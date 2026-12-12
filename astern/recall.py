"""Recall: what did past sessions already think, try and decide about X?

astern is the **record source**; ``ir`` owns indexing and search; the multi-hop
loop belongs to ``raglab``. This module is that seam, and nothing more: it
renders the store into JSON-able records (:func:`records`), registers them with
``ir`` as named corpora and builds them (:func:`index`), and asks ``ir`` to
search them (:func:`recall`).

Four grains, deliberately separate corpora rather than one mixed pile:

- ``session_synopses`` — one record per session, from the ``synopsis`` lens's
  findings: goal, problems and their solutions, decisions, corrections, rendered
  as short prose. Small, LLM-distilled, and the best hit for *what was decided*.
- ``session_turns`` — one record per turn (prompt + the assistant's closing
  text) of a top-level session (``kind == "session"``). Free, fine-grained, and
  the best hit for *what was actually tried*; this is the shape ``ir``'s
  :class:`ir.ClaudeTurn` strategy already indexes.
- ``subagent_turns`` — the same shape as ``session_turns``, but for the
  transcripts a session delegates to (``kind in ("subagent", "workflow")``).
  A subagent's "user prompt" is the *parent's* task instruction, not a human
  asking a question, so unfiltered it duplicates the parent's own content and
  drowns it out — indexing it as a **separate** corpus keeps that duplication
  from ever reaching ``session_turns`` while still making it searchable on
  purpose. It answers *what did an agent do*, which is a different question
  from *what did we decide*; :func:`recall` therefore excludes it by default
  and includes it only when asked (``grains`` names it, or
  ``include_subagents=True``).

- ``episodes`` — one record per run of consecutive turns on one topic, as the
  ``episodes`` lens cuts a top-level session (on compactions, away summaries, time
  gaps and file-set changes): the prompts, the closing answer and any recap. The
  natural unit for *the thinking around X*. Searched by default since astern#55,
  beside the other two.

``ir`` (and its ``ef`` / ``vd`` dependencies) is an optional extra:
``pip install "astern[recall]"``. Every import of it is lazy and inside
:func:`_ir`, so ``import astern`` stays as light as it was.

>>> from astern.store import MemoryStore
>>> store = MemoryStore()
>>> store.sessions['s1'] = {'session_id': 's1', 'title': 'Fix CI', 'project': 'astern'}
>>> store.turns['s1'] = [{'index': 0, 'uuid': 'u0', 'user_prompt': 'why is CI red?',
...                       'assistant_summary': 'a stale lockfile', 'tools': []}]
>>> [r['id'] for r in records('session_turns', store=store)]
['s1:u0']
"""

from __future__ import annotations

import json
import os
import types
from collections.abc import Callable, Hashable, Iterable, Iterator, Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

from astern.store import Store, mk_store

#: The grains astern indexes, and the ir corpus name each becomes.
GRAINS = ("session_synopses", "session_turns", "subagent_turns", "episodes")

#: A session's own ``kind`` field (see ``astern.sources.KINDS``) selects which
#: grain its turns feed. Missing/empty defaults to ``"session"`` — older stores,
#: and every synthetic test fixture, never set it.
SESSION_KINDS = frozenset({"session"})
SUBAGENT_KINDS = frozenset({"subagent", "workflow"})

#: The grains :func:`recall` searches when ``grains="all"`` (the default) and
#: ``include_subagents`` is not set — the ones that answer "what was decided" /
#: "what was actually tried" by *this* session. ``episodes`` joined after a
#: comparison on real questions (astern#55). The grains are fused rank by rank, ties
#: broken in this tuple's order (so the order is part of the contract): when each grain
#: has at least k/3 hits, ``episodes`` holds every third slot (the 3rd and 6th at the
#: default k=8), and a grain that runs dry gives its slots to the others. Over 8
#: hand-judged questions the episode hits answered the question about as often as the
#: hits they displaced, slightly more (4 against 3 at k=8, 3 against 2 at k=5), often
#: naming the event where the other grains name only the session; the cost is that one
#: session could fill several slots, which ``recall`` now collapses to one hit (astern#74).
#: ``subagent_turns`` joins only when named explicitly or ``include_subagents=True``.
DFLT_RECALL_GRAINS = ("session_synopses", "session_turns", "episodes")

#: How much of an episode's text a record carries, and of each part of it: the recap
#: first (the best summary there is), then the prompts, then the closing answer.
EPISODE_TEXT_CHARS = 4000
EPISODE_PART_CHARS = {"recap": 1500, "prompts": 1500, "closing_summary": 1000}

#: The embedder every astern corpus is built with unless told otherwise.
#: ``ir``'s local ``all-MiniLM-L6-v2`` — offline after a one-time model
#: download, **no API key, no per-query cost**. ``embedder="light"`` selects
#: ir's numpy-only hashing embedder instead: zero download (what the tests use),
#: at the price of dense scores that carry almost no semantics — with ``light``
#: prefer ``mode="lexical"``.
DFLT_EMBEDDER = "default"

#: Retrieval mode for :func:`recall`: dense + BM25, fused. Session prose is
#: long-form, but the queries that matter carry identifiers ("json schema
#: retries", "ledger"), which is exactly where the lexical leg earns its keep.
DFLT_MODE = "hybrid"

#: How much of a hit's text a recall result carries. Enough to judge relevance;
#: the full record is one ``astern show`` away, which is what ``pointer`` says.
SNIPPET_CHARS = 600

#: Corpora outside astern that a recall reaches into when they are registered
#: *and* built — the skills you already have, the reports you already wrote.
COMPANION_CORPORA = ("skills", "reports")

#: Each companion corpus is searched on its own and may add at most this many hits after
#: the session hits (beyond k), and only when ``ir`` does not abstain on it. Fused with the
#: sessions at a lower weight (the first design) their best score sat below the selector's
#: relative cutoff, so none ever appeared (astern#75): a quota says what is promised.
COMPANION_QUOTA = 1

