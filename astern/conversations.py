"""The chats of an assistant's data export as plain records, without the Claude Code shape.

The importers (:mod:`astern.importers`) turn an export into a searchable home. This is the
same reading for a tool that only wants the chats: :func:`iter_conversations` yields one
:class:`Conversation` per chat, with its source, id, time, title and what the user wrote.
Nothing is stored.

- claude.ai and ChatGPT: one record per conversation, on the branch the user ended on
  (:mod:`astern.claude_ai`, :mod:`astern.chatgpt`).
- Gemini: Google Takeout has no conversations, so turns are grouped into sessions by time
  (:mod:`astern.gemini`); ``gap_minutes=0`` gives one record per prompt (two sent at the
  very same time stay together), and ``prompt_prefixes`` names the title prefixes of the account's language.
- A conversation that comes twice (the same id in two parts) is given once, as it first
  comes. A record that says nothing at all is left out.
- ChatGPT's numbered parts are read one at a time; the other two exports are one file each,
  read whole.

A copy of this parsing that must live elsewhere (a stdlib-only script vendored into a
skill, say) can be checked against it on the exports and the expected records in
``tests/data/exports/``.

>>> import json, tempfile
>>> chat = {"uuid": "c1", "name": "Trip plan", "created_at": "2026-11-01T10:00:00Z",
...         "chat_messages": [{"sender": "human", "text": "Where to eat in Lyon?"},
...                           {"sender": "assistant", "text": "Try a bouchon."}]}
>>> with tempfile.TemporaryDirectory() as d:
...     _ = Path(d, "conversations.json").write_text(json.dumps([chat]))
...     (c,) = iter_conversations(d)
>>> c.source, c.id, c.title, c.user_texts, c.created.year
('claude-ai', 'c1', 'Trip plan', ('Where to eat in Lyon?',), 2026)
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from astern.claude_ai import iter_messages
from astern.gemini import parse_time
from astern.importers import IMPORTERS, Importer, detect, importer_for


@dataclass(frozen=True)
class Conversation:
    """One chat, reduced to what the user asked."""

    #: the importer's name: ``claude-ai``, ``chatgpt`` or ``gemini``
    source: str
    #: the conversation's id in its export; ``""`` when it has none
    id: str
    #: when it started, in UTC; ``None`` when the export does not say
    created: datetime | None
    title: str
    #: what the user wrote, one text per message, oldest first
    user_texts: tuple[str, ...]


def _plain(conv: dict[str, Any], *, source: str) -> Conversation:
    said = (text.strip() for who, text, _ in iter_messages(conv) if who == "user")
    return Conversation(
        source=source,
        id=str(conv.get("uuid") or ""),
        created=parse_time(conv.get("created_at")),
        title=str(conv.get("name") or "").strip(),
        user_texts=tuple(said),
    )


def iter_conversations(
    export: str | Path,
    *,
    source: str | None = None,
    importers: Sequence[Importer] = IMPORTERS,
    **options: Any,
) -> Iterator[Conversation]:
    """Every conversation of ``export`` (a ZIP, a folder or the JSON file), each once.

    ``source`` names the importer; without it, the one that recognises the export.
    ``options`` go to that importer's reader (:attr:`astern.importers.Importer.read`):
    ``gap_minutes`` and ``prompt_prefixes`` for Gemini. An unknown ``source`` or a path no
    importer recognises raises here, not at the first conversation.
    """
    imp = (
        importer_for(source, importers=importers)
        if source is not None
        else detect(export, importers=importers)
    )
    if imp.read is None:
        raise ValueError(f"importer {imp.name!r} has no reader of conversations")
    return _each_once(imp.read(export, **options), source=imp.name)


def _each_once(
    conversations: Iterable[dict[str, Any]], *, source: str
) -> Iterator[Conversation]:
    seen: set[str] = set()
    for conv in conversations:
        if not isinstance(conv, dict):
            continue
        plain = _plain(conv, source=source)
        if plain.id and plain.id in seen:
            continue
        if not (plain.id or plain.created or plain.title or plain.user_texts):
            continue
        seen.add(plain.id)
        yield plain
