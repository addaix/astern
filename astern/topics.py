"""Living topic pages: sessions grouped by topic, one short page each, kept current.

``recall`` answers a query; nothing kept a standing page per theme across many
sessions, so a reader re-queried or reopened transcripts. :func:`refresh_topics` groups
the top-level sessions (imported chats included) into topics and keeps one markdown
page per topic: its decisions, what may still be open, its sources. Zero tokens: it
reads what the ``synopsis`` lens already judged and, for a session never judged, its
title and first prompts.

- **Grouping**: average linkage over the tf-idf cosine of each session's text (two
  groups join while their sessions are, on average, at least ``threshold`` alike). Single
  linkage chains sessions into one giant group. ``embedder=`` swaps in real embeddings,
  with a threshold on their scale. A topic needs :data:`MIN_MEMBERS` sessions.
- **A brief is not a topic**: terms in more than :data:`MAX_DF` of the sessions are left out
  (a brief every worker gets, a greeting, work words). A theme can be in more than that
  share too (the main project), and by its words alone it cannot be told from a brief in
  several wordings. Where they stand tells them apart: a brief is in the prompts, a subject
  is in the title the session was given or the goal a judge read. So a common term is kept
  when it is in one of those in :data:`SUBJECT_SHARE` of the sessions that have it, unless
  it nearly always comes with the same word there (:data:`TEMPLATE_SHARE` beside it,
  :data:`TOGETHER_SHARE` anywhere): that is a
  stock phrase ("Fix the failing test in ..."). A theme of sessions with neither, or one
  always named by the same phrase, can still come out in pieces. Two limits the other way:
  a few work words in ever new combinations ("X: fix test", "X: review fix") can group
  sessions that say little else, and only English small words are left out, so those of
  another language count as terms.
- **Cost**: pairs are scored through an inverted index, so pairs that share no term cost
  nothing. Over :data:`EXACT_UP_TO` sessions, pairs under :data:`PAIR_FLOOR` of
  ``threshold`` count as 0. Time and memory still grow with the square of the sessions
  when every session shares terms with every other: a warning says so before a grouping
  that will take long (:data:`SLOW_PRODUCTS`), not with ``embedder=``.
- **Limits**: a session never judged is read by its title and first prompts, so
  sessions started by one templated brief can group by the brief rather than the
  subject; judged sessions group by what they were about.
- **Stable between runs**: a new group can take the id (and the name) of a stored topic
  it keeps at least :data:`MATCH_KEPT` of, so a topic that grows keeps both. Ids are
  handed out over all such pairs at once, the closest (Jaccard) first, so a big topic
  that absorbs a small one keeps its own name and a dropped topic that returns whole
  gets its id back. A renamed topic left without a group then takes the free group that is
  mostly its sessions, if there is one (:data:`NAME_KEPT`), and remembers the sessions it
  had, so the name goes back to them when they come together again. A group that matches
  none is a new topic, under an id no stored topic has.
- **Renames survive** while the topic does: :func:`rename` sets a topic's ``name``;
  regeneration keeps it with the id (see above) and only refreshes ``auto_name`` (the
  group's commonest terms). When two topics merge, one name stays.
- **Rewritten, never appended**, and only when the page would read differently. When
  nothing the grouping reads changed, the grouping is not run at all.
- **Writing is a seam**: every page is kept in the store's ``pages``
  (``<data_dir>/pages/<topic id>.md``), and ``write(topic, markdown)`` is also handed
  each page that changed in the run (a publisher that needs every page reads
  ``pages``). The markdown is not scrubbed: a writer that sends it off the machine
  passes it through ``openloops.egress.scrub`` first.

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
import warnings
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timezone
from itertools import combinations, pairwise
from typing import Any

from astern import corrections as _c
from astern.store import Store, mk_store

#: Fewer sessions than this are not a topic.
MIN_MEMBERS = 2
#: Mean tf-idf cosine at or above which two groups of sessions are one topic.
DFLT_THRESHOLD = 0.2
#: A term in more than this share of the sessions is left out of the grouping (a brief
#: most sessions start from), unless it is their subject (:data:`SUBJECT_SHARE`)...
MAX_DF = 0.4
#: ... once it is in more sessions than this (a small corpus keeps every term).
MIN_DF_CUT = 5
#: A term is the subject of the sessions that have it, not a brief's word, when this share of
#: them has it in the title they were given or in a judged goal.
SUBJECT_SHARE = 0.5
#: ... unless one and the same word stands next to it in this share of those titles and goals:
#: then it belongs to a stock phrase.
TEMPLATE_SHARE = 0.8
#: ... or unless one and the same other common word is anywhere in this share of them: a stock
#: phrase in several wordings.
TOGETHER_SHARE = 0.9
#: The grouping's version: a new one groups every store again.
GROUPING = 3
#: A new group can take a stored topic's id only when it holds at least this share of
#: the topic's sessions (so a topic that grows keeps its id and name); see ``_match``.
MATCH_KEPT = 0.5
#: A renamed topic no group matched keeps its name on a free group that holds this share of
#: its sessions, when they are at least half of the group.
NAME_KEPT = 0.3
#: Up to this many sessions every pair counts in the averages...
EXACT_UP_TO = 500
#: ... and over it, pairs this fraction of ``threshold`` alike or more (weaker ones count as 0): near-exact
#: average linkage, without every faint pair in memory.
PAIR_FLOOR = 0.25
#: A grouping that takes more products of term weights than this is announced as slow: about
#: 1,800 sessions that all draw on one small vocabulary, half a minute.
SLOW_PRODUCTS = 8_000_000
#: The page's format: a new one rewrites every page once.
PAGE_FORMAT = 2
#: How many first prompts stand for a session never judged...
N_PROMPTS = 3
#: ... and how much of each (a long brief should not outweigh the title).
PROMPT_CHARS = 400
#: How many items of each kind a page lists (newest sessions first).
PAGE_ITEMS = 12
#: Answers that mean a problem was not solved (the judge writes "unclear" for what it
#: could not tell): the problem may still be open.
_UNSOLVED = frozenset({"", "unclear", "none", "unknown", "n/a", "unsolved", "open"})
#: The key, in the ``topics`` store, of what the last grouping read (not a topic).
STATE_KEY = "_state"

Write = Callable[[dict[str, Any], str], Any]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _text(x: Any) -> str:
    return x if isinstance(x, str) else ""


def _texts(x: Any) -> list[str]:
    """The non-empty strings of a list; anything else is no list (a hand edit, an old
    finding written before coercion)."""
    return (
        [s for s in x if isinstance(s, str) and s.strip()] if isinstance(x, list) else []
    )


def _synopses(store: Store, sid: str) -> list[dict[str, Any]]:
    """Every synopsis the session has (an incremental run adds one per new scope)."""
    found = store.findings.get(f"synopsis/{sid}") or []
    if not isinstance(found, list):
        return []
    return [f["evidence"] for f in found if isinstance(f, dict) and f.get("kind") == "synopsis" and isinstance(f.get("evidence"), dict)]  # fmt: skip


def _norm(text: str) -> str:
    return " ".join(text.casefold().split())


def _doc(store: Store, sid: str, meta: Mapping[str, Any]) -> dict[str, Any]:
    """What a session says about its topic: its synopses' goals, decisions and problems,
    else its title and first prompts."""
    syn = _synopses(store, sid)
    goals = [g for g in (_text(s.get("goal")) for s in syn) if g.strip()]
    decisions = [d for s in syn for d in _texts(s.get("notable_decisions"))]
    problems = [p for s in syn for p in (s.get("problems") if isinstance(s.get("problems"), list) else []) if isinstance(p, dict)]  # fmt: skip
    open_qs, solved = [], []
    for p in problems:
        problem = _text(p.get("problem")).strip()
        if not problem:
            continue
        if _text(p.get("solution")).strip().lower() in _UNSOLVED:
            open_qs.append(problem)
        else:
            solved.append(_norm(problem))
    title = _text(meta.get("title"))
    subject = " ".join([title, *goals]) if syn else ""
    if syn:
        text = " ".join(
            [title, *goals, *decisions, *(_text(p.get("problem")) for p in problems)]
        )
    else:
        turns = store.turns.get(sid) or []
        prompts = [_text(t.get("user_prompt"))[:PROMPT_CHARS] for t in turns[:N_PROMPTS] if isinstance(t, dict)]  # fmt: skip
        text = " ".join([title, *prompts])
        # an import that has no titles copies a prompt: that is no title given
        copied = _norm(title).strip("\"'“”").removesuffix("...").removesuffix("…")
        whole = [_norm(_text(t.get("user_prompt"))) for t in turns[:N_PROMPTS] if isinstance(t, dict)]  # fmt: skip
        if any(whole) and not any(p.startswith(copied) for p in whole):
            subject = title
    return {
        "sid": sid,
        "text": text,
        "subject": subject,
        "title": title or sid[:8],
        "home": _text(meta.get("home")),
        "ended_at": _text(meta.get("ended_at")),
        "goals": goals,
        "decisions": decisions,
        "open_questions": open_qs,
        "solved": solved,
        "judged": bool(syn),
    }


def _docs(store: Store, *, since: str | None) -> list[dict[str, Any]]:
    out = []
    for sid in sorted(store.sessions):  # a fixed order: it breaks ties in the grouping
        meta = store.sessions[sid]
        if not isinstance(meta, dict):
            continue
        if meta.get("kind", "session") != "session" or meta.get("parent_id"):
            continue  # a subagent's work belongs to its session
        if since and _text(meta.get("ended_at")) < since:
            continue
        doc = _doc(store, sid, meta)
        if _c._terms(doc["text"]):
            out.append(doc)
    return out


def _vocabulary(docs: list[dict[str, Any]], *, max_df: float) -> list[list[str]]:
    """Each session's terms, without those too common to tell topics apart, unless they are
    what the sessions that have them are about (:data:`SUBJECT_SHARE`)."""
    terms = [_c._terms(d["text"]) for d in docs]
    df = Counter(w for t in terms for w in set(t))
    subjects = [_c._terms(d["subject"]) for d in docs]
    about = Counter(w for s in subjects for w in set(s))
    cut = max(max_df * len(terms), MIN_DF_CUT)
    common = {w for w, n in df.items() if n > cut}
    named = {w for w in common if about[w] >= SUBJECT_SHARE * df[w]}
    beside = Counter(pair for s in subjects for pair in set(pairwise(s)))
    along = Counter(p for s in subjects for p in combinations(sorted(named & set(s)), 2))
    template = {
        w
        for pairs, share in ((beside, TEMPLATE_SHARE), (along, TOGETHER_SHARE))
        for pair, n in pairs.items()
        for w in pair
        if n >= share * about[w]
    }
    kept = set(df) - common | named - template
    return [[w for w in t if w in kept] for t in terms]


def _warn_if_slow(vecs: list[dict[str, float]]) -> None:
    df = Counter(w for v in vecs for w in v)
    products = sum(n * n for n in df.values()) // 2
    if products > SLOW_PRODUCTS:
        warnings.warn(
            f"grouping {len(vecs)} sessions that share much of their vocabulary: this can take "
            "minutes, and time and memory grow with the square of the sessions; since= groups "
            "fewer",
            stacklevel=3,
        )


def _close_pairs(
    vecs: list[dict[str, float]], *, threshold: float
) -> Iterable[tuple[int, int, float]]:
    """``(i, j, cosine)`` for the pairs at least ``threshold`` alike, scoring only pairs
    that share a term (an inverted index), as sparse dot products."""
    postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
    for i, v in enumerate(vecs):
        for w, x in v.items():
            postings[w].append((i, x))
    for i, v in enumerate(vecs):
        dots: dict[int, float] = defaultdict(float)
        for w, x in v.items():
            for j, y in postings[w]:
                if j > i:
                    dots[j] += x * y
        for j, d in dots.items():
            if d >= threshold:
                yield i, j, d


def _all_pairs(
    n: int, sim: Callable[[int, int], float], *, threshold: float
) -> Iterable[tuple[int, int, float]]:
    for i in range(n):
        for j in range(i + 1, n):
            x = sim(i, j)
            if x >= threshold:
                yield i, j, x


def _average_linkage(
    n: int, pairs: Iterable[tuple[int, int, float]], *, threshold: float
) -> list[list[int]]:
    """Groups of ``range(n)``: merge the two groups most alike on average, while that
    average is at least ``threshold``. ``pairs`` are ``(i, j, similarity)``; a pair not
    given counts as 0.

    >>> pairs = [(0, 1, 0.9), (1, 2, 0.5), (2, 3, 0.1)]
    >>> sorted(map(sorted, _average_linkage(4, pairs, threshold=0.3)))
    [[0, 1], [2], [3]]
    """
    members = {i: [i] for i in range(n)}
    link: dict[int, dict[int, float]] = defaultdict(dict)
    heap = []
    for i, j, x in pairs:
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


def _hash(obj: Any) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()[:16]


def _jaccard(a: Iterable[str], b: Iterable[str]) -> float:
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 0.0


def _match(
    groups: list[list[str]], stored: Mapping[str, dict[str, Any]]
) -> dict[int, str]:
    """Which group (by position) takes which stored topic's id: among the pairs where the
    group keeps at least :data:`MATCH_KEPT` of the topic, the closest pair first (Jaccard),
    a live topic before a dropped one at a tie, then the most shared sessions; each group
    and each topic once. So a big topic that absorbs a small one keeps its own id, a
    dropped topic that returns whole gets its id back, and a dropped topic's old members
    do not pull a live topic's id away. The pairing is greedy, not the best overall. Then a
    renamed topic without a group takes the free one its sessions are at least half of
    (:data:`NAME_KEPT`): when what it had absorbed splits out again, its name stays. Such a
    topic remembers the sessions it had (``anchor``): a group is matched against them too, so
    the name returns to them when they are together again, unless a name in use is on them.
    It remembers them for as long as they are apart, whatever else it grows into meanwhile.

    >>> _match([['a', 'b', 'c', 'x'], ['y']], {'t1': {'members': ['a', 'b', 'c']}, 't2': {'members': ['x']}})
    {0: 't1'}
    """
    holders: dict[str, list[str]] = defaultdict(list)
    for k, t in stored.items():
        for sid in {*(t.get("members") or []), *(t.get("anchor") or [])}:
            holders[sid].append(k)
    candidates = []
    for n, sids in enumerate(groups):
        group = set(sids)
        taken = {  # a name in use keeps its group from a name that would return to it
            k
            for sid in group
            for k in holders.get(sid, ())
            if stored[k].get("name")
            and stored[k].get("active", True)
            and _kept(group, stored[k].get("members") or ()) >= MATCH_KEPT
        }
        for k in sorted({k for sid in group for k in holders.get(sid, ())}):
            dropped = not stored[k].get("active", True)
            anchor = None if taken - {k} else stored[k].get("anchor")
            for held in (stored[k].get("members"), anchor):
                if _kept(group, held or ()) >= MATCH_KEPT:
                    shared = len(group & set(held))
                    closest = -shared / len(group | set(held))
                    candidates.append((closest, dropped, -shared, n, k))
    out: dict[int, str] = {}
    for *_, n, k in sorted(candidates):
        if n not in out and k not in out.values():
            out[n] = k
    unplaced = []
    for n, sids in enumerate(groups):
        if n in out:
            continue
        for k in sorted({k for sid in sids for k in holders.get(sid, ())}):
            topic = stored[k]
            had = set(topic.get("anchor") or topic["members"])
            shared = len(had & set(sids))
            kept = shared / len(had)
            mostly = shared * 2 >= len(set(sids)) and shared >= MIN_MEMBERS
            if topic.get("name") and mostly and kept >= NAME_KEPT:
                unplaced.append((not topic.get("active", True), -kept, n, k))
    for *_, n, k in sorted(unplaced):
        if n not in out and k not in out.values():
            out[n] = k
    return out


def _kept(group: Iterable[str], stored: Iterable[str]) -> float:
    """The share of a stored topic's sessions a new group holds."""
    stored = set(stored)
    return len(set(group) & stored) / len(stored) if stored else 0.0