#: How many times k hits :func:`recall` first asks ``ir`` for when it keeps one hit per
#: session (``dedup``). One session can fill many slots (every matching turn is a hit), so
#: when that yields fewer than k sessions the ask doubles, up to ``DEDUP_MAX_FETCH`` hits.
DEDUP_OVERFETCH = 3
DEDUP_MAX_FETCH = 96

#: At most this many other matching grains are listed on a hit as ``also``.
ALSO_MAX = 5

#: Record fields lifted into ir's hard-filter metadata, per grain. This is the
#: JSON-friendly stand-in for a ``metadata_of`` callable (which a registry entry
#: could not carry) — see ``ir.CorpusSource.from_records``.
METADATA_KEYS = {
    "session_synopses": (
        "session_id",
        "title",
        "project",
        "cwd",
        "started_at",
        "ended_at",
        "timestamp",
        "outcome",
        "prs",
        "n_turns",
    ),
    "session_turns": (
        "turn_index",
        "pointer",
        "n_errors",
        "n_tool_calls",
        "tools",
        "files",
        "title",
    ),
    "subagent_turns": (
        "turn_index",
        "pointer",
        "n_errors",
        "n_tool_calls",
        "tools",
        "files",
        "title",
        "kind",
        "parent_id",
        "parent_title",
        "parent_project",
    ),
    "episodes": (
        "session_id",
        "title",
        "project",
        "cwd",
        "started_at",
        "ended_at",
        "timestamp",
        "turn_index",
        "start_index",
        "n_turns",
        "starts_on",
        "files",
        "pointer",
    ),
}

_MISSING_IR = (
    "astern recall needs `ir` (and its ef / vd dependencies): "
    'pip install "astern[recall]". '
    "ir owns the indexing and the search; astern only supplies the records."
)


def _ir():
    """Import ``ir``, or say what to install. Called before any other ``ir`` import, so a
    missing ``ir`` always gets this message."""
    try:
        import ir
    except ImportError as e:  # pragma: no cover - exercised by the message test
        raise ImportError(f"{_MISSING_IR} (import failed: {e})") from e
    return ir


# --------------------------------------------------------------------------- #
# Records — astern's half of the contract
# --------------------------------------------------------------------------- #


def _iso_cutoff(since_days: float | None) -> str | None:
    """The ISO timestamp ``since_days`` ago, in the shape transcripts use.

    >>> _iso_cutoff(None) is None
    True
    >>> _iso_cutoff(1).endswith('Z')
    True
    """
    if since_days is None:
        return None
    when = datetime.now(timezone.utc) - timedelta(days=float(since_days))
    return _normalize_ts(when.isoformat(timespec="seconds"))


def _matches(session: dict[str, Any], *, project: str | None, cutoff: str | None) -> bool:
    """Whether a session passes the project / recency filters.

    ``project`` is a **substring** of the session's project, project slug or cwd —
    the same rule ``astern sessions --project`` uses, and the cwd is in it because
    a session about a project is often not *rooted* at it: a Claude group dir or a
    worktree gives the session a cwd basename that names neither.

    >>> s = {'project': 'agent-x', 'cwd': '/p/astern/.claude/worktrees/agent-x',
    ...      'ended_at': '2026-09-01T00:00:00Z'}
    >>> _matches(s, project='astern', cutoff=None)
    True
    >>> _matches(s, project='vd', cutoff=None)
    False
    >>> _matches(s, project=None, cutoff='2026-09-02T00:00:00Z')
    False
    """
    named = " ".join(
        str(session.get(k) or "") for k in ("project", "project_slug", "cwd")
    )
    if project and project not in named:
        return False
    if cutoff is not None:
        ended = _normalize_ts(session.get("ended_at") or "")
        if not ended or ended < _normalize_ts(cutoff):
            return False
    return True


def _normalize_ts(ts: str) -> str:
    """ISO timestamps in one comparable shape — the ``Z`` one transcripts write.

    Timestamps are compared as **strings** (that is what a ``vd`` metadata filter
    does too), so the two spellings UTC has must be reduced to one, or a stored
    ``…Z`` stamp would sort after every ``…+00:00`` cutoff and a date filter would
    quietly keep everything.

    >>> _normalize_ts('2026-09-01T10:00:00+00:00')
    '2026-09-01T10:00:00Z'
    >>> _normalize_ts('2026-09-01T10:00:00Z'), _normalize_ts('')
    ('2026-09-01T10:00:00Z', '')
    """
    if not ts:
        return ""
    return ts[: -len("+00:00")] + "Z" if ts.endswith("+00:00") else ts


def _kind_of(session: dict[str, Any]) -> str:
    """A session's own ``kind``, defaulting to ``"session"`` when unset."""
    return session.get("kind") or "session"


def _sessions(
    store: Store,
    *,
    project: str | None,
    since_days: float | None,
    kinds: frozenset[str] | None = None,
) -> Iterator[tuple[str, dict[str, Any]]]:
    """The synced sessions passing the filters, as ``(session_id, meta)``.

    ``kinds`` restricts by :func:`_kind_of`; ``None`` means no restriction — used
    when resolving a project filter (:func:`_filter`), because that filter is
    shared across whichever grains a search names and must not silently drop a
    ``subagent_turns`` session for being the wrong kind.
    """
    cutoff = _iso_cutoff(since_days)
    for sid in store.sessions:
        try:
            session = store.sessions[sid]
        except (KeyError, ValueError):  # a half-written file is not a reason to stop
            continue
        if kinds is not None and _kind_of(session) not in kinds:
            continue
        if _matches(session, project=project, cutoff=cutoff):
            yield sid, session


