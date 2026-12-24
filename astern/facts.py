"""A metadata-only index over every transcript: what was called, by which model, who wrote.

``sync`` keeps what a session *said* (turns, with their text). Measuring the agent setup over
months needs the opposite: every transcript, subagents included, and no text at all. This
module reads each transcript once and keeps, per transcript, a few small tables that
*reducers* extract from its records:

- ``messages``: one row per API message, ``[time, id, model, effort, input, cache write,
  cache read, output, cache write kept an hour]`` (one message spans several lines; it is counted
  once). The last is a part of ``cache write``, with a price of its own: 0 where a record does not say,
  and missing from the row of a transcript deleted before version 4, which has eight columns;
- ``calls``: one row per tool call, ``[time, id, tool, target, lines, cwd]``. The target is the
  file path, the skill, the subagent type, or the *programs* of a Bash command
  (:func:`command_programs`), never the command; ``lines`` is how many lines an edit adds;
  ``cwd`` is given when it changes, else ``None``;
- ``imports``: one row per source file written whole and not read or edited before,
  ``[time, id, path, lines, names]``: the top-level modules or packages it imports, never its
  text, so that reuse can be told from rewriting;
- ``prompts``: one row per message that starts work, ``[time, id, writer, characters]``, with
  who wrote it (:func:`writer`), never what;
- ``landed``: one row per commit made (``["commit", time, call id, short hash, cwd]``) and per
  pull request linked or merged (``["pr"/"merge", time, call id, "owner/repo#n", cwd]``), read
  from the results of the calls, so a commit joins its session with no trailer (a commit made
  with ``git commit -q`` prints no hash and is missed);
- ``listings``: one row per list of skills the session was shown, ``[time, id, skills,
  characters, first list?, names]``: which skills were installed, and what listing them costs;
- ``about``: the session's cwd, branch, version, entry point and bridge id, its tool results
  and how many were errors.

The index is one SQLite file (``<data dir>/facts.sqlite``), keyed by transcript, and
incremental: a transcript whose size and time did not change is not read again. ``reducers=``
is the seam: another tool adds its own table to the same pass instead of reading the
transcripts a second time.

A resumed or forked session repeats the records of the one it came from, so rows carry a short
hash of the record's id and :func:`rows` drops repeats across transcripts.

>>> command_programs("cd /x && git commit -m 'a note' | cat", programs={"cd", "git", "cat"})
'cd && git commit | cat'
>>> writer({"origin": {"kind": "human"}, "promptSource": "typed"}, "do it")
'person'
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import zlib
from collections.abc import Callable, Iterable, Iterator, Mapping
from functools import lru_cache
from hashlib import blake2b
from pathlib import Path
from typing import Any

from astern.sources import ALL_HOMES, KINDS, SessionFile, fast_loads, iter_session_files

#: Raise it when a reducer's rows change shape or meaning: every transcript still on disk is then
#: read again. One deleted since keeps the rows it had.
FACTS_VERSION = 4
DB_NAME = "facts.sqlite"
EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
AGENT_TOOLS = ("Agent", "Task")

Reducer = Callable[[Iterable[Mapping[str, Any]]], Any]


# --- reading ------------------------------------------------------------------

_ASSISTANT, _USER = b'"type":"assistant"', b'"type":"user"'
_RESULT, _ERROR = b'"type":"tool_result"', b'"is_error":true'
_META = (b'"type":"bridge-session"', b'"type":"pr-link"')
_LISTING = b'"type":"skill_listing"'
#: What git prints for a commit (``[main abc1234] subject``), and gh for a merge.
_COMMIT = re.compile(rb"\[[^\[\]\"\n]{1,120} ([0-9a-f]{7,12})\] ")
_MERGED = re.compile(rb"erged pull request ((?:[\w.-]+/[\w.-]+)?#\d+)")


#: Claude Code writes compact JSON, which the byte tests here rely on; an imported or rewritten
#: transcript may not be, and is made so first.
_SPACED = b'": '


def _compact(line: bytes) -> bytes:
    try:
        record = fast_loads(line.decode("utf-8", "replace"))
    except ValueError:
        return b""
    return json.dumps(record, separators=(",", ":"), ensure_ascii=False).encode()


def _landed_in(line: bytes) -> list[list[str]]:
    """The commits and merges a tool result's line reports: ``[["commit", hash], ...]``."""
    out = []
    if b" changed" in line:
        out += [["commit", h.decode()] for h in _COMMIT.findall(line)]
    if b"erged pull request " in line:
        out += [["merge", n.decode()] for n in _MERGED.findall(line)]
    return [list(x) for x in dict.fromkeys(map(tuple, out))]


