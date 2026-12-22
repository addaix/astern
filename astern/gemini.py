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
- Idempotent like the other imports: a session is rewritten only when one of its
  turns changed. A re-import that groups turns differently (a turn joining two
  sessions, a first turn aged out, another ``gap_minutes``) moves the sessions it
  replaced to ``<home>/retired/``; only sessions inside the export's time span are
  touched, and a session a newer export wrote is never downgraded by an older one.
- **One Google account per home.** Takeout says nothing of the account, so a second
  account's export would read as replacing the first's sessions: import it into its
  own home (``dest=``). Sessions that only an older export holds stay in the home
  (auto-deleted activity is not removed). A retired session leaves the store at the
  next ``sync`` and the recall index at the next ``index``.
- **Newer and older exports.** A Takeout ZIP's name says when it was exported
  (``takeout-<UTC stamp>-NNN.zip``, :func:`export_time`); the home keeps the newest
  such time and that export's first activity (``.exports.json``). A ZIP exported later
  rewrites its sessions even where they end after its own last activity (a deleted last
  turn shortens its session), but never one whose last turn is later than both the
  moment it was exported and its own last activity (another import knew of more). One exported earlier changes nothing from
  the newest export's first activity on: it adds or rewrites only sessions that end
  before it (activity the newer export aged out). A session that straddles it is added
  up to it, so its earlier turns are searchable, unless the home holds a session of that
  time already: then it is left out whole. Two exports older than the newest are not told
  apart: import them oldest first too. A folder, a loose ``MyActivity.json`` or a ZIP renamed since keeps the rule
  below, and resets the record, so the next named ZIP is compared to nothing and keeps
  the rule below too.
- **Known limits of re-importing** (for an export whose time is not known, these
  cannot be told apart from an older export's import): a session whose last turn was
  deleted is kept as it was (``kept_newer``) when that turn was later than anything the
  newer export still holds, until a later export has activity after it; a session that straddles
  the export's start (its first turn aged out) is retired whole (a newer named export
  does this too), so its aged-out turns
  move to ``retired/`` with it rather than staying searchable; and re-importing an
  older export after a newer one can put a turn in two sessions or bring back an
  answer as the older export had it, inside the older export's span. Import exports
  oldest first.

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

import hashlib
import io
import json
import re
import zipfile
from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta, timezone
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

#: A session's id: this prefix and its first turn's UTC time.
SID_PREFIX = "gemini-"
#: A Takeout ZIP's name: when Google made it (UTC), then its part number.
_TAKEOUT_NAME = re.compile(r"takeout-(\d{8}T\d{6}Z)-\d+\.zip", re.IGNORECASE)
#: The home's record of the newest named export imported (its time, its first activity).
_EXPORTS = ".exports.json"
_SID_TIME = "%Y%m%dT%H%M%S%f"

#: How much of the first prompt names its session.
TITLE_CHARS = 80