def _session_fields(sid: str, session: dict[str, Any]) -> dict[str, Any]:
    """The metadata every grain's records carry, whatever the grain."""
    return {
        "session_id": sid,
        "title": session.get("title") or "",
        "project": session.get("project") or "",
        "cwd": session.get("cwd") or "",
        "git_branch": session.get("git_branch") or "",
    }


def _bullets(items: list[Any], keys: tuple[str, ...], *, limit: int = 8) -> list[str]:
    """Render list-of-dict findings as ``a — b`` lines, skipping the empty ones.

    >>> _bullets([{'problem': 'p', 'solution': 's'}, {'problem': ''}],
    ...          ('problem', 'solution'))
    ['p — s']
    """
    out = []
    for item in items[:limit]:
        if not isinstance(item, dict):
            continue
        parts = [str(item.get(k) or "").strip() for k in keys]
        parts = [p for p in parts if p]
        if parts:
            out.append(" — ".join(parts))
    return out


def synopsis_text(evidence: dict[str, Any]) -> str:
    """The prose a synopsis finding becomes: goal, outcome, problems, decisions.

    Only the fields that answer *what was decided and what went wrong* — the
    session's vocabulary and skill candidates are for the reports, not for
    recall, and padding the embedded text with them dilutes the signal.

    >>> print(synopsis_text({'goal': 'unred the CI', 'outcome': 'done',
    ...                      'problems': [{'problem': 'stale lockfile',
    ...                                    'solution': 'regenerated it'}],
    ...                      'notable_decisions': ['pin numpy below 2']}))
    Goal: unred the CI
    Outcome: done
    Problems and solutions:
    - stale lockfile — regenerated it
    Decisions:
    - pin numpy below 2
    """
    lines = []
    if evidence.get("goal"):
        lines.append(f"Goal: {evidence['goal']}")
    if evidence.get("outcome"):
        lines.append(f"Outcome: {evidence['outcome']}")
    sections = (
        ("Problems and solutions", "problems", ("problem", "solution")),
        ("Friction", "friction", ("what", "cause_guess")),
        ("Corrections", "corrections", ("what_user_said", "rule_candidate")),
    )
    for heading, key, fields in sections:
        got = _bullets(list(evidence.get(key) or []), fields)
        if got:
            lines.append(f"{heading}:")
            lines += [f"- {line}" for line in got]
    decisions = [str(d).strip() for d in (evidence.get("notable_decisions") or [])]
    decisions = [d for d in decisions if d]
    if decisions:
        lines.append("Decisions:")
        lines += [f"- {d}" for d in decisions]
    return "\n".join(lines)


def _synopsis_records(
    store: Store, sid: str, session: dict[str, Any]
) -> Iterator[dict[str, Any]]:
    """One record per session, merging every ``synopsis`` finding it has.

    A resumed session is judged incrementally, so its findings list holds
    several synopses; they are extensions of one another, and the record joins
    them rather than picking one — dropping the later ones would index a
    session by what it looked like halfway through.
    """
    key = f"synopsis/{sid}"
    if key not in store.findings:
        return
    try:
        found = list(store.findings[key])
    except (KeyError, ValueError):
        return
    texts, outcome = [], ""
    for f in found:
        if f.get("kind") != "synopsis" or not isinstance(f.get("evidence"), dict):
            continue
        text = synopsis_text(f["evidence"])
        if text:
            texts.append(text)
            outcome = f["evidence"].get("outcome") or outcome
    if not texts:
        return
    ended = session.get("ended_at") or ""
    yield {
        "id": sid,
        "text": "\n\n".join(texts),
        **_session_fields(sid, session),
        "started_at": session.get("started_at") or "",
        "ended_at": ended,
        "timestamp": ended,
        "outcome": outcome,
        "prs": [
            f"{p.get('repo') or ''}#{p.get('number')}"
            for p in (session.get("prs") or [])
            if isinstance(p, dict)
        ],
        "n_turns": len(store.turns[sid]) if sid in store.turns else 0,
        "pointer": f"astern show {sid}",
    }


def episode_text(
    evidence: dict[str, Any],
    *,
    max_chars: int = EPISODE_TEXT_CHARS,
    part_chars: dict[str, Any] | None = None,
) -> str:
    """The prose an episode finding becomes: its recap, prompts and closing answer.

    Each part has its own budget (``part_chars``, default :data:`EPISODE_PART_CHARS`),
    so a long closing answer can never push the recap out.

    >>> print(episode_text({'prompts': ['fix the parser', 'and its test'],
    ...                     'closing_summary': 'Both pass.', 'recap': 'Parser fixed.'}))
    Recap: Parser fixed.
    Asked:
    - fix the parser
    - and its test
    Ended with: Both pass.
    """
    budget = {**EPISODE_PART_CHARS, **(part_chars or {})}
    parts = []
    recap = str(evidence.get("recap") or "").strip()
    if recap:
        parts.append(f"Recap: {recap}"[: budget["recap"]])
    prompts = [str(p).strip() for p in (evidence.get("prompts") or []) if str(p).strip()]
    if prompts:
        asked = "\n".join(["Asked:"] + [f"- {p}" for p in prompts])
        parts.append(asked[: budget["prompts"]])
    closing = str(evidence.get("closing_summary") or "").strip()
    if closing:
        parts.append(f"Ended with: {closing}"[: budget["closing_summary"]])
    return "\n".join(parts)[:max_chars]


def _episode_findings(
    store: Store, sid: str, session: dict[str, Any]
) -> list[dict[str, Any]]:
    """The session's episodes, cut now from its turns (no tokens, ~2 ms a session).

    Never the ``episodes`` findings ``sync`` stored: a summary written onto the last
    turn after a sync leaves the turn count unchanged, so the ledger does not re-run
    the lens and the stored cut can be stale. Those findings serve reports; the grain
    always reflects the turns as they are.
    """
    try:
        turns = list(store.turns[sid]) if sid in store.turns else []
    except (KeyError, ValueError):
        return []
    from astern.lenses.episodes import episodes as cut

    return cut(session, turns)