def _anchor(group: list[str], prior: Mapping[str, Any]) -> list[str]:
    """The sessions a topic had before it was matched to less than :data:`MATCH_KEPT` of them
    (it keeps its name meanwhile); empty while it has them."""
    had = prior.get("anchor") or prior.get("members") or []
    return [] if not had or _kept(group, had) >= MATCH_KEPT else sorted(had)


def _new_id(members: list[str], taken: Iterable[str]) -> str:
    """An id from the members, salted until no stored or chosen topic has it."""
    taken = set(taken)
    seed, n = "|".join(sorted(members)), 0
    while True:
        tid = "t-" + hashlib.sha256(f"{seed}#{n}".encode()).hexdigest()[:10]
        if tid not in taken:
            return tid
        n += 1


def page(
    topic: Mapping[str, Any], members: list[dict[str, Any]], *, items: int = PAGE_ITEMS
) -> str:
    """The markdown page of a topic: what it is about, decisions, what may be open,
    sources. A problem is listed as possibly open when a session left it unsolved and
    no session of the topic solved it.

    >>> print(page({'id': 't-1', 'name': 'CI', 'terms': ['lockfil']},
    ...            [{'sid': 'abcdef123', 'title': 'Fix CI', 'home': 'claude', 'ended_at': '2026-09-01T10:00:00Z',
    ...              'goals': ['unred CI'], 'decisions': ['pin uv'], 'open_questions': ['flaky'], 'solved': ['flaky']}]))
    # CI
    <BLANKLINE>
    1 session, last 2026-09-01. Terms: lockfil.
    <BLANKLINE>
    ## Decisions
    <BLANKLINE>
    - pin uv (`abcdef12`)
    <BLANKLINE>
    ## Possibly open
    <BLANKLINE>
    - none recorded
    <BLANKLINE>
    ## Sources
    <BLANKLINE>
    - `abcdef12` 2026-09-01 Fix CI (claude): unred CI
    <BLANKLINE>
    `astern show <id>` opens a session.
    """
    newest = sorted(members, key=lambda d: (d["ended_at"], d["sid"]), reverse=True)
    solved = {s for d in members for s in d.get("solved") or []}

    def listed(field: str, *, skip: set[str] = frozenset()) -> list[str]:
        out, seen = [], set()
        for d in newest:
            for x in d[field]:
                if x not in seen and _norm(x) not in skip:
                    seen.add(x)
                    out.append(f"- {x} (`{d['sid'][:8]}`)")
        return out[:items] or ["- none recorded"]

    n = len(members)
    last = newest[0]["ended_at"][:10] if newest else ""
    terms = ", ".join(topic.get("terms") or [])
    lines = [f"# {topic.get('name') or topic.get('auto_name') or topic['id']}", ""]
    lines += [f"{n} session{'s' if n != 1 else ''}, last {last}. Terms: {terms}.", ""]
    lines += ["## Decisions", "", *listed("decisions"), ""]
    lines += ["## Possibly open", "", *listed("open_questions", skip=solved)]
    lines += ["", "## Sources", ""]
    for d in newest[:items]:
        goal = f": {d['goals'][0]}" if d["goals"] else ""
        home = f" ({d['home']})" if d["home"] else ""
        lines.append(f"- `{d['sid'][:8]}` {d['ended_at'][:10]} {d['title']}{home}{goal}")
    if n > items:
        lines.append(f"- … and {n - items} more")
    lines += ["", "`astern show <id>` opens a session."]
    return "\n".join(lines)


