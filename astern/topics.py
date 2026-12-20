"""Living topic pages: sessions grouped by topic, one short page each, kept current.

``recall`` answers a query; nothing kept a standing page per theme across many
sessions, so a reader re-queried or reopened transcripts. :func:`refresh_topics` groups
the top-level sessions (imported chats included) into topics and keeps one markdown
page per topic: its decisions, its open questions, its sources. Zero tokens: it reads
what the ``synopsis`` lens already judged and, for a session never judged, its title
and first prompts.

- **Grouping**: average linkage over the tf-idf cosine of each session's text (two
  groups join while their sessions are, on average, at least ``threshold`` alike), with
  the terms in more than :data:`MAX_DF` of the sessions left out: a brief every worker
  gets, or a greeting, is not a topic. Single linkage chains such sessions into one
  giant group. ``embedder=`` swaps in real embeddings, with a threshold on their scale.
  A topic needs :data:`MIN_MEMBERS` sessions.
- **Stable between runs**: a new group takes the id (and the name) of the stored topic
  whose members it shares most, when that overlap (Jaccard) reaches
  :data:`MATCH_JACCARD`; a group that matches none is a new topic.
- **Renames survive**: :func:`rename` sets a topic's ``name``; regeneration keeps it
  and only refreshes ``auto_name`` (the group's commonest terms).
- **Rewritten, never appended**, and only when the topic changed: a digest of its
  members, their end times and their synopses decides.
- **Writing is a seam**: ``write(topic, markdown)``; the default puts the page in the
  store's ``pages`` (``<data_dir>/pages/<topic id>.md``). Publishing a page anywhere
  else is another tool's job.

>>> from astern.store import MemoryStore
>>> s = MemoryStore()
>>> for sid, title in [('a', 'fix the lockfile in CI'), ('b', 'CI lockfile broken again'),
...                    ('c', 'plan a trip to Lyon')]:
...     s.sessions[sid] = {'session_id': sid, 'title': title, 'kind': 'session', 'ended_at': '2026-09-01'}
>>> pages = {}
>>> out = refresh_topics(store=s, write=lambda t, md: pages.__setitem__(t['id'], md))
>>> [sorted(t['members']) for t in out['topics']]
[['a', 'b']]
>>> refresh_topics(store=s, write=lambda t, md: pages.__setitem__(t['id'], md))['rewritten']
[]
"""

from __future__ import annotations

import hashlib
import heapq
import json
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timezone
from typing import Any

from astern import corrections as _c
from astern.store import Store, mk_store

#: Fewer sessions than this are not a topic.
MIN_MEMBERS = 2
#: Mean tf-idf cosine at or above which two groups of sessions are one topic.
DFLT_THRESHOLD = 0.2
#: A term in more than this share of the sessions is left out of the grouping...
MAX_DF = 0.2
#: ... once it is in more sessions than this (a small corpus keeps every term).
MIN_DF_CUT = 5
#: A new group keeps a stored topic's id when their members overlap this much.
MATCH_JACCARD = 0.5
#: How many first prompts stand for a session never judged.
N_PROMPTS = 3
#: How many items of each kind a page lists (newest sessions first).
PAGE_ITEMS = 12
#: Answers that mean a problem was not solved: the problem is an open question.
_UNSOLVED = frozenset({"", "unclear", "none", "unknown", "n/a", "unsolved", "open"})

Write = Callable[[dict[str, Any], str], Any]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _synopses(store: Store, sid: str) -> list[dict[str, Any]]:
    """Every synopsis the session has (an incremental run adds one per new scope)."""
    found = store.findings.get(f"synopsis/{sid}") or []
    return [f["evidence"] for f in found if f.get("kind") == "synopsis" and isinstance(f.get("evidence"), dict)]  # fmt: skip


def _doc(store: Store, sid: str, meta: Mapping[str, Any]) -> dict[str, Any]:
    """What a session says about its topic: its synopses' goals, decisions and problems,
    else its title and first prompts."""
    syn = _synopses(store, sid)
    decisions = [d for s in syn for d in s.get("notable_decisions") or [] if d]
    problems = [p for s in syn for p in s.get("problems") or [] if isinstance(p, dict)]
    open_qs = [
        p.get("problem") or ""
        for p in problems
        if str(p.get("solution") or "").strip().lower() in _UNSOLVED and p.get("problem")
    ]
    if syn:
        text = " ".join(
            [meta.get("title") or "", *(s.get("goal") or "" for s in syn), *decisions,
             *(p.get("problem") or "" for p in problems)]
        )  # fmt: skip
    else:
        prompts = [
            t.get("user_prompt") or "" for t in (store.turns.get(sid) or [])[:N_PROMPTS]
        ]
        text = " ".join([meta.get("title") or "", *prompts])
    return {
        "sid": sid,
        "text": text,
        "title": meta.get("title") or sid[:8],
        "home": meta.get("home") or "",
        "ended_at": meta.get("ended_at") or "",
        "goals": [s.get("goal") for s in syn if s.get("goal")],
        "decisions": decisions,
        "open_questions": open_qs,
        "judged": bool(syn),
    }


