"""Which agent instructions were in force at a date?

Asking *why did the agent do that* ends at what it had been told: the project's
``CLAUDE.md`` and rules, and the global file, skills, sub-agents, hooks and settings of
the Claude home. This module answers for a past date, from what is still on disk:

- a file inside a git repository: its state at the last commit before the date, on the
  current branch. For the home's skills, agents and hooks, that means following the links
  that install them to the repository that holds them;
- a file outside any repository: the file itself when it has not changed since, else its
  dated backups (``<name>.bak…``) on each side of the date. When those two differ, the
  content changed at an unknown moment between them, and the row says so;
- otherwise ``unknown``, which is reported and never guessed.

Two limits, stated in the result's ``notes``: the links are *today's* links, so a skill
that was installed then and has since been removed does not appear; and "in force" means
"existed in that state", not "was read". Which skills a session loaded and which hooks
fired is what the transcripts say (``astern lenses hooks``).

>>> parse_when('2026-03-01').isoformat()
'2026-03-01T23:59:59+00:00'
>>> parse_when('2026-03-01T10:00:00+02:00').isoformat()
'2026-03-01T10:00:00+02:00'
"""

from __future__ import annotations

import filecmp
import glob
import os
from collections.abc import Iterable
from datetime import datetime, time, timezone
from pathlib import Path
from typing import Any

from astern.provenance import _git

#: What a repository can hold that instructs a coding agent (git pathspecs).
REPO_INSTRUCTIONS = (
    ":(glob)**/CLAUDE.md",
    ":(glob)**/CLAUDE.local.md",
    ":(glob)**/AGENTS.md",
    ":(glob)**/GEMINI.md",
    ".claude",
    ".cursor/rules",
    ".cursorrules",
    ".github/copilot-instructions.md",
    ".github/instructions",
    ".mcp.json",
)

#: The home's single files, and its folders of installed primitives.
HOME_FILES = ("CLAUDE.md", "settings.json", "settings.local.json")
HOME_FOLDERS = ("skills", "agents", "hooks", "commands", "rules")

TODAYS_LINKS_NOTE = (
    "skills, agents and hooks are found through today's links: one that was installed "
    "then and removed since is not listed"
)
BACKUP_DATES_NOTE = (
    "a file no repository holds is dated by its modification time, which a copy or a "
    "restore can change; check it against the date in a backup's name"
)
PRESENT_IS_NOT_READ_NOTE = (
    "present at that date does not mean read: `astern lenses hooks` and the session's "
    "own transcript say what was used"
)


def parse_when(when: str | datetime) -> datetime:
    """An aware datetime; a bare date means the end of that day, UTC."""
    if isinstance(when, datetime):
        found = when
    else:
        text = str(when).strip()
        found = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if len(text) <= 10:
            found = datetime.combine(found.date(), time(23, 59, 59))
    return found if found.tzinfo else found.replace(tzinfo=timezone.utc)


def _commit_before(repo: str, when: datetime, *paths: str) -> dict[str, str] | None:
    spec = ("--", *paths) if paths else ()
    fmt = "--format=%h%x00%cI"
    out = _git(
        repo, "log", "-1", "--first-parent", f"--before={when.isoformat()}", fmt, *spec
    )
    if not out.strip():
        return None
    sha, date = out.strip().split("\x00")
    return {"commit": sha, "date": date}


def commit_dated(repo: str | Path, revision: str) -> dict[str, str] | None:
    """``{commit, date}`` of a revision, dated by when it was committed."""
    verify = ("rev-parse", "--verify", "--quiet", "--end-of-options")
    sha = _git(repo, *verify, revision + "^{commit}").strip()
    out = _git(repo, "log", "-1", "--format=%h%x00%cI", sha, "--") if sha else ""
    return dict(zip(("commit", "date"), out.strip().split("\x00"))) if out else None


def repo_instructions(
    repo: str | Path, when: str | datetime, *, revision: str | None = None
) -> dict[str, Any]:
    """The instruction files in ``repo``'s tree at ``when``, with the commit to read.

    That commit is the last one of the current branch before ``when``, by its own line
    of history (a side branch merged later was not in force); or ``revision``, if given.
    """
    root = str(repo)
    if revision:
        head = commit_dated(root, revision)
    else:
        head = _commit_before(root, parse_when(when))
    if head is None:
        return {"repo": root, "commit": None, "files": []}
    # ls-tree takes no glob magic, so list the tree and match here.
    names = _listed(root, "ls-tree", "-r", "--name-only", head["commit"])
    return {"repo": root, **head, "files": [n for n in names if _is_instruction(n)]}


def _listed(root: str, *args: str) -> list[str]:
    """A git listing of paths, unquoted whatever they contain."""
    command, *rest = args
    return [p for p in _git(root, command, "-z", *rest).split("\0") if p]


