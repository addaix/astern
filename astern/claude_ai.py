"""claude.ai chats as a searchable home, from the official data export.

A personal claude.ai account has no API for its chat history; the fair route is
Settings → Privacy → Export data, which emails a ZIP holding ``conversations.json``.
This module turns such an export into a *home*: a synthetic ``~/.claude``-shaped
directory (``<data_dir>/homes/claude-ai/projects/claude-ai/<uuid>.jsonl``) whose
transcripts use Claude Code's record shapes. Everything astern already does over
homes (``grep``, ``sync``, ``recall`` through the store) then works on it unchanged;
:func:`astern.sources.discover_homes` lists it as home ``claude-ai``.

- Ingesting is idempotent: a conversation is rewritten only when its
  ``(uuid, updated_at)`` changed (a manifest in the home).
- An export need not hold every chat (it can be asked for a time range, and newer chats
  may come in a separate ZIP), so a chat missing from one is counted (``absent``), never
  taken for deleted, unless you say the export is ``complete``.
- Each session gets ``cwd=''``, ``title=name`` and ``href=https://claude.ai/chat/<uuid>``
  (a ``claude-ai-meta`` record), and its file mtime is the conversation's ``updated_at``.
- Tolerant: a message's text is ``text``, else the text blocks of ``content[]``;
  ``messages`` is accepted for ``chat_messages``.

Not this: scraping cookies or internal endpoints, or mining the desktop app's cache.

>>> import json, tempfile
>>> conv = [{"uuid": "c1", "name": "Trip plan", "created_at": "2026-11-01T10:00:00Z",
...          "updated_at": "2026-11-01T10:05:00Z", "chat_messages": [
...   {"uuid": "m1", "sender": "human", "text": "Where to eat in Lyon?",
...    "created_at": "2026-11-01T10:00:00Z"},
...   {"uuid": "m2", "sender": "assistant", "text": "",
...    "content": [{"type": "text", "text": "Try a bouchon."}],
...    "created_at": "2026-11-01T10:01:00Z"}]}]
>>> with tempfile.TemporaryDirectory() as d:
...     Path(d, "conversations.json").write_text(json.dumps(conv)) and None
...     r = ingest(Path(d, "conversations.json"), dest=Path(d, "home"))
...     again = ingest(Path(d, "conversations.json"), dest=Path(d, "home"))
...     (r["written"], again["written"], again["unchanged"])
(1, 0, 1)
"""

from __future__ import annotations

import io
import json
import os
import re
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any

from astern.sources import Home

#: A conversation's id is its file's name: no path in it.
_SAFE_ID_RE = re.compile(r"[\w-]+")

#: The home's directory name under ``<data_dir>/homes/``, and so the ``home`` of every hit.
HOME_NAME = "claude-ai"

#: The one project directory inside the home (claude.ai chats have no cwd).
PROJECT_DIR = "claude-ai"

#: The page a conversation lives at.
HREF = "https://claude.ai/chat/{uuid}"

#: Where exports land unless told otherwise, and what their archive is called.
DFLT_FOLDER = "~/Downloads"
EXPORT_GLOB = "data-*.zip"

_MANIFEST = ".manifest.json"
_MEMBER = "conversations.json"

#: A conversations file by its name: a part, a copy, or either still downloading
#: (``.json.part``), but not another format (``.jsonl``).
_CONVERSATIONS_RE = re.compile(r"conversations.*\.json(?![a-z0-9])", re.IGNORECASE)

#: How browsers name a download that has not finished.
_UNFINISHED = (".crdownload", ".opdownload", ".download", ".part", ".partial")

#: How many ZIPs deep a complete import looks for conversations files; one deeper counts
#: as unread.
_MAX_ZIP_DEPTH = 3


def default_dest() -> Path:
    """``<data_dir>/homes/claude-ai``: the synthetic home (follows ``$ASTERN_DATA_DIR``)."""
    from astern.store import data_dir

    return data_dir() / "homes" / HOME_NAME


def find_exports(folder: str | Path = DFLT_FOLDER) -> list[Path]:
    """Export archives (``data-*.zip``) in ``folder``, newest first."""
    found = Path(folder).expanduser().glob(EXPORT_GLOB)
    return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)