_ACTIVITY_FILE = "MyActivity.json"
_PRODUCT_RE = re.compile(r"gemini|bard", re.IGNORECASE)
_BLOCK_TAGS = frozenset(
    {"p", "br", "li", "div", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table"}
)
_SKIP_TAGS = frozenset({"script", "style"})
_CELL_TAGS = frozenset({"td", "th"})
_PRE_SPACE, _PRE_TAB = "\x01", "\x02"


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._pre = self._skip = self._cells = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in _SKIP_TAGS:
            self._skip += 1
        elif tag == "pre":
            self._pre += 1
            self.parts.append("\n")
        elif tag in _CELL_TAGS:
            if self._cells:
                self.parts.append(" | ")
            self._cells += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")
            self._cells = 0 if tag == "tr" else self._cells

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
        elif tag == "pre":
            self._pre = max(0, self._pre - 1)
            self.parts.append("\n")
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._pre:  # code keeps its indentation
            self.parts.append(data.replace(" ", _PRE_SPACE).replace("\t", _PRE_TAB))
        else:
            self.parts.append(re.sub(r"\s+", " ", data))


def html_text(html: Any) -> str:
    """The text of an answer's HTML: tags dropped, blocks on their own lines, code in
    ``<pre>`` as written, table cells separated, scripts and styles left out.

    >>> html_text("<p>One &amp; two</p><ul><li>a</li><li>b</li></ul>")
    'One & two\\na\\nb'
    >>> html_text("<pre>def f():\\n    return 1</pre><table><tr><td>x</td><td>y</td></tr></table>")
    'def f():\\n    return 1\\nx | y'
    """
    parser = _Text()
    parser.feed(str(html or ""))
    parser.close()
    lines = (line.strip(" \t") for line in "".join(parser.parts).split("\n"))
    text = "\n".join(line for line in lines if line)
    return text.replace(_PRE_SPACE, " ").replace(_PRE_TAB, "\t")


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


def html_only(names: list[str]) -> bool:
    """Whether a Takeout holds Gemini activity as HTML only (Takeout's default), which
    this importer cannot read: the export has to be redone choosing JSON."""
    gem = [n for n in names if _PRODUCT_RE.search(n)]
    return any(n.endswith("MyActivity.html") for n in gem) and not _is_export(names)


#: What to tell someone whose Takeout holds HTML.
HTML_HINT = (
    "this Takeout holds Gemini activity as HTML; export again choosing JSON under "
    "My Activity → Multiple formats"
)


def find_exports(folder: str | Path = DFLT_FOLDER) -> list[Path]:
    """Takeout archives in ``folder`` holding Gemini activity, newest first (by the time
    in a Takeout name, else the file's own). Only the archive's list of names is read."""
    found = []
    for p in Path(folder).expanduser().glob("*.zip"):
        try:
            with zipfile.ZipFile(p) as z:
                if _is_export(z.namelist()):
                    found.append(p)
        except (OSError, zipfile.BadZipFile):
            continue

    def newest(p: Path) -> float:  # the time in its name, else when the file was written
        when = export_time(p)
        return when.timestamp() if when is not None else p.stat().st_mtime

    return sorted(found, key=newest, reverse=True)


def _entries_of(data: Any) -> Iterator[dict[str, Any]]:
    for e in data if isinstance(data, list) else []:
        if not isinstance(e, dict):
            continue
        products = e.get("products")
        if not isinstance(products, list):
            products = [products] if isinstance(products, str) else []
        products = " ".join([str(e.get("header") or ""), *map(str, products)])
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
        found = sorted(f.as_posix() for f in p.rglob(_ACTIVITY_FILE))
        files = [Path(f) for f in _activity_members(found)]
    else:
        files = [p]
    if not files:
        raise ValueError(f"{p} has no {_ACTIVITY_FILE}")
    for f in files:
        yield from _entries_of(json.loads(f.read_text(encoding="utf-8")))


def _when(entry: dict[str, Any]) -> datetime | None:
    """The entry's time in UTC."""
    return parse_time(entry.get("time"))


def parse_time(value: Any) -> datetime | None:
    """An ISO 8601 time, with any number of decimals, in UTC (one without a zone is read as
    UTC); ``None`` when it is not one.

    >>> parse_time("2026-11-01T11:00:00.5+01:00") == parse_time("2026-11-01T10:00:00.500Z")
    True
    """
    raw = str(value or "").strip().replace("Z", "+00:00")
    raw = re.sub(r"\.(\d+)", lambda m: "." + (m.group(1) + "000000")[:6], raw)
    try:
        when = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.astimezone(timezone.utc)


def _answer(entry: dict[str, Any]) -> str:
    items = entry.get("safeHtmlItem") or []
    if isinstance(items, (dict, str)):
        items = [items]
    if not isinstance(items, list):
        return ""
    html = [i.get("html") if isinstance(i, dict) else i for i in items]
    texts = (html_text(h) for h in html if isinstance(h, (str, int, float)))
    return "\n\n".join(t for t in texts if t)


def _prompt(entry: dict[str, Any], prefixes: Iterable[str]) -> str | None:
    """The prompt of a turn, or ``None`` when the entry is not one (feedback, a Gem,
    an extension used): an entry is a turn when its title has a prompt prefix or it
    carries an answer."""
    title = str(entry.get("title") or "")
    for pre in prefixes:
        if title.startswith(pre) or title == pre.strip():
            return title[len(pre) :].strip()
    return title.strip() if _answer(entry) else None


def _iso(d: datetime) -> str:
    return d.isoformat().replace("+00:00", "Z")


def _session(turns: list[tuple[datetime, str, str]]) -> dict[str, Any]:
    first, last = turns[0][0], turns[-1][0]
    sid = SID_PREFIX + first.strftime(_SID_TIME)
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
    name = next((t[1] for t in turns if t[1]), "Gemini")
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
    before: datetime | None = None,
) -> list[dict[str, Any]]:
    """Group single-turn entries into sessions (a pause over ``gap_minutes`` splits),
    oldest first, each in the shape :mod:`astern.claude_ai` writes from. ``before`` leaves
    out the turns from that time on."""
    if not float(gap_minutes) >= 0:
        raise ValueError(
            f"gap_minutes is a number of minutes, 0 or more, not {gap_minutes!r}"
        )
    prefixes = (
        (prompt_prefixes,) if isinstance(prompt_prefixes, str) else tuple(prompt_prefixes)
    )
    turns = []
    for e in entries:
        when, prompt = _when(e), _prompt(e, prefixes)
        if when is None or prompt is None or (before is not None and when >= before):
            continue
        answer = _answer(e)
        if prompt or answer:  # a turn whose prompt is lost keeps its answer
            turns.append((when, prompt, answer))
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