def _episode_records(
    store: Store, sid: str, session: dict[str, Any]
) -> Iterator[dict[str, Any]]:
    """One record per episode of a session that carries prose."""
    fields = _session_fields(sid, session)
    for position, f in enumerate(_episode_findings(store, sid, session)):
        ev = f.get("evidence") or {}
        text = episode_text(ev)
        if not text:
            continue
        start = ev.get("start_index")
        n_turns = int(ev.get("n_turns") or 1)
        # an episode that starts inside a turn shares its start_index with the one before
        inside = f"-{ev['start_uuid'] or f'p{position}'}" if "start_uuid" in ev else ""
        yield {
            "id": f"{sid}:ep{start if start is not None else f'p{position}'}{inside}",
            "text": text,
            **fields,
            "started_at": ev.get("started_at") or "",
            "ended_at": ev.get("ended_at") or "",
            "timestamp": ev.get("ended_at") or "",
            "turn_index": start,
            "start_index": start,
            "end_index": ev.get("end_index"),
            "n_turns": n_turns,
            "starts_on": ev.get("starts_on") or "",
            "files": list(ev.get("files") or []),
            "pointer": f"astern show {sid} --from-turn {start or 0} --turns {n_turns}",
        }


def _files_touched(turn: dict[str, Any]) -> list[str]:
    """The files an Edit/Write/NotebookEdit touched in this turn, deduped.

    >>> _files_touched({'tools': [{'name': 'Edit', 'digest': '/a/b.py'},
    ...                           {'name': 'Bash', 'digest': 'ls'}]})
    ['/a/b.py']
    """
    out: list[str] = []
    for t in turn.get("tools") or []:
        if t.get("name") in ("Edit", "Write", "NotebookEdit", "MultiEdit"):
            digest = str(t.get("digest") or "").strip()
            if digest and digest not in out:
                out.append(digest)
    return out


def _parent_fields(store: Store, session: dict[str, Any]) -> dict[str, Any]:
    """``kind`` + ``parent_id`` + the *parent's* title/project, for a subagent record.

    A subagent transcript almost never carries its own ``ai-title`` /
    ``custom-title`` record (only a top-level session gets titled), so the field
    worth indexing is the parent's — without it a subagent hit is an address with
    no context: whose task was this?
    """
    parent_id = session.get("parent_id") or ""
    parent_title = parent_project = ""
    if parent_id:
        try:
            parent = store.sessions[parent_id]
        except (KeyError, ValueError):
            parent = None
        if parent:
            parent_title = parent.get("title") or ""
            parent_project = parent.get("project") or ""
    return {
        "kind": _kind_of(session),
        "parent_id": parent_id,
        "parent_title": parent_title,
        "parent_project": parent_project,
    }


def _turn_records(
    store: Store,
    sid: str,
    session: dict[str, Any],
    *,
    include_full: bool,
    extra: dict[str, Any] | None = None,
) -> Iterator[dict[str, Any]]:
    """One record per turn that carries prose; the shape ``ir.ClaudeTurn`` indexes.

    ``extra`` merges in extra metadata (:func:`_parent_fields`, for
    ``subagent_turns``) without disturbing the fields every turn record carries.
    """
    if sid not in store.turns:
        return
    try:
        turns = list(store.turns[sid])
    except (KeyError, ValueError):
        return
    fields = _session_fields(sid, session)
    for turn in turns:
        user = (turn.get("user_prompt") or "").strip()
        summary = (turn.get("assistant_summary") or "").strip()
        if not user and not summary:
            continue  # a turn with no prose is a tool-call artifact, not a memory
        tools = [t.get("name", "") for t in (turn.get("tools") or []) if t.get("name")]
        record = {
            "id": f"{sid}:{turn.get('uuid') or turn.get('index')}",
            **fields,
            "session_title": fields["title"],
            "user_prompt": user,
            "assistant_summary": summary,
            "turn_index": turn.get("index"),
            "timestamp": turn.get("timestamp") or "",
            "git_branch": turn.get("git_branch") or fields["git_branch"],
            "model": (turn.get("models") or [""])[0],
            "tools": sorted(set(tools)),
            "n_tool_calls": int(turn.get("n_tool_calls") or 0),
            "n_errors": int(turn.get("n_errors") or 0),
            "files": _files_touched(turn),
            "has_tool_use": bool(tools),
            "pointer": f"astern show {sid} --from-turn {turn.get('index') or 0} --turns 1",
        }
        if extra:
            record.update(extra)
        if include_full:
            record["assistant_full"] = (turn.get("assistant_full") or "").strip()
        yield record


def records(
    grain: str,
    *,
    store: str | Store | None = None,
    project: str | None = None,
    since_days: float | None = None,
    include_full: bool = False,
) -> Iterator[dict[str, Any]]:
    """Yield the JSON-able records of one ``grain``, in the shape ``ir`` indexes.

    Ids are stable, because they are what the index keys on: ``<sid>`` for a
    synopsis, ``<sid>:<turn_uuid>`` for a turn. ``project`` / ``since_days``
    narrow the *source*; the same filters exist at query time in :func:`recall`,
    where they are hard metadata filters and cost nothing to change.

    >>> from astern.store import MemoryStore
    >>> store = MemoryStore()
    >>> store.sessions['s1'] = {'session_id': 's1', 'project': 'astern'}
    >>> store.findings['synopsis/s1'] = [
    ...     {'kind': 'synopsis', 'evidence': {'goal': 'ship recall', 'outcome': 'done'}}]
    >>> rec = next(records('session_synopses', store=store))
    >>> rec['id'], rec['outcome'], rec['text'].splitlines()[0]
    ('s1', 'done', 'Goal: ship recall')
    """
    if grain not in GRAINS:
        raise ValueError(f"unknown grain {grain!r}; known: {GRAINS}")
    store = mk_store(store)
    kinds = SUBAGENT_KINDS if grain == "subagent_turns" else SESSION_KINDS
    for sid, session in _sessions(
        store, project=project, since_days=since_days, kinds=kinds
    ):
        if grain == "session_synopses":
            yield from _synopsis_records(store, sid, session)
        elif grain == "episodes":
            yield from _episode_records(store, sid, session)
        elif grain == "session_turns":
            yield from _turn_records(store, sid, session, include_full=include_full)
        else:
            extra = _parent_fields(store, session)
            yield from _turn_records(
                store, sid, session, include_full=include_full, extra=extra
            )


