"""Gemini chats as a searchable home, from Google Takeout.

Google Takeout's *My Activity → Gemini Apps* gives ``MyActivity.json``: one flat list
of activity entries, newest first, each a **single turn**. The prompt is the entry's
``title`` after a prefix in the account's language ("Prompted ", "Eingegebener
Prompt: "...), the answer is HTML in ``safeHtmlItem[].html``. This module turns such
an export into a home ``gemini`` (``<data_dir>/homes/gemini/``), the same way
:mod:`astern.chatgpt` and :mod:`astern.claude_ai` do, so ``grep``, ``sync`` and
``recall`` work on it unchanged.

- The export has no conversation ids, so turns are grouped into sessions by time:
  a gap longer than ``gap_minutes`` (default :data:`DFLT_GAP_MINUTES`) starts a new
  one. A session's id is its first turn's time, so a re-import that adds turns to the
  last session rewrites that session in place.
- Kept: the prompt and the answer as text (tags stripped, paragraphs kept). Left out:
  every other activity (feedback, Gems, extensions used, settings), attached files,
  images, and anything not in the export.
- Prompt prefixes are a seam (``prompt_prefixes=``, default :data:`PROMPT_PREFIXES`);
  an entry with an answer whose title has no known prefix is kept with its title whole.
- Idempotent like the other imports: a session is rewritten only when its last turn's
  time changed.

Not this: scraping gemini.google.com, its cookies or internal endpoints.

>>> entries = [
...   {"header": "Gemini Apps", "title": "Prompted Where to eat in Lyon?",
...    "time": "2026-11-01T10:00:00.000Z", "products": ["Gemini Apps"],
...    "safeHtmlItem": [{"html": "<p>Try a <b>bouchon</b>.</p>"}]},
...   {"header": "Gemini Apps", "title": "Gave feedback: Good response",
...    "time": "2026-11-01T10:01:00.000Z", "products": ["Gemini Apps"]}]
>>> (s,) = sessions(entries)
>>> [(m["sender"], m["text"]) for m in s["chat_messages"]]
[('human', 'Where to eat in Lyon?'), ('assistant', 'Try a bouchon.')]
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from astern import claude_ai

#: The home's directory name under ``<data_dir>/homes/``, and so the ``home`` of every hit.
HOME_NAME = "gemini"

#: The one project directory inside the home (Gemini chats have no cwd).
PROJECT_DIR = "gemini"

#: Takeout gives no link to a chat; this is where its activity is listed.
HREF = "https://myactivity.google.com/product/gemini"

#: The record type that marks a session as imported from Gemini.
META_TYPE = "gemini-meta"

#: Where exports land unless told otherwise.
DFLT_FOLDER = "~/Downloads"

#: A pause longer than this between two turns starts a new session.
DFLT_GAP_MINUTES = 30.0

#: The title prefixes Takeout puts before a prompt, by account language (English and
#: German seen in real exports). Extend through ``prompt_prefixes=`` for another one;
#: without it, a turn that has an answer is still kept, its title whole.
PROMPT_PREFIXES = (
    "Prompted ",
    "Eingegebener Prompt: ",
)

#: How much of the first prompt names its session.
TITLE_CHARS = 80

_ACTIVITY_FILE = "MyActivity.json"
_PRODUCT_RE = re.compile(r"gemini|bard", re.IGNORECASE)
_BLOCK_TAGS = frozenset(
    {"p", "br", "li", "div", "pre", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}
)


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def html_text(html: str) -> str:
    """The text of an answer's HTML: tags dropped, blocks on their own lines.

    >>> html_text("<p>One &amp; two</p><ul><li>a</li><li>b</li></ul>")
    'One & two\\na\\nb'
    """
    parser = _Text()
    parser.feed(html or "")
    parser.close()
    lines = (" ".join(line.split()) for line in "".join(parser.parts).split("\n"))
    return "\n".join(line for line in lines if line)


def default_dest() -> Path:
    """``<data_dir>/homes/gemini``: the synthetic home (follows ``$ASTERN_DATA_DIR``)."""
    from astern.store import data_dir

    return data_dir() / "homes" / HOME_NAME


def _activity_members(names: list[str]) -> list[str]:
    """The ``MyActivity.json`` members of a Takeout archive under a Gemini (or Bard)
    folder; any ``MyActivity.json`` when no folder says so (folder names are localized,
    and entries are filtered by product anyway)."""
    acts = [n for n in names if n.rsplit("/", 1)[-1] == _ACTIVITY_FILE]
    gem = [n for n in acts if _PRODUCT_RE.search(n)]
    return gem or acts


def _is_export(names: list[str]) -> bool:
    return any(
        n.rsplit("/", 1)[-1] == _ACTIVITY_FILE and _PRODUCT_RE.search(n) for n in names
    )


def find_exports(folder: str | Path = DFLT_FOLDER) -> list[Path]:
    """Takeout archives in ``folder`` holding Gemini activity, newest first. Only the
    archive's list of names is read."""
    found = []
    for p in Path(folder).expanduser().glob("*.zip"):
        try:
            with zipfile.ZipFile(p) as z:
                if _is_export(z.namelist()):
                    found.append(p)
        except (OSError, zipfile.BadZipFile):
            continue
    return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)


