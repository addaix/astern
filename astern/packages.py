"""The package universe: which repositories exist, what they ship, and how a path maps to one.

A seam for lenses that need to say *which package* something touched (:mod:`astern.lenses.reach`).
:class:`Universe` is plain data (package roots with their console scripts and importable
names, plus the skills, subagents and MCP servers each package serves); anything can build one.
:func:`discover_universe` is the default builder: git repositories under the projects
folder (``$PP``), the scripts of their ``pyproject.toml`` / ``package.json``, and the skills
and agents linked from the Claude home. A lens takes ``packages=`` (a :class:`Universe`, or a
zero-argument callable returning one) and never reads a manifest itself.

Paths are compared after :func:`normalize`, which rewrites every machine's project root
(``/Users/<me>/Dropbox/py/proj``, ``/root/py/proj``, ``~/py/proj``) to ``$PP``: a
transcript mirrored from another machine matches the same packages.

>>> normalize('cd /Users/me/Dropbox/py/proj/t/astern && ls /root/py/proj/i/dol')
'cd $PP/t/astern && ls $PP/i/dol'
>>> u = Universe(packages={'t/astern': Package('astern', 't/astern')})
>>> u.package_of('$PP/t/astern/astern/turns.py'), u.package_of('/root/worktrees/t/astern-38/x.py')
('t/astern', 't/astern')
>>> u.package_of('$PP/t/other/x.py') is None
True
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

try:  # pragma: no cover - 3.10 fallback
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore

PP_TOKEN = "$PP"
#: Every spelling of "the projects folder" a transcript may carry, whichever machine wrote it.
_PP_RE = re.compile(
    r"(?:/Users/[^/\s'\"]+/Dropbox|/root|/home/[^/\s'\"]+|~|\$HOME)/py/proj(?=/|\b)"
)
_WORKTREE_RE = re.compile(
    r"(?:/root|/Users/[^/\s]+|/home/[^/\s]+|~)/worktrees/([^/\s]+)/([^/\s]+)"
)
#: Folders never searched for repositories.
SKIP_DIRS = frozenset(
    {"_agent_work", "node_modules", ".venv", "venv", "__pycache__", "_tmp"}
)
MAX_DEPTH = 3
#: Deepest package root, in path parts below ``$PP`` (``i/o/pkg`` is three).
MAX_ROOT_PARTS = 4


def normalize(text: str) -> str:
    """Rewrite every machine's projects folder to ``$PP`` (see the module docstring)."""
    return _PP_RE.sub(PP_TOKEN, text)


@dataclass(frozen=True)
class Package:
    """One repository: ``root`` is relative to ``$PP`` (``t/astern``)."""

    name: str
    root: str
    scripts: frozenset[str] = (
        frozenset()
    )  # console scripts: pyproject [project.scripts], package.json bin
    modules: frozenset[str] = frozenset()  # top-level importable names


@dataclass(frozen=True)
class Universe:
    """The packages, and which package serves each skill, subagent and MCP server."""

    packages: Mapping[str, Package] = field(default_factory=dict)  # by root
    skills: Mapping[str, str] = field(default_factory=dict)  # skill name -> root
    agents: Mapping[str, str] = field(default_factory=dict)  # subagent type -> root
    mcp: Mapping[str, str] = field(default_factory=dict)  # MCP server name -> root

    def package_of(self, path: str) -> str | None:
        """The root of the package a path lies in (``$PP/...``, or a worktree), else ``None``."""
        path = normalize(path)
        wt = _WORKTREE_RE.search(path)
        if wt:  # worktrees/<group>/<repo>[-branch]: the repo is the longest dash-prefix that exists
            group, name = wt.groups()
            parts = name.split("-")
            for n in range(len(parts), 0, -1):
                root = f"{group}/{'-'.join(parts[:n])}"
                if root in self.packages:
                    return root
        if PP_TOKEN + "/" not in path and not path.startswith(PP_TOKEN):
            return None
        rest = path[path.index(PP_TOKEN) + len(PP_TOKEN) :].lstrip("/")
        parts = [p for p in re.split(r"[/\s'\"`;&|)]", rest) if p]
        for n in range(min(len(parts), MAX_ROOT_PARTS), 0, -1):
            root = "/".join(parts[:n])
            if root in self.packages:
                return root
        return None

    def unique_map(self, attr: str) -> dict[str, str]:
        """``{name: root}`` over every package for ``scripts`` or ``modules``, ambiguous names dropped."""
        seen: dict[str, str | None] = {}
        for pkg in self.packages.values():
            for n in getattr(pkg, attr):
                seen[n] = pkg.root if seen.get(n, pkg.root) == pkg.root else None
        return {n: r for n, r in seen.items() if r}