def synopsis_records() -> list[dict[str, Any]]:
    """Every session-synopsis record in the default store — ``ir``'s fetcher.

    A registry entry is JSON, so ``ir`` holds a *reference* to this function
    (``"astern.recall:synopsis_records"``) rather than an object: that is what
    lets ``ir build session_synopses``, in a process that knows nothing about
    this one, rebuild the corpus. ``$ASTERN_DATA_DIR`` therefore selects the
    store here exactly as it does for every other astern verb.
    """
    return list(records("session_synopses"))


def turn_records() -> list[dict[str, Any]]:
    """Every top-level-session turn record in the default store — ``ir``'s fetcher."""
    return list(records("session_turns"))


def subagent_turn_records() -> list[dict[str, Any]]:
    """Every subagent/workflow turn record in the default store — ``ir``'s fetcher.

    Kept as its own corpus (never merged into :func:`turn_records`) so a
    subagent's turns — whose "user prompt" is the parent session's task
    instruction, not a human asking a question — never dilute ``session_turns``.
    """
    return list(records("subagent_turns"))


#: the surfaces of a ``session_turns`` record whose vectors stand for its turn: the prompt
#: only, measured on a real store (astern#54): the assistant's summary adds a vector to
#: continuation turns, which then read as a new topic about half the time
DFLT_TURN_VECTOR_KINDS = ("user_prompt",)
#: the cosine distance between two prompts over which the episodes lens starts a new topic;
#: measured on 150 sessions (1332 turns, 80 cuts by the other rules), vectors carried over
#: continuation turns: 14 more cuts, of which 9 were real changes of subject (astern#54)
DFLT_TOPIC_DISTANCE = 0.7


def turn_vectors(
    sid: str,
    turns: Iterable[dict[str, Any]],
    *,
    kinds: Sequence[str] = DFLT_TURN_VECTOR_KINDS,
    records_of: Callable[[str], Iterable[Any]] | None = None,
    carry: bool = True,
) -> dict[Hashable, list[float]]:
    """Each turn's vector, from recall's ``session_turns`` corpus: the mean of its surfaces of
    ``kinds``, keyed as :func:`astern.lenses.episodes.turn_key` keys it.

    A turn with no surface of those kinds (a continuation, with no prompt of its own) takes
    the vector of the last turn before it that had one when ``carry`` is on, so the episodes
    lens, which compares a turn with the last one before it that has prose, compares prompt
    with prompt. A turn before any vector has none; a compaction summary neither has one nor
    passes one on. The carry runs across cuts made by the other rules: a continuation just
    after such a cut carries the prompt from before it, so the next prompt can still cut on
    topic, leaving that continuation an episode of its own.

    ``records_of(artifact_id)`` gives an artifact's stored records (each with
    ``surface_kind`` and ``vector``); the default reads the local corpus through ``ir``'s
    ledger, never embeds anything, and raises :class:`FileNotFoundError` when the corpus was
    never built (``astern index``) rather than creating it empty.

    >>> from types import SimpleNamespace as R
    >>> stored = {"s:u1": [R(surface_kind="user_prompt", vector=[1.0, 0.0]),
    ...                    R(surface_kind="assistant_summary", vector=[0.0, 1.0])],
    ...           "s:u2": [R(surface_kind="assistant_summary", vector=[0.0, 1.0])]}
    >>> turns = [{"uuid": "u0"}, {"uuid": "u1"}, {"uuid": "u2"}]
    >>> turn_vectors("s", turns, records_of=lambda a: stored.get(a, []))
    {'u1': [1.0, 0.0], 'u2': [1.0, 0.0]}
    >>> turn_vectors("s", turns, records_of=lambda a: stored.get(a, []), carry=False)
    {'u1': [1.0, 0.0]}
    """
    from astern.lenses.episodes import is_compact_summary, turn_key

    if isinstance(kinds, str):
        raise TypeError(f"kinds is a sequence of surface kinds, e.g. ({kinds!r},)")
    if records_of is None:
        records_of = _corpus_records("session_turns", kinds=kinds)
    wanted, out, last = set(kinds), {}, None
    for turn in turns:
        if is_compact_summary(turn):
            # recall indexes the summary as its prompt, but the lens never compares with it:
            # neither a vector of its own nor one to pass on
            continue
        # recall ids a turn by its uuid; one without is indexed by its position, which is
        # recounted each time a transcript is read, so it is not trusted to name the same turn
        vectors = (
            [
                [float(x) for x in r.vector]
                for r in records_of(f"{sid}:{turn['uuid']}")
                if r.surface_kind in wanted and r.vector is not None and len(r.vector)
            ]
            if turn.get("uuid")
            else []
        )
        if len({len(v) for v in vectors}) > 1:
            raise ValueError(
                f"turn {turn_key(turn)!r} of {sid!r} has vectors of different lengths:"
                " the corpus mixes embedders, re-index it (`astern index`)"
            )
        if vectors:
            last = [sum(xs) / len(vectors) for xs in zip(*vectors)]
            out[turn_key(turn)] = last
        elif carry and last is not None:
            out[turn_key(turn)] = last
    return out


