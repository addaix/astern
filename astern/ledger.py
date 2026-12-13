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
                    from ``from_index``, and the last turn seen again when it grew since
                    (read while live). Only lenses that declare ``incremental=True``
                    get this; the rest fall back to ``full``.
- ``full``        — never analyzed, analyzed by an older lens version, or the turns the
                    lens saw are no longer the first ones (a re-split, caught by a digest
                    of their uuids).

A heuristic (``H``) lens costs nothing, so it re-runs (``full``) whenever its findings
could point past the stored turns or were computed from another shape of them: on any
shrink, to no turns included, on a new turn split, and on a version change even with no
turns, or when never run on the session. The ledger earns its keep on the LLM lenses,
where a resumed session must not pay again for the turns it already paid for.

>>> e = {}
>>> ten = [{'uuid': f'u{i + 1}'} for i in range(10)]
>>> plan(e, lens='problems', version=1, turns=ten, incremental=True).action
'full'
>>> mark(e, lens='problems', version=1, through_index=10, through_uuid='u10')
>>> plan(e, lens='problems', version=1, turns=ten, incremental=True).action
'skip'
>>> grown = [{'uuid': f'u{i + 1}'} for i in range(14)]  # u10 is still turn 10: just grew
>>> p = plan(e, lens='problems', version=1, turns=grown, incremental=True); p.action, p.from_index
('incremental', 10)
>>> plan(e, lens='problems', version=2, turns=grown, incremental=True).action
'full'
>>> plan(e, lens='problems', version=1, turns=grown, incremental=False).action
'full'
>>> shifted = [{'uuid': 'new'}] + grown[:-1]  # a turn was inserted before it
>>> plan(e, lens='problems', version=1, turns=shifted, incremental=True).action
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


def _anchor_grew(
    state: dict[str, Any], turns: Sequence[dict[str, Any]], through: int
) -> bool:
    """Whether the last turn the lens saw has grown since (``ended_at`` moved later): a lens
    run while the session was live saw that turn before its assistant and tool records came
    in, under the same uuid, so neither the uuid nor the digest can tell. An earlier
    ``ended_at`` is a lagging copy, not growth; an entry from before ``through_ended_at``
    was recorded, or a time that does not parse, cannot tell: ``False``."""
    if not 0 < through <= len(turns):
        return False
    seen = _moment(state.get("through_ended_at"))
    now = _moment(turns[through - 1].get("ended_at"))
    return seen is not None and now is not None and now > seen


def _moment(value: Any) -> datetime | None:
    """An ISO time (``Z`` or an offset; naive read as UTC), or ``None``."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def plan(
    entry: dict[str, Any],
    *,
    lens: str,
    version: int,
    turns: Sequence[dict[str, Any]],
    incremental: bool,
    kind: str = "L",
) -> Plan:
    """Decide what a lens has to do for a session, given its ledger entry and its turns.

    What the lens saw is checked against ``turns`` (the session's current turn list): when
    the turns up to ``through_index`` are not the ones recorded, the turn list changed
    under the lens, so it starts over (``full``) instead of trusting shifted indexes. When
    the last turn it saw has grown since (``ended_at`` moved: it was read while live), that
    turn is analyzed again: ``incremental`` from it, or ``full`` (a lens that is not
    incremental re-reads the session each time its last turn grows). A later ``ended_at``
    after a new turn split, with no new turn, is not taken for growth: the split may
    compute it another way.
    Fewer turns than the lens saw, with the same turn split, is an older copy of the
    transcript in the store (another home, a lagging mirror), not a change: ``skip`` for a
    judged lens (``kind`` ``'L'``), so a lagging copy never pays a judge again.

    A heuristic lens (``kind`` ``'H'``) costs nothing and must not keep findings that point
    past the stored turns or were computed from another shape of them, so it re-runs
    (``full``) on any shrink and whenever the turns were split by another
    :data:`~astern.turns.TURNS_VERSION` than the one it saw. A judged lens is not re-run for
    a new split alone (that would pay for every session at each bump); it is when the split
    moved the turns it saw.

    No turns (an empty ``turns``) never replaces a judged lens's result and never pays a
    judge: ``skip``. A heuristic lens never run on the session, run at another
    ``version``, or run on turns that are gone, costs nothing and may report on the
    session itself: ``full`` (heuristic lenses run in ``sync``, which re-reads a session
    whose turns record is missing, so no turns there means none).
    """
    n_turns = len(turns)
    state = (entry.get("lenses") or {}).get(lens)
    if not turns:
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
    if through > 0:
        if through > n_turns:
            if kind != "L":
                return Plan(
                    "full",
                    0,
                    f"fewer turns ({n_turns} of {through} seen): re-analyzing",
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
                n_turns,
                f"an older copy of the session ({n_turns} of {through} turns seen)",
            )
        if kind != "L" and _resplit(state, entry):
            return Plan("full", 0, "the turns were split another way: re-analyzing")
        if lost := _turns_changed(state, turns):
            return Plan("full", 0, f"{lost}: re-analyzing")
    grew = _anchor_grew(state, turns, through)
    if grew and through >= n_turns and _resplit(state, entry):
        # a new split may compute ``ended_at`` another way: that alone never pays a judge;
        # a run that new turns make anyway still takes the anchor turn again
        grew = False
    if through >= n_turns and not grew:
        return Plan("skip", n_turns, "all turns covered")
    new = f"{n_turns - through} new turns" if through < n_turns else ""
    why = ", ".join(
        x for x in (new, f"turn {through} grew since it was read" if grew else "") if x
    )
    if incremental:
        return Plan("incremental", through - 1 if grew else through, why)
    return Plan("full", 0, f"{why}, lens is not incremental")


def mark(
    entry: dict[str, Any],
    *,
    lens: str,
    version: int,
    through_index: int,
    through_uuid: str = "",
    through_digest: str = "",
    through_ended_at: str = "",
    first_uuid: str = "",
    turns_version: int | None = None,
    usage: dict[str, Any] | None = None,
) -> None:
    """Record that ``lens`` (at ``version``) has now seen turns ``[0, through_index)``.

    ``through_uuid`` is the last of them, ``through_ended_at`` when that last turn ended
    then (a turn read while live grows later under the same uuid), ``first_uuid`` the
    first and ``through_digest`` (:func:`turns_digest`) all of them; with ``turns_version``, the split of the stored turns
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
        "through_ended_at": through_ended_at,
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