def read_conversations(export: str | Path) -> list[dict[str, Any]]:
    """The conversation list of an export: a ZIP, a folder, or ``conversations.json`` itself.
    An entry that is no conversation comes back as ``{}``: one without an id, which
    :func:`ingest` counts as skipped."""
    p = Path(export).expanduser()
    if p.is_dir():
        p = p / _MEMBER
    if p.suffix.lower() == ".zip":
        with zipfile.ZipFile(p) as z:
            name = next(
                (n for n in z.namelist() if n.rsplit("/", 1)[-1] == _MEMBER), None
            )
            if name is None:
                raise ValueError(f"{p} has no {_MEMBER}")
            data = json.load(io.TextIOWrapper(z.open(name), encoding="utf-8"))
    else:
        data = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(data, dict):  # tolerate {"conversations": [...]}
        data = data.get("conversations", [])
    if not isinstance(data, list):
        raise ValueError(f"{p} holds no list of conversations")  # noqa: TRY004
    return [c if isinstance(c, dict) else {} for c in data]


def _names_in(export: Path) -> list[str]:
    """The file names an export holds, at any depth: a ZIP's members, or a folder's files
    (as ``/`` paths under it; a linked folder is followed once). A folder that cannot be
    listed raises: what it holds would go unseen."""
    if export.is_dir():

        def stop(error: OSError):
            raise ValueError(
                f"complete=True needs every chat to be read, and {error.filename} cannot "
                f"be listed ({error.strerror})"
            ) from error

        names, seen = [], set()
        for folder, below, files in os.walk(export, onerror=stop, followlinks=True):
            if (real := os.path.realpath(folder)) in seen:
                below.clear()
                continue
            seen.add(real)
            # no stat: a file that cannot be examined still has a name to judge
            names += [(Path(folder) / f).relative_to(export).as_posix() for f in files]
        return names
    if export.suffix.lower() == ".zip":
        with zipfile.ZipFile(export) as z:
            return z.namelist()
    return []


def _names_beside(file: Path) -> list[str]:
    """The names of the files in the folder of a loose *file*, itself included (a browser may
    keep an unfinished download as a folder)."""
    return [
        f.name
        for f in file.parent.iterdir()
        if not f.is_dir() or f.name.lower().endswith(_UNFINISHED)
    ]


def _is_conversations(name: str) -> bool:
    """Whether a file's name is that of a conversations file: any case, any number, also a
    copy, a compressed one or an unfinished download.

    >>> [_is_conversations(n) for n in ("a/Conversations-001.JSON", "conversations (1).json",
    ...     "conversations.json.part2", "conversations.jsonl", "my-conversations.json")]
    [True, True, True, False, False]
    """
    return bool(_CONVERSATIONS_RE.match(re.split(r"[\\/]", name)[-1]))


def _hidden_parts(export: Path, names: list[str]) -> list[str]:
    """What an export (its files are *names*) may hold in a place no importer reads: the
    conversations files of the ZIPs inside it, a ZIP that cannot be opened, and, in a folder,
    a download that has not finished, whatever its name."""

    def inside(opened: Callable[[], Any], label: str, depth: int = 1) -> Iterator[str]:
        try:
            with opened() as file, zipfile.ZipFile(file) as z:
                for name in z.namelist():
                    nested = name.lower().endswith(".zip")
                    if nested and depth < _MAX_ZIP_DEPTH:
                        yield from inside(
                            partial(z.open, name), f"{label}/{name}", depth + 1
                        )
                    elif nested or _is_conversations(name):
                        yield f"{label}/{name}"
        except Exception:  # noqa: BLE001 - whatever stops the reading, its files are unseen
            yield label

    zips = [n for n in names if n.lower().endswith(".zip")]
    if export.is_dir():
        found = [
            part for n in zips for part in inside(partial(open, export / n, "rb"), n)
        ]
        unfinished = [n for n in names if n.lower().endswith(_UNFINISHED)]
        return found + [n for n in unfinished if not _is_conversations(n)]
    if not zips:
        return []
    with zipfile.ZipFile(export) as z:
        return [part for n in zips for part in inside(partial(z.open, n), n)]


def refuse_unread_conversations(
    names: list[str], read: list[str], *, hidden: Iterable[str] = ()
) -> None:
    """Raise if an export holds a conversations file (``conversations*.json``, any case, also
    one still downloading) beyond those *read*: the chats in it would pass for deleted ones
    in a complete import. A name listed in *names* more often than in *read* counts as
    unread; so does everything in *hidden*, whatever its name.

    >>> refuse_unread_conversations(["a/conversations.json"], ["a/conversations.json"])
    >>> refuse_unread_conversations(["Conversations-001.JSON"], [])
    Traceback (most recent call last):
    ...
    ValueError: complete=True needs every chat to be read, and these were not: Conversations-001.JSON (remove duplicates, give the folder that holds them all, or import without complete=True)
    """
    unread = Counter(filter(_is_conversations, names)) - Counter(read)
    unread.update(hidden)
    if unread:
        raise ValueError(
            "complete=True needs every chat to be read, and these were not: "
            + ", ".join(sorted(unread.elements()))
            + " (remove duplicates, give the folder that holds them all, or import without complete=True)"
        )