def light_records(path: str | os.PathLike[str]) -> Iterator[Mapping[str, Any]]:
    """The records of a transcript the reducers read. A line is decoded only when it is an
    assistant line, a prompt, a ``bridge-session``, a ``pr-link`` or a skill listing; a tool result (most of the
    bytes) becomes ``{"type": "tool_result", "error": bool}``, decoded only when it reports a
    commit or a merge (then with ``landed``, ``timestamp``, ``cwd`` and ``call``)."""
    with open(path, "rb") as fh:
        for line in fh:
            if _SPACED in line[:80]:
                line = _compact(line)
            if _ASSISTANT in line or (_USER in line and _RESULT not in line):
                pass
            elif _USER in line:
                result = {"type": "tool_result", "error": _ERROR in line}
                landed = _landed_in(line)
                if landed:
                    result.update(_result_facts(line), landed=landed)
                yield result
                continue
            elif _LISTING not in line and not any(m in line[:400] for m in _META):
                continue
            try:
                record = fast_loads(line.decode("utf-8", "replace"))
            except ValueError:
                continue
            if isinstance(record, dict):
                yield record


def _result_facts(line: bytes) -> dict[str, Any]:
    try:
        record = fast_loads(line.decode("utf-8", "replace"))
        blocks = record["message"]["content"]
        call = next(b["tool_use_id"] for b in blocks if b.get("tool_use_id"))
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration):
        return {}
    return {"timestamp": record.get("timestamp"), "cwd": record.get("cwd"), "call": call}


def short_id(text: str | None) -> str:
    """A short hash of a record's id: enough to drop repeats, nothing to read back."""
    return blake2b((text or "").encode(), digest_size=6).hexdigest() if text else ""


# --- a Bash command as its programs -------------------------------------------

_SPLIT = re.compile(r"([;&(|\n]+)")
_ASSIGNMENTS = re.compile(r"^(?:\w+=\S*\s+)+")
#: Programs whose first word (two for ``gh``) is a subcommand worth keeping, not an argument.
SUBCOMMANDS = {
    **dict.fromkeys(
        ["git", "npm", "pnpm", "yarn", "bun", "uv", "pip", "cargo", "docker", "aws", "brew", "priv", "ol", "wads", "crowsnest", "annals", "astern", "opsward", "ir", "projreg", "whenthen", "correspond", "skill", "equerry", "systemctl"], 1),
    "gh": 2,
}  # fmt: skip
_SUBCOMMAND = re.compile(r"[a-z][a-z-]{0,19}$")
_DROPPED_RUN = re.compile(r"(?:_\s*([;&(|\n]+)\s*)+")
#: What is kept of a segment that names a SKILL.md: the readers, short flags, redirects, the path.
_SKILL_READERS = frozenset(["cat", "head", "tail", "sed", "less", "bat", "nl"])


#: ``git`` is ``git.exe`` on Windows, and is called ``git`` there too.
_WINDOWS_SUFFIX = re.compile(r"\.(?:exe|cmd|bat|com)$", re.IGNORECASE)


@lru_cache(maxsize=1)
def path_programs() -> frozenset[str]:
    """The names of the executables on ``$PATH``, and the shell's own that matter here."""
    names = {"cd", "source", "export", "echo", "printf", "test", "for", "while", "if"}
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        try:
            names.update(_WINDOWS_SUFFIX.sub("", n) for n in os.listdir(folder or "."))
        except OSError:
            continue
    return frozenset(names)


def _head(segment: str, programs: Iterable[str]) -> str:
    words = _ASSIGNMENTS.sub("", segment.strip() + " ").split(None, 3)
    if not words:
        return ""
    program = _WINDOWS_SUFFIX.sub("", re.split(r"[/\\]", words[0])[-1])
    if program not in programs:
        return "_"
    if "SKILL.md" in segment:
        kept = [w for w in segment.split()[1:]
                if "SKILL.md" in w or w in (">", ">>") or (w[0] == "-" and len(w) < 12)
                or w.strip("'\"") in _SKILL_READERS]  # fmt: skip
        return " ".join([program, *kept])
    kept = [program]
    for word in words[1 : 1 + SUBCOMMANDS.get(program, 0)]:
        if not _SUBCOMMAND.match(word):
            break
        kept.append(word)
    return " ".join(kept)


