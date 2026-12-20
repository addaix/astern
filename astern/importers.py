"""The chat importers: one registry, so a new assistant's export is one entry.

Each importer turns an assistant's official data export into a searchable home
(:mod:`astern.claude_ai`, :mod:`astern.chatgpt`, :mod:`astern.gemini`). An
:class:`Importer` names its home, says whether a path is one of its exports, finds its
exports in a folder, and ingests one. :func:`chat_import` loops over :data:`IMPORTERS`:
it takes the importer asked for, else the one that recognises the path, else the
newest export any of them finds.

>>> [i.name for i in IMPORTERS]
['claude-ai', 'chatgpt', 'gemini']
>>> importer_for('gemini').home
'gemini'
"""

from __future__ import annotations

import json
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from astern import chatgpt, claude_ai, gemini


@dataclass(frozen=True)
class Importer:
    """One assistant's export: its home, how to recognise and find it, how to read it."""

    name: str
    home: str
    is_export: Callable[[Path], bool]
    find_exports: Callable[..., list[Path]]
    ingest: Callable[..., dict[str, Any]]
    doc: str = ""


def _zip_names(p: Path) -> list[str]:
    try:
        with zipfile.ZipFile(p) as z:
            return z.namelist()
    except (OSError, zipfile.BadZipFile):
        return []


def _base(names: list[str]) -> set[str]:
    return {n.rsplit("/", 1)[-1] for n in names}


def _names(p: Path) -> list[str]:
    """What a path holds, as archive-style names: a ZIP's members, a folder's files
    (one level), or the file itself."""
    if p.suffix == ".zip":
        return _zip_names(p)
    if p.is_dir():
        return [f.name for f in p.iterdir()]
    return [p.name]


def _first_conversation(p: Path) -> dict[str, Any]:
    """The first conversation of a loose ``conversations*.json`` (to tell its maker)."""
    try:
        if p.suffix == ".zip":
            return {}
        f = p if p.is_file() else next(iter(sorted(p.glob("conversations*.json"))), None)
        if f is None:
            return {}
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if isinstance(data, dict):
        data = data.get("conversations", [])
    return (
        next((c for c in data if isinstance(c, dict)), {})
        if isinstance(data, list)
        else {}
    )


def _is_chatgpt(p: Path) -> bool:
    names = _names(p)
    if "chat.html" in _base(names) and any("conversations" in n for n in names):
        return True
    return p.suffix != ".zip" and "mapping" in _first_conversation(p)


def _is_claude_ai(p: Path) -> bool:
    names = _names(p)
    if "conversations.json" not in _base(names) or "chat.html" in _base(names):
        return False
    return p.suffix == ".zip" or "mapping" not in _first_conversation(p)


def _is_gemini(p: Path) -> bool:
    if p.is_dir():
        return any(True for _ in p.rglob("MyActivity.json"))
    return gemini._is_export(_names(p)) or p.name == "MyActivity.json"


IMPORTERS: Sequence[Importer] = (
    Importer("claude-ai", claude_ai.HOME_NAME, _is_claude_ai, claude_ai.find_exports,
             claude_ai.ingest, "claude.ai: Settings → Privacy → Export data"),
    Importer("chatgpt", chatgpt.HOME_NAME, _is_chatgpt, chatgpt.find_exports,
             chatgpt.ingest, "ChatGPT: Settings → Data controls → Export data"),
    Importer("gemini", gemini.HOME_NAME, _is_gemini, gemini.find_exports,
             gemini.ingest, "Gemini: Google Takeout → My Activity → Gemini Apps"),
)  # fmt: skip


def importer_for(source: str, *, importers: Sequence[Importer] = IMPORTERS) -> Importer:
    """The importer named ``source`` (its name or its home)."""
    for i in importers:
        if source in (i.name, i.home):
            return i
    raise KeyError(f"no importer {source!r}; known: {[i.name for i in importers]}")


def detect(export: str | Path, *, importers: Sequence[Importer] = IMPORTERS) -> Importer:
    """The importer whose export ``export`` is."""
    p = Path(export).expanduser()
    for i in importers:
        if i.is_export(p):
            return i
    raise ValueError(
        f"{p} is not an export astern can read; known: "
        + "; ".join(i.doc or i.name for i in importers)
    )


def chat_import(
    export: str | Path | None = None,
    *,
    source: str | None = None,
    folder: str | Path = claude_ai.DFLT_FOLDER,
    importers: Sequence[Importer] = IMPORTERS,
) -> dict[str, Any]:
    """Make an assistant's chat export searchable as its home.

    ``source`` names the importer (``claude-ai``, ``chatgpt``, ``gemini``); without it,
    the importer that recognises ``export``; without ``export`` either, the newest
    export any importer finds in ``folder``.
    """
    if source is not None:
        imp = importer_for(source, importers=importers)
        return {**imp.ingest(export, folder=folder), "source": imp.name}
    if export is not None:
        imp = detect(export, importers=importers)
        return {**imp.ingest(export, folder=folder), "source": imp.name}
    found = [(p, i) for i in importers for p in i.find_exports(folder)]
    if not found:
        raise FileNotFoundError(
            f"no chat export in {folder}; known: "
            + "; ".join(i.doc or i.name for i in importers)
        )
    path, imp = max(found, key=lambda pi: pi[0].stat().st_mtime)
    return {**imp.ingest(path, folder=folder), "source": imp.name}