def _docs(store: Store, *, since: str | None) -> list[dict[str, Any]]:
    out = []
    for sid in store.sessions:
        meta = store.sessions[sid]
        if meta.get("kind", "session") != "session" or meta.get("parent_id"):
            continue  # a subagent's work belongs to its session
        if since and (meta.get("ended_at") or "") < since:
            continue
        doc = _doc(store, sid, meta)
        if _c._terms(doc["text"]):
            out.append(doc)
    return out


def _vocabulary(docs: list[dict[str, Any]], *, max_df: float) -> list[list[str]]:
    """Each session's terms, without those too common to tell topics apart."""
    terms = [_c._terms(d["text"]) for d in docs]
    df = Counter(w for t in terms for w in set(t))
    cut = max(max_df * len(terms), MIN_DF_CUT)
    return [[w for w in t if df[w] <= cut] for t in terms]


def _average_linkage(
    n: int, sim: Callable[[int, int], float], *, threshold: float
) -> list[list[int]]:
    """Groups of ``range(n)``: merge the two groups most alike on average, while that
    average is at least ``threshold``.

    >>> s = {(0, 1): 0.9, (1, 2): 0.5, (0, 2): 0.0, (2, 3): 0.1}
    >>> groups = _average_linkage(4, lambda i, j: s.get((i, j), 0.0), threshold=0.3)
    >>> sorted(map(sorted, groups))
    [[0, 1], [2], [3]]
    """
    members = {i: [i] for i in range(n)}
    link: dict[int, dict[int, float]] = defaultdict(dict)
    heap = []
    for i in range(n):
        for j in range(i + 1, n):
            x = sim(i, j)
            if x > 0:
                link[i][j] = link[j][i] = x
                if x >= threshold:
                    heap.append((-x, i, j))
    heapq.heapify(heap)

    def avg(a: int, b: int) -> float:
        return link[a].get(b, 0.0) / (len(members[a]) * len(members[b]))

    while heap:
        neg, a, b = heapq.heappop(heap)
        if a not in members or b not in members or abs(avg(a, b) + neg) > 1e-12:
            continue  # a group already merged, or an entry made stale by a merge
        members[a] += members.pop(b)
        for c, x in link.pop(b).items():
            link[c].pop(b, None)
            if c != a:
                link[a][c] = link[c][a] = link[a].get(c, 0.0) + x
        link[a].pop(b, None)
        for c in link[a]:
            if avg(a, c) >= threshold:
                heapq.heappush(heap, (-avg(a, c), min(a, c), max(a, c)))
    return list(members.values())


def _theme(members: list[list[str]], idf: dict[str, float], *, n: int) -> list[str]:
    """Terms shared by the most members, ties broken by rarity across the corpus."""
    df = Counter(w for m in members for w in set(m))
    return sorted(df, key=lambda w: (-df[w], -idf.get(w, 0.0), w))[:n]


def _digest(members: list[dict[str, Any]]) -> str:
    h = hashlib.sha256()
    for d in sorted(members, key=lambda d: d["sid"]):
        h.update(json.dumps([d["sid"], d["ended_at"], d["goals"], d["decisions"],
                             d["open_questions"]], sort_keys=True).encode())  # fmt: skip
    return h.hexdigest()[:16]


def _jaccard(a: Iterable[str], b: Iterable[str]) -> float:
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 0.0


def _new_id(members: list[str]) -> str:
    return "t-" + hashlib.sha256("|".join(sorted(members)).encode()).hexdigest()[:10]