def command_programs(command: str, *, programs: Iterable[str] | None = None) -> str:
    """A Bash command reduced to its programs, each with its subcommand, and the separators
    between them; a segment that starts with no known program (prose in a heredoc, code) is ``_``.
    Arguments are dropped, but for the path of a ``SKILL.md`` a segment names.

    >>> p = {"rg", "gh", "cat"}
    >>> command_programs("gh search issues 'private words'; rg secret", programs=p)
    'gh search issues ; rg'
    >>> command_programs("cat ~/.claude/skills/a/SKILL.md | head", programs=p | {"head"})
    'cat ~/.claude/skills/a/SKILL.md | head'
    """
    known = path_programs() if programs is None else programs
    parts = _SPLIT.split(command)
    out = [part if i % 2 else _head(part, known) for i, part in enumerate(parts)]
    text = " ".join(x for x in out if x)
    return _DROPPED_RUN.sub(lambda m: f"_ {m.group(1)} ", text).strip()


# --- who wrote a prompt -------------------------------------------------------

#: Text openings that say who wrote a message whose record does not (older Claude Code).
WRITER_OPENINGS = (
    ("<task-notification", "task"),
    ("<cross-session-message", "session"),
    ("Another Claude session sent", "session"),
    ('From "', "session"),
    ("<local-command", ""),
    ("<command-", "person"),
    ("<bash-", "person"),
    ("<system-reminder", "harness"),
)
_BY_ORIGIN = {
    "human": "person", "peer": "session", "task-notification": "task",
    "task_notification": "task", "scheduled": "schedule", "sdk": "program", "system": "harness",
}  # fmt: skip


#: A message another program relays for a person: its sender's name says it is a connector.
_CONNECTOR = re.compile(r'(?:from-name=|From )"[^"\n]{0,80}\bconnector\b')


def writer(record: Mapping[str, Any], text: str) -> str:
    """Who wrote a ``user`` record: ``person``, ``session`` (another one), ``connector`` (a person,
    through an app that relays to the session), ``task`` (a background
    task's notice, or the report of a subagent of this session), ``schedule``, ``program`` (a
    headless run), ``harness`` (the summary of a compacted context too), ``unknown``, or
    ``""`` for a line that asks nothing (a local command's output). A slash command is a person's.

    The record says so since mid 2026 (``origin.kind``, ``turnOrigin``, ``promptSource``); before,
    only the opening of the text does (:data:`WRITER_OPENINGS`), else it is ``unknown``.
    """
    if record.get("isCompactSummary"):  # it repeats the origin of the turn it cut
        return "harness"
    turn, origin = record.get("turnOrigin"), record.get("origin") or {}
    if origin.get("senderTaskId"):  # a "peer" too, but one this session started
        return "task"
    kinds = [
        turn if turn == "scheduled" else None,
        origin.get("kind"),
        turn if isinstance(turn, str) else None,
    ]
    start = text.lstrip()
    found = next((_BY_ORIGIN[kind] for kind in kinds if kind in _BY_ORIGIN), None)
    if found is None:
        found = next(
            (who for opening, who in WRITER_OPENINGS if start.startswith(opening)), None
        )
    if found is not None:
        return (
            "connector"
            if found == "session" and _CONNECTOR.search(start[:600])
            else found
        )
    source = record.get("promptSource")
    if source == "sdk" or str(record.get("entrypoint", "")).startswith("sdk"):
        return "program"
    if source in ("typed", "queued"):
        return "person"
    return "harness" if record.get("isMeta") or source == "system" else "unknown"


# --- the reducers -------------------------------------------------------------


def messages(records: Iterable[Mapping[str, Any]]) -> list[list]:
    """One row per API message: its model, effort and tokens (the last line's figures)."""
    seen: dict[str, list] = {}
    for r in records:
        if r.get("type") != "assistant":
            continue
        m = r.get("message") or {}
        u = m.get("usage")
        if not isinstance(u, dict) or m.get("model") == "<synthetic>":
            continue
        split = u.get("cache_creation")
        hour = split.get("ephemeral_1h_input_tokens") if isinstance(split, dict) else 0
        write = int(u.get("cache_creation_input_tokens") or 0)
        key = m.get("id") or r.get("uuid") or str(len(seen))
        first = seen.get(key)
        seen[key] = [
            first[0] if first else str(r.get("timestamp") or "")[:19], short_id(key),
            m.get("model") or "", r.get("effort") or r.get("perTurnEffort") or "",
            int(u.get("input_tokens") or 0), write, int(u.get("cache_read_input_tokens") or 0),
            int(u.get("output_tokens") or 0), max(0, min(int(hour or 0), write)),
        ]  # fmt: skip
    return list(seen.values())


