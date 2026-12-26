"""Spend thresholds: a warning level and a hard level per session or per project.

``astern`` already reads token use per session, but a runaway session used to be
noticed only in a later report. :func:`check` compares the running totals of live and
recent sessions, and of each project over a window, to thresholds from the settings,
and writes **one event per crossing**. An event is not repeated until the level clears:
``none → warn`` emits ``warn``, ``warn → hard`` emits ``hard``, ``none → hard`` emits
``hard`` once; falling back below a level clears it silently, so a later crossing emits
again.

Delivery is another tool's job. Events are JSON files under ``<store>/events/spend/``
that any notifier can read, and :func:`check` takes a ``notify=`` callback called once
per new event. ``astern refresh`` runs the check after sync and index when thresholds
are configured.

Settings (the ``spend`` section of ``$ASTERN_SETTINGS``, else
``$XDG_CONFIG_HOME/astern/settings.json``, else ``~/.config/astern/settings.json``; or
pass the mapping as ``settings=``)::

    {"spend": {
      "window_hours": 24,                 # recent sessions, and the project window
      "session": {"warn": {"tokens": 2e7}, "hard": {"tokens": 6e7}},
      "project": {"warn": {"cost_usd": 50}},
      "projects": {"astern": {"session": {"hard": {"tokens": 1e8}}},   # merged per level;
                   "scratch": {"session": {"warn": null}, "project": null}},  # null = off
      "prices": {"claude-opus-*": {"input_tokens": 15, "output_tokens": 75,
                                   "cache_creation_input_tokens": 18.75,
                                   "cache_read_input_tokens": 1.5}},   # USD per million
      "token_keys": ["input_tokens", "output_tokens",
                     "cache_creation_input_tokens", "cache_read_input_tokens"]
    }}

A level is crossed when any of its metrics (``tokens``, ``cost_usd``) reaches its
limit. A session's total is the whole session, its subagents and workflows included;
a project's is every turn of the project whose timestamp falls in the window. Cost is
an estimate from ``prices`` (USD per million tokens of each usage kind it names, matched
to the model by ``fnmatch``); a model with no price adds nothing and is named in the
event's ``unpriced_models``. A session's figures also carry Claude Code's own
``reported_cost_usd`` when its transcript has one. A project with no turn left in the
window clears its level.

>>> from astern.store import MemoryStore
>>> s = MemoryStore()
>>> s.sessions['a'] = {'project': 'p', 'ended_at': '2026-09-01T10:00:00Z'}
>>> s.turns['a'] = [{'timestamp': '2026-09-01T10:00:00Z', 'models': ['m'],
...                  'usage': {'input_tokens': 900, 'output_tokens': 200}}]
>>> cfg = {'session': {'warn': {'tokens': 1000}}}
>>> out = check(store=s, settings=cfg, now='2026-09-01T12:00:00Z')
>>> [(e['scope'], e['id'], e['level'], e['figures']['tokens']) for e in out['events']]
[('session', 'a', 'warn', 1100)]
>>> check(store=s, settings=cfg, now='2026-09-01T12:00:00Z')['events']  # not repeated
[]
"""

from __future__ import annotations

import copy
import json
import math
import os
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from astern.items import TOKEN_KEYS, turn_model
from astern.store import MemoryStore, Store, mk_store

SECTION = "spend"
LEVELS = ("warn", "hard")  # in rising order
METRICS = ("tokens", "cost_usd")
SCOPES = ("session", "project")
DFLT_WINDOW_HOURS = 24.0
#: How long ``refresh`` keeps the subagent transcripts of a session gone quiet (or the window,
#: if longer): a session resumed later still counts what its earlier subagents spent.
NESTED_KEEP_DAYS = 30.0
PRICE_UNIT = 1_000_000  # prices are USD per this many tokens
EVENT_KIND = "spend_threshold"
_SETTING_KEYS = {"window_hours", "token_keys", "prices", "projects", *SCOPES}

Notify = Callable[[dict[str, Any]], Any]


# --- settings -----------------------------------------------------------------


def settings_path() -> Path:
    """``$ASTERN_SETTINGS`` → ``$XDG_CONFIG_HOME/astern/settings.json`` → ``~/.config/...``."""
    env = os.environ.get("ASTERN_SETTINGS")
    if env:
        return Path(env).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base).expanduser() / "astern" / "settings.json"