def read_sessions(export: str | Path, **options: Any) -> list[dict[str, Any]]:
    """The :func:`sessions` of an export's entries (:func:`iter_entries`)."""
    return sessions(iter_entries(export), **options)


def _stamp(conv: dict[str, Any]) -> str:
    """``<last turn time>#<digest of the messages>``: a turn deleted, changed or added
    anywhere in the session changes it."""
    body = json.dumps(conv["chat_messages"], sort_keys=True, ensure_ascii=False)
    return f"{conv['updated_at']}#{hashlib.sha256(body.encode()).hexdigest()[:16]}"


def _span(grouped: list[dict[str, Any]]) -> tuple[datetime | None, datetime | None]:
    if not grouped:
        return None, None
    return _when({"time": grouped[0]["created_at"]}), _when(
        {"time": grouped[-1]["updated_at"]}
    )


def _last_of(stamp: str) -> datetime | None:
    return _when({"time": str(stamp).split("#", 1)[0]})


def _first_of(uuid: str) -> datetime | None:
    """When a session of this home began, from its id."""
    if not uuid.startswith(SID_PREFIX):
        return None
    try:
        first = datetime.strptime(uuid[len(SID_PREFIX) :], _SID_TIME)
    except ValueError:
        return None
    return first.replace(tzinfo=timezone.utc)


def _not_newer(
    grouped: list[dict[str, Any]], manifest: dict[str, str]
) -> list[dict[str, Any]]:
    """The sessions to write: one a newer export already wrote with turns after this
    export's end is left as it is (an older export never downgrades a session). A
    session whose last turn the newer export deleted looks the same, and is kept too
    (see the module's known limits)."""
    _, hi = _span(grouped)
    if hi is None:
        return grouped
    keep = []
    for conv in grouped:
        last = _last_of(manifest.get(conv["uuid"], ""))
        if last is None or last <= hi:
            keep.append(conv)
    return keep


def _held(conv: dict[str, Any], stays: dict[str, str]) -> bool:
    """Whether one of the sessions that stay in the home (``{id: stamp}``) overlaps the time
    of ``conv``: its turns, or later answers to them, are there."""
    lo, hi = _span([conv])
    spans = ((_first_of(uuid), _last_of(stamp)) for uuid, stamp in stays.items())
    return any(a and b and a <= hi and b >= lo for a, b in spans)


def _replaced_within(grouped: list[dict[str, Any]]):
    """``retire(uuid, old_stamp)``: an earlier session this export no longer produces
    is retired when its time span overlaps the export's (the export covers that time,
    so its turns now live in other sessions, or were deleted). Sessions outside the
    export's span, older or newer, are left alone. One that straddles the export's start
    is retired whole, its aged-out turns with it (see the module's known limits).

    >>> retire = _replaced_within([{"created_at": "2026-11-01T10:00:00Z",
    ...                             "updated_at": "2026-11-01T12:00:00Z"}])
    >>> retire("gemini-20261101T110000000000", "2026-11-01T11:30:00Z#x")
    True
    >>> retire("gemini-20251101T110000000000", "2025-11-01T11:30:00Z#x")
    False
    """
    if not grouped:
        return lambda uuid, old: False
    lo, hi = _span(grouped)

    def retire(uuid: str, old: str) -> bool:
        first, last = _first_of(uuid), _last_of(old)
        if first is None or last is None or lo is None or hi is None:
            return False
        # covered by the export: it began before its end and ended within it (one that
        # ends later holds turns this older export never had)
        return first <= hi and lo <= last <= hi

    return retire


