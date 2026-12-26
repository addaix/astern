"""From a line of code back to the session turn that wrote it.

The chain, and why each link is needed:

1. **git** — ``git blame -L`` names the *last* commit to touch the line, which after
   a CI ``ruff format`` pass is a bot; ``git log -S`` names the commit that
   *introduced* the text. Both are reported, because when they differ the second is
   almost always the one you wanted.
2. **the trailer** — a ``Claude-Session: https://claude.ai/code/session_<id>`` line in
   the commit message. That ``<id>`` is the *claude.ai* session id, which is **not**
   the local transcript's ``sessionId``: the transcript carries a ``bridge-session``
   record (``{"sessionId": <uuid>, "bridgeSessionId": "cse_<id>"}``) that joins the
   two, and :func:`astern.turns.session_meta` keeps it as ``bridge_session_id``.
3. **the store** — the session's turns *and its subagents'* turns are searched for the
   ``Edit`` / ``Write`` / ``Bash`` call whose ``input_text`` contains the line. The
   subagent half is not optional: an agent that delegates writes the code from the
   subagent transcript, and the parent's turns never contain the line.

With no trailer (older work, another machine) step 2 has nothing to say, so step 3
runs over every session whose ``cwd`` is inside the repo, narrowed to a date window
around the commit.

>>> normalize('  return  sum(x)   ')
'return sum(x)'
>>> loose("f('a', 12)")
"f('a', 0)"
>>> session_id_from_trailer('feat: x\\n\\nClaude-Session: https://claude.ai/code/session_01ABC')
'01ABC'
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from astern.store import Store

#: The tools whose ``input_text`` can carry a line of source, best first. A ``Write``
#: or ``Edit`` *is* the line; a ``Bash`` heredoc merely might be, so it ranks lower.
WRITE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
SHELL_TOOLS = ("Bash",)

#: How much of the turn's prose to carry back, per the answer's contract.
PROMPT_CHARS = 300
EXCERPT_CHARS = 500

#: A line shorter than this matches too much to be evidence of anything.
MIN_NEEDLE_CHARS = 8

#: The same floor for a *path* needle, which is specific at a length a line is not.
MIN_PATH_CHARS = 4

#: A commit subject shorter than this is shared by too many commits.
MIN_SUBJECT_CHARS = 16

#: A commit is dated within its session's records, give or take a clock.
COMMIT_SLACK_MINUTES = 10.0

#: A line is written before its commit, give or take a day (an author date can be older).
AFTER_COMMIT = timedelta(days=1)

#: How many letters a line needs for its digits to be safely ignored.
MIN_LOOSE_LETTERS = 5

_NOT_LETTERS_RE = re.compile(r"[\W\d_]+")

#: The calls that make a commit or a pull request, as opposed to mentioning one.
_COMMITS_RE = re.compile(
    r"\bgit\s+(?:-[cC]\s+\S+\s+|--\S+\s+)*commit(?![\w-])"
    r"|\bgh\s+pr\s+(?:create|merge|edit)\b"
    r"|\bgh\s+api\b(?=[^|\n]*/pulls\b)(?=[^|\n]*\s(?:-X|--method|-f|-F|--field|--input)\b)"
)
_PR_SUFFIX_RE = re.compile(r"\s*\(#\d+\)$")
#: A trailer starts its line; prose that merely mentions ``Claude-Session:`` does not.
_TRAILER_RE = re.compile(
    r"^\s*Claude-Session:\s*(\S*session_[A-Za-z0-9]+)", re.IGNORECASE | re.MULTILINE
)
_SESSION_IN_URL_RE = re.compile(r"session_([A-Za-z0-9]+)")
_QUOTES_RE = re.compile(r"[\"'`]")
_DIGITS_RE = re.compile(r"\d+")


# --- normalization ------------------------------------------------------------


def normalize(text: str) -> str:
    """Collapse every run of whitespace, so indentation and reflow stop mattering.

    >>> normalize('a\\t b\\n  c ')
    'a b c'
    """
    return " ".join(str(text).split())


def loose(text: str) -> str:
    """:func:`normalize`, then flatten quote style and every integer literal.

    A formatter rewrites ``'x'`` to ``"x"`` and a refactor renumbers a constant
    without either being a different line; this is the second pass that still finds it.

    >>> loose('assert n == 42, "boom"')
    "assert n == 0, 'boom'"
    """
    return _DIGITS_RE.sub("0", _QUOTES_RE.sub("'", normalize(text)))


# --- git ----------------------------------------------------------------------


def _git(repo: str | Path, *args: str, timeout: float = 60.0) -> str:
    """Run one ``git`` command in ``repo``; empty string if it fails at all."""
    try:
        out = subprocess.run(
            ["git", *args],
            cwd=str(repo),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout if out.returncode == 0 else ""


def repo_root(path: str | Path) -> str | None:
    """The work tree containing ``path`` (a file or a directory), or ``None``."""
    p = Path(path).expanduser().resolve()
    start = p if p.is_dir() else p.parent
    root = _git(start, "rev-parse", "--show-toplevel").strip()
    return root or None


def session_id_from_trailer(message: str) -> str | None:
    """The claude.ai session id in a commit message's ``Claude-Session:`` trailer.

    Accepts the URL form and a bare ``session_<id>``; returns the id without prefix.

    >>> session_id_from_trailer('no trailer here') is None
    True
    >>> session_id_from_trailer('x\\n\\nClaude-Session: session_01Z9')
    '01Z9'
    """
    m = _TRAILER_RE.search(message or "")
    if not m:
        return None
    return _SESSION_IN_URL_RE.search(m.group(1)).group(1)


def bridge_key(raw: str) -> str:
    """The comparable half of a bridge id: ``cse_01AB`` and ``session_01AB`` agree.

    The transcript's ``bridge-session`` record prefixes the id ``cse_``; the commit
    trailer's URL prefixes the same id ``session_``. Only the tail is the identity.

    >>> bridge_key('cse_01AB'), bridge_key('session_01AB'), bridge_key('01AB')
    ('01AB', '01AB', '01AB')
    """
    raw = (raw or "").strip()
    return raw.rsplit("_", 1)[-1] if "_" in raw else raw


def commit_record(repo: str | Path, sha: str) -> dict[str, Any] | None:
    """One commit as ``{sha, short_sha, subject, author, date, session_id}``."""
    if not sha:
        return None
    out = _git(repo, "show", "-s", "--format=%H%x00%h%x00%s%x00%an%x00%aI%x00%B", sha)
    if not out:
        return None
    parts = out.split("\x00")
    if len(parts) < 6:
        return None
    return {
        "sha": parts[0].strip(),
        "short_sha": parts[1].strip(),
        "subject": parts[2].strip(),
        "author": parts[3].strip(),
        "date": parts[4].strip(),
        "session_id": session_id_from_trailer(parts[5]),
    }


def blame_commit(repo: str | Path, rel_path: str, line: int) -> str:
    """The sha of the commit that last touched ``line`` (``''`` when blame fails)."""
    out = _git(repo, "blame", "-L", f"{line},{line}", "--porcelain", "--", str(rel_path))
    if not out:
        return ""
    first = out.splitlines()[0].split(" ", 1)[0]
    return "" if set(first) == {"0"} else first


def introducing_commit(repo: str | Path, rel_path: str, text: str) -> str:
    """The oldest commit whose diff changed the count of ``text`` in ``rel_path``."""
    needle = normalize(text)
    if len(needle) < MIN_NEEDLE_CHARS:
        return ""
    out = _git(
        repo,
        "log",
        "--reverse",
        "--format=%H",
        f"-S{text.strip()}",
        "--",
        str(rel_path),
    )
    lines = [l for l in out.splitlines() if l.strip()]
    return lines[0].strip() if lines else ""


def sessions_open_at(
    store: Store, when: datetime, *, slack_minutes: float = COMMIT_SLACK_MINUTES
) -> list[str]:
    """Sessions of any folder whose first and last records surround ``when``."""
    slack = timedelta(minutes=slack_minutes)
    out = []
    for sid in store.sessions:
        s = store.sessions[sid]
        start, end = _iso(s.get("started_at") or ""), _iso(s.get("ended_at") or "")
        if start and end and start - slack <= when <= end + slack:
            out.append(sid)
    return out


def store_span(store: Store) -> tuple[str | None, str | None]:
    """When the store's first session started and its last one ended (ISO, or ``None``)."""
    rows = [store.sessions[sid] for sid in store.sessions]
    starts = [r["started_at"] for r in rows if r.get("started_at")]
    ends = [r["ended_at"] for r in rows if r.get("ended_at")]
    return min(starts, default=None), max(ends, default=None)