def _corpus_records(name: str, *, kinds: Sequence[str]) -> Callable[[str], list[Any]]:
    """``records_of`` over the local corpus ``name``, which must have been built."""
    ir = _ir()
    from ir.config import data_dir, safe_name
    from ir.retrieve import NoLedgerEntry, records_for_artifact

    # look before opening: CorpusStore.local creates the corpus's folders, and its
    # ledger_items reads every entry; one directory entry is enough to know it was built
    ledger = data_dir() / "corpora" / safe_name(name) / "ledger"
    try:
        with os.scandir(ledger) as entries:
            built = next(entries, None) is not None
    except FileNotFoundError:
        built = False
    if not built:
        raise FileNotFoundError(
            f"the {name!r} corpus is not built on this machine: run `astern index` first"
        )
    store = ir.CorpusStore.local(name)
    kind = kinds[0] if len(kinds) == 1 else None  # one kind: ir filters it

    def records_of(artifact_id: str) -> list[Any]:
        try:
            return records_for_artifact(store, artifact_id, surface_kind=kind)
        except NoLedgerEntry:  # not indexed (yet): no vector. A stale ledger still raises
            return []

    return records_of


def topic_split(
    sid: str,
    turns: Sequence[dict[str, Any]],
    *,
    max_distance: float = DFLT_TOPIC_DISTANCE,
    **vector_kw: Any,
) -> Callable[[dict[str, Any], dict[str, Any]], bool]:
    """A ``split_on`` for the episodes lens (``ctx["split_on"]``) that cuts where two prompts
    of a session are further apart than ``max_distance``, with :func:`turn_vectors`."""
    from astern.lenses.episodes import vector_jump

    return vector_jump(turn_vectors(sid, turns, **vector_kw), max_distance=max_distance)


def episode_records() -> list[dict[str, Any]]:
    """Every episode record of the top-level sessions in the default store — ``ir``'s fetcher."""
    return list(records("episodes"))


#: grain -> the registry entry ``ir`` persists for it. The fetchers are named,
#: never passed: an entry that held a callable could not be written to disk.
CORPUS_SPECS: dict[str, dict[str, Any]] = {
    "session_synopses": {
        "kind": "records",
        "fetcher": "astern.recall:synopsis_records",
        "strategy": {"name": "Chunked", "params": {"text_key": "text"}},
        "metadata_keys": list(METADATA_KEYS["session_synopses"]),
    },
    "session_turns": {
        "kind": "records",
        "fetcher": "astern.recall:turn_records",
        "strategy": {"name": "ClaudeTurn", "params": {"include_full": False}},
        "metadata_keys": list(METADATA_KEYS["session_turns"]),
    },
    "subagent_turns": {
        "kind": "records",
        "fetcher": "astern.recall:subagent_turn_records",
        "strategy": {"name": "ClaudeTurn", "params": {"include_full": False}},
        "metadata_keys": list(METADATA_KEYS["subagent_turns"]),
    },
    "episodes": {
        "kind": "records",
        "fetcher": "astern.recall:episode_records",
        "strategy": {"name": "Chunked", "params": {"text_key": "text"}},
        "metadata_keys": list(METADATA_KEYS["episodes"]),
    },
}


# --------------------------------------------------------------------------- #
# index / recall — ir's half, driven through its public API
# --------------------------------------------------------------------------- #


def _grains(grain: str) -> list[str]:
    """``'all'`` or a comma-separated list -> grain names. Used by :func:`index`,
    where ``'all'`` means every grain — :func:`recall` resolves ``'all'``
    differently (see :func:`_recall_grain_names`).

    >>> _grains('all')
    ['session_synopses', 'session_turns', 'subagent_turns', 'episodes']
    >>> _grains('session_turns')
    ['session_turns']
    """
    if grain in ("all", "*", ""):
        return list(GRAINS)
    names = [g.strip() for g in str(grain).split(",") if g.strip()]
    unknown = [g for g in names if g not in GRAINS]
    if unknown:
        raise ValueError(f"unknown grain(s) {unknown}; known: {GRAINS}")
    return names


def _recall_grain_names(grains: str, *, include_subagents: bool) -> list[str]:
    """Resolve :func:`recall`'s ``grains=`` seam.

    ``'all'`` (the default) means :data:`DFLT_RECALL_GRAINS` — ``subagent_turns``
    joins only when named explicitly or ``include_subagents=True``. A named list
    is honoured verbatim, ``subagent_turns`` included, because naming it *is* the
    ask.

    >>> _recall_grain_names('all', include_subagents=False)
    ['session_synopses', 'session_turns', 'episodes']
    >>> _recall_grain_names('all', include_subagents=True)
    ['session_synopses', 'session_turns', 'episodes', 'subagent_turns']
    >>> _recall_grain_names('subagent_turns', include_subagents=False)
    ['subagent_turns']
    """
    if grains in ("all", "*", ""):
        names = list(DFLT_RECALL_GRAINS)
        if include_subagents and "subagent_turns" not in names:
            names.append("subagent_turns")
        return names
    return _grains(grains)


