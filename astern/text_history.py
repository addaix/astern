"""Which commits brought a text into a repository, and which took it out?

``git log -S<text>`` answers this for one string at a time, puts the string in a process
argument (which any process listing shows), skips merges, and calls two branches one line
of history. This module reads the history once (``git log -p``) and matches in Python, so

- the text never leaves this process;
- any number of lines costs one pass;
- each commit is compared with its own parents: a text a merge merely carries over is
  credited to the commit of the side branch, and one that a merge itself drops or brings
  back is credited to the merge;
- a rename is not an event, and a path is followed back through its renames;
- a git failure raises, since "no commit" would be read as an all-clear.

Files git treats as binary are not searched. The history read is that of ``HEAD``.

>>> [n[0] for n in needles_of('short\\nhello there')[0]]
['hello there']
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import threading
import unicodedata
from collections.abc import Iterable, Iterator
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
    """The paths that count: all, or a file or folder with the names it had before.

    The history is read newest first, so when a rename into the scope goes by, the older
    commits still to come are read under the older name.
    """

    def __init__(self, path: str | None):
        self._names = None if path in (None, "", ".") else {path.rstrip("/")}
        #: A file that left the scope under another name: ``(old, new)``.
        self.left: list[tuple[str, str]] = []

    def __contains__(self, path: str | None) -> bool:
        if path is None:
            return False
        if self._names is None:
            return True
        return any(path == n or path.startswith(n + "/") for n in self._names)

    def renamed(self, old: str | None, new: str | None) -> None:
        if self._names is None or old is None or new is None:
            return
        if new in self:
            self._names.add(old)
        elif old in self:
            self.left.append((old, new))


def _commits(stream: IO[bytes], match: _Matcher, scope: _Scope) -> Iterator[dict]:
    """One record per commit: its parents, and each needle's change against the first."""
    commit: dict[str, Any] | None = None
    old = new = renamed_from = None
    minus = plus = 0
    for line in stream:
        if minus or plus:
            sign = line[:1]
            if sign == b"\\":  # "\ No newline at end of file"
                continue
            step = 1 if sign == b"+" else -1
            minus, plus = minus - (step < 0), plus - (step > 0)
            path = new if step > 0 else old
            # A renamed file is one file: it counts under its newer name on both sides.
            if commit is not None and ((new or old) in scope):
                for i in match(line[1:]):
                    commit["delta"][i] = commit["delta"].get(i, 0) + step
                    if step > 0 and path:
                        commit["paths"].setdefault(path, None)
        elif line.startswith(_COMMIT_MARK):
            if commit is not None:
                yield commit
            sha, *parents = line[len(_COMMIT_MARK) :].decode().split()
            commit = {"sha": sha, "parents": parents, "delta": {}, "paths": {}}
        elif line.startswith(b"diff --git "):
            old = new = renamed_from = None
        elif line.startswith(b"rename from "):
            renamed_from = _path_of(line[len(b"rename from ") :])
        elif line.startswith(b"rename to "):
            scope.renamed(renamed_from, _path_of(line[len(b"rename to ") :]))
        elif line.startswith(b"--- "):
            old = _strip_side(_path_of(line[4:]))
        elif line.startswith(b"+++ "):
            new = _strip_side(_path_of(line[4:]))
        else:
            hunk = _HUNK_RE.match(line)
            if hunk:
                minus, plus = (1 if n is None else int(n) for n in hunk.groups())
    if commit is not None:
        yield commit


def _strip_side(path: str | None) -> str | None:
    return path[2:] if path else None


#: Everything a user's git configuration could change about the output, pinned.
_LOG = (
    "-c",
    "core.quotePath=false",
    "log",
    "HEAD",
    "--topo-order",
    "--format=%x01commit %H %P",
    "--patch",
    "--unified=0",
    "--diff-merges=first-parent",
    "--root",
    "--find-renames",
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
    "--no-notes",
    "--no-show-signature",
    "--src-prefix=a/",
    "--dst-prefix=b/",
)


def _read_history(
    repo: str, match: _Matcher, scope: _Scope, *, seconds: float
) -> list[dict]:
    late = threading.Event()
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(
            ["git", *_LOG], cwd=repo, stdout=subprocess.PIPE, stderr=errors
        )

        def give_up() -> None:
            late.set()
            process.kill()

        timer = threading.Timer(seconds, give_up)
        timer.start()
        try:
            out = list(_commits(process.stdout, match, scope))
            code = process.wait()
        finally:
            timer.cancel()
            process.stdout.close()
            if process.poll() is None:
                process.kill()
                process.wait()
        if late.is_set():
            raise HistoryError(
                f"reading the history took more than {seconds:g} s; there is no answer"
            )
        if code:
            errors.seek(0)
            said = errors.read().decode("utf-8", "replace").strip()
            raise HistoryError(f"git log failed: {said[:300]}")
    return out


def _ask(repo: str, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=False
    )
    return done.stdout.strip() if done.returncode == 0 else ""


def text_history(
    repo: str | Path,
    needles: Iterable[Needle],
    *,
    path: str | None = None,
    seconds: float = SCAN_SECONDS,
) -> dict[str, Any]:
    """The commits that added or took out ``needles``, oldest first, and what is left.

    ``touched`` has one row per commit, ``{sha, added, removed, paths}``: how many needles
    it made present or absent, and the files it added them to. ``present`` is how many
    are in the tree of ``HEAD``. ``shallow`` says that the clone's history is cut, so its
    oldest commit is credited with everything before it. ``left`` lists the files that
    were renamed out of ``path``, whose later history is not counted.
    """
    root, needles = str(repo), list(needles)
    if not needles:
        raise ValueError("the text has no line long enough to trace")
    scope = _Scope(path)
    history = _read_history(root, _Matcher(needles), scope, seconds=seconds)
    counts: dict[str, dict[int, int]] = {}
    touched = []
    for commit in reversed(history):  # parents before children
        parents = [counts.get(p, {}) for p in commit["parents"]]
        now = dict(parents[0]) if parents else {}
        for i, step in commit["delta"].items():
            now[i] = now.get(i, 0) + step
        now = counts[commit["sha"]] = {i: n for i, n in now.items() if n > 0}
        added = removed = 0
        fork: dict[int, int] | None = None
        for i in {*now, *(i for p in parents for i in p)}:
            had = [i in p for p in parents]
            if any(had) == all(had) or not had:
                expected = any(had)
            else:
                # The branches disagree. The one that changed since they parted wins, and
                # the merge is an event only when it decided otherwise.
                if fork is None:
                    base = _ask(root, "merge-base", *commit["parents"][:2])
                    fork = counts.get(base, {})
                expected = i not in fork
            added += i in now and not expected
            removed += i not in now and expected
        if added or removed:
            row = {"sha": commit["sha"], "added": added, "removed": removed}
            touched.append(row | {"paths": list(commit["paths"])})
    head = counts.get(history[0]["sha"], {}) if history else {}
    return {
        "touched": touched,
        "present": len(head),
        "shallow": _ask(root, "rev-parse", "--is-shallow-repository") == "true",
        "left": scope.left,
    }