def _n_lines(value: Any) -> int:
    return value.count("\n") + 1 if isinstance(value, str) and value else 0


def _target(name: str, args: Mapping[str, Any]) -> str:
    if name == "Bash":
        return command_programs(str(args.get("command") or ""))
    if name in AGENT_TOOLS:
        kind = str(args.get("subagent_type") or "")
        return f"{kind}|{args['model']}" if args.get("model") else kind
    if name == "Skill":
        return str(args.get("skill") or "")
    return str(args.get("file_path") or args.get("notebook_path") or "")


def calls(records: Iterable[Mapping[str, Any]]) -> list[list]:
    """One row per tool call: the tool, its target (no text), the lines an edit adds, the cwd
    when it changed."""
    out, cwd, seen = [], None, set()
    for r in records:
        content = (r.get("message") or {}).get("content")
        if r.get("type") != "assistant" or not isinstance(content, list):
            continue
        for b in content:
            if not isinstance(b, dict) or b.get("type") != "tool_use":
                continue
            ident = short_id(b.get("id"))
            if ident and ident in seen:
                continue
            seen.add(ident)
            name = str(b.get("name") or "")
            args = b.get("input") if isinstance(b.get("input"), dict) else {}
            lines = 0
            if name in EDIT_TOOLS:
                edits = args.get("edits") if name == "MultiEdit" else [args]
                for e in edits if isinstance(edits, list) else []:
                    new = e.get("content") or e.get("new_string") or e.get("new_source")
                    lines += max(_n_lines(new) - _n_lines(e.get("old_string")), 0)
            here = str(r.get("cwd") or "")
            out.append([str(r.get("timestamp") or "")[:19], ident, name, _target(name, args),
                        lines, here if here != cwd else None])  # fmt: skip
            cwd = here
    return out


_PY_IMPORT = re.compile(
    r"^[ \t]*(?:from[ \t]+([A-Za-z_]\w*)[\w.]*[ \t]+import\b|import[ \t]+([A-Za-z_][\w., \t]*))",
    re.MULTILINE,
)
_JS_IMPORT = re.compile(
    r"""(?:\bfrom|\bimport|\brequire\()\s*['"]((?:@[\w.-]+/)?[\w-][\w.-]*)"""
)
SOURCE_SUFFIXES = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs")


def imported_names(path: str, text: str) -> list[str]:
    """The top-level modules (Python) or packages (JS/TS) a source file imports, sorted.

    >>> imported_names("a.py", "import os.path, json as j\\nfrom dol.base import Store\\nfrom . import x")
    ['dol', 'json', 'os']
    >>> imported_names("a.ts", "import {z} from 'zod'; import x from './x'; import '@a/b/c'")
    ['@a/b', 'zod']
    """
    if not path.endswith(".py"):
        return sorted(set(_JS_IMPORT.findall(text)))
    out = set()
    for module, several in _PY_IMPORT.findall(text):
        parts = (
            [module]
            if module
            else [p.split()[0] for p in several.split(",") if p.split()]
        )
        out.update(p.split(".")[0] for p in parts)
    return sorted(out - {""})


def imports(records: Iterable[Mapping[str, Any]]) -> list[list]:
    """One row per new source file: a Write of a file the transcript had not touched before."""
    out, seen = [], set()
    for r in records:
        content = (r.get("message") or {}).get("content")
        if r.get("type") != "assistant" or not isinstance(content, list):
            continue
        for b in content:
            args = (
                b.get("input")
                if isinstance(b, dict) and b.get("type") == "tool_use"
                else None
            )
            path = str(args.get("file_path") or "") if isinstance(args, dict) else ""
            if not path.endswith(SOURCE_SUFFIXES):
                continue
            if b.get("name") == "Write" and path not in seen:
                text = str(args.get("content") or "")
                out.append([str(r.get("timestamp") or "")[:19], short_id(b.get("id")), path,
                            _n_lines(text), imported_names(path, text)])  # fmt: skip
            seen.add(path)
    return out