def _is_instruction(path: str) -> bool:
    """Does ``path`` match one of :data:`REPO_INSTRUCTIONS`?

    >>> _is_instruction('docs/CLAUDE.md'), _is_instruction('.claude/skills/x/SKILL.md')
    (True, True)
    >>> _is_instruction('src/claude.py')
    False
    """
    for spec in REPO_INSTRUCTIONS:
        if spec.startswith(":(glob)**/"):
            if os.path.basename(path) == spec.rsplit("/", 1)[-1]:
                return True
        elif path == spec or path.startswith(spec + "/"):
            return True
    return False


def _iso(when: datetime) -> str:
    return when.isoformat(timespec="seconds")


def _mtime(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)


def _from_backups(path: Path, at: datetime) -> dict[str, Any]:
    """What is known, at ``at``, of a file that no repository holds.

    Unchanged since ``at``: the file itself is the answer. Otherwise its dated copies on
    each side of ``at``, and whether the two are ``identical``; when they are not, the
    content changed at an unknown moment between them.
    """
    if path.is_file() and _mtime(path) <= at:
        return {"state": "unchanged since", "date": _iso(_mtime(path))}
    copies = sorted(
        (_mtime(copy), copy)
        for copy in path.parent.glob(glob.escape(path.name) + ".*")
        if ".bak" in copy.name[len(path.name) :] and copy.is_file()
    )
    before = next(((d, c) for d, c in reversed(copies) if d <= at), None)
    after = next(((d, c) for d, c in copies if d > at), None)
    pair = {"copy_before": before, "copy_after": after}
    return {
        # A later copy alone says nothing of the date: the file may not have existed.
        "state": "backup" if before else "unknown",
        **{k: v and {"name": v[1].name, "date": _iso(v[0])} for k, v in pair.items()},
        "identical": filecmp.cmp(before[1], after[1], shallow=False)
        if before and after
        else None,
    }


class _Repos:
    """Each repository's files at one date, asked of git once per repository."""

    def __init__(self, at: datetime):
        self.at = at
        self._seen: dict[str, dict[str, Any]] = {}

    def root_of(self, path: Path) -> str | None:
        """The nearest parent that holds a ``.git`` (a folder, or a worktree's file)."""
        return next(
            (str(p) for p in (path, *path.parents) if (p / ".git").exists()), None
        )

    def __getitem__(self, root: str) -> dict[str, Any]:
        if root not in self._seen:
            head = _commit_before(root, self.at)
            tree = ("ls-tree", "-r", "--name-only")
            then = _listed(root, *tree, head["commit"]) if head else []
            self._seen[root] = {
                "head": head,
                "then": _with_folders(then),
                "now": _with_folders(_listed(root, "ls-files")),
            }
        return self._seen[root]


def _with_folders(paths: Iterable[str]) -> set[str]:
    """The paths and every folder above them.

    >>> sorted(_with_folders(['a/b/c.md']))
    ['a', 'a/b', 'a/b/c.md']
    """
    out: set[str] = set()
    for path in paths:
        while path and path not in out:
            out.add(path)
            path = path.rpartition("/")[0]
    return out


def _state(path: Path, repos: _Repos) -> dict[str, Any]:
    real = path.resolve()
    root = repos.root_of(real)
    if root is None:
        return _from_backups(real, repos.at)
    rel, repo = Path(os.path.relpath(real, root)).as_posix(), repos[root]
    where = {"repo": root, "path": rel}
    if rel in repo["then"]:
        return {"state": "versioned", **where, **repo["head"]}
    return (
        {"state": "not at this path yet", **where}
        if rel in repo["now"]
        else _from_backups(real, repos.at)
    )


def home_instructions(home: str | Path, when: str | datetime) -> list[dict[str, Any]]:
    """The state at ``when`` of each primitive installed in one Claude home."""
    base, at = Path(home).expanduser(), parse_when(when)
    items = [("file", base / name) for name in HOME_FILES if (base / name).is_file()]
    for kind in HOME_FOLDERS:
        folder = base / kind
        if folder.is_dir():
            names = sorted(
                p for p in folder.iterdir() if not p.name.startswith((".", "_"))
            )
            items += [(kind, p) for p in names]
    repos = _Repos(at)
    out = []
    for kind, path in items:
        row = {"kind": kind, "name": path.name}
        broken = not path.exists()
        out.append(row | ({"state": "broken link"} if broken else _state(path, repos)))
    return out


def count_states(rows: Iterable[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """``{kind: {state: n}}``, the summary of :func:`home_instructions`.

    >>> count_states([{'kind': 'skills', 'state': 'unknown'}] * 2)
    {'skills': {'unknown': 2}}
    """
    out: dict[str, dict[str, int]] = {}
    for row in rows:
        states = out.setdefault(row["kind"], {})
        states[row["state"]] = states.get(row["state"], 0) + 1
    return out
