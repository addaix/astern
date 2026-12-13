"""Idempotency: what has already been analyzed, so no token is spent twice.

One ledger entry per session. It records the source file's fingerprint (size and
mtime) and, per lens, the lens version and the last turn index the lens has seen.
:func:`plan` turns that into one of three actions:

- ``skip``        — this lens version already covered every turn that exists; or, for
                    an ``L`` (judged) lens, the store holds an older copy of the session
                    (fewer turns, same split, same first turn; a shorter copy is trusted
                    to be a prefix without checking) or there are no turns: an ``L`` lens
                    never pays a judge for nothing.
- ``incremental`` — the session grew (it was resumed); analyze only the new turns,
                    from ``from_index``. Only lenses that declare ``incremental=True``
                    get this; the rest fall back to ``full``.
- ``full``        — never analyzed, analyzed by an older lens version, or the turns the
                    lens saw are no longer the first ones (a re-split, caught by a digest
                    of their uuids).

A heuristic (``H``) lens costs nothing, so it re-runs (``full``) whenever its findings
could point past the stored turns: on any shrink, to no turns included, and on a version
change even with no turns, or when never run on the session. The ledger earns its keep on the LLM lenses, where a resumed
session must not pay again for the turns it already paid for.

>>> e = {}
>>> plan(e, lens='problems', version=1, n_turns=10, incremental=True).action
'full'
>>> mark(e, lens='problems', version=1, through_index=10, through_uuid='u10')
>>> plan(e, lens='problems', version=1, n_turns=10, incremental=True).action
'skip'
>>> p = plan(e, lens='problems', version=1, n_turns=14, incremental=True); p.action, p.from_index
('incremental', 10)
>>> plan(e, lens='problems', version=2, n_turns=14, incremental=True).action
'full'
>>> plan(e, lens='problems', version=1, n_turns=14, incremental=False).action
'full'
>>> grown = [{'uuid': f'u{i + 1}'} for i in range(14)]  # u10 is still turn 10: just grew
>>> plan(e, lens='problems', version=1, n_turns=14, incremental=True, turns=grown).action
'incremental'
>>> shifted = [{'uuid': 'new'}] + grown[:-1]  # a turn was inserted before it
>>> plan(e, lens='problems', version=1, n_turns=14, incremental=True, turns=shifted).action
'full'
"""

from __future__ import annotations

import hashlib
from collections.abc import MutableMapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True)
class Plan:
    action: str  # 'skip' | 'incremental' | 'full'
    from_index: int  # first turn index to analyze (0 for full)
    reason: str


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def turns_digest(turns: Sequence[dict[str, Any]]) -> str:
    """A short fingerprint of the turn uuids, in order: what a lens saw, cheaply comparable."""
    h = hashlib.sha1()
    for t in turns:
        h.update(str(t.get("uuid") or "").encode())
        h.update(b"\n")
    return h.hexdigest()[:16]


def _turns_changed(state: dict[str, Any], turns: Sequence[dict[str, Any]]) -> str | None:
    """Why the turns a lens saw are no longer the first ``through_index`` of ``turns``, if so.

    A re-read that split the transcript differently (:data:`astern.turns.TURNS_VERSION`) can
    insert or move turns mid-session and shift the indexes, so ``through_index`` would point
    past turns never judged. ``through_digest`` (every uuid the lens saw) catches any such
    change; an entry from before it has only ``through_uuid``, the last one. With neither
    there is nothing to compare.
    """
    through = int(state.get("through_index", 0))
    digest, uuid = state.get("through_digest") or "", state.get("through_uuid") or ""
    if digest:
        if turns_digest(turns[:through]) != digest:
            return "the turns the lens saw are no longer the first ones"
    elif uuid and turns[through - 1].get("uuid") != uuid:
        return f"turn {through} is no longer the one the lens stopped at"
    return None


def _resplit(state: dict[str, Any], entry: dict[str, Any]) -> bool:
    """Whether the stored turns were split by another :data:`~astern.turns.TURNS_VERSION`
    than the turns the lens saw (``touch_source`` records the stored one). A lens state that
    does not say is taken as the same (re-paying is the costly guess); a source that does not
    say is version 1, as :func:`source_changed` reads it."""
    seen = state.get("turns_version")
    now = (entry.get("source") or {}).get("turns_version", 1)
    return seen is not None and now is not None and seen != now


