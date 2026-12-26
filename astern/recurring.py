"""``recurring``: what keeps happening across sessions, as scored, stable candidates.

Per-session lenses say "this session rewrote a script" or "this command failed";
nothing said "this fragment was rewritten in 62 sessions". This module reads the
findings the heuristic lenses already stored (plus ``corrections``), groups them across
sessions, and keeps one **candidate** per pattern in ``store.candidates``. No transcript
is re-parsed and no token is spent.

Four signals (the first three come from stored findings, the last from the turn store):

- ``rewrite``    a ``rewrites`` fingerprint: the same inline script written again.
- ``error``      a ``friction`` ``tool_error`` with the same tool + normalized command.
- ``retry``      a ``friction`` ``retry`` with the same tool + normalized command.
- ``correction`` a ``corrections`` theme: the owner corrected the same thing again.

A candidate has:

- a **stable id** (``signal`` + a hash of the signature; corrections reuse the id of a
  stored candidate whose theme terms overlap ≥ :data:`THEME_OVERLAP`, since themes drift);
- a **detector spec**, a small JSON dict that :func:`detect` re-runs on *any* window
  (this is what the ``effect`` lens needs: the same question asked before and after a fix);
- a **score** = sessions × mean tokens of the affected turns (the cost, not just the count);
- evidence pointers (session, turn index, turn uuid), and a ``status``:
  ``new | filed | noise | closed | verified | recurred`` with an ``issue`` link.

The unit of "session" is the top-level session: a subagent's hits count for its parent.

Detector specs::

    {"signal": "rewrite", "key": "<fingerprint>"}
    {"signal": "error", "key": "<tool>:<hash>"}      # likewise "retry"
    {"signal": "correction", "terms": ["worktree", "merge", ...]}

>>> candidate_id("rewrite", "abc") == candidate_id("rewrite", "abc")
True
"""

from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from typing import Any

from astern.lenses.commands import normalize_script
from astern.store import Store, mk_store

