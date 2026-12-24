"""Which commits brought a text into a repository, and which took it out?

``git log -S<text>`` answers this for one string at a time, puts the string in a process
argument (which any process listing shows), skips merges, and calls two branches one line
of history. This module reads the history once (``git log -p``) and matches in Python, so

- the text never leaves this process;
- any number of lines costs one pass;
- each commit is compared with its own parents: a text a merge merely carries over is
  credited to the commit of the side branch, and one that a merge itself drops or brings
  back is credited to the merge;
- a file that moves takes its text along, and a path is followed through its renames;
- a git failure, or output this module cannot account for, raises, since "no commit"
  would be read as an all-clear.

The history read is that of ``HEAD``. Files git treats as binary are not searched, and
the answer counts them.

>>> [n[0] for n in needles_of('short\\nhello there')[0]]
['hello there']
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
import time
import unicodedata
from collections.abc import Iterable
from pathlib import Path
from typing import IO, Any

#: A line shorter than this (whitespace collapsed) is in too many places to trace.
MIN_NEEDLE_CHARS = 8

#: How many lines of one text are traced, longest first.
MAX_NEEDLES = 400

#: How long the pass over the history may take before it is given up, loudly.
SCAN_SECONDS = 600.0

_COMMIT_MARK = b"\x01commit "
_HUNK_RE = re.compile(rb"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")

Needle = tuple[str, ...]


class HistoryError(RuntimeError):
    """The history could not be read to the end, so there is no answer."""


def needles_of(text: str, *, limit: int = MAX_NEEDLES) -> tuple[list[Needle], int]:
    """The lines of ``text`` to trace, each with its equivalent forms, and how many not.

    The forms are what the same line looks like inside a JSON file or a notebook, and in
    the two Unicode normal forms. The second value counts the lines left out: too short,
    or past ``limit``.

    >>> needles_of('print("hello there")\\nx = 1')
    ([('print("hello there")', 'print(\\\\"hello there\\\\")')], 1)
    """
    lines = [l for l in dict.fromkeys(l.strip() for l in text.splitlines()) if l]
    kept = [l for l in lines if len(" ".join(l.split())) >= MIN_NEEDLE_CHARS]
    kept = sorted(kept, key=len, reverse=True)[:limit]
    return [_forms(l) for l in kept], len(lines) - len(kept)


def _forms(line: str) -> Needle:
    out = [line]
    for form in ("NFC", "NFD"):
        same = unicodedata.normalize(form, line)
        escaped = (json.dumps(same, ensure_ascii=e)[1:-1] for e in (False, True))
        out += [same, *escaped]
    return tuple(dict.fromkeys(out))


class _Matcher:
    """Which needles a line of bytes holds."""

    def __init__(self, needles: list[Needle]):
        self._forms = [
            (form.encode("utf-8", "surrogatepass"), i)
            for i, forms in enumerate(needles)
            for form in forms
        ]
        # One pattern rules most lines out; the per-needle test then runs on the rest.
        self._any = re.compile(b"|".join(re.escape(f) for f, _ in self._forms))

    def __call__(self, line: bytes) -> set[int]:
        if not self._any.search(line):
            return set()
        return {i for form, i in self._forms if form in line}


def _path_of(raw: bytes) -> str | None:
    """The path on a ``---``/``+++``/``rename`` line; ``None`` for ``/dev/null``."""
    raw = raw.rstrip(b"\n")
    if raw.startswith(b'"') and raw.rstrip(b"\t").endswith(b'"'):
        body = raw.rstrip(b"\t")[1:-1]
        raw = body.decode("unicode_escape").encode("latin-1")
    else:
        raw = raw.rstrip(b"\t")
    if raw == b"/dev/null":
        return None
    return raw.decode("utf-8", "surrogateescape")


class _Scope:
    """The paths that count: all of them, or a file or folder and its other names."""

    def __init__(self, path: str | None, renames: Iterable[tuple[str, str]] = ()):
        whole = path in (None, "", ".")
        self._names = None if whole else {str(path).rstrip("/")}
        #: The other names the path's files had, before or since.
        self.also: list[str] = []
        pairs = list(renames)
        grew = not whole
        while grew:
            grew = False
            for pair in pairs:
                inside = [name in self for name in pair]
                if any(inside) and not all(inside):
                    other = pair[inside.index(False)]
                    self._names.add(other)
                    self.also.append(other)
                    grew = True

    def __contains__(self, path: str | None) -> bool:
        if path is None:
            return False
        if self._names is None or path in self._names:
            return True
        folder = path.rpartition("/")[0]
        while folder:
            if folder in self._names:
                return True
            folder = folder.rpartition("/")[0]
        return False


def _strip_side(path: str | None) -> str | None:
    return path[2:] if path else None


#: Everything a user's git configuration could change about the output, pinned.
_LOG = (
    "-c",
    "core.quotePath=false",
    "log",
    "--topo-order",
    "--diff-merges=first-parent",
    "--root",
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
    "--no-notes",
    "--no-show-signature",
    "--submodule=short",
)
_PATCH = (
    "--format=%x01commit %H %P",
    "--patch",
    "--unified=0",
    "--inter-hunk-context=0",
    "--src-prefix=a/",
    "--dst-prefix=b/",
)
#: ``-l0``: look for renames however many files a commit touches.
_FOLLOW = ("--find-renames", "-l0")


class _Git:
    """git, in one repository, within one time budget, and never failing quietly."""

    def __init__(self, repo: str, seconds: float):
        self._repo, self._seconds = repo, seconds
        self._end = time.monotonic() + seconds
        # This variable would override the options above.
        self._env = {k: v for k, v in os.environ.items() if k != "GIT_DIFF_OPTS"}

    def _late(self) -> HistoryError:
        return HistoryError(
            f"reading the history took more than {self._seconds:g} s; there is no answer"
        )

    def ask(self, *args: str, no: tuple[int, ...] = ()) -> str:
        """The output of one command; an exit status in ``no`` means an empty answer."""
        left = self._end - time.monotonic()
        if left <= 0:
            raise self._late()
        try:
            done = subprocess.run(
                ["git", *args],
                cwd=self._repo,
                env=self._env,
                capture_output=True,
                timeout=left,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise self._late() from None
        if done.returncode and done.returncode not in no:
            raise _failed(args, done.stderr)
        return "" if done.returncode else done.stdout.decode("utf-8", "surrogateescape")

    def read(self, args: tuple[str, ...], parse: Any) -> Any:
        """``parse(stdout)`` of one long command, streamed."""
        late = threading.Event()
        with tempfile.TemporaryFile() as errors:
            process = subprocess.Popen(
                ["git", *args],
                cwd=self._repo,
                env=self._env,
                stdout=subprocess.PIPE,
                stderr=errors,
            )

            def give_up() -> None:
                late.set()
                process.kill()

            timer = threading.Timer(max(0.0, self._end - time.monotonic()), give_up)
            timer.start()
            try:
                out = parse(process.stdout)
                code = process.wait()
            except HistoryError:
                if late.is_set():  # the output was cut because the time was up
                    raise self._late() from None
                raise
            finally:
                timer.cancel()
                process.stdout.close()
                if process.poll() is None:
                    process.kill()
                    process.wait()
            if late.is_set():
                raise self._late()
            if code:
                errors.seek(0)
                raise _failed(args, errors.read())
        return out


def _failed(args: tuple[str, ...], stderr: bytes) -> HistoryError:
    command = next((a for a in args if a in ("log", "merge-base", "rev-parse")), "")
    said = stderr.decode("utf-8", "replace").strip()
    return HistoryError(f"git {command} failed: {said[:300]}")


def _renames(git: _Git) -> list[tuple[str, str]]:
    """Every ``(old, new)`` name of a file the history renamed."""
    show = ("--format=", "--name-status", "-z", "--diff-filter=R")
    fields = git.ask(*_LOG, *_FOLLOW, *show, "HEAD", "--").split("\0")
    fields = [f.lstrip("\n") for f in fields]
    return [
        (fields[i + 1], fields[i + 2])
        for i in range(0, len(fields) - 2, 3)
        if fields[i].startswith("R")
    ]


def _commits(stream: IO[bytes], match: _Matcher, scope: _Scope) -> list[dict]:
    """One record per commit: its parents, and each needle's change against the first."""
    out: list[dict[str, Any]] = []
    commit: dict[str, Any] = {}
    old = new = None
    minus = plus = 0
    for line in stream:
        if minus or plus:
            sign = line[:1]
            if sign == b"\\":  # "\ No newline at end of file"
                continue
            # A context line is on both sides, and changes nothing.
            minus -= sign in b"- "
            plus -= sign in b"+ "
            if sign not in b"+- " or minus < 0 or plus < 0:
                raise HistoryError("git's diff could not be parsed; there is no answer")
            if sign == b" " or (new or old) not in scope:
                continue
            for i in match(line[1:]):
                step = 1 if sign == b"+" else -1
                commit["delta"][i] = commit["delta"].get(i, 0) + step
                if step > 0:
                    commit["paths"].setdefault(new, None)
                    commit["lines"][i] = commit["lines"].get(i, 0) + 1
        elif line.startswith(_COMMIT_MARK):
            sha, *parents = line[len(_COMMIT_MARK) :].decode().split()
            commit = {"sha": sha, "parents": parents, "delta": {}, "lines": {}}
            commit |= {"paths": {}, "binary": 0}
            out.append(commit)
        elif line.startswith(b"diff --git "):
            old = new = None
        elif line.startswith(b"--- "):
            old = _strip_side(_path_of(line[4:]))
        elif line.startswith(b"+++ "):
            new = _strip_side(_path_of(line[4:]))
        elif line.startswith(b"Binary files "):
            commit["binary"] += 1
        else:
            hunk = _HUNK_RE.match(line)
            if hunk:
                minus, plus = (1 if n is None else int(n) for n in hunk.groups())
    if minus or plus:
        raise HistoryError("git's diff ended early; there is no answer")
    return out