def plan(
    entry: dict[str, Any],
    *,
    lens: str,
    version: int,
    n_turns: int,
    incremental: bool,
    turns: Sequence[dict[str, Any]] | None = None,
    kind: str = "L",
) -> Plan:
    """Decide what a lens has to do for a session, given its ledger entry.

    Pass ``turns`` (the session's current turn list) to have what the lens saw checked
    against it: when the turns up to ``through_index`` are not the ones recorded, the turn
    list changed under the lens, so it starts over (``full``) instead of trusting shifted
    indexes. Fewer turns than the lens saw, with the same turn split, is an older copy of
    the transcript in the store (another home, a lagging mirror), not a change: ``skip``
    for a judged lens (``kind`` ``'L'``), so a lagging copy never pays a judge again. A
    heuristic lens (``kind`` ``'H'``) costs nothing and must not keep findings that point
    past the stored turns, so any shrink re-runs it: ``full``.
    No turns (``n_turns`` 0, or an empty ``turns``: a missing turns record) never replaces
    a judged lens's result and never pays a judge: ``skip``. A heuristic lens never run on
    the session, run at another ``version``, or run on turns that are gone, costs nothing and
    may report on the session itself: ``full`` (heuristic lenses run in ``sync``, which
    re-reads a session whose turns record is missing, so no turns there means none).
    """
    state = (entry.get("lenses") or {}).get(lens)
    if n_turns <= 0 or (turns is not None and not turns):
        if kind == "L":
            return Plan("skip", 0, "no turns to analyze")
        if not state:
            return Plan("full", 0, "never analyzed (no turns)")
        if state.get("version") != version:
            return Plan(
                "full", 0, f"lens version {state.get('version')} → {version} (no turns)"
            )
        if int(state.get("through_index", 0)) > 0:  # its findings name turns now gone
            return Plan("full", 0, "no turns left of those the lens saw: re-analyzing")
        return Plan("skip", 0, "no turns to analyze")
    if not state:
        return Plan("full", 0, "never analyzed")
    if state.get("version") != version:
        return Plan("full", 0, f"lens version {state.get('version')} → {version}")
    through = int(state.get("through_index", 0))
    if turns is not None and through > 0:
        if through > len(turns):
            if kind != "L":
                return Plan(
                    "full",
                    0,
                    f"fewer turns ({len(turns)} of {through} seen): re-analyzing",
                )
            if _resplit(state, entry):
                return Plan("full", 0, "the turn split changed: re-analyzing")
            first = state.get("first_uuid") or ""
            if first and turns[0].get("uuid") != first:
                return Plan(
                    "full",
                    0,
                    "fewer turns, and not the session the lens saw: re-analyzing",
                )
            return Plan(
                "skip",
                len(turns),
                f"an older copy of the session ({len(turns)} of {through} turns seen)",
            )
        if lost := _turns_changed(state, turns):
            return Plan("full", 0, f"{lost}: re-analyzing")
    if through >= n_turns:
        return Plan("skip", n_turns, "all turns covered")
    if incremental:
        return Plan("incremental", through, f"{n_turns - through} new turns")
    return Plan("full", 0, f"{n_turns - through} new turns, lens is not incremental")


def mark(
    entry: dict[str, Any],
    *,
    lens: str,
    version: int,
    through_index: int,
    through_uuid: str = "",
    through_digest: str = "",
    first_uuid: str = "",
    turns_version: int | None = None,
    usage: dict[str, Any] | None = None,
) -> None:
    """Record that ``lens`` (at ``version``) has now seen turns ``[0, through_index)``.

    ``through_uuid`` is the last of them, ``first_uuid`` the first and ``through_digest``
    (:func:`turns_digest`) all of them; with ``turns_version``, the split of the stored turns
    the lens saw (the entry's ``source``), they let :func:`plan` tell a re-split from growth
    or from an older copy.

    ``usage`` accumulates across incremental runs so the entry always says what the
    session has cost this lens in total.
    """
    lenses = entry.setdefault("lenses", {})
    prev = lenses.get(lens) or {}
    total = dict(prev.get("usage") or {}) if prev.get("version") == version else {}
    for k, v in (usage or {}).items():
        if isinstance(v, (int, float)):
            total[k] = total.get(k, 0) + v
    lenses[lens] = {
        "version": version,
        "through_index": through_index,
        "through_uuid": through_uuid,
        "through_digest": through_digest,
        "first_uuid": first_uuid,
        "turns_version": turns_version,
        "at": _now(),
        "runs": (prev.get("runs", 0) if prev.get("version") == version else 0) + 1,
        "usage": total,
    }


def source_changed(
    entry: dict[str, Any],
    fingerprint: dict[str, Any],
    *,
    turns_version: int | None = None,
) -> bool:
    """Has the transcript file changed since the ledger last saw it, or were its turns
    extracted in an older shape (``turns_version``, default the current
    :data:`astern.turns.TURNS_VERSION`; an entry without one is version 1)?"""
    if turns_version is None:
        from astern.turns import TURNS_VERSION as turns_version
    source = entry.get("source") or {}
    return (
        source.get("fingerprint") != fingerprint
        or source.get("turns_version", 1) != turns_version
    )


def touch_source(
    entry: dict[str, Any],
    *,
    path: str,
    home: str,
    fingerprint: dict[str, Any],
    n_turns: int,
    last_uuid: str,
) -> None:
    from astern.turns import TURNS_VERSION

    entry["source"] = {
        "path": path,
        "home": home,
        "fingerprint": fingerprint,
        "turns_version": TURNS_VERSION,
        "synced_at": _now(),
    }
    entry["n_turns"] = n_turns
    entry["last_turn_uuid"] = last_uuid


def get_entry(ledger: MutableMapping[str, Any], session_id: str) -> dict[str, Any]:
    try:
        return dict(ledger[session_id])
    except KeyError:
        return {}