def _entries_of(data: Any) -> Iterator[dict[str, Any]]:
    for e in data if isinstance(data, list) else []:
        if not isinstance(e, dict):
            continue
        products = " ".join(
            [str(e.get("header") or ""), *map(str, e.get("products") or [])]
        )
        if _PRODUCT_RE.search(products):
            yield e


def iter_entries(export: str | Path) -> Iterator[dict[str, Any]]:
    """Every Gemini activity entry of an export: a Takeout ZIP, a folder holding
    ``MyActivity.json`` (searched below it), or that file."""
    p = Path(export).expanduser()
    if p.suffix == ".zip":
        with zipfile.ZipFile(p) as z:
            members = _activity_members(z.namelist())
            if not members:
                raise ValueError(f"{p} has no {_ACTIVITY_FILE}")
            for name in members:
                with z.open(name) as member:
                    yield from _entries_of(
                        json.load(io.TextIOWrapper(member, encoding="utf-8"))
                    )
        return
    if p.is_dir():
        found = sorted(str(f) for f in p.rglob(_ACTIVITY_FILE))
        files = [Path(f) for f in _activity_members(found)]
    else:
        files = [p]
    if not files:
        raise ValueError(f"{p} has no {_ACTIVITY_FILE}")
    for f in files:
        yield from _entries_of(json.loads(f.read_text(encoding="utf-8")))


def _when(entry: dict[str, Any]) -> datetime | None:
    try:
        return datetime.fromisoformat(str(entry.get("time") or "").replace("Z", "+00:00"))
    except ValueError:
        return None


def _answer(entry: dict[str, Any]) -> str:
    items = entry.get("safeHtmlItem") or []
    return "\n\n".join(
        t
        for t in (html_text(i.get("html") or "") for i in items if isinstance(i, dict))
        if t
    )


def _prompt(entry: dict[str, Any], prefixes: Iterable[str]) -> str | None:
    """The prompt of a turn, or ``None`` when the entry is not one (feedback, a Gem,
    an extension used): an entry is a turn when its title has a prompt prefix or it
    carries an answer."""
    title = str(entry.get("title") or "")
    for pre in prefixes:
        if title.startswith(pre):
            return title[len(pre) :].strip()
    return title.strip() if _answer(entry) else None


def _iso(d: datetime) -> str:
    return d.isoformat().replace("+00:00", "Z")


def _session(turns: list[tuple[datetime, str, str]]) -> dict[str, Any]:
    first, last = turns[0][0], turns[-1][0]
    sid = "gemini-" + first.strftime("%Y%m%dT%H%M%S%f")
    messages = []
    for i, (when, prompt, answer) in enumerate(turns):
        stamp = _iso(when)
        messages.append(
            {
                "uuid": f"{sid}-{i}-q",
                "sender": "human",
                "text": prompt,
                "created_at": stamp,
            }
        )
        if answer:
            messages.append(
                {
                    "uuid": f"{sid}-{i}-a",
                    "sender": "assistant",
                    "text": answer,
                    "created_at": stamp,
                }
            )
    name = turns[0][1]
    return {
        "uuid": sid,
        "name": name if len(name) <= TITLE_CHARS else name[: TITLE_CHARS - 1] + "…",
        "created_at": _iso(first),
        "updated_at": _iso(last),
        "chat_messages": messages,
    }


def sessions(
    entries: Iterable[dict[str, Any]],
    *,
    gap_minutes: float = DFLT_GAP_MINUTES,
    prompt_prefixes: Iterable[str] = PROMPT_PREFIXES,
) -> list[dict[str, Any]]:
    """Group single-turn entries into sessions (a pause over ``gap_minutes`` splits),
    oldest first, each in the shape :mod:`astern.claude_ai` writes from."""
    prefixes = tuple(prompt_prefixes)
    turns = []
    for e in entries:
        when, prompt = _when(e), _prompt(e, prefixes)
        if when is None or not prompt:
            continue
        turns.append((when, prompt, _answer(e)))
    turns.sort(key=lambda t: t[0])
    gap = timedelta(minutes=float(gap_minutes))
    out: list[dict[str, Any]] = []
    group: list[tuple[datetime, str, str]] = []
    for t in turns:
        if group and t[0] - group[-1][0] > gap:
            out.append(_session(group))
            group = []
        group.append(t)
    if group:
        out.append(_session(group))
    return out


def ingest(
    export: str | Path | None = None,
    *,
    folder: str | Path = DFLT_FOLDER,
    dest: str | Path | None = None,
    gap_minutes: float = DFLT_GAP_MINUTES,
    prompt_prefixes: Iterable[str] = PROMPT_PREFIXES,
) -> dict[str, Any]:
    """Render a Gemini Takeout export into the ``gemini`` home; rewrite only what changed.

    ``export``: a Takeout ZIP, a folder, or ``MyActivity.json``; without one, the newest
    Takeout ZIP holding Gemini activity in ``folder``. Returns counts and the home's path.
    """
    if export is None:
        found = find_exports(folder)
        if not found:
            raise FileNotFoundError(
                f"no Google Takeout ZIP with Gemini activity ({_ACTIVITY_FILE}) in {folder}"
            )
        export = found[0]
    grouped = sessions(
        iter_entries(export), gap_minutes=gap_minutes, prompt_prefixes=prompt_prefixes
    )
    result = claude_ai.ingest(
        conversations=grouped,
        dest=dest or default_dest(),
        href=HREF,
        meta_type=META_TYPE,
        project_dir=PROJECT_DIR,
    )
    return {**result, "export": str(export)}