def load_settings(settings: Mapping[str, Any] | str | Path | None = None) -> dict:
    """The validated ``spend`` section; ``{}`` when nothing is configured.

    ``settings`` is the section itself, a whole settings mapping holding a ``spend``
    key, a path to a JSON file, or ``None`` for :func:`settings_path` (absent → ``{}``).
    A file holds the whole app's settings, so one without a ``spend`` key reads as
    ``{}``; a mapping without one is read as the section itself, so a key it does not
    know is an error (a typo must not pass for "no thresholds").

    >>> load_settings({'spend': {'session': {'warn': {'tokens': 5}}}})['session']
    {'warn': {'tokens': 5}}
    >>> load_settings({'session': {'warn': {'tokn': 5}}})
    Traceback (most recent call last):
    ...
    ValueError: spend.session.warn: unknown metric 'tokn' (known: tokens, cost_usd)
    """
    return _read_settings(settings)[0]


def _read_settings(
    settings: Mapping[str, Any] | str | Path | None,
) -> tuple[dict, bool]:
    """``(section, given)``: the validated section, and whether the settings speak for
    the thresholds at all. A missing default file, or a default file with no ``spend``
    key (it may hold only other apps' settings), does not, so a check must not take it
    for "every threshold removed". A file named on purpose (``settings=`` or
    ``$ASTERN_SETTINGS``) does, and so does ``"spend": null`` or ``{}``: the way to
    switch thresholds off and clear their levels."""
    if settings is None or isinstance(settings, (str, Path)):
        p = Path(settings).expanduser() if settings is not None else settings_path()
        if not p.exists():
            if settings is not None:
                raise FileNotFoundError(f"astern settings file not found: {p}")
            return {}, False
        try:
            whole = json.loads(p.read_text())
        except ValueError as e:
            raise ValueError(f"astern settings file {p} is not valid JSON: {e}") from e
        if not isinstance(whole, Mapping):
            raise ValueError(f"astern settings file {p}: expected a JSON object")
        # a file holds the whole app's settings: only its ``spend`` section is ours
        named = settings is not None or bool(os.environ.get("ASTERN_SETTINGS"))
        if SECTION not in whole:
            return {}, named
        section = whole[SECTION]
    elif isinstance(settings, Mapping):
        section = settings.get(SECTION, settings)
    else:
        raise ValueError(
            f"spend settings must be a mapping, got {type(settings).__name__}"
        )
    if section is None:  # "spend": null switches the thresholds off
        return {}, True
    if not isinstance(section, Mapping):  # "spend": [] or 0 is not "no thresholds"
        raise ValueError(  # noqa: TRY004  one ValueError family for settings
            f"spend settings must be a mapping, got {type(section).__name__}"
        )
    _validate(section)
    return dict(section), True


def _validate(section: Mapping[str, Any]) -> None:
    unknown = set(section) - _SETTING_KEYS
    if unknown:
        hint = (  # nothing here is a spend key: likely a whole app's settings mapping
            f"; a whole settings mapping holds its thresholds under {SECTION!r}"
            if not set(section) & _SETTING_KEYS
            else ""
        )
        raise ValueError(
            f"spend: unknown key(s) {sorted(unknown)} (known: {sorted(_SETTING_KEYS)})"
            + hint
        )
    for key, kind in (
        ("projects", Mapping),
        ("prices", Mapping),
        ("token_keys", (list, tuple)),
    ):
        if section.get(key) is not None and not isinstance(section[key], kind):
            raise ValueError(
                f"spend.{key}: expected a {'mapping' if kind is Mapping else 'list'}"
            )
    for scope in SCOPES:
        where = f"spend.{scope}"
        _validate_levels(section.get(scope) or {}, where=where)
        _check_order(section.get(scope) or {}, where=where)
    for name, over in (section.get("projects") or {}).items():
        if not isinstance(over, Mapping) or set(over) - set(SCOPES):
            raise ValueError(
                f"spend.projects.{name}: expected a mapping of {SCOPES} to levels"
            )
        for scope in SCOPES:
            where = f"spend.projects.{name}.{scope}"
            if over.get(scope) is not None:
                _validate_levels(over[scope], where=where, allow_off=True)
            _check_order(_levels_for(section, scope, name), where=where + " (merged)")
    for pattern, price in (section.get("prices") or {}).items():
        if not isinstance(price, Mapping):
            msg = f"spend.prices.{pattern}: expected a mapping of token kind to USD"
            raise ValueError(msg)  # noqa: TRY004  one ValueError family for settings
        for k, v in price.items():
            if k not in TOKEN_KEYS:
                raise ValueError(
                    f"spend.prices.{pattern}: unknown token kind {k!r} (known: {', '.join(TOKEN_KEYS)})"
                )
            _number(v, where=f"spend.prices.{pattern}.{k}", allow_zero=True)
    w = section.get("window_hours", DFLT_WINDOW_HOURS)
    _number(w, where="spend.window_hours")
    try:
        datetime.now(timezone.utc) - timedelta(hours=w)
    except (OverflowError, ValueError):
        raise ValueError(f"spend.window_hours: {w!r} is too large") from None
    keys = section.get("token_keys")
    if keys is not None and (
        isinstance(keys, str)
        or not keys
        or not all(isinstance(k, str) and k.strip() for k in keys)
    ):
        raise ValueError(
            "spend.token_keys: expected a non-empty list of usage field names"
        )