class _Presence:
    """How many lines of each commit's tree hold each needle, and what is an event."""

    def __init__(self, git: _Git):
        self._git = git
        self._counts: dict[str, dict[int, int]] = {}

    def of(self, sha: str) -> dict[int, int]:
        return self._counts.get(sha, {})

    def add(self, commit: dict[str, Any]) -> tuple[set[int], set[int]]:
        """Take the next commit, parents first; the needles it added and took out."""
        parents, delta = commit["parents"], commit["delta"]
        tables = [self.of(p) for p in parents] or [{}]
        now = tables[0]
        if delta:
            now = dict(now)
            for i, step in delta.items():
                now[i] = now.get(i, 0) + step
            now = {i: n for i, n in now.items() if n > 0}
        self._counts[commit["sha"]] = now
        if len(tables) == 1:
            changed: Iterable[int] = delta
        elif all(t is now for t in tables):
            changed = ()
        else:
            changed = {*now, *(i for t in tables for i in t)}
        added, removed = set(), set()
        bases: dict[str, list[dict[int, int]]] = {}
        for i in changed:
            expected = self._expected(i, parents, tables, bases)
            if expected is False and i in now:
                added.add(i)
            elif expected is True and i not in now:
                removed.add(i)
        return added, removed

    def _expected(self, i, parents, tables, bases) -> bool | None:
        """Is needle ``i`` there, if the commit only took its parents' changes over?

        Where a parent disagrees with the first one, the side that changed since they
        parted wins. ``None``: they parted more than once, and the points disagree.
        """
        first = i in tables[0]
        for parent, table in zip(parents[1:], tables[1:]):
            if (i in table) == first:
                continue
            if parent not in bases:
                # Status 1 and no output: two histories with no common commit.
                found = self._git.ask("merge-base", "--all", parents[0], parent, no=(1,))
                bases[parent] = [self.of(sha) for sha in found.split()] or [{}]
            then = {i in base for base in bases[parent]}
            if len(then) > 1:
                return None
            if then == {first}:
                return not first
        return first