def _refuse_incomplete(export: Path) -> None:
    """Raise unless :func:`read_conversations` reads every conversations file of *export*."""
    if not export.is_dir() and export.suffix.lower() != ".zip":
        refuse_unread_conversations(_names_beside(export), [export.name])
        if re.fullmatch(r"conversations-\d+", export.stem, re.IGNORECASE):
            raise ValueError(
                f"complete=True needs the whole export, and {export.name} is one part of it"
            )
        return
    names = _names_in(export)
    if export.is_dir():  # read at its top only
        read = [n for n in names if n == _MEMBER]
    else:  # read at the first member of that name
        read = [n for n in names if n.rsplit("/", 1)[-1] == _MEMBER][:1]
    refuse_unread_conversations(names, read, hidden=_hidden_parts(export, names))


def _message_text(msg: dict[str, Any]) -> str:
    text = msg.get("text")
    if isinstance(text, str) and text.strip():
        return text
    blocks = msg.get("content")
    if isinstance(blocks, str):
        return blocks
    parts = [
        b.get("text", "")
        for b in (blocks if isinstance(blocks, list) else [])
        if isinstance(b, dict) and b.get("type", "text") == "text"
    ]
    return "\n\n".join(p for p in parts if isinstance(p, str) and p.strip())


def iter_messages(
    conv: dict[str, Any],
) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """``(who, text, message)`` of each message of *conv* that says something, in order;
    ``who`` is ``user`` or ``assistant``."""
    messages = conv.get("chat_messages") or conv.get("messages")
    for msg in messages if isinstance(messages, list) else []:
        if not isinstance(msg, dict):
            continue
        text = _message_text(msg)
        if text.strip():
            human = msg.get("sender", msg.get("role")) in ("human", "user")
            yield "user" if human else "assistant", text, msg


def conversation_records(
    conv: dict[str, Any], *, href: str = HREF, meta_type: str = "claude-ai-meta"
) -> Iterator[dict[str, Any]]:
    """One conversation as Claude Code-shaped transcript records.

    ``href`` (a format string with ``{uuid}``) and ``meta_type`` name where the
    conversation lives and which export it came from; another assistant's importer
    (:mod:`astern.chatgpt`) passes its own and reuses everything else.
    """
    sid = conv["uuid"]
    yield {
        "type": meta_type,
        "sessionId": sid,
        "href": href.format(uuid=sid),
        "created_at": conv.get("created_at"),
        "updated_at": conv.get("updated_at"),
    }
    if conv.get("name"):
        yield {"type": "ai-title", "sessionId": sid, "aiTitle": conv["name"]}
    for who, text, msg in iter_messages(conv):
        base = {
            "uuid": msg.get("uuid") or "",
            "sessionId": sid,
            "cwd": "",
            "timestamp": msg.get("created_at") or conv.get("created_at") or "",
        }
        if who == "user":
            yield {**base, "type": "user", "message": {"role": "user", "content": text}}
        else:
            yield {
                **base,
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "id": msg.get("uuid") or "",
                    "model": "",
                    "usage": {},
                    "content": [{"type": "text", "text": text}],
                },
            }


def is_imported_home(home: str | Path) -> bool:
    """``home`` was written by an importer (:func:`ingest` keeps its manifest there), so its
    files are the only copy of the chats it holds: a session no imported home holds any
    more is gone from the source (retired by a re-import, or removed by hand)."""
    return (Path(home).expanduser() / _MANIFEST).is_file()