def index(
    grain: str = "all",
    *,
    store: str | Store | None = None,
    embedder: str = DFLT_EMBEDDER,
    refresh: bool = False,
) -> dict[str, Any]:
    """Register the astern corpora with ``ir`` and build them. Idempotent.

    Registration writes ``ir``'s corpora config (``~/.config/ir/corpora.json``);
    the build embeds only what changed, because ``ir`` keys every artifact on a
    content hash — so re-running after a ``sync`` costs the new records only.
    ``refresh=True`` re-registers first, which is how an embedder change takes
    effect (``ir`` then re-embeds everything, its ledger having pinned the old
    embedder id).

    ``store=`` is honoured by pointing ``$ASTERN_DATA_DIR`` at it for the build,
    because the fetcher ``ir`` calls back is a *name*, resolved in a process
    that never saw this call's arguments.
    """
    ir = _ir()
    names = _grains(grain)
    out: dict[str, Any] = {"embedder": embedder, "corpora": {}}
    with _store_env(store):
        for name in names:
            spec = dict(CORPUS_SPECS[name])
            kind = spec.pop("kind")
            entry = ir.registry.get(name)
            # a spec that changed (a metadata key added, #57) is registered again too,
            # or an existing install would keep the old one until --refresh; ir keeps
            # the strategy beside the params, not in them (#65)
            params = {k: v for k, v in spec.items() if k != "strategy"}
            stale = entry is not None and (
                _plain(entry.get("params")) != _plain(params)
                or _plain(entry.get("strategy")) != _plain(spec.get("strategy"))
            )
            if refresh or entry is None or entry.get("embedder") != embedder or stale:
                # a new registration replaces the entry: keep this machine's settings
                kept = {k: entry[k] for k in REGISTRY_SETTINGS if entry and entry.get(k)}
                ir.register(name, kind, embedder=embedder, **kept, **spec)
            corpus = ir.build_corpus(name)
            out["corpora"][name] = {
                "n_records": len(corpus),
                "n_artifacts": _n_artifacts(corpus),
                "embedder_id": corpus.embedder_id,
                "path": str(ir.config.corpus_dir(name)),
            }
    out["config"] = str(ir.config.registry_path())
    return out


#: What an ir registry entry holds beside its spec, set on this machine (``ir`` settings).
REGISTRY_SETTINGS = ("maintenance", "storage", "search_defaults")


def _plain(value: Any) -> Any:
    """``value`` as the registry's JSON file gives it back (tuples as lists)."""
    return json.loads(json.dumps(value, default=str))


def _n_artifacts(corpus) -> int:
    """How many source records the corpus holds (records are per *surface*)."""
    try:
        return sum(1 for _ in corpus.store.ledger_items())
    except (AttributeError, TypeError):  # pragma: no cover - store variants
        return 0


class _store_env:
    """Point ``$ASTERN_DATA_DIR`` at ``store`` for the duration of a build.

    The fetcher ir calls is named, not passed, so a non-default store can only
    reach it through the environment — the same seam ``astern sync`` uses.
    """

    def __init__(self, store: str | Store | None):
        self.root = None if store is None else str(mk_store(store).root)
        self.previous: str | None = None

    def __enter__(self):
        if self.root is not None:
            self.previous = os.environ.get("ASTERN_DATA_DIR")
            os.environ["ASTERN_DATA_DIR"] = self.root
        return self

    def __exit__(self, *exc):
        if self.root is not None:
            if self.previous is None:
                os.environ.pop("ASTERN_DATA_DIR", None)
            else:
                os.environ["ASTERN_DATA_DIR"] = self.previous
        return False


def _built_corpora(ir, names: list[str]) -> tuple[list[str], list[str]]:
    """Split ``names`` into the corpora that are built and those that are not."""
    built, missing = [], []
    for name in names:
        try:
            corpus = ir.open_corpus(name)
            (built if len(corpus) else missing).append(name)
        except Exception:  # noqa: BLE001 - an unopenable corpus is simply not built
            missing.append(name)
    return built, missing


def _filter(
    store: Store, *, project: str | None, since_days: float | None
) -> dict[str, Any] | None:
    """The ``vd`` metadata filter for a recall, or ``None``.

    A ``vd`` filter has equality and ranges, not substrings — so ``project`` is
    resolved **through the store** into the session ids it names, and the index
    is filtered on those. That is not a workaround: the store is the SSOT of
    which sessions a project has, and it knows what a bare ``project`` field
    cannot — that a session run from a Claude group dir or a git worktree
    carries neither the project's name nor its slug, only its cwd.

    >>> from astern.store import MemoryStore
    >>> store = MemoryStore()
    >>> store.sessions['s1'] = {'cwd': '/p/astern/.claude/worktrees/w', 'project': 'w'}
    >>> _filter(store, project='astern', since_days=None)
    {'session_id': {'$in': ['s1']}}
    >>> _filter(store, project=None, since_days=None) is None
    True
    """
    clauses: dict[str, Any] = {}
    if project:
        ids = [sid for sid, _ in _sessions(store, project=project, since_days=None)]
        clauses["session_id"] = {"$in": sorted(ids)}
    cutoff = _iso_cutoff(since_days)
    if cutoff:
        clauses["timestamp"] = {"$gte": cutoff}
    return clauses or None


def _hit(disclosure) -> dict[str, Any]:
    """One ir ``Disclosure`` as a recall hit — small, cited, and followable."""
    meta = dict(disclosure.metadata or {})
    sid = meta.get("session_id") or ""
    text = disclosure.summary or ""
    pointer = meta.get("pointer") or disclosure.pointer
    if not pointer and sid:
        pointer = f"astern show {sid}"
    # A session hit is named by its session's title (often empty — sessions are
    # not always titled); a subagent hit falls back to its *parent's* title
    # (its own is almost never set — see _parent_fields); only a non-session hit
    # falls back to the artifact name, where the name is a skill or a file path
    # and means something.
    title = (
        meta.get("title") or meta.get("session_title") or meta.get("parent_title") or ""
    )
    return {
        "grain": disclosure.source or "",
        "score": round(float(disclosure.score), 4),
        "session_id": sid,
        "title": title or ("" if sid else disclosure.name),
        "project": meta.get("project") or "",
        "timestamp": meta.get("timestamp") or meta.get("ended_at") or "",
        "turn_index": meta.get("turn_index"),
        "text": text[:SNIPPET_CHARS] + ("…" if len(text) > SNIPPET_CHARS else ""),
        "pointer": pointer or "",
    }