def text_history(
    repo: str | Path,
    needles: Iterable[Needle],
    *,
    path: str | None = None,
    seconds: float = SCAN_SECONDS,
) -> dict[str, Any]:
    """The commits that added or took out ``needles``, oldest first, and what is left.

    - ``touched``: a row per commit, ``{sha, added, removed, paths}``: how many needles it
      made present or absent, and the files it added them to;
    - ``introduced``: the commit that brought most of the text. A line written many times
      in the history (an import, a brace) weighs little, the earliest commit wins a tie;
    - ``removed``: the last commit that took out a needle that is still gone;
    - ``present``: how many needles are in the tree of ``HEAD``;
    - ``also``: the other names under which the files of ``path`` were followed;
    - ``binary``: how many times a commit changed a file git treats as binary;
    - ``shallow``: the clone's history is cut, so its oldest commit is credited with
      everything before it.
    """
    needles = list(needles)
    if not needles:
        raise ValueError("the text has no line long enough to trace")
    git = _Git(str(repo), seconds)
    match, scope, follow = _Matcher(needles), _Scope(path), ("--no-renames",)
    if path not in (None, "", "."):
        if not git.ask("log", "-1", "--format=%H", "HEAD", "--", f":(top,literal){path}"):
            raise ValueError(f"no commit on the current branch has a path {path!r}")
        scope, follow = _Scope(path, _renames(git)), _FOLLOW
    history = git.read(
        (*_LOG, *follow, *_PATCH, "HEAD", "--"), lambda out: _commits(out, match, scope)
    )
    presence = _Presence(git)
    written: dict[int, int] = {}
    events = []
    for commit in reversed(history):  # parents before children
        if len(commit["parents"]) < 2:
            for i, n in commit["lines"].items():
                written[i] = written.get(i, 0) + n
        added, removed = presence.add(commit)
        if added or removed:
            events.append((commit, added, removed))
    head = presence.of(history[0]["sha"])

    def weight(event: tuple[dict, set[int], set[int]]) -> float:
        return sum(1 / max(1, written.get(i, 1)) ** 2 for i in event[1])

    adding = [e for e in events if e[1]]
    taking = [e for e in events if any(i not in head for i in e[2])]
    return {
        "touched": [
            {
                "sha": commit["sha"],
                "added": len(added),
                "removed": len(removed),
                "paths": list(commit["paths"]),
            }
            for commit, added, removed in events
        ],
        "introduced": max(adding, key=weight)[0]["sha"] if adding else None,
        "removed": taking[-1][0]["sha"] if taking else None,
        "present": len(head),
        "also": scope.also,
        "binary": sum(c["binary"] for c in history),
        "shallow": git.ask("rev-parse", "--is-shallow-repository").strip() == "true",
    }