def _default_write(store: Store) -> Write:
    def write(topic: dict[str, Any], markdown: str) -> None:
        store.pages[topic["id"]] = markdown + "\n"

    return write


def stored_topics(store: Store) -> dict[str, dict[str, Any]]:
    """The stored topics by id (the grouping's own state left out)."""
    return {k: store.topics[k] for k in store.topics if not k.startswith("_")}


def refresh_topics(
    *,
    store: str | Store | None = None,
    write: Write | None = None,
    since: str | None = None,
    threshold: float = DFLT_THRESHOLD,
    embedder: Callable[[list[str]], list[list[float]]] | None = None,
    min_members: int = MIN_MEMBERS,
    max_df: float = MAX_DF,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Group sessions into topics and rewrite the page of every topic that changed.

    ``since`` (an ISO date) keeps sessions that ended after it. Returns the topics, the
    ids whose page was rewritten, and the ids that no longer have enough sessions
    (``dropped``: their record is kept, marked ``active: False``, so a rename survives
    their return). ``dry_run`` groups and returns without storing or writing anything:
    a one-off ``since`` or ``threshold`` would otherwise rewrite the stored topics, and
    the next regular run rewrite them back. When nothing the grouping reads changed
    since the last run (``skipped: True``), nothing is regrouped.
    """
    store = mk_store(store)
    sinks = [_default_write(store), *([write] if write is not None else [])]

    def write_page(topic: dict[str, Any], markdown: str) -> None:
        for sink in sinks:
            sink(topic, markdown)

    docs = _docs(store, since=since)
    params = [since, float(threshold), int(min_members), float(max_df), embedder is None, PAGE_FORMAT, PAGE_ITEMS, GROUPING]  # fmt: skip
    names = {k: t["name"] for k, t in stored_topics(store).items() if t.get("name")}
    inputs = _hash([params, names, [[d[k] for k in sorted(d)] for d in docs]])
    state = store.topics.get(STATE_KEY) or {}
    active = [t for t in stored_topics(store).values() if t.get("active", True)]
    pages_here = all(t["id"] in store.pages for t in active)  # else a removed one returns
    if not dry_run and state.get("inputs") == inputs and pages_here:
        kept = active
        return {"n_sessions": len(docs), "topics": kept, "rewritten": [], "dropped": [], "skipped": True}  # fmt: skip
    floor = float(threshold) * PAIR_FLOOR if len(docs) > EXACT_UP_TO else 0.0

    def grouped(pairs: Iterable[tuple[int, int, float]]) -> list[list[int]]:
        return _average_linkage(len(docs), pairs, threshold=float(threshold))

    vocab = _vocabulary(docs, max_df=float(max_df))
    vecs, idf = _c._tfidf(vocab)
    if embedder is None:
        _warn_if_slow(vecs)
        groups = grouped(_close_pairs(vecs, threshold=floor))
    else:
        sim = _c.pairwise_similarity([d["text"] for d in docs], embedder=embedder)
        groups = grouped(_all_pairs(len(docs), sim, threshold=floor))
    stored = stored_topics(store)
    ordered = sorted(groups, key=lambda g: (-len(g), min(docs[i]["sid"] for i in g)))
    ordered = [g for g in ordered if len(g) >= int(min_members)]
    matched = _match([[docs[i]["sid"] for i in g] for g in ordered], stored)
    taken: set[str] = set(matched.values())
    topics, rewritten = [], []
    for n, idx in enumerate(ordered):
        members = [docs[i] for i in idx]
        sids = [d["sid"] for d in members]
        tid = matched.get(n) or _new_id(sids, [*stored, *taken])
        taken.add(tid)
        prior = stored.get(tid) or {}
        topic = {
            "id": tid,
            "name": prior.get("name") or "",
            "auto_name": " ".join(_theme([vocab[i] for i in idx], idf, n=3)),
            "terms": _theme([vocab[i] for i in idx], idf, n=_c.N_THEME_TERMS),
            "members": sorted(sids),
            "active": True,
            "created_at": prior.get("created_at") or _now(),
            "updated_at": prior.get("updated_at") or _now(),
        }
        if anchor := _anchor(sids, prior):
            topic["anchor"] = anchor
        markdown = page(topic, members)
        topic["digest"] = _hash(
            markdown
        )  # rewritten when the page would read differently
        missing = tid not in store.pages
        if (
            topic["digest"] != prior.get("digest")
            or not prior.get("active", True)
            or missing
        ):
            topic["updated_at"] = _now()
            if not dry_run:
                write_page(topic, markdown)
            rewritten.append(tid)
        if not dry_run:
            store.topics[tid] = topic
        topics.append(topic)
    dropped = [k for k, t in stored.items() if k not in taken and t.get("active", True)]
    if not dry_run:
        for k in dropped:
            store.topics[k] = {**stored[k], "active": False}
        store.topics[STATE_KEY] = {"inputs": inputs, "at": _now()}
    return {
        "n_sessions": len(docs),
        "topics": topics,
        "rewritten": rewritten,
        "dropped": dropped,
        "skipped": False,
    }


def rename(
    topic_id: str, name: str, *, store: str | Store | None = None
) -> dict[str, Any]:
    """Name a topic, the sessions it has now; the name stays with the topic while a group still holds at least half of its sessions and no closer match claims them; when the topic splits, it stays on the part that is mostly its own (:data:`NAME_KEPT`) and returns to the whole when that is together again; a dropped topic keeps it, and gets it back when it returns (``''`` goes back to the automatic one). The page is rewritten at the next :func:`refresh_topics`."""
    store = mk_store(store)
    known = stored_topics(store)
    if topic_id not in known:
        raise KeyError(f"no topic {topic_id!r}; known: {sorted(known)[:20]}")
    t = {**known[topic_id], "name": str(name), "digest": ""}
    t.pop("anchor", None)  # the sessions an earlier name was given to
    store.topics[topic_id] = t
    return t