def committed_by(
    store: Store, commit: dict[str, Any], session_ids: Iterable[str]
) -> list[dict[str, Any]]:
    """Shell calls that carry a commit's subject: who typed the commit, or its PR title.

    The way to a session when the message holds no trailer (a public repository may strip
    it on purpose). GitHub's `` (#12)`` suffix is dropped first, since a squash merge adds
    it after the session wrote the title. A short subject proves nothing and finds none.
    """
    subject = _PR_SUFFIX_RE.sub("", commit.get("subject") or "")
    if len(normalize(subject)) < MIN_SUBJECT_CHARS:
        return []
    hits = rank_hits(
        h
        for h in iter_hits(store, session_ids, subject, keep_input=True)
        if h["tool"] in SHELL_TOOLS
        and h["match"] == "exact"
        and _COMMITS_RE.search(h["input_text"])
    )
    return [{k: v for k, v in h.items() if k != "input_text"} for h in hits]


#: The fields that repeat what someone wrote.
_WRITTEN_FIELDS = frozenset(
    {"text", "subject", "digest", "user_prompt", "assistant_excerpt"}
)


def redact(result: dict[str, Any], *, forms: Iterable[str] = ()) -> dict[str, Any]:
    """``why``'s answer without the text, the subjects, the prompts or the prose.

    Lengths stand in for them, and each of ``forms`` (the text's lines) is blanked
    wherever else it occurs, a path or a note included. For tracing something that must
    not be repeated, a secret or personal data, into a terminal, a transcript or an
    issue. Ids, dates and paths stay: a file *named* after part of the text still shows.

    >>> redact({'text': 'abc', 'hits': [{'tool': 'Bash', 'digest': 'xy'}], 'entire': {}})
    {'text': '<3 chars>', 'hits': [{'tool': 'Bash', 'digest': '<2 chars>'}], 'entire': None}
    >>> redact({'notes': ['see tok_12345']}, forms=['tok_12345'])
    {'notes': ['see <text>'], 'entire': None}
    """
    known = sorted((f for f in forms if f), key=len, reverse=True)

    def clean(value: Any, key: str = "") -> Any:
        if key in _WRITTEN_FIELDS:
            return f"<{len(str(value or ''))} chars>"
        if isinstance(value, dict):
            return {k: clean(v, k) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [clean(v) for v in value]
        if isinstance(value, str):
            for form in known:
                value = value.replace(form, "<text>")
        return value

    return {**clean({k: v for k, v in result.items() if k != "entire"}), "entire": None}


def line_text(repo: str | Path, rel_path: str, line: int) -> str:
    """Line ``line`` of the working-tree file (1-based), or ``''``."""
    p = Path(repo) / rel_path
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            for i, raw in enumerate(f, 1):
                if i == line:
                    return raw.rstrip("\n")
    except OSError:
        return ""
    return ""


def changed_files(repo: str | Path, sha: str) -> list[str]:
    """The paths one commit touched."""
    out = _git(repo, "show", "--name-only", "--format=", sha)
    return [l.strip() for l in out.splitlines() if l.strip()]


# --- the Entire CLI, when this repo is enabled ---------------------------------


def entire_available(repo: str | Path) -> bool:
    """Is the ``entire`` binary on PATH *and* enabled in this repo?"""
    if shutil.which("entire") is None:
        return False
    return (Path(repo) / ".entire" / "settings.json").is_file()


def entire_why(
    repo: str | Path, rel_path: str, line: int, *, timeout: float = 60.0
) -> Any:
    """``entire why <file>:<line> --json``, verbatim; ``None`` when unavailable.

    Generation-time provenance, and therefore the better answer when it exists —
    Entire recorded the checkpoint as the line was written. It only speaks for work
    done after the repo was enabled, which is why astern's own chain runs regardless.
    """
    if not entire_available(repo):
        return None
    try:
        out = subprocess.run(
            ["entire", "why", f"{rel_path}:{line}", "--json"],
            cwd=str(repo),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as e:
        return {"error": f"{type(e).__name__}: {e}"}
    if out.returncode != 0:
        return {"error": (out.stderr or out.stdout).strip()[:500]}
    try:
        return json.loads(out.stdout)
    except ValueError:
        return {"error": "entire why --json did not return JSON"}


# --- searching the store ------------------------------------------------------


def _iso(ts: str):
    try:
        found = datetime.fromisoformat((ts or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return found if found.tzinfo else found.replace(tzinfo=timezone.utc)


def sessions_for_bridge(store: Store, bridge_id: str) -> list[str]:
    """Local session ids whose ``bridge_session_id`` is the trailer's claude.ai id."""
    want = bridge_key(bridge_id)
    return [
        sid
        for sid in store.sessions
        if bridge_key(store.sessions[sid].get("bridge_session_id") or "") == want and want
    ]


def with_subagents(store: Store, session_ids: Iterable[str]) -> list[str]:
    """``session_ids`` plus every stored transcript nested under one of them."""
    out = list(dict.fromkeys(session_ids))
    parents = set(out)
    for sid in store.sessions:
        if sid in parents:
            continue
        if (store.sessions[sid].get("parent_id") or "") in parents:
            out.append(sid)
    return out


def _is_inside(folder: str, root: str, *, path: Any = os.path) -> bool:
    """Whether ``folder`` is ``root`` or lies below it, compared as the system compares paths:
    without regard to case on Windows (``path`` is the module of path rules).

    >>> import ntpath, posixpath
    >>> _is_inside(r"c:\\users\\x\\Proj\\src", r"C:\\Users\\x\\proj", path=ntpath)
    True
    >>> [_is_inside(f, "/w/proj", path=posixpath) for f in ("/w/proj", "/w/Proj", "/w/proj2")]
    [True, False, False]
    """
    folder, root = path.normcase(folder), path.normcase(root)
    return folder == root or folder.startswith(root.rstrip(path.sep) + path.sep)


def sessions_in_repo(
    store: Store, repo: str, *, around: datetime | None = None, window_days: float = 14.0
) -> list[str]:
    """Session ids whose ``cwd`` is inside ``repo``, optionally near a commit date: those
    open at any time from ``window_days`` before it to a day after it, however long they went on.

    A worktree session's ``cwd`` is still under the repo root, so this keeps them;
    a session that edited the repo from somewhere else is what the date window and
    the whole-store scan are for.
    """
    root = str(Path(repo).resolve())
    lo = hi = None
    if around is not None:
        lo, hi = around - timedelta(days=window_days), around + AFTER_COMMIT
    out = []
    for sid in store.sessions:
        s = store.sessions[sid]
        cwd = str(s.get("cwd") or "")
        if not cwd or not _is_inside(cwd, root):
            continue
        if lo is not None:
            ends = [_iso(s.get(k) or "") for k in ("started_at", "ended_at")]
            known = [t for t in ends if t is not None]
            if not known or min(known) > hi or max(known) < lo:
                continue
        out.append(sid)
    return out


def written_by_then(
    hits: Iterable[dict[str, Any]], when: datetime | None
) -> list[dict[str, Any]]:
    """The hits that can have written a commit of ``when``: not those of a later turn, which
    a session that went on after it holds too. One without a time stays.

    >>> when = _iso("2026-11-10T10:00:00Z")
    >>> hits = [{"timestamp": t} for t in ("2026-11-09T10:00:00Z", "2026-12-19T10:00:00Z", "")]
    >>> [h["timestamp"] for h in written_by_then(hits, when)]
    ['2026-11-09T10:00:00Z', '']
    """
    return [
        h
        for h in hits
        if when is None
        or (at := _iso(h.get("timestamp") or "")) is None
        or at <= when + AFTER_COMMIT
    ]


def n_calls(hits: Iterable[dict[str, Any]]) -> int:
    """How many tool calls the hits come from, at least: a call that matches several of the
    lines, or of the files, asked about is a hit for each, and two edits of one file in one
    turn look the same.

    >>> hit = {"session_id": "s", "turn_index": 3, "tool": "Edit", "digest": "mod.py"}
    >>> n_calls([hit, hit, {**hit, "turn_index": 4}])
    2
    """
    keys = ("session_id", "turn_index", "tool", "digest")
    return len({tuple(h.get(k) for k in keys) for h in hits})


def _tool_rank(name: str) -> int:
    if name in WRITE_TOOLS:
        return 0
    return 1 if name in SHELL_TOOLS else 2


def iter_hits(
    store: Store,
    session_ids: Iterable[str],
    text: str,
    *,
    fields: tuple[str, ...] = ("input_text",),
    min_chars: int = MIN_NEEDLE_CHARS,
    keep_input: bool = False,
) -> Iterator[dict[str, Any]]:
    """Every tool call in those sessions whose input text contains ``text``.

    Two passes over each candidate: the whitespace-normalized line (``match='exact'``)
    and then :func:`loose` (``match='loose'``), so a reformatted or renumbered line is
    still found, and the answer says which pass found it.

    ``fields`` says which part of the recorded tool call to search. ``input_text`` is
    the body a ``Write`` wrote or an ``Edit`` inserted, and is what a *line* is found
    in; ``digest`` is the call's short label (a path, a command), and is what a *file*
    is found in — a ``Write``'s body never contains its own path.

    ``min_chars`` is the floor below which a needle matches too much to be evidence.
    It is lower for a path than for a line: ``mod.py`` is short but still specific,
    where a six-character *line* is not.
    """
    strict, fuzzy = normalize(text), loose(text)
    if len(strict) < min_chars:
        return
    # Without its digits, a phone number or a date matches nearly any call.
    specific = len(_NOT_LETTERS_RE.sub("", fuzzy)) >= MIN_LOOSE_LETTERS
    for sid in session_ids:
        if sid not in store.turns:
            continue
        session = store.sessions.get(sid, {})
        for turn in store.turns[sid]:
            for tool in turn.get("tools") or ():
                body = " ".join(str(tool.get(f) or "") for f in fields)
                if not body.strip():
                    continue
                if strict in normalize(body):
                    match = "exact"
                elif specific and fuzzy in loose(body):
                    match = "loose"
                else:
                    continue
                kept = {"input_text": body} if keep_input else {}
                yield {
                    **kept,
                    "session_id": sid,
                    "parent_id": session.get("parent_id") or None,
                    "turn_index": turn.get("index"),
                    "timestamp": turn.get("timestamp") or "",
                    "tool": tool.get("name") or "",
                    "digest": tool.get("digest") or "",
                    "match": match,
                    "user_prompt": (turn.get("user_prompt") or "")[:PROMPT_CHARS],
                    "assistant_excerpt": (
                        turn.get("assistant_full") or turn.get("assistant_summary") or ""
                    )[:EXCERPT_CHARS],
                }


def rank_hits(hits: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Best evidence first: an exact match, from a writing tool, earliest in time.

    Earliest wins because the question is *who wrote this line*, and a later turn
    that merely re-wrote the same file is the answer to a different question.

    >>> a = {'match': 'loose', 'tool': 'Write', 'timestamp': '2026-01-01'}
    >>> b = {'match': 'exact', 'tool': 'Bash', 'timestamp': '2026-01-02'}
    >>> c = {'match': 'exact', 'tool': 'Write', 'timestamp': '2026-01-03'}
    >>> [h['tool'] for h in rank_hits([a, b, c])]
    ['Write', 'Bash', 'Write']
    """
    return sorted(
        hits,
        key=lambda h: (
            0 if h.get("match") == "exact" else 1,
            _tool_rank(h.get("tool") or ""),
            h.get("timestamp") or "",
        ),
    )