def _text(record: Mapping[str, Any]) -> str:
    content = (record.get("message") or {}).get("content")
    if isinstance(content, list):
        content = " ".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return content if isinstance(content, str) else ""


def prompts(records: Iterable[Mapping[str, Any]]) -> list[list]:
    """One row per message that starts or feeds work: when, who wrote it, how long it is."""
    out = []
    for r in records:
        if r.get("type") != "user":
            continue
        text = _text(r)
        who = writer(r, text)
        if who and text.strip():
            out.append([str(r.get("timestamp") or "")[:19], short_id(r.get("uuid")), who, len(text)])  # fmt: skip
    return out


def landed(records: Iterable[Mapping[str, Any]]) -> list[list]:
    """The commits made, and the pull requests linked and merged, each once."""
    out: dict[tuple, list] = {}
    for r in records:
        when, cwd = str(r.get("timestamp") or "")[:19], str(r.get("cwd") or "")
        found = [[k, v] for k, v in r.get("landed") or ()]
        if r.get("type") == "pr-link":
            found = [["pr", f"{r.get('prRepository') or ''}#{r.get('prNumber')}"]]
        for kind, what in found:
            out.setdefault((kind, what), [kind, when, short_id(r.get("call")), what, cwd])
    return list(out.values())


def listings(records: Iterable[Mapping[str, Any]]) -> list[list]:
    """Each list of skills the session was shown: how many, how long, their names."""
    out = []
    for r in records:
        a = r.get("attachment")
        if isinstance(a, dict) and a.get("type") == "skill_listing":
            names = a.get("names") or []
            out.append([str(r.get("timestamp") or "")[:19], short_id(r.get("uuid")),
                        a.get("skillCount") or len(names), len(a.get("content") or ""),
                        bool(a.get("isInitial")), names])  # fmt: skip
    return out