SIGNALS = ("rewrite", "error", "retry", "correction")
STATUSES = ("new", "filed", "noise", "closed", "verified", "recurred", "merged")
# ``merged``: judged to be the same pattern as another candidate (``merged_into``), filed
# there as one issue; its detector spec rides in that candidate's ``detectors``.
DFLT_WINDOW_DAYS = 30
DFLT_MIN_SESSIONS = 3
#: Jaccard overlap of theme terms above which a correction theme is "the same" candidate.
THEME_OVERLAP = 0.5
#: Evidence pointers kept per candidate (the rest are counted, not stored).
MAX_EVIDENCE = 5
_DIGEST_CHARS = 200
_SIGNAL_FINDINGS = {
    "rewrite": ("rewrites", "inline_script"),
    "error": ("friction", "tool_error"),
    "retry": ("friction", "retry"),
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def candidate_id(signal: str, signature: str) -> str:
    return f"{signal}-{hashlib.sha1(f'{signal}:{signature}'.encode()).hexdigest()[:10]}"


def _command_key(tool: str, digest: str) -> str:
    norm = normalize_script((digest or "")[:_DIGEST_CHARS])
    return f"{tool}:{hashlib.sha1(norm.encode()).hexdigest()[:12]}"


def _unit(store: Store, sid: str) -> str:
    """The top-level session a (possibly nested) transcript belongs to."""
    s = store.sessions.get(sid) if sid in store.sessions else None
    return (s or {}).get("parent_id") or sid


def _hit(signal, key, sid, unit, f, **extra) -> dict[str, Any]:
    ev = f.get("evidence") or {}
    return {
        "signal": signal,
        "key": key,
        "session_id": sid,
        "unit": unit,
        "turn_index": ev.get("turn_index"),
        "turn_uuid": ev.get("turn_uuid"),
        "at": ev.get("at") or "",
        **extra,
    }


def _in_window(at: str, since: str | None, until: str | None) -> bool:
    if not at:
        return since is None and until is None
    return (since is None or at >= since) and (until is None or at < until)


def scan(
    store: Store,
    *,
    signals: Iterable[str] = SIGNALS,
    since: str | None = None,
    until: str | None = None,
) -> list[dict[str, Any]]:
    """Every hit of the finding-based signals whose timestamp is in ``[since, until)``."""
    hits: list[dict[str, Any]] = []
    wanted = {s for s in signals if s in _SIGNAL_FINDINGS}
    by_lens: dict[str, set[Any]] = defaultdict(set)
    for sig in wanted:
        by_lens[_SIGNAL_FINDINGS[sig][0]].add(sig)
    for k in list(store.findings):
        lens_name, _, sid = k.partition("/")
        if lens_name not in by_lens:
            continue
        unit = None
        for f in store.findings[k]:
            for sig in by_lens[lens_name]:
                if f.get("kind") != _SIGNAL_FINDINGS[sig][1]:
                    continue
                at = (f.get("evidence") or {}).get("at") or ""
                if not _in_window(at, since, until):
                    continue
                unit = unit or _unit(store, sid)
                ev = f.get("evidence") or {}
                if sig == "rewrite":
                    key, extra = (
                        ev.get("fingerprint", ""),
                        {
                            "label": ev.get("first_line", "")[:120],
                            "language": ev.get("language", ""),
                        },
                    )
                else:
                    key = _command_key(ev.get("tool", ""), ev.get("digest", ""))
                    extra = {
                        "label": f"{ev.get('tool')}: {(ev.get('digest') or '')[:100]}"
                    }
                if key:
                    hits.append(_hit(sig, key, sid, unit, f, **extra))
    return hits


def _turn_tokens(store: Store, sid: str, index: int | None, _memo: dict[str, Any]) -> int:
    """Input + output + cache-creation tokens of one turn (cache reads are nearly free)."""
    if index is None or sid not in store.turns:
        return 0
    turns = _memo.get(sid)
    if turns is None:
        turns = _memo[sid] = {t.get("index"): t for t in store.turns[sid]}
    u = (turns.get(index) or {}).get("usage") or {}
    return sum(
        int(u.get(k) or 0)
        for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens")
    )


def _terms_of(text: str) -> list[str]:
    from astern.corrections import _terms

    return _terms(text)


def _correction_rows(
    store: Store, since: str | None, until: str | None
) -> list[dict[str, Any]]:
    from astern.corrections import CUES, _candidates

    rows = _candidates(store, project=None, since_days=None, cues=CUES, first_turns=False)
    return [r for r in rows if _in_window(r["timestamp"], since, until)]


def _correction_hits(
    store: Store, since: str | None, until: str | None, *, min_sessions: int
) -> list[dict[str, Any]]:
    """Correction clusters as hits, each cluster keyed by its theme terms (a ``|``-joined key)."""
    from astern import corrections as C

    rows = _correction_rows(store, since, until)
    if not rows:
        return []
    groups, idf = C._cluster(rows, threshold=C.DFLT_THRESHOLD, embedder=None)
    hits = []
    for g in groups:
        members = [rows[i] for i in g]
        if len({_unit(store, m["session_id"]) for m in members}) < min_sessions:
            continue
        key = "|".join(C._theme_terms(members, idf))
        for m in members:
            hits.append(
                {
                    "signal": "correction",
                    "key": key,
                    "session_id": m["session_id"],
                    "unit": _unit(store, m["session_id"]),
                    "turn_index": m["turn_index"],
                    "turn_uuid": m["turn_uuid"],
                    "at": m["timestamp"],
                    "label": m["text"][:120],
                }
            )
    return hits


def _jaccard(a: Iterable[str], b: Iterable[str]) -> float:
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 0.0


def _spec(signal: str, key: str) -> dict[str, Any]:
    return (
        {"signal": signal, "terms": key.split("|")}
        if signal == "correction"
        else {"signal": signal, "key": key}
    )


def recurring(
    *,
    window_days: float = DFLT_WINDOW_DAYS,
    min_sessions: int = DFLT_MIN_SESSIONS,
    signals: str = ",".join(SIGNALS),
    top: int = 20,
    store: str | Store | None = None,
) -> dict[str, Any]:
    """Cluster findings across sessions into scored candidates; store them; return the top.

    Idempotent: a second run keeps every id, status, issue link and note; only counts,
    scores and evidence are refreshed. Candidates seen earlier and not in this window
    stay as they were (a pattern that fell silent is information, not garbage).
    """
    store = mk_store(store)
    window_days, min_sessions, top = float(window_days), int(min_sessions), int(top)
    names = [s.strip() for s in signals.split(",") if s.strip()]
    now = _now()
    since = _iso(now - timedelta(days=window_days))
    hits = scan(store, signals=names, since=since)
    if "correction" in names:
        hits += _correction_hits(store, since, None, min_sessions=min_sessions)
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for h in hits:
        groups[(h["signal"], h["key"])].append(h)
    stored = {k: store.candidates[k] for k in store.candidates}
    memo: dict[str, Any] = {}
    n_new = 0
    for (signal, key), hs in groups.items():
        units = {h["unit"] for h in hs}
        if len(units) < min_sessions:
            continue
        cid = _stable_id(signal, key, stored)
        tokens = [_turn_tokens(store, h["session_id"], h["turn_index"], memo) for h in hs]
        mean_tokens = sum(tokens) / len(tokens) if tokens else 0
        ordered = sorted(hs, key=lambda h: h["at"])
        prev = stored.get(cid)
        rec = {
            **(
                prev
                or {"status": "new", "issue": None, "note": "", "first_seen": _iso(now)}
            ),
            "id": cid,
            "signal": signal,
            "signature": hs[0].get("label", ""),
            "detector": _spec(signal, key),
            "window_days": window_days,
            "mined_since": mined_since(prev) if prev else since,
            "n_sessions": len(units),
            "n_hits": len(hs),
            "mean_tokens": round(mean_tokens),
            "score": round(len(units) * mean_tokens),
            "last_seen": ordered[-1]["at"],
            "sessions": sorted(units)[: MAX_EVIDENCE * 4],
            "evidence": [
                {k: h[k] for k in ("session_id", "turn_index", "turn_uuid", "at")}
                for h in ordered[-MAX_EVIDENCE:]
            ],
            "updated_at": _iso(now),
        }
        if prev is None:
            n_new += 1
        store.candidates[cid] = rec
        stored[cid] = rec
    return {
        "window_days": window_days,
        "min_sessions": min_sessions,
        "n_hits": len(hits),
        "n_candidates": len(stored),
        "n_new": n_new,
        "top": candidates(top=top, store=store),
    }


def mined_since(c: dict[str, Any]) -> str | None:
    """Where the period a candidate was found in starts: ``mined_since``, noted when it was
    first stored. A record from before that was noted gives its ``first_seen`` less the
    window of its last run, the nearest there is.

    >>> mined_since({"first_seen": "2026-11-10T00:00:00+00:00", "window_days": 9})
    '2026-11-01T00:00:00+00:00'
    """
    if known := c.get("mined_since"):
        return known
    try:
        first = datetime.fromisoformat(str(c.get("first_seen")).replace("Z", "+00:00"))
        return _iso(first - timedelta(days=c.get("window_days") or DFLT_WINDOW_DAYS))
    except (ValueError, TypeError, OverflowError):
        return None


def _stable_id(signal: str, key: str, stored: dict[str, dict[str, Any]]) -> str:
    if signal != "correction":
        return candidate_id(signal, key)
    terms = key.split("|")
    best, best_j = None, 0.0
    for cid, c in stored.items():
        if c.get("signal") != "correction":
            continue
        j = _jaccard(terms, c["detector"].get("terms", []))
        if j > best_j:
            best, best_j = cid, j
    return best if best and best_j >= THEME_OVERLAP else candidate_id(signal, key)


def candidates(
    *,
    status: str | None = None,
    top: int = 20,
    signal: str | None = None,
    store: str | Store | None = None,
) -> list[dict[str, Any]]:
    """Stored candidates, highest score first; ``status`` and ``signal`` filter."""
    store = mk_store(store)
    rows = [store.candidates[k] for k in store.candidates]
    rows = [
        r
        for r in rows
        if (status is None or r.get("status") == status)
        and (signal is None or r.get("signal") == signal)
    ]
    rows.sort(key=lambda r: -r.get("score", 0))
    return rows[: int(top)]


def candidate_mark(
    id: str,
    status: str,
    *,
    issue: str | None = None,
    note: str | None = None,
    store: str | Store | None = None,
) -> dict[str, Any]:
    """Set a candidate's ``status`` (and optionally its ``issue`` link and ``note``).

    ``noise`` is sticky: later ``recurring`` runs refresh numbers but never reset it.
    """
    store = mk_store(store)
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}, got {status!r}")
    keys = [k for k in store.candidates if k == id or k.startswith(id)]
    if len(keys) != 1:
        raise KeyError(f"{id!r} matches {len(keys)} candidates")
    rec = store.candidates[keys[0]]
    rec["status"] = status
    if status == "closed":
        rec["closed_at"] = _iso(_now())
    if issue is not None:
        rec["issue"] = issue
    if note is not None:
        rec["note"] = note
    store.candidates[keys[0]] = rec
    return rec


