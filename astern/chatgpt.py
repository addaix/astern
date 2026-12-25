"""ChatGPT chats as a searchable home, from the official data export.

ChatGPT's Settings → Data controls → Export data emails a ZIP holding
``conversations.json`` (large accounts get numbered parts, ``conversations-000.json``,
``conversations-001.json``...) beside ``chat.html``. This module turns such an export
into a home ``chatgpt`` (``<data_dir>/homes/chatgpt/``), the same way
:mod:`astern.claude_ai` does for claude.ai: each conversation is reduced to the
branch the user ended on and written as Claude Code-shaped records, so ``grep``,
``sync``, ``recall`` and :func:`astern.sources.discover_homes` work on it unchanged.

- A ChatGPT conversation is a tree (``mapping``): an edited or regenerated message
  leaves its other branches in it. Only the branch from ``current_node`` up to the
  root is kept, oldest first, so a message is never counted twice.
- Kept: what the user and the assistant said, as text: ``text``, the string parts of
  ``multimodal_text``, voice-mode transcriptions (``audio_transcription`` parts), and
  ``code``. Left out: system messages; tool calls and tool results (web search quotes,
  browsing, code execution output); reasoning summaries (``thoughts``,
  ``reasoning_recap``); canvas documents; messages hidden from the conversation;
  images, audio and files, which the export holds apart. Citation markers that web
  search leaves in the assistant's text are removed.
- Read one part at a time, so a large export (split into numbered parts) is never
  held in memory whole.
- Idempotent like the claude.ai import: a conversation is rewritten only when its
  ``update_time`` changed (with neither time, when its last message changed). Each
  session's link is ``https://chatgpt.com/c/<id>``.

Not this: scraping the web app, its cookies or internal endpoints.

>>> import json, tempfile
>>> conv = {"id": "c1", "title": "Lyon", "create_time": 1764583200.0,
...         "update_time": 1764583500.0, "current_node": "a1", "mapping": {
...   "root": {"id": "root", "message": None, "parent": None, "children": ["u1"]},
...   "u1": {"id": "u1", "parent": "root", "children": ["a0", "a1"], "message": {
...       "author": {"role": "user"}, "create_time": 1764583200.0,
...       "content": {"content_type": "text", "parts": ["Where to eat in Lyon?"]}}},
...   "a0": {"id": "a0", "parent": "u1", "children": [], "message": {
...       "author": {"role": "assistant"}, "content": {"content_type": "text", "parts": ["(regenerated away)"]}}},
...   "a1": {"id": "a1", "parent": "u1", "children": [], "message": {
...       "author": {"role": "assistant"}, "create_time": 1764583260.0,
...       "content": {"content_type": "text", "parts": ["Try a bouchon."]}}}}}
>>> [(m["sender"], m["text"]) for m in to_claude_ai_shape(conv)["chat_messages"]]
[('human', 'Where to eat in Lyon?'), ('assistant', 'Try a bouchon.')]
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from collections.abc import Iterator
from datetime import datetime, timezone
from itertools import count
from pathlib import Path
from typing import Any

from astern import claude_ai

#: The home's directory name under ``<data_dir>/homes/``, and so the ``home`` of every hit.
HOME_NAME = "chatgpt"

#: The one project directory inside the home (ChatGPT chats have no cwd).
PROJECT_DIR = "chatgpt"

#: The page a conversation lives at.
HREF = "https://chatgpt.com/c/{uuid}"

#: The record type that marks a session as imported from ChatGPT.
META_TYPE = "chatgpt-meta"

#: Where exports land unless told otherwise.
DFLT_FOLDER = "~/Downloads"

#: The file that tells a ChatGPT export from another ZIP holding ``conversations.json``.
_MARKER = "chat.html"
_PART_RE = re.compile(r"(^|/)conversations(-\d+)?\.json$")
_TEXT_TYPES = ("text", "multimodal_text")
_NUMBER_RE = re.compile(r"-(\d+)\.json$")
#: web search's citation markers (private-use characters) in the assistant's text
_CITATION_RE = re.compile("\ue200[^\ue201]*\ue201")


def default_dest() -> Path:
    """``<data_dir>/homes/chatgpt``: the synthetic home (follows ``$ASTERN_DATA_DIR``)."""
    from astern.store import data_dir

    return data_dir() / "homes" / HOME_NAME


def _is_export(names: list[str]) -> bool:
    base = {n.rsplit("/", 1)[-1] for n in names}
    return _MARKER in base and any(_PART_RE.search(n) for n in names)


def find_exports(folder: str | Path = DFLT_FOLDER) -> list[Path]:
    """ChatGPT export archives in ``folder``, newest first: ZIPs that hold ``chat.html``
    and ``conversations.json`` (or its numbered parts). Only the archive's list of
    names is read."""
    found = []
    for p in Path(folder).expanduser().glob("*.zip"):
        try:
            with zipfile.ZipFile(p) as z:
                if _is_export(z.namelist()):
                    found.append(p)
        except (OSError, zipfile.BadZipFile):
            continue
    return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)


def _parts_in_order(names: list[str]) -> list[str]:
    """``conversations.json`` and its numbered parts, by number (``-1000`` after ``-999``).

    >>> _parts_in_order(['x/conversations-1000.json', 'x/conversations-999.json', 'chat.html'])
    ['x/conversations-999.json', 'x/conversations-1000.json']
    """

    def number(name: str) -> int:
        found = _NUMBER_RE.search(name)
        return int(found.group(1)) if found else -1

    return sorted((n for n in names if _PART_RE.search(n)), key=number)


def _missing_part(names: list[str]) -> str | None:
    """What the numbers of an export's parts say is missing, or ``None``. They run from 0
    without a gap; from 1 where ``conversations.json`` itself comes first, or where the
    numbers are not padded. That the last ones are missing, no number tells.

    >>> _missing_part(["conversations-000.json", "conversations-002.json"])
    'part 1'
    >>> _missing_part(["conversations-001.json", "conversations-002.json"])
    'part 0'
    >>> _missing_part(["conversations.json", "conversations-1.json", "chat.html"])
    """
    parts = {n.rsplit("/", 1)[-1] for n in names if _PART_RE.search(n)}
    written = {m.group(1) for n in parts if (m := _NUMBER_RE.search(n))}
    if not written:
        return None
    numbers = {int(w) for w in written}
    from_one = 0 not in numbers and ("1" in written or "conversations.json" in parts)
    gone = next(n for n in count(int(from_one)) if n not in numbers)
    return f"part {gone}" if gone < max(numbers) else None


def _conversations_of(
    data: Any, *, name: str = "", strict: bool = False
) -> Iterator[dict[str, Any]]:
    if isinstance(data, dict):  # tolerate {"conversations": [...]}
        data = data.get("conversations")
    if strict and not isinstance(data, list):
        raise ValueError(
            f"complete=True needs every chat to be read, and {name} holds no list of "
            "conversations"
        )
    # one that is no conversation counts as one without an id: skipped, not unseen
    for c in data if isinstance(data, list) else ():
        yield c if isinstance(c, dict) else {}


def iter_conversations(
    export: str | Path, *, strict: bool = False
) -> Iterator[dict[str, Any]]:
    """Every conversation of an export, one part at a time: a ZIP, a folder, or a
    ``conversations*.json`` file. Numbered parts are read in order. A part that holds no
    list of conversations counts as empty; with ``strict`` it raises."""
    p = Path(export).expanduser()
    if p.suffix.lower() == ".zip":
        with zipfile.ZipFile(p) as z:
            names = _parts_in_order(z.namelist())
            if not names:
                raise ValueError(f"{p} has no conversations.json")
            for name in names:
                with z.open(name) as member:
                    data = json.load(io.TextIOWrapper(member, encoding="utf-8"))
                yield from _conversations_of(data, name=name, strict=strict)
                del data
        return
    files = (
        [p / n for n in _parts_in_order([f.name for f in p.iterdir()])]
        if p.is_dir()
        else [p]
    )
    if not files:
        raise ValueError(f"{p} has no conversations.json")
    for f in files:
        data = json.loads(f.read_text(encoding="utf-8"))
        yield from _conversations_of(data, name=f.name, strict=strict)


def read_conversations(export: str | Path) -> list[dict[str, Any]]:
    """Every conversation of an export, as a list (:func:`iter_conversations`)."""
    return list(iter_conversations(export))


def _iso(epoch: Any) -> str | None:
    try:
        return (
            datetime.fromtimestamp(float(epoch), tz=timezone.utc)
            .isoformat()
            .replace("+00:00", "Z")
        )
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _dict(value: Any) -> dict[str, Any]:
    """*value*, or an empty mapping where a malformed record holds something else."""
    return value if isinstance(value, dict) else {}


def _seconds(message: dict[str, Any]) -> float:
    when = message.get("create_time")
    return when if isinstance(when, (int, float)) else 0


def thread(conv: dict[str, Any]) -> list[dict[str, Any]]:
    """The messages of the branch the user ended on, oldest first.

    From ``current_node`` up to the root; a conversation without a usable
    ``current_node`` falls back to every message, ordered by time.
    """
    mapping = _dict(conv.get("mapping"))
    current, seen, path = conv.get("current_node"), set(), []
    if isinstance(current, str) and current in mapping:
        while isinstance(current, str) and current in mapping and current not in seen:
            seen.add(current)
            node = _dict(mapping[current])
            if message := _dict(node.get("message")):
                path.append(message)
            current = node.get("parent")
        return path[::-1]
    messages = [m for n in mapping.values() if (m := _dict(_dict(n).get("message")))]
    return sorted(messages, key=_seconds)


def _text(message: dict[str, Any]) -> str:
    content = _dict(message.get("content"))
    kind = content.get("content_type")
    if kind == "code":
        return code if isinstance(code := content.get("text"), str) else ""
    if kind not in _TEXT_TYPES:
        return ""
    texts = []
    parts = content.get("parts")
    for part in parts if isinstance(parts, list) else []:
        if isinstance(part, dict) and part.get("content_type") == "audio_transcription":
            part = part.get("text")  # what was said in voice mode
        if isinstance(part, str) and part.strip():
            texts.append(_CITATION_RE.sub("", part))
    return "\n\n".join(texts)


def _messages(conv: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for m in thread(conv):
        role = _dict(m.get("author")).get("role")
        if role not in ("user", "assistant"):
            continue
        if _dict(m.get("metadata")).get("is_visually_hidden_from_conversation"):
            continue
        if role == "assistant" and m.get("recipient", "all") != "all":
            continue  # a call to a tool, not words for the user
        text = _text(m)
        if not text.strip():
            continue
        yield {
            "uuid": m.get("id") or "",
            "sender": "human" if role == "user" else "assistant",
            "text": text,
            "created_at": _iso(m.get("create_time")),
        }


def to_claude_ai_shape(conv: dict[str, Any]) -> dict[str, Any]:
    """One ChatGPT conversation in the shape :mod:`astern.claude_ai` writes from."""
    created = _iso(conv.get("create_time"))
    messages = list(_messages(conv))
    updated = _iso(conv.get("update_time")) or created
    if not updated:  # no time at all: the last message says whether it changed
        last = messages[-1]["uuid"] if messages else ""
        updated = f"n{len(messages)}-{last}"
    uuid = str(conv.get("id") or conv.get("conversation_id") or "")
    return {
        "uuid": uuid
        if claude_ai._SAFE_ID_RE.fullmatch(uuid)
        else "",  # a file name: no path in it
        "name": conv.get("title") or "",
        "created_at": created,
        "updated_at": updated,
        "chat_messages": messages,
    }


def read_threads(export: str | Path, *, strict: bool = False) -> Iterator[dict[str, Any]]:
    """Every conversation of an export (:func:`iter_conversations`), as
    :func:`to_claude_ai_shape` gives it."""
    return map(to_claude_ai_shape, iter_conversations(export, strict=strict))


def ingest(
    export: str | Path | None = None,
    *,
    folder: str | Path = DFLT_FOLDER,
    dest: str | Path | None = None,
    complete: bool = False,
) -> dict[str, Any]:
    """Render a ChatGPT export into the ``chatgpt`` home; rewrite only what changed.

    ``export``: a ZIP, a folder, or a ``conversations*.json`` file; without one, the
    newest ChatGPT export ZIP in ``folder``. ``complete=True`` says that the export holds
    every chat of the account, so that one it lacks was deleted and leaves the home
    (:func:`astern.claude_ai.ingest`); without it they are only counted (``absent``). It is
    refused when the numbers of the export's parts show that one is missing, or when a part
    was not read as a list of conversations.
    Returns counts and the home's path.
    """
    if export is None:
        found = find_exports(folder)
        if not found:
            raise FileNotFoundError(
                f"no ChatGPT export (a ZIP holding {_MARKER} and conversations.json) in {folder}"
            )
        export = found[0]
    if (
        complete
        and Path(export).suffix.lower() == ".json"
        and re.search(r"-\d", Path(export).stem)
    ):
        raise ValueError(
            f"complete=True needs the whole export, and {Path(export).name} is one part of "
            "it: give the ZIP, or the folder that holds every part"
        )
    read: list[str] = []
    if complete:
        hidden: list[str] = []
        path = Path(export).expanduser()
        # a loose file is one of the conversations files beside it: they must all be it
        if path.is_file() and path.suffix.lower() == ".json":
            names = claude_ai._names_beside(path)
        else:
            names = claude_ai._names_in(path)
            hidden = claude_ai._hidden_parts(path, names)
        if path.is_dir():  # read at its top only
            read = _parts_in_order([n for n in names if "/" not in n])
        elif path.suffix.lower() == ".json":
            read = [path.name]
        else:  # a ZIP: a member written twice is opened by name, so one copy is never read
            read = list(dict.fromkeys(_parts_in_order(names)))
        claude_ai.refuse_unread_conversations(names, read, hidden=hidden)
    if complete and (gone := _missing_part(read)):
        raise ValueError(
            f"complete=True needs the whole export, and {Path(export).name} lacks {gone} of "
            "its conversations: the chats in there would be taken for deleted (a single "
            "file that holds them all is named conversations.json)"
        )
    result = claude_ai.ingest(
        conversations=read_threads(export, strict=complete),
        dest=dest or default_dest(),
        href=HREF,
        meta_type=META_TYPE,
        project_dir=PROJECT_DIR,
        complete=complete,
    )
    return {**result, "export": str(export)}
