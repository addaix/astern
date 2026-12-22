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

import os
import zipfile
from collections.abc import Callable, Iterable, Sequence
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
    #: ``ingest`` takes ``complete``: an export can hold every chat there is (a Google Takeout
    #: holds a span of time, and :mod:`astern.gemini` retires what it replaces by itself)
    can_be_complete: bool = False
    #: The conversations of one export, in the shape :mod:`astern.claude_ai` writes from
    #: (:func:`astern.conversations.iter_conversations` makes plain records of them)
    read: Callable[..., Iterable[dict[str, Any]]] | None = None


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


#: How much of a loose ``conversations.json`` is read to tell its maker.
HEAD_BYTES = 64 * 1024


def _conversations_file(p: Path) -> Path | None:
    if p.is_file():
        return p if p.name.startswith("conversations") and p.suffix == ".json" else None
    if p.is_dir():
        return next(iter(sorted(p.glob("conversations*.json"))), None)
    return None


def _looks_like_chatgpt(p: Path) -> bool:
    """A loose ChatGPT ``conversations.json`` holds ``mapping`` trees; only the file's
    head is read (claude.ai's holds ``chat_messages``)."""
    f = _conversations_file(p)
    if f is None:
        return False
    try:
        with open(f, "rb") as fh:
            head = fh.read(HEAD_BYTES)
    except OSError:
        return False
    return b'"mapping"' in head and b'"chat_messages"' not in head


def _is_gemini_path(n: str) -> bool:
    return n.rsplit("/", 1)[-1] == "MyActivity.json" and bool(
        gemini._PRODUCT_RE.search(n)
    )


def _inside(f: Path, p: Path) -> str:
    """*f*'s path from *p*'s parent: the export folder's own name and what is under it,
    never the folders above it (an ancestor named "gemini" says nothing of the export).

    >>> _inside(Path("/home/gemini-notes/Takeout/My Activity/Chrome/MyActivity.json"),
    ...         Path("/home/gemini-notes/Takeout"))
    'Takeout/My Activity/Chrome/MyActivity.json'
    """
    p = Path(os.path.abspath(p))  # "." or "..": its own name, a symlink's as given
    return Path(os.path.abspath(f)).relative_to(p.parent).as_posix()


def _is_gemini(p: Path) -> bool:
    if p.is_dir():
        return any(_is_gemini_path(_inside(f, p)) for f in p.rglob("MyActivity.json"))
    if p.suffix == ".zip":
        return gemini._is_export(_zip_names(p))
    return p.name == "MyActivity.json"


def _is_chatgpt(p: Path) -> bool:
    if p.suffix == ".zip":
        return chatgpt._is_export(_zip_names(p))
    return _conversations_file(p) is not None and _looks_like_chatgpt(p)


def _is_claude_ai(p: Path) -> bool:
    if p.suffix == ".zip":
        names = _zip_names(p)
        return "conversations.json" in _base(names) and not chatgpt._is_export(names)
    return _conversations_file(p) is not None and not _looks_like_chatgpt(p)


IMPORTERS: Sequence[Importer] = (
    Importer("claude-ai", claude_ai.HOME_NAME, _is_claude_ai, claude_ai.find_exports,
             claude_ai.ingest, "claude.ai: Settings → Privacy → Export data",
             can_be_complete=True, read=claude_ai.read_conversations),
    Importer("chatgpt", chatgpt.HOME_NAME, _is_chatgpt, chatgpt.find_exports,
             chatgpt.ingest, "ChatGPT: Settings → Data controls → Export data",
             can_be_complete=True, read=chatgpt.read_threads),
    Importer("gemini", gemini.HOME_NAME, _is_gemini, gemini.find_exports,
             gemini.ingest, "Gemini: Google Takeout → My Activity → Gemini Apps",
             read=gemini.read_sessions),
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
    names = (
        [_inside(f, p) for f in p.rglob("MyActivity.html")] if p.is_dir() else _names(p)
    )
    if gemini.html_only(names):
        raise ValueError(f"{p}: {gemini.HTML_HINT}")
    raise ValueError(
        f"{p} is not an export astern can read; known: "
        + "; ".join(i.doc or i.name for i in importers)
    )


def chat_import(
    export: str | Path | None = None,
    *,
    source: str | None = None,
    folder: str | Path = claude_ai.DFLT_FOLDER,
    complete: bool = False,
    importers: Sequence[Importer] = IMPORTERS,
) -> dict[str, Any]:
    """Make an assistant's chat export searchable as its home.

    ``source`` names the importer (``claude-ai``, ``chatgpt``, ``gemini``); without it,
    the importer that recognises ``export``; without ``export`` either, the newest
    export any importer finds in ``folder``. ``complete=True``: the export holds every chat
    of the account, so a stored one it lacks was deleted there and is retired.
    """

    def ingest(imp: Importer, export) -> dict[str, Any]:
        if complete and not imp.can_be_complete:
            raise ValueError(
                f"complete=True does not apply to {imp.name}: its export covers a span of "
                "time, and what a newer one replaces is retired without it"
            )
        options = {"complete": True} if complete else {}
        return {**imp.ingest(export, folder=folder, **options), "source": imp.name}

    if source is not None:
        return ingest(importer_for(source, importers=importers), export)
    if export is not None:
        return ingest(detect(export, importers=importers), export)
    # a finder may match by name only (claude.ai's data-*.zip): keep what is an export
    found = [(p, i) for i in importers for p in i.find_exports(folder) if i.is_export(p)]
    if not found:
        raise FileNotFoundError(
            f"no chat export in {folder}; known: "
            + "; ".join(i.doc or i.name for i in importers)
        )
    path, imp = max(found, key=lambda pi: pi[0].stat().st_mtime)
    return ingest(imp, path)