def about(records: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """The transcript's own facts: first and last time, cwd, branch, version, entry point, bridge id, tool results."""
    out: dict[str, Any] = {"results": 0, "errors": 0}
    for r in records:
        if r.get("type") == "tool_result":
            out["results"] += 1
            out["errors"] += r["error"]
            continue
        if r.get("timestamp"):
            when = str(r["timestamp"])[:19]
            out["first"] = min(out.get("first", when), when)
            out["last"] = max(out.get("last", when), when)
        if r.get("bridgeSessionId"):
            out["bridge"] = r["bridgeSessionId"]
        for ours, theirs in (("cwd", "cwd"), ("branch", "gitBranch"), ("version", "version"),
                             ("entrypoint", "entrypoint")):  # fmt: skip
            if r.get(theirs) and ours not in out:
                out[ours] = r[theirs]
    return out


DFLT_REDUCERS: dict[str, Reducer] = {
    "messages": messages, "calls": calls, "imports": imports, "prompts": prompts, "landed": landed,
    "listings": listings, "about": about,
}  # fmt: skip


# --- the index ----------------------------------------------------------------


def facts_path(db: str | os.PathLike[str] | None = None) -> Path:
    """``db``, else ``facts.sqlite`` in astern's data folder."""
    from astern.store import data_dir

    return Path(db).expanduser() if db else data_dir() / DB_NAME


def _connect(db: str | os.PathLike[str] | None) -> sqlite3.Connection:
    path = facts_path(db)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=60)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute(
        "CREATE TABLE IF NOT EXISTS transcripts (key TEXT PRIMARY KEY, home TEXT, session TEXT,"
        " parent TEXT, kind TEXT, project TEXT, size INTEGER, mtime REAL, version INTEGER)"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS facts (key TEXT, reducer TEXT, value BLOB,"
        " PRIMARY KEY (key, reducer))"
    )
    return con


def _key(sf: SessionFile) -> str:
    return f"{sf.parent_id or ''}/{sf.session_id}"


def _reduce(job: tuple[SessionFile, Mapping[str, Reducer]]) -> tuple[SessionFile, dict]:
    sf, reducers = job
    try:
        records = list(light_records(sf.path))
    except OSError:
        return sf, {}
    return sf, {
        name: zlib.compress(json.dumps(reduce(records)).encode(), 6)
        for name, reduce in reducers.items()
    }


def scan(
    home: Any = ALL_HOMES,
    *,
    db: str | os.PathLike[str] | None = None,
    reducers: Mapping[str, Reducer] | None = None,
    since_days: float | None = None,
    kinds: Iterable[str] = KINDS,
    workers: int = 1,
    budget: float | None = None,
) -> dict[str, Any]:
    """Bring the index up to date: read each new or changed transcript once.

    ``reducers`` adds or replaces tables (name to a function of the records); a transcript that
    lacks one of them is read again. ``budget`` stops after that many seconds (the rest is read
    by the next call, newest first). Returns counts: read, unchanged, left, bytes, seconds.
    """
    wanted = {**DFLT_REDUCERS, **(reducers or {})}
    start = time.time()
    con = _connect(db)
    have: dict[str, set[str]] = {}
    for key, name in con.execute("SELECT key, reducer FROM facts"):
        have.setdefault(key, set()).add(name)
    known = {
        k: (s, m, v)
        for k, s, m, v in con.execute("SELECT key, size, mtime, version FROM transcripts")
    }
    jobs, unchanged = [], 0
    for sf in iter_session_files(home, since_days=since_days, kinds=kinds):
        key = _key(sf)
        same = known.get(key) == (sf.size, sf.mtime, FACTS_VERSION)
        missing = {
            n: r for n, r in wanted.items() if not same or n not in have.get(key, ())
        }
        if missing:
            jobs.append((sf, missing))
        else:
            unchanged += 1
    done = size = 0

    def store(sf: SessionFile, values: dict) -> None:
        nonlocal done, size
        key = _key(sf)
        con.execute(
            "INSERT OR REPLACE INTO transcripts VALUES (?,?,?,?,?,?,?,?,?)",
            (key, sf.home, sf.session_id, sf.parent_id, sf.kind, sf.project_slug, sf.size,
             sf.mtime, FACTS_VERSION),
        )  # fmt: skip
        con.executemany(
            "INSERT OR REPLACE INTO facts VALUES (?,?,?)",
            [(key, name, value) for name, value in values.items()],
        )
        done += 1
        size += sf.size
        if done % 200 == 0:
            con.commit()

    def late() -> bool:
        return budget is not None and time.time() - start > budget

    if workers > 1 and len(jobs) > workers:
        from multiprocessing import get_context

        with get_context("spawn").Pool(workers) as pool:
            for sf, values in pool.imap_unordered(_reduce, jobs, chunksize=4):
                if values:
                    store(sf, values)
                if late():
                    pool.terminate()
                    break
    else:
        for job in jobs:
            sf, values = _reduce(job)
            if values:
                store(sf, values)
            if late():
                break
    con.commit()
    con.close()
    return {"read": done, "unchanged": unchanged, "left": len(jobs) - done, "bytes": size,
            "seconds": round(time.time() - start, 1)}  # fmt: skip


def transcripts(
    *,
    db: str | os.PathLike[str] | None = None,
    tables: Iterable[str] | None = None,
    kinds: Iterable[str] = KINDS,
) -> Iterator[dict[str, Any]]:
    """Each indexed transcript, oldest first: its facts (``session``, ``parent``, ``kind``,
    ``home``, ``project``, ``mtime``) and the named tables (default: all, those of added reducers too). ``kinds`` keeps only those transcripts."""
    tables, kinds = None if tables is None else set(tables), set(kinds)
    con = _connect(db)
    try:
        cursor = con.execute(
            "SELECT key, home, session, parent, kind, project, mtime FROM transcripts ORDER BY mtime"
        )
        for key, home, session, parent, kind, project, mtime in cursor.fetchall():
            if kind not in kinds:
                continue
            out = {"home": home, "session": session, "parent": parent, "kind": kind,
                   "project": project, "mtime": mtime}  # fmt: skip
            for name, value in con.execute("SELECT reducer, value FROM facts WHERE key = ?", (key,)):  # fmt: skip
                if tables is None or name in tables:
                    out[name] = json.loads(zlib.decompress(value))
            yield out
    finally:
        con.close()


def rows(
    table: str, *, db: str | os.PathLike[str] | None = None, id_column: int = 1
) -> Iterator[tuple[dict[str, Any], list]]:
    """``(transcript, row)`` for every row of one table, a repeated record given once: the
    earliest transcript that holds it keeps it."""
    seen: set[str] = set()
    for t in transcripts(db=db, tables=(table, "about")):
        for row in t.pop(table, None) or []:
            ident = row[id_column]
            if ident and ident in seen:
                continue
            seen.add(ident)
            yield t, row