def _validate_levels(
    levels: Mapping[str, Any], *, where: str, allow_off: bool = False
) -> None:
    if not isinstance(levels, Mapping):
        raise ValueError(f"{where}: expected a mapping of {LEVELS} to limits")  # noqa: TRY004  one ValueError family for settings
    bad = set(levels) - set(LEVELS)
    if bad:
        raise ValueError(
            f"{where}: unknown level(s) {sorted(bad)} (known: {', '.join(LEVELS)})"
        )
    for level, limits in levels.items():
        if limits is None and allow_off:
            continue  # a project override switching this level off
        if not isinstance(limits, Mapping) or not limits:
            raise ValueError(
                f"{where}.{level}: expected a mapping like {{'tokens': 1e7}}"
            )
        for metric, v in limits.items():
            if metric not in METRICS:
                raise ValueError(
                    f"{where}.{level}: unknown metric {metric!r} (known: {', '.join(METRICS)})"
                )
            _number(v, where=f"{where}.{level}.{metric}")


def _check_order(levels: Mapping[str, Any], *, where: str) -> None:
    warn, hard = levels.get("warn") or {}, levels.get("hard") or {}
    for metric in set(warn) & set(hard):
        if float(hard[metric]) < float(warn[metric]):
            raise ValueError(
                f"{where}: hard {metric} ({hard[metric]}) is below warn ({warn[metric]})"
            )


def _number(v: Any, *, where: str, allow_zero: bool = False) -> None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{where}: expected a number, got {v!r}")
    if v < 0 or (v == 0 and not allow_zero):
        raise ValueError(
            f"{where}: expected a {'non-negative' if allow_zero else 'positive'} number, got {v!r}"
        )


def configured(section: Mapping[str, Any]) -> bool:
    """Whether any threshold is set (prices alone do not make a check worth running)."""
    if any(section.get(s) for s in SCOPES):
        return True
    overrides = (section.get("projects") or {}).values()
    return any(
        any(v is not None for v in (o.get(s) or {}).values())
        for o in overrides
        for s in SCOPES
    )


def _levels_for(section: Mapping[str, Any], scope: str, project: str) -> dict[str, Any]:
    """The scope's levels for ``project``: the global ones, merged per level with the
    project's override. ``null`` switches a level off (``{"warn": null}``), or the whole
    scope (``"session": null``).

    >>> cfg = {'session': {'warn': {'tokens': 1}, 'hard': {'tokens': 9}},
    ...        'projects': {'a': {'session': {'hard': {'tokens': 99}}}, 'b': {'session': None}}}
    >>> _levels_for(cfg, 'session', 'a'), _levels_for(cfg, 'session', 'b')
    ({'warn': {'tokens': 1}, 'hard': {'tokens': 99}}, {})
    """
    levels = dict(section.get(scope) or {})
    over = (section.get("projects") or {}).get(project) or {}
    if scope in over:
        if over[scope] is None:
            return {}
        for level, limits in over[scope].items():
            if limits is None:
                levels.pop(level, None)
            else:
                levels[level] = limits
    return levels


# --- totals -------------------------------------------------------------------