def page(
    topic: Mapping[str, Any], members: list[dict[str, Any]], *, items: int = PAGE_ITEMS
) -> str:
    """The markdown page of a topic: what it is about, decisions, open questions, sources.

    >>> print(page({'id': 't-1', 'name': 'CI', 'terms': ['lockfil']},
    ...            [{'sid': 'abcdef123', 'title': 'Fix CI', 'home': 'claude', 'ended_at': '2026-09-01T10:00:00Z',
    ...              'goals': ['unred CI'], 'decisions': ['pin uv'], 'open_questions': []}]))
    # CI
    <BLANKLINE>
    1 session, last 2026-09-01. Terms: lockfil.
    <BLANKLINE>
    ## Decisions
    <BLANKLINE>
    - pin uv (`abcdef12`)
    <BLANKLINE>
    ## Open questions
    <BLANKLINE>
    - none recorded
    <BLANKLINE>
    ## Sources
    <BLANKLINE>
    - `abcdef12` 2026-09-01 Fix CI (claude): unred CI
    """
    newest = sorted(members, key=lambda d: d["ended_at"], reverse=True)

    def listed(field: str) -> list[str]:
        out, seen = [], set()
        for d in newest:
            for x in d[field]:
                if x not in seen:
                    seen.add(x)
                    out.append(f"- {x} (`{d['sid'][:8]}`)")
        return out[:items] or ["- none recorded"]

    n = len(members)
    last = newest[0]["ended_at"][:10] if newest else ""
    lines = [f"# {topic.get('name') or topic.get('auto_name') or topic['id']}", ""]
    lines += [
        f"{n} session{'s' if n != 1 else ''}, last {last}. Terms: {', '.join(topic.get('terms') or [])}.",
        "",
    ]
    lines += [
        "## Decisions",
        "",
        *listed("decisions"),
        "",
        "## Open questions",
        "",
        *listed("open_questions"),
    ]
    lines += ["", "## Sources", ""]
    for d in newest[:items]:
        goal = f": {d['goals'][0]}" if d["goals"] else ""
        home = f" ({d['home']})" if d["home"] else ""
        lines.append(f"- `{d['sid'][:8]}` {d['ended_at'][:10]} {d['title']}{home}{goal}")
    if n > items:
        lines.append(f"- … and {n - items} more")
    return "\n".join(lines)


def _default_write(store: Store) -> Write:
    def write(topic: dict[str, Any], markdown: str) -> None:
        store.pages[topic["id"]] = markdown + "\n"

    return write


def refresh_topics(
    *,
    store: str | Store | None = None,
    write: Write | None = None,
    since: str | None = None,
    threshold: float = DFLT_THRESHOLD,
    embedder: Callable[[list[str]], list[list[float]]] | None = None,
    min_members: int = MIN_MEMBERS,
    max_df: float = MAX_DF,
) -> dict[str, Any]:
    """Group sessions into topics and rewrite the page of every topic that changed.

    ``since`` (an ISO date) keeps sessions that ended after it. Returns the topics, the
    ids whose page was rewritten, and the ids that no longer have enough sessions
    (``dropped``: their record is kept, marked ``active: False``, so a rename survives
    their return).
    """
    store = mk_store(store)
    write = write or _default_write(store)
    docs = _docs(store, since=since)
    vocab = _vocabulary(docs, max_df=float(max_df))
    vecs, idf = _c._tfidf(vocab)
    sim = (
        _c.pairwise_similarity([d["text"] for d in docs], embedder=embedder)
        if embedder is not None
        else (lambda i, j: _c._cos(vecs[i], vecs[j]))
    )
    groups = _average_linkage(len(docs), sim, threshold=float(threshold))
    stored = {k: store.topics[k] for k in store.topics}
    taken: set[str] = set()
    topics, rewritten = [], []
    for idx in sorted(groups, key=lambda g: (-len(g), min(docs[i]["sid"] for i in g))):
        members = [docs[i] for i in idx]
        if len(members) < int(min_members):
            continue
        sids = [d["sid"] for d in members]
        best = max(
            (
                (k, _jaccard(sids, t.get("members") or []))
                for k, t in stored.items()
                if k not in taken
            ),
            key=lambda kv: kv[1],
            default=(None, 0.0),
        )
        tid = best[0] if best[1] >= MATCH_JACCARD else _new_id(sids)
        taken.add(tid)
        prior = stored.get(tid) or {}
        digest = _digest(members)
        topic = {
            "id": tid,
            "name": prior.get("name") or "",
            "auto_name": " ".join(_theme([vocab[i] for i in idx], idf, n=3)),
            "terms": _theme([vocab[i] for i in idx], idf, n=_c.N_THEME_TERMS),
            "members": sorted(sids),
            "digest": digest,
            "active": True,
            "created_at": prior.get("created_at") or _now(),
            "updated_at": prior.get("updated_at") or _now(),
        }
        if digest != prior.get("digest") or not prior.get("active", True):
            topic["updated_at"] = _now()
            write(topic, page(topic, members))
            rewritten.append(tid)
        store.topics[tid] = topic
        topics.append(topic)
    dropped = []
    for k, t in stored.items():
        if k not in taken and t.get("active", True):
            store.topics[k] = {**t, "active": False}
            dropped.append(k)
    return {
        "n_sessions": len(docs),
        "topics": topics,
        "rewritten": rewritten,
        "dropped": dropped,
    }


def rename(
    topic_id: str, name: str, *, store: str | Store | None = None
) -> dict[str, Any]:
    """Name a topic; the name survives every regeneration (``''`` goes back to the
    automatic one). The page is rewritten at the next :func:`refresh_topics`."""
    store = mk_store(store)
    if topic_id not in store.topics:
        known = sorted(store.topics)
        raise KeyError(f"no topic {topic_id!r}; known: {known[:20]}")
    t = {**store.topics[topic_id], "name": str(name), "digest": ""}
    store.topics[topic_id] = t
    return t