def export_time(export: str | Path) -> datetime | None:
    """When a Takeout ZIP was exported, from its name (``takeout-20261216T100000Z-001.zip``);
    ``None`` for any other name, a folder or a loose file.

    >>> export_time("takeout-20261216T100000Z-001.zip").isoformat()
    '2026-12-16T10:00:00+00:00'
    >>> export_time("MyActivity.json") is None
    True
    """
    m = _TAKEOUT_NAME.fullmatch(Path(export).name)
    if m is None:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").replace(
            tzinfo=timezone.utc
        )
    except ValueError:
        return None


def _read_exports(home: Path) -> dict[str, Any]:
    try:
        data = json.loads((home / _EXPORTS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _order(when: datetime | None, record: dict[str, Any]) -> str:
    """``newer``, ``older`` or ``unknown``: this export against the newest one recorded."""
    newest = _when({"time": record.get("exported_at") or ""})
    if when is None or newest is None or when == newest:
        return "unknown" if when is None or newest is None else "same"
    return "newer" if when > newest else "older"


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
    if not isinstance(prompt_prefixes, str):
        prompt_prefixes = tuple(prompt_prefixes)  # read twice for an older export
    options = {"gap_minutes": gap_minutes, "prompt_prefixes": prompt_prefixes}
    entries = list(iter_entries(export))
    grouped = sessions(entries, **options)
    home = Path(dest).expanduser() if dest else default_dest()
    when = export_time(export)
    record = _read_exports(home)
    order = _order(when, record)
    retire = _replaced_within(grouped)
    if order == "newer":  # it knows of every turn deleted before it was made
        manifest = claude_ai.read_manifest(home)

        _, hi = _span(grouped)

        def before_it(stamp: str) -> bool:
            """No stored turn it could not know of: none from the moment it was made on,
            beyond its own last activity (Takeout gathers past its name's time, #127)."""
            last = _last_of(stamp)
            return last is None or last < when or (hi is not None and last <= hi)

        # a session with a turn it could not know of: neither rewritten nor retired
        fresh = [c for c in grouped if before_it(manifest.get(c["uuid"], ""))]
        spanned = retire

        def retire(uuid: str, old: str) -> bool:
            return before_it(old) and spanned(uuid, old)

    else:
        fresh = _not_newer(grouped, claude_ai.read_manifest(home))
    if order == "older":  # nothing from the newest export's first activity on changes
        first = _when({"time": record.get("first") or ""})
        if first is not None:
            fresh = [c for c in fresh if (_last_of(c["updated_at"]) or first) < first]
            within = retire
            produced = {c["uuid"] for c in grouped}  # left out above: kept, never retired

            def retire(uuid: str, old: str) -> bool:
                last = _last_of(old)
                return (
                    uuid not in produced
                    and last is not None
                    and last < first
                    and within(uuid, old)
                )

            # the one session that runs past that time is added up to it
            ends = {c["uuid"]: _last_of(c["updated_at"]) for c in grouped}
            rewritten = {c["uuid"] for c in fresh}
            stays = {
                uuid: stamp
                for uuid, stamp in claude_ai.read_manifest(home).items()
                if uuid not in rewritten and not retire(uuid, stamp)
            }
            cut = [
                c
                for c in sessions(entries, **options, before=first)
                if (ends[c["uuid"]] or first) >= first
            ]
            left_out = [c for c in cut if _held(c, stays)]
            fresh += [c for c in cut if c not in left_out]
            replaced = retire

            def retire(uuid: str, old: str) -> bool:
                """As before, but a session left out replaces nothing at its own time."""
                return replaced(uuid, old) and not any(
                    _held(c, {uuid: old}) for c in left_out
                )

    result = claude_ai.ingest(
        conversations=fresh,
        dest=home,
        href=HREF,
        meta_type=META_TYPE,
        project_dir=PROJECT_DIR,
        stamp=_stamp,
        retire=retire,
    )
    result["kept_newer"] = len(grouped) - len(fresh)
    if order in ("newer", "unknown"):  # the newest named export, or none known
        lo, _ = _span(grouped)
        first = (
            _iso(lo) if lo else record.get("first") or ""
        )  # an empty one keeps the fence
        record = {"exported_at": _iso(when), "first": first} if when is not None else {}
        (home / _EXPORTS).write_text(json.dumps(record), encoding="utf-8")
    return {**result, "export": str(export), "order": order}