def _when(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _price(model: str, prices: Mapping[str, Mapping[str, float]]) -> Mapping | None:
    if model in prices:
        return prices[model]
    for pattern, p in prices.items():
        if fnmatchcase(model, pattern):
            return p
    return None


class _Tally:
    """Running tokens and estimated cost of a set of turns."""

    def __init__(self, token_keys: Iterable[str], prices: Mapping[str, Any]):
        self.keys, self.prices = tuple(token_keys), prices
        self.tokens = 0
        self.cost = 0.0
        self.by_model: dict[str, int] = defaultdict(int)
        self.unpriced: set[str] = set()
        self.project = ""

    def add(self, turn: Mapping[str, Any]) -> None:
        usage = turn.get("usage")
        usage = usage if isinstance(usage, Mapping) else {}
        models = turn.get("models")
        model = (
            str(turn_model(turn))
            if isinstance(models, (list, tuple, type(None)))
            else "unknown"
        )
        n = sum(_count(usage.get(k)) for k in self.keys)
        if n:
            self.tokens += n
            self.by_model[model] += n
        price = _price(model, self.prices)
        if price is None:
            if n:
                self.unpriced.add(model)
            return
        # cost prices every kind the price names, whatever ``token_keys`` counts
        self.cost += sum(_count(usage.get(k)) * float(v) for k, v in price.items())

    def figures(self) -> dict[str, Any]:
        return {
            "tokens": self.tokens,
            "cost_usd": round(self.cost / PRICE_UNIT, 4),
            "tokens_by_model": dict(sorted(self.by_model.items())),
            "unpriced_models": sorted(self.unpriced),
        }


#: A stored token count above this is damage, not use, and counts as 0 (a far larger one
#: would not even convert to a float for the cost).
MAX_TOKEN_COUNT = 10**15
#: What a store read raises for an entry it cannot give back: dol reports a file it cannot
#: decode, a directory or an unreadable file as a ``KeyError``, bad JSON as a ``ValueError``.
_UNREADABLE = (ValueError, KeyError, OSError)


def _count(v: Any) -> int:
    """A token count as stored, or 0 for one that is not a plausible number (damage)."""
    if isinstance(v, bool):
        return 0
    try:
        n = int(v or 0)
    except (TypeError, ValueError, OverflowError):
        return 0
    return n if 0 <= n <= MAX_TOKEN_COUNT else 0


def _not_files(store: Store, kind: str, prefix: str = "") -> list[str]:
    """``<kind>/<key>`` of each entry of an on-disk store that is not a regular file (a
    directory named ``<id>.json``): the store does not list it, so it would be skipped
    without a word. A store of dicts has none."""
    root = getattr(store, "root", None)
    if type(store)._open is not Store._open or root is None:
        return []
    base = Path(root) / kind
    if not base.is_dir():
        return []
    return sorted(
        f"{kind}/{f.relative_to(base).as_posix()[: -len('.json')]}"
        for f in (base / prefix).rglob("*.json")
        if not f.is_file()
    )


def _turns_of(store: Store, sid: str, unreadable: list[str] | None) -> list[Mapping]:
    """The session's turns that are objects; a damaged list or entry is noted in
    ``unreadable`` (``turns/<id>``) and left out, so one bad file cannot stop the check."""
    try:
        turns = (store.turns[sid] or ()) if sid in store.turns else ()
    except _UNREADABLE:  # not valid JSON, not decodable, not a file
        turns = None
    if not isinstance(turns, (list, tuple)):
        if unreadable is not None:
            unreadable.append(f"turns/{sid}")
        return []
    good = [t for t in turns if isinstance(t, Mapping)]
    if len(good) != len(turns) and unreadable is not None:
        unreadable.append(f"turns/{sid}")
    return good


def _nested_store(store: Store) -> Store:
    """Where ``refresh`` keeps the nested transcripts it syncs for :func:`check`:
    ``<root>/nested/``, apart from the sessions every other verb reads. For a store that is
    not on disk, one in memory."""
    if type(store)._open is not Store._open:
        return MemoryStore()
    return Store(root=Path(store.root) / "nested")


class _Both(Mapping):
    """Two mappings read as one: ``merge`` makes one value of what each holds under a key."""

    def __init__(self, *maps: Mapping[str, Any], merge: Callable[[list], Any]):
        self.maps, self.merge = maps, merge

    def __getitem__(self, key):
        found, error = [], KeyError(key)
        for m in self.maps:
            if key in m:
                try:
                    found.append(m[key])
                except _UNREADABLE as e:  # the other's copy will do
                    error = e
        if not found:
            raise error
        return found[0] if len(found) == 1 else self.merge(found)

    def __contains__(self, key):
        return any(key in m for m in self.maps)

    def __iter__(self):
        return iter(dict.fromkeys(k for m in self.maps for k in m))

    def __len__(self):
        return sum(1 for _ in self)


def _with_nested(store: Store) -> Store:
    """``store`` as :func:`check` reads it: its sessions and turns, and those of its
    :func:`_nested_store`. A transcript in both gives the later record and the fuller
    list of turns. What the check writes goes to ``store``."""
    if type(store)._open is not Store._open:
        return store
    nested, both = _nested_store(store), copy.copy(store)
    if not nested.root.is_dir():
        return store
    both.sessions = _Both(store.sessions, nested.sessions, merge=_later)
    both.turns = _Both(store.turns, nested.turns, merge=_fullest)
    return both


def _later(records: list) -> Any:
    """The session record with the latest activity (one that is not a record is ignored)."""
    good = [r for r in records if isinstance(r, Mapping)] or records[:1]
    if not isinstance(good[0], Mapping):
        return good[0]
    return max(good, key=lambda r: str(r.get("ended_at") or ""))


def _fullest(lists: list) -> Any:
    """Of several copies of a transcript's turns, the one read last: a transcript only
    grows, by turns or within its last one."""

    def size(turns) -> tuple[int, int]:
        usages = [t.get("usage") for t in turns if isinstance(t, Mapping)]
        used = (_count(n) for u in usages if isinstance(u, Mapping) for n in u.values())
        return len(turns), sum(used)

    good = [turns for turns in lists if isinstance(turns, (list, tuple))]
    return max(good, key=size) if good else lists[0]


def _drop_unreadable(store: Store) -> None:
    """Take the entries that cannot be read out of a :func:`_nested_store`, so the next
    sync reads their transcripts again."""
    bad = set()
    for kind, shape in (
        (store.sessions, Mapping),
        (store.turns, (list, tuple)),
        (store.ledger, Mapping),
    ):
        for sid in list(kind):
            try:
                if not isinstance(kind[sid], shape):
                    bad.add(sid)
            except _UNREADABLE:
                bad.add(sid)
    _forget(store, bad)


def _forget(nested: Store, sids: Iterable[str]) -> None:
    """Take transcripts out of a :func:`_nested_store`."""
    for sid in sids:
        for kind in (nested.sessions, nested.turns, nested.ledger):
            with suppress(*_UNREADABLE):
                del kind[sid]


def _drop_quiet(
    store: Store, *, before: datetime, unread: Iterable[str] = ()
) -> list[str]:
    """Take out of the :func:`_nested_store` of ``store`` the transcripts of each session
    that neither it nor any of its subagents was active in since ``before``, and return
    their ids. They are copies: the transcripts stay, and so does ``store`` itself. A session
    is not known to be quiet, so its transcripts stay, when a record of it cannot be read or
    has no date, when it is its own ancestor, or when ``unread`` names one of its transcripts
    (the last sync could not read it: what is stored of it is old). A subagent's record that
    cannot be read does not say whose it is; ``refresh`` takes those out before it syncs."""
    if (both := _with_nested(store)) is store:
        return []
    unreadable: list[str] = []
    metas, roots, active = _families(both, before, unreadable)
    unsure = {*unread, *(u.partition("/")[2] for u in unreadable)}
    unsure |= {s for s, m in metas.items() if _last_active(both, s, m) is None}
    circular = {r for r in roots.values() if (metas.get(r) or {}).get("parent_id")}
    keep = active | circular | {roots.get(s, s) for s in unsure}
    nested = _nested_store(store)
    quiet = [s for s in nested.sessions if s in roots and roots[s] not in keep]
    _forget(nested, quiet)
    return quiet


def _root(sid: str, parents: Mapping[str, str | None]) -> str:
    """The top of ``sid``'s parent chain; a parent not (yet) in the store is still the
    root, so a subagent synced before its session is never checked as a session."""
    seen = {sid}
    while parents.get(sid) and parents[sid] not in seen:
        sid = parents[sid]
        seen.add(sid)
    return sid


def _last_active(
    store: Store, sid: str, meta: Mapping[str, Any], unreadable: list[str] | None = None
) -> datetime | None:
    when = _when(meta.get("ended_at")) or _when(meta.get("started_at"))
    if when is not None:
        return when
    stamps = [_when(t.get("timestamp")) for t in _turns_of(store, sid, unreadable)]
    return max((w for w in stamps if w is not None), default=None)


def _families(
    store: Store, since: datetime, unreadable: list[str] | None = None
) -> tuple[dict[str, Mapping[str, Any]], dict[str, str], set[str]]:
    """The session records that can be read, the top of each one's parent chain, and the
    tops of the families with a member active since ``since``. What cannot be read is noted
    in ``unreadable``."""
    metas = {}
    for sid in store.sessions:
        try:
            m = store.sessions[sid]
        except _UNREADABLE:  # not valid JSON, not decodable, not a file
            m = None
        if isinstance(m, Mapping):
            metas[sid] = m
        elif unreadable is not None:
            unreadable.append(f"sessions/{sid}")
    parents = {}
    for sid, m in metas.items():
        parent = m.get("parent_id")
        if parent is not None and not isinstance(parent, str):
            if unreadable is not None:
                unreadable.append(f"sessions/{sid}")
            parent = None
        parents[sid] = parent
    roots = {sid: _root(sid, parents) for sid in metas}
    recent = set()
    for sid, m in metas.items():
        when = _last_active(store, sid, m, unreadable)
        if when is not None and when >= since:
            recent.add(roots[sid])
    return metas, roots, recent


def _uncounted(turn: Mapping[str, Any], seen: dict[str, Any]) -> Mapping[str, Any]:
    """``turn`` with only the usage that its copies in other transcripts (``seen``, brought
    up to date) did not give yet. What all copies hold is the turn itself and counts once;
    what one holds beyond that is a fork's own work, which can sit in its copy of the turn
    it left from: over ``k`` copies, their sum less ``k - 1`` times the smallest.

    >>> seen = {}
    >>> [_uncounted({"usage": {"input_tokens": n}}, seen)["usage"] for n in (100, 130, 90)]
    [{'input_tokens': 100}, {'input_tokens': 30}, {'input_tokens': 10}]
    """
    usage = turn.get("usage")
    if not isinstance(usage, Mapping):
        return turn
    copies, least = seen.get("copies", 0), seen.setdefault("least", {})
    more = {}
    for k in dict.fromkeys([*usage, *least]):
        n = _count(usage.get(k))
        m = least.get(k, 0)
        more[k] = n - m if n >= m else (copies - 1) * (m - n)
        least[k] = min(m, n) if copies else n
    seen["copies"] = copies + 1
    return {**turn, "usage": more}


def totals(
    store: Store,
    *,
    since: datetime,
    until: datetime | None = None,
    token_keys: Iterable[str] = TOKEN_KEYS,
    prices: Mapping[str, Any] | None = None,
    unreadable: list[str] | None = None,
) -> dict[str, dict[str, dict[str, Any]]]:
    """Running figures of recent sessions and of each project's window.

    ``session``: each top-level session that it or any of its subagents was active in
    since ``since``, with its *whole* total (subagents included, as far back as the store
    holds them: ``refresh`` keeps those of a session quiet for :data:`NESTED_KEEP_DAYS` no
    longer). A turn several
    transcripts of it hold, as a fork repeats its parent's, counts once, with
    the work each adds to it (:func:`_uncounted`). ``project``: per
    project, every turn timestamped at or after ``since`` and, given ``until`` (a
    back-dated check), not after it. A session whose stored meta is not a readable
    mapping is left out, a parent id that is not a string is read as none, and a damaged
    turn list or turn is left out: each noted in ``unreadable``.
    """
    prices = prices or {}
    metas, roots, recent = _families(store, since, unreadable)
    sessions: dict[str, _Tally] = {}
    projects: dict[str, _Tally] = {}
    counted: dict[str, dict[str, dict]] = defaultdict(dict)  # root -> turn -> its usage
    for sid, root in roots.items():
        if root not in recent:
            continue
        project = (
            (metas.get(root) or {}).get("project") or metas[sid].get("project") or ""
        )
        project = project if isinstance(project, str) else str(project)
        tally = sessions.setdefault(root, _Tally(token_keys, prices))
        tally.project = tally.project or project
        ptally = projects.setdefault(project, _Tally(token_keys, prices))
        for turn in _turns_of(store, sid, unreadable):
            if isinstance(uuid := turn.get("uuid"), str) and uuid:
                turn = _uncounted(turn, counted[root].setdefault(uuid, {}))
            tally.add(turn)
            when = _when(turn.get("timestamp"))
            if when is not None and when >= since and (until is None or when <= until):
                ptally.add(turn)

    def session_figures(sid: str, t: _Tally) -> dict[str, Any]:
        meta = metas.get(sid) or {}
        cs = meta.get("cost_state")
        reported = cs.get("totalCostUSD") if isinstance(cs, Mapping) else None
        return {
            **t.figures(),
            "project": t.project,
            "started_at": meta.get("started_at") or "",
            "ended_at": meta.get("ended_at") or "",
            # Claude Code's own figure for the top-level session, when it wrote one
            "reported_cost_usd": reported if isinstance(reported, (int, float)) else None,
            "counted": "whole session, subagents included",
        }

    return {
        "session": {sid: session_figures(sid, t) for sid, t in sessions.items()},
        "project": {
            p: {**t.figures(), "project": p, "counted": "turns in the window"}
            for p, t in projects.items()
        },
    }


# --- crossings ----------------------------------------------------------------


def level_of(
    figures: Mapping[str, Any], levels: Mapping[str, Any]
) -> tuple[str | None, dict]:
    """The highest level whose limits ``figures`` reach, and the metric that reached it.

    >>> level_of({'tokens': 50, 'cost_usd': 2.0}, {'warn': {'tokens': 40}, 'hard': {'cost_usd': 3}})
    ('warn', {'metric': 'tokens', 'value': 50, 'limit': 40})
    >>> level_of({'tokens': 5}, {'warn': {'tokens': 40}})
    (None, {})
    """
    for level in reversed(LEVELS):
        for metric, limit in (levels.get(level) or {}).items():
            value = figures.get(metric) or 0
            if value >= limit:
                return level, {"metric": metric, "value": value, "limit": limit}
    return None, {}


def _rank(level: str | None) -> int:
    return LEVELS.index(level) + 1 if level in LEVELS else 0


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _key(ident: str) -> str:
    """A store-safe, reversible form of a session id or project name."""
    return quote(ident, safe="") if ident else "%00"  # quote never yields %00 for a name


def _event_key(at: datetime, scope: str, ident: str, level: str) -> str:
    stamp = at.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{SECTION}/{stamp}-{scope}-{_key(ident)}-{level}"


#: How many keys an event tries when its own is blocked (a directory in its place),
#: before it is named unreadable instead.
EVENT_WRITE_TRIES = 3
#: The most suffixes an event looks through for a free key (crossings in one second).
EVENT_MAX_SUFFIX = 1000


def _write_event(store: Store, event: dict[str, Any], at: datetime) -> str | None:
    """Write ``event`` under its key, or the next free suffix (``-2``, ``-3``: two crossings
    in one second keep both, and a key a directory blocks is passed over). ``None`` when
    :data:`EVENT_WRITE_TRIES` keys were blocked or :data:`EVENT_MAX_SUFFIX` were tried;
    else the key. Any other write error (a full disk, a permission) is raised: the event
    must not be lost without a word."""
    base = _event_key(at, event["scope"], event["id"], event["level"])
    blocked = 0
    for n in range(1, EVENT_MAX_SUFFIX + 1):
        key = base if n == 1 else f"{base}-{n}"
        if key in store.events:
            continue
        try:
            store.events[key] = event
        except _UNREADABLE:
            if not _is_dir_on_disk(store, "events", key):
                raise
            blocked += 1
            if blocked >= EVENT_WRITE_TRIES:
                return None
            continue
        return key
    return None


def _is_dir_on_disk(store: Store, kind: str, key: str) -> bool:
    """Whether a directory sits where the on-disk store keeps ``<kind>/<key>`` (as
    :func:`_not_files` names them); never for a store of dicts."""
    root = getattr(store, "root", None)
    if type(store)._open is not Store._open or root is None:
        return False
    return (Path(root) / kind / f"{key}.json").is_dir()


def _raw(store: Store, key: str) -> tuple[Any, bool]:
    """``(entry, readable)``: the stored level entry, and whether it is an object (or
    absent). One that is not valid JSON (an interrupted write) or that the store cannot
    decode is unreadable too."""
    try:
        # not ``.get``: dol's own ``get`` reads an undecodable file as absent
        state = store.levels[key] if key in store.levels else None  # noqa: SIM401
    except _UNREADABLE:
        return None, False
    return state, state is None or isinstance(state, Mapping)


def _state(store: Store, key: str, unreadable: list[str] | None = None) -> dict[str, Any]:
    """The stored level state at ``key``; ``{}`` (and ``key`` noted in ``unreadable``)
    for an entry that is not an object or not valid JSON, which a later write replaces."""
    state, ok = _raw(store, key)
    if ok:
        return dict(state or {})
    if unreadable is not None:
        unreadable.append(f"levels/{key}")
    return {}


def _gone_projects(
    store: Store, present: Iterable[str], unreadable: list[str] | None = None
) -> dict[str, dict[str, Any]]:
    """Projects at a level that have no turn in the window now: their figures are zero,
    so they clear (a quiet project must not stay at ``warn`` and swallow its next
    crossing). Sessions are not revisited: one that went quiet has not shrunk."""
    prefix = f"{SECTION}/project/"
    present = set(present)
    out = {}
    for k in list(store.levels):
        if not k.startswith(prefix):
            continue
        state = _state(store, k, unreadable)
        ident = state.get("id", unquote(k[len(prefix) :]))
        corrupt = not _raw(store, k)[1]
        if (state.get("level") or corrupt) and ident not in present:
            out[ident] = {"tokens": 0, "cost_usd": 0.0, "project": ident}
    return out


def _clear_all(store: Store) -> None:
    for k in list(store.levels):
        if k.startswith(SECTION + "/"):
            state = _state(store, k)
            if state.get("level") or not _raw(store, k)[1]:
                try:
                    store.levels[k] = {**state, "level": None}
                except _UNREADABLE:  # a directory in its place: named by the next check
                    pass


def check(
    *,
    store: str | Store | None = None,
    settings: Mapping[str, Any] | str | Path | None = None,
    notify: Notify | None = None,
    now: str | datetime | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Compare recent running totals to the thresholds; write one event per crossing.

    Returns ``configured`` (``False`` when no threshold is set: stored levels are then
    cleared only when the settings hold a ``spend`` section, so a run that cannot see
    the settings, such as a scheduled one without ``$ASTERN_SETTINGS``, leaves them), the
    ``window``, every session and project currently at a level (``at_level``), and the
    ``events`` written by this call. ``notify(event)`` is called once per new event,
    as soon as it and its level are written; its failure is reported in ``notify_errors`` and does not undo
    the event. ``unreadable`` lists stored entries that are not objects: a session's
    is left out, a level entry is read as no level and rewritten; an event no key can be
    written under (a directory in its place) is named ``events/<key>``, still returned and
    notified. ``dry_run`` computes everything and writes nothing (so it cannot tell an event
    that would be blocked).
    """
    section, given = _read_settings(settings)
    store = _with_nested(mk_store(store))
    if not configured(section):
        if given and not dry_run:
            _clear_all(store)  # thresholds removed: a level they set no longer holds
        out = {"configured": False, "events": [], "at_level": []}
        named = os.environ.get("ASTERN_SETTINGS")
        if settings is None and named and not settings_path().exists():
            # said, not raised: a scheduled run must still read the status
            out["settings_missing"] = str(settings_path())
        return out
    at = _when(now) if isinstance(now, str) else (now or datetime.now(timezone.utc))
    if at is None:
        raise ValueError(f"now: not an ISO time: {now!r}")
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    hours = float(section.get("window_hours", DFLT_WINDOW_HOURS))
    since = at - timedelta(hours=hours)
    window = {"since": _iso(since), "until": _iso(at), "hours": hours}
    blocked = set(_not_files(store, "levels", SECTION))  # a level cannot be written
    unreadable: list[str] = [
        *_not_files(store, "sessions"),
        *_not_files(store, "turns"),
        *_not_files(store, "events", SECTION),  # an event key a directory blocks
        *sorted(blocked),
    ]
    figures = totals(
        store,
        since=since,
        until=at,
        token_keys=section.get("token_keys") or TOKEN_KEYS,
        prices=section.get("prices") or {},
        unreadable=unreadable,
    )
    figures["project"].update(_gone_projects(store, figures["project"], unreadable))
    events, at_level, errors = [], [], []

    def tell(e: dict[str, Any]) -> None:
        try:
            notify(e)
        except Exception as exc:  # noqa: BLE001  delivery is another tool's: keep the event
            errors.append(
                {"event": f"{e['scope']}/{e['id']}/{e['level']}", "error": repr(exc)}
            )

    for scope in SCOPES:
        for ident, fig in figures[scope].items():
            levels = _levels_for(section, scope, fig.get("project") or "")
            level, why = level_of(fig, levels) if levels else (None, {})
            state_key = f"{SECTION}/{scope}/{_key(ident)}"
            if level:  # listed even when its level entry is blocked (#121)
                at_level.append({"scope": scope, "id": ident, "level": level, **why})
            if f"levels/{state_key}" in blocked:
                continue  # no level can be kept here: an event would repeat every run
            readable = _raw(store, state_key)[1]
            prior = _state(store, state_key, unreadable).get("level")
            if _rank(level) == _rank(prior) and readable:
                continue  # an unreadable entry falls through and is rewritten
            event = None
            if _rank(level) > _rank(prior):
                event = {
                    "kind": EVENT_KIND,
                    "scope": scope,
                    "id": ident,
                    "project": fig.get("project") or "",
                    "level": level,
                    "previous_level": prior,
                    **why,
                    "limits": levels,
                    "figures": {k: v for k, v in fig.items() if k != "project"},
                    # a session's figures are its whole total: the window only chose it
                    ("window" if scope == "project" else "recent_within"): window,
                    "at": _iso(at),
                }
                events.append(event)
                if not dry_run and _write_event(store, event, at) is None:
                    # still notified, and its level kept: named, not raised (#121)
                    key = _event_key(at, scope, ident, level)
                    unreadable.append(f"events/{key}")
            if not dry_run:
                store.levels[state_key] = {"id": ident, "level": level, "since": _iso(at)}
                # told as soon as it and its level are kept: a later write that raises
                # cannot leave it stored and never told (#123)
                if event is not None and notify is not None:
                    tell(event)
    return {
        "configured": True,
        "window": window,
        "n_sessions": len(figures["session"]),
        "n_projects": len(figures["project"]),
        "at_level": at_level,
        "events": events,
        "notify_errors": errors,
        "unreadable": sorted(set(unreadable)),
        "dry_run": dry_run,
    }


def events(
    *, store: str | Store | None = None, since: str | None = None, limit: int = 50
) -> list[dict[str, Any]]:
    """Spend events written so far, newest first (``since``: an ISO time to keep after)."""
    store = mk_store(store)
    keys = sorted((k for k in store.events if k.startswith(SECTION + "/")), reverse=True)
    out = []
    cut = _when(since) if since else None
    if since and cut is None:
        raise ValueError(f"since: not an ISO time: {since!r}")
    for k in keys:
        e = store.events[k]
        if cut is not None and (_when(e.get("at")) or cut) < cut:
            break
        out.append(e)
        if len(out) >= int(limit):
            break
    return out