def _dedup_by_session(hits: list[dict[str, Any]], k: int) -> list[dict[str, Any]]:
    """The best hit per session, at most ``k``, the others named on it as ``also``.

    ``hits`` come best first. A hit with no ``session_id`` (a skill, a report) is its own.
    ``also`` (present only on a hit that absorbed others, at most :data:`ALSO_MAX`) lists
    each as ``{"grain", "turn_index", "pointer"}``, so the most specific evidence stays
    one ``astern show`` away.

    >>> a = {"session_id": "s1", "grain": "session_synopses", "turn_index": None}
    >>> b = {"session_id": "s1", "grain": "episodes", "turn_index": 12, "pointer": "p"}
    >>> c = {"session_id": "", "grain": "skills", "turn_index": None}
    >>> [(h["grain"], h.get("also")) for h in _dedup_by_session([a, b, c], 8)]
    [('session_synopses', [{'grain': 'episodes', 'turn_index': 12, 'pointer': 'p'}]), ('skills', None)]
    """
    kept: dict[str, dict[str, Any]] = {}
    out: list[dict[str, Any]] = []
    for hit in hits:
        sid = hit["session_id"]
        if sid and sid in kept:
            also = kept[sid].setdefault("also", [])
            if len(also) < ALSO_MAX:
                also.append(
                    {key: hit.get(key) for key in ("grain", "turn_index", "pointer")}
                )
        else:
            if sid:
                kept[sid] = hit
            out.append(hit)
    return out[:k]


def recall(
    query: str,
    *,
    grains: str = "all",
    project: str | None = None,
    since_days: float | None = None,
    k: int = 8,
    mode: str | None = None,
    store: str | Store | None = None,
    companions: bool = True,
    include_subagents: bool = False,
    dedup: bool = True,
) -> dict[str, Any]:
    """What past sessions already thought about ``query`` — ``ir`` federated over the grains.

    Searches ``session_synopses``, ``session_turns`` and ``episodes`` (whichever are
    built) by default, and — when no project/date filter is set — the ``skills`` and
    ``reports`` corpora if this machine has them, each searched alone (at most
    ``COMPANION_QUOTA`` hit each, added after the sessions', when ``ir`` does not abstain). A filter excludes those two
    deliberately rather than silently: they carry no ``session_id`` or
    ``timestamp`` metadata, so a hard filter would drop every one of their hits
    without saying so.

    ``subagent_turns`` (what a delegated agent did, not what was decided) is
    excluded by default — a subagent's "user prompt" is the parent's task
    instruction, and unfiltered it duplicates the parent's own turns and drowns
    them out. Name it in ``grains`` or pass ``include_subagents=True`` to search
    it too.

    With ``dedup`` (the default) the k slots name k sessions: after fusion only a session's
    best hit stays, and its other matching grains are listed on it (``also``: grain, turn and
    pointer of each). ``ir`` is asked for more hits, doubling while fewer than k sessions
    came back and more exist. ``n_retrieved`` and ``notes`` describe that whole pool, not the
    hits returned. ``dedup=False`` returns the fused hits as they come, where one session
    can take several slots.

    Returns hits with a ``pointer`` — the command that fetches the full record —
    because the point is to read the few that matter, not to paste prose here.
    """
    ir = _ir()
    names = _recall_grain_names(grains, include_subagents=include_subagents)
    filter_ = _filter(mk_store(store), project=project, since_days=since_days)
    notes: list[str] = []
    if project and not (filter_ or {}).get("session_id", {}).get("$in"):
        notes.append(
            f"no synced session matches project={project!r} — `astern sessions "
            f"--project {project}` shows what the store knows"
        )
    with _store_env(store):
        built, missing = _built_corpora(ir, names)
        if missing:
            notes.append(
                f"not built: {', '.join(missing)} — run `astern index` "
                f"(after `astern sync`) to build them"
            )
        extra: list[str] = []
        if companions and filter_ is None:
            extra, _ = _built_corpora(ir, list(COMPANION_CORPORA))
        elif companions and filter_ is not None:
            notes.append(
                f"{'/'.join(COMPANION_CORPORA)} skipped: they carry no project or "
                f"timestamp metadata, so a filtered search cannot include them"
            )
        if not built and not extra:
            return {
                "query": query,
                "hits": [],
                "abstained": True,
                "notes": notes or ["no astern corpus is built"],
            }
        fetch = int(k) * (DEDUP_OVERFETCH if dedup else 1)
        result = types.SimpleNamespace(results=[], abstained=True, n_retrieved=0, reason="")
        while built:
            result = ir.discover(
                built,
                query,
                k=fetch,
                mode=mode or DFLT_MODE,
                filter=filter_,
                max_k=fetch,
            )
            hits = [_hit(d) for d in result.results]
            if not dedup:
                break
            hits = _dedup_by_session(hits, int(k))
            # a full pool that named fewer than k sessions may hide more: ask for more
            if len(hits) >= int(k) or len(result.results) < fetch or fetch >= DEDUP_MAX_FETCH:
                break
            fetch = min(fetch * 2, DEDUP_MAX_FETCH)
        if not built:
            hits = []
        for name in extra:  # each companion on its own: a quota, not a share of the fusion
            found = ir.discover(
                [name], query, k=COMPANION_QUOTA, mode=mode or DFLT_MODE, max_k=COMPANION_QUOTA
            )
            if not found.abstained:
                hits += [_hit(d) for d in found.results][:COMPANION_QUOTA]
    return {
        "query": query,
        "corpora": built + extra,
        "mode": mode or DFLT_MODE,
        "filter": filter_,
        "hits": hits,
        "abstained": bool(result.abstained) and not hits,
        "n_retrieved": result.n_retrieved,
        "notes": notes + ([result.reason] if result.reason else []),
    }