def _read_package(path: Path, root: str) -> Package:
    scripts: set[str] = set()
    modules: set[str] = set()
    name = path.name
    try:
        py = tomllib.loads((path / "pyproject.toml").read_text())
        proj = py.get("project", {})
        name = proj.get("name", name)
        scripts |= set(proj.get("scripts") or {})
    except (OSError, ValueError):
        pass
    try:
        pj = json.loads((path / "package.json").read_text())
        bin_ = pj.get("bin")
        scripts |= (
            {bin_ and pj.get("name", "")} if isinstance(bin_, str) else set(bin_ or {})
        )
        scripts.discard("")
        scripts.discard(None)
    except (OSError, ValueError):
        pass
    try:
        for child in path.iterdir():
            if child.is_dir() and (child / "__init__.py").is_file():
                modules.add(child.name)
    except OSError:
        pass
    modules.add(path.name.replace("-", "_"))
    return Package(
        name=name, root=root, scripts=frozenset(scripts), modules=frozenset(modules)
    )


def _repos(pp: Path, *, max_depth: int = MAX_DEPTH):
    def walk(d: Path, depth: int):
        try:
            children = sorted(p for p in d.iterdir() if p.is_dir() and not p.is_symlink())
        except OSError:
            return
        for c in children:
            if c.name in SKIP_DIRS or (c.name.startswith(".") and c.name != ".git"):
                continue
            if (c / ".git").exists():
                yield c
            elif depth < max_depth:
                yield from walk(c, depth + 1)

    yield from walk(pp, 1)


def _link_targets(
    folder: Path, marker: str | None, universe_roots: dict[str, Path]
) -> dict[str, str]:
    """``{entry name: package root}`` for the entries of ``folder`` whose real path lies in a package."""
    out: dict[str, str] = {}
    try:
        entries = sorted(folder.iterdir())
    except OSError:
        return out
    for e in entries:
        target = (e / marker) if marker else e
        try:
            real = target.resolve()
        except OSError:
            continue
        for root, rpath in universe_roots.items():
            if real == rpath or rpath in real.parents:
                out[e.stem if not marker else e.name] = root
                break
    return out


def discover_universe(
    pp: str | Path | None = None,
    *,
    claude_home: str | Path | None = None,
    max_depth: int = MAX_DEPTH,
) -> Universe:
    """Build a :class:`Universe` from the git repositories under ``pp`` (``$PP``) and a Claude home.

    Skills and subagents come from each repository's ``skills/`` and ``.claude/skills/`` and
    ``agents/``, and from the Claude home's ``skills/`` and ``agents/`` entries, which are
    usually links into a repository (their real path decides the owner).
    """
    pp = Path(pp or os.environ.get("PP") or Path.home() / "py" / "proj")
    home = Path(claude_home or os.environ.get("ASTERN_HOME") or Path.home() / ".claude")
    packages: dict[str, Package] = {}
    paths: dict[str, Path] = {}
    for repo in _repos(pp, max_depth=max_depth):
        root = repo.relative_to(pp).as_posix()
        packages[root] = _read_package(repo, root)
        paths[root] = repo.resolve()
    skills: dict[str, str] = {}
    agents: dict[str, str] = {}
    for root, path in paths.items():
        for sub in ("skills", ".claude/skills"):
            skills.update(_link_targets(path / sub, "SKILL.md", {root: path}))
        agents.update(_link_targets(path / "agents", None, {root: path}))
    skills.update(_link_targets(home / "skills", "SKILL.md", paths))
    agents.update(_link_targets(home / "agents", None, paths))
    return Universe(packages=packages, skills=skills, agents=agents)


@lru_cache(maxsize=1)
def default_universe() -> Universe:
    """:func:`discover_universe` with the environment's folders, once per process."""
    return discover_universe()
