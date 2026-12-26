"""The skills astern ships, and the command that makes an agent host see them.

The real files live in ``astern/data/skills/<name>/SKILL.md`` — inside the
package, so ``pip install astern`` carries them and ``gh skill`` (which matches
any non-hidden ``**/skills/*/SKILL.md``) discovers them. Claude Code reads only
``.claude/skills/``, so this repo keeps a relative symlink there, and a *user*
gets the same bridge from :func:`install_skills`.

Assets are **discovered from the directory**, never listed here: shipping a new
skill is adding a directory. Installing one is a symlink, so upgrading the
package upgrades the skill; where symlinks are unavailable, a copy, and the plan
says which happened. What somebody else put at a destination, or a copy somebody edited,
reads ``conflict`` and stays as it was until ``force``; our own unedited copy and a dead link
are replaced. The placing itself is :func:`skill.install_bundled`, the one installer of
bundled skills this package shares with the others; this module keeps the plan's shape.

>>> [asset.name for asset in bundled()]
['astern-recall']
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = ["Asset", "bundled", "claude_home", "install_skills"]

_DATA_DIR = Path(__file__).parent / "data"


def claude_home(target: str | Path | None = None) -> Path:
    """Where an agent host looks: ``target`` → ``$CLAUDE_CONFIG_DIR`` → ``~/.claude``."""
    if target is not None:
        return Path(target).expanduser()
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env).expanduser() if env else Path.home() / ".claude"


@dataclass(frozen=True)
class Asset:
    """One installable thing: a skill directory shipped inside the package."""

    kind: str
    name: str
    source: Path


def bundled() -> list[Asset]:
    """Every skill this package ships, discovered from ``astern/data/skills``."""
    skills = _DATA_DIR / "skills"
    assets = [
        Asset("skill", p.name, p)
        for p in (sorted(skills.iterdir()) if skills.is_dir() else ())
        if (p / "SKILL.md").is_file()
    ]
    return sorted(assets, key=lambda a: a.name)


#: The row keys the command prints, out of :func:`skill.install_bundled`'s.
_ROW_KEYS = ("kind", "name", "destination", "action", "method", "reason")


def install_skills(
    *,
    target: str | Path | None = None,
    only: Sequence[str] | str | None = None,
    force: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Make the bundled skills visible to Claude Code. Idempotent.

    Links each into ``target`` (default ``$CLAUDE_CONFIG_DIR`` or ``~/.claude``).
    Returns the plan: one row per asset with its action — ``install``, ``ok``
    (already ours) or ``conflict`` (something else is there; left alone unless
    ``force``). ``only`` names the skills to install; an unknown name raises
    ``ValueError``. A skill that could not be looked at or placed raises ``OSError``, once
    the others are placed (``dry_run`` too).

    >>> plan = install_skills(target='/nonexistent/host', dry_run=True)
    >>> plan['counts']
    {'install': 1, 'ok': 0, 'conflict': 0}
    """
    from skill import install_bundled, install_counts

    host = claude_home(target)
    wanted = None if only is None else [n for n in _as_names(only) if n]
    rows = install_bundled(
        _DATA_DIR, homes=[host], force=force, dry_run=dry_run, only=wanted
    )
    rows = [{k: row[k] for k in _ROW_KEYS} for row in rows]
    if failed := [r for r in rows if r["action"] == "error"]:
        raise OSError(
            "; ".join(f"{r['name']} not installed: {r['reason']}" for r in failed)
        )
    counts = install_counts(rows)
    return {"target": str(host), "dry_run": dry_run, "actions": rows, "counts": counts}


def _as_names(only: Sequence[str] | str) -> list[str]:
    """``only`` as a list of names — a CLI hands one comma-separated string.

    >>> _as_names('a, b'), _as_names(['a'])
    (['a', 'b'], ['a'])
    """
    names = only.split(",") if isinstance(only, str) else list(only)
    return [n.strip() for n in names]