def _sessions_in(store: Store, since: str | None, until: str | None) -> int:
    n = 0
    for sid in store.sessions:
        s = store.sessions[sid]
        if s.get("kind", "session") == "session" and _in_window(
            s.get("started_at") or "", since, until
        ):
            n += 1
    return n


def detect_many(
    specs: list[dict[str, Any]],
    *,
    since: str | None = None,
    until: str | None = None,
    store: str | Store | None = None,
    union: bool = False,
) -> list[dict[str, Any]]:
    """Re-run detector specs on a window ``[since, until)``: hits, sessions hit, sessions seen.

    With ``union=True`` the result is one row for the specs together: a session hit by
    several of them counts once (a merged pattern, see :func:`detect_union`).

    ``rate_per_100`` is sessions hit per 100 sessions that *started* in the window, the
    unit ``effect`` compares before and after a fix.
    """
    store = mk_store(store)
    signals = {s["signal"] for s in specs}
    hits = scan(store, signals=signals, since=since, until=until)
    by_key: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for h in hits:
        by_key[(h["signal"], h["key"])].append(h)
    rows = _correction_rows(store, since, until) if "correction" in signals else []
    row_terms = [(r, set(_terms_of(r["text"]))) for r in rows]
    n_sessions = _sessions_in(store, since, until)

    def units_of(spec: dict[str, Any]) -> tuple[set[Any], int]:
        if spec["signal"] == "correction":
            terms = set(spec["terms"])
            need = max(1, math.ceil(len(terms) / 2))
            units = {
                _unit(store, r["session_id"])
                for r, t in row_terms
                if len(terms & t) >= need
            }
            return units, sum(1 for r, t in row_terms if len(terms & t) >= need)
        hs = by_key.get((spec["signal"], spec["key"]), [])
        return {h["unit"] for h in hs}, len(hs)

    def row(units: set[Any], n_hits: int) -> dict[str, Any]:
        return {
            "n_hits": n_hits,
            "n_sessions_hit": len(units),
            "n_sessions": n_sessions,
            "rate_per_100": round(100 * len(units) / n_sessions, 2)
            if n_sessions
            else None,
        }

    parts = [units_of(spec) for spec in specs]
    if union:
        return [row(set().union(*(u for u, _ in parts)), sum(n for _, n in parts))]
    return [row(units, n) for units, n in parts]


def detect_union(specs: list[dict[str, Any]], **kw: Any) -> dict[str, Any]:
    """One row for a pattern that several specs describe: their sessions, counted once."""
    return detect_many(specs, union=True, **kw)[0]


def detect(spec: dict[str, Any], **kw: Any) -> dict[str, Any]:
    """:func:`detect_many` for one spec."""
    return detect_many([spec], **kw)[0]