def read_manifest(home: str | Path) -> dict[str, str]:
    """``{conversation id: stamp}`` of what was last written into ``home`` (empty if none)."""
    try:
        data = json.loads((Path(home).expanduser() / _MANIFEST).read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _absent_from(newest: float | None) -> Callable[[str, str], bool]:
    """``retire(uuid, old_stamp)`` for a complete export whose latest conversation changed at
    *newest*: a conversation it lacks was deleted when it last changed no later than that,
    since the export would hold it. One that changed later may be newer than the export (an
    older export imported after a newer one), so it stays; so does one with no time.

    >>> gone = _absent_from(_epoch("2026-11-05T00:00:00Z"))
    >>> [gone("c", t) for t in ("2026-11-01T10:00:00Z", "2026-11-09T10:00:00Z", "n3-m2")]
    [True, False, False]
    """

    def retire(uuid: str, old: str) -> bool:
        changed = _epoch(old)
        return newest is not None and changed is not None and changed <= newest

    return retire


def _epoch(iso: str | None) -> float | None:
    try:
        return datetime.fromisoformat(str(iso or "").replace("Z", "+00:00")).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def ingest(
    export: str | Path | None = None,
    *,
    folder: str | Path = DFLT_FOLDER,
    dest: str | Path | None = None,
    conversations: Iterable[dict[str, Any]] | None = None,
    href: str = HREF,
    meta_type: str = "claude-ai-meta",
    project_dir: str = PROJECT_DIR,
    stamp: Callable[[dict[str, Any]], str] | None = None,
    retire: Callable[[str, str], bool] | None = None,
    complete: bool = False,
) -> dict[str, Any]:
    """Render an export into the ``claude-ai`` home; rewrite only what changed.

    ``export``: a ZIP, a folder, or ``conversations.json``; without one, the newest
    ``data-*.zip`` in ``folder``. ``conversations`` bypasses reading (already-parsed
    list, in this module's shape). ``href`` and ``meta_type`` are passed to
    :func:`conversation_records`; ``project_dir`` names the home's one project
    directory. ``stamp(conv)`` is what says a conversation changed (default its
    ``updated_at``). ``retire(uuid, old_stamp)`` is asked about each conversation of an
    earlier import that this one did not produce; a ``True`` moves its file out of the
    home's projects, to ``<home>/retired/`` (an importer whose session ids can change
    between imports passes one). Without one, ``absent`` counts the conversations of
    earlier imports that this export would hold if it were complete; ``complete=True`` says
    that it is (one ZIP, of all time, of the only account imported here), and retires
    them: they were deleted from the account. An export with a conversation that has no id
    retires nothing: that one may be any of them. Returns counts and the home's path.
    """
    if conversations is None:
        if export is None:
            found = find_exports(folder)
            if not found:
                raise FileNotFoundError(f"no {EXPORT_GLOB} in {folder}")
            export = found[0]
        if complete:
            _refuse_incomplete(Path(export).expanduser())
        conversations = read_conversations(export)
    home = Path(dest).expanduser() if dest else default_dest()
    pdir = home / "projects" / project_dir
    pdir.mkdir(parents=True, exist_ok=True)
    manifest_path = home / _MANIFEST
    manifest = read_manifest(home)
    written = unchanged = skipped = retired = 0
    absent = 0
    newest: float | None = None  # when this export's latest conversation changed
    seen: set[str] = set()
    for conv in conversations:
        uuid = conv.get("uuid") if isinstance(conv, dict) else None
        if not (isinstance(uuid, str) and _SAFE_ID_RE.fullmatch(uuid)):
            skipped += 1  # no id, or one that is no file name
            continue
        seen.add(conv["uuid"])
        ts = _epoch(conv.get("updated_at"))
        if ts is not None:
            newest = ts if newest is None else max(newest, ts)
        new = stamp(conv) if stamp else conv.get("updated_at") or ""
        if (
            manifest.get(conv["uuid"]) == new
            and (pdir / f"{conv['uuid']}.jsonl").exists()
        ):
            unchanged += 1
            continue
        path = pdir / f"{conv['uuid']}.jsonl"
        path.write_text(
            "\n".join(
                json.dumps(r, ensure_ascii=False)
                for r in conversation_records(conv, href=href, meta_type=meta_type)
            )
            + "\n",
            encoding="utf-8",
            errors="replace",  # a text cut inside an emoji
        )
        if ts is not None:
            os.utime(path, (ts, ts))
        manifest[conv["uuid"]] = new
        written += 1
    gone = retire or _absent_from(newest)
    for uuid in [u for u in manifest if u not in seen]:
        if not gone(uuid, manifest[uuid]):
            continue
        if retire is None and (not complete or skipped):
            absent += 1
            continue
        old = pdir / f"{uuid}.jsonl"
        if old.exists():
            (home / "retired").mkdir(exist_ok=True)
            target, n = home / "retired" / old.name, 1
            while target.exists():  # an earlier retired copy is kept
                target, n = home / "retired" / f"{uuid}.{n}.jsonl", n + 1
            old.replace(target)
        del manifest[uuid]
        retired += 1
    manifest_path.write_text(json.dumps(manifest, indent=0, sort_keys=True))
    return {
        "home": str(home),
        "export": str(export) if export else None,
        "written": written,
        "unchanged": unchanged,
        "skipped": skipped,
        "retired": retired,
        "absent": absent,
        "n_conversations": written + unchanged,
    }


def home(dest: str | Path | None = None) -> Home | None:
    """The ``claude-ai`` :class:`~astern.sources.Home` if an export was ingested."""
    path = Path(dest).expanduser() if dest else default_dest()
    return Home(name=HOME_NAME, path=path) if (path / "projects").is_dir() else None
