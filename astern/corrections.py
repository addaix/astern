"""Corrections the user had to repeat: themes corrected in two or more sessions.

A correction that recurs is a rule that did not stick. This is the *reading* of that: which
subject came back, in which sessions, and, given ``rules=``, whether a rule already covered it.
The *measure*, one value for each week with enough folders, is ``corrections_held`` of ``opsward
weekly``, which counts folders in the log of a write-back hook. It does not depend on how texts
cluster; this module sees what the log cannot, whether two corrections are about the same
thing. So a change in the number is read here, and the count of clusters is not tracked as a
second number. Zero tokens, no API key: it reads the turn store
(prompts the human typed), keeps the ones shaped like a correction or a restated rule
(:data:`CUES`; never a session's first prompt, which is the task statement or a dispatch brief, unless ``first_turns=True``), clusters them by *subject* (the owner rarely says "I already told you";
they restate the rule), and keeps the clusters that span at least ``min_sessions``
distinct sessions.

Clustering is single-linkage over cosine similarity of tf-idf vectors. The vectors are
a seam: pass ``embedder=`` (a callable ``list[str] -> list[list[float]]``, unit-norm
rows) to cluster on real embeddings instead, e.g. ir's local MiniLM.

With ``rules=`` (files or folders of markdown), each cluster is matched to the rule
line that covers it best, the rule is dated from git history (first commit that added
the line; file mtime as fallback) and a cluster whose sessions continue after that date
is flagged ``recurred_after_rule``: the rule exists and the correction came back anyway.

>>> from astern.store import MemoryStore
>>> store = MemoryStore()
>>> for sid, day in (('s1', '01'), ('s2', '05')):
...     store.sessions[sid] = {'session_id': sid, 'cwd': '/p/x', 'kind': 'session'}
...     store.turns[sid] = [{'index': 1, 'uuid': 'u' + sid, 'timestamp': f'2026-11-{day}T10:00:00Z',
...         'user_prompt': 'Always use deferred disclosure in the readme, never dump everything up front'}]
>>> out = corrections(store=store)
>>> out['n_clusters'], out['clusters'][0]['n_sessions']
(1, 2)
"""

from __future__ import annotations

import math
import re
import subprocess
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from astern.store import Store, mk_store
from astern.turns import is_human_prompt

#: Phrases that make a typed prompt correction-shaped: a restated rule, a redirect, a
#: complaint. Lowercase regexes, matched against the lowercased prompt.
CUES = (
    r"\balways\b",
    r"\bnever\b",
    r"\bdon'?t\b",
    r"\bdo not\b",
    r"\bstop\b",
    r"\bas (?:always|usual)\b",
    r"\bi (?:already )?(?:told|said|asked)\b",
    r"\bnot what i\b",
    r"\bfleet rule\b",
    r"\bthat'?s not\b",
)

#: Prompts above this length are briefs or pasted material, not corrections.
MAX_PROMPT_CHARS = 700

#: Prompts below this length carry no subject.
MIN_PROMPT_CHARS = 20

#: Dispatch briefs carry the reply contract; they are agent-written, never corrections.
BRIEF_MARKERS = re.compile(
    r"reply in at most five lines|reply contract|you are worker|your ledger|\bhandoff\b",
    re.IGNORECASE,
)

#: Cosine similarity at or above which two corrections are the same theme.
DFLT_THRESHOLD = 0.3

#: A rule line matches a cluster when it covers at least this share of the cluster's
#: top terms (idf-weighted).
DFLT_RULE_COVERAGE = 0.5

#: How many terms describe a cluster's subject.
N_THEME_TERMS = 6

_STOP = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "he",
        "her",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "just",
        "me",
        "my",
        "no",
        "not",
        "of",
        "on",
        "or",
        "our",
        "out",
        "she",
        "so",
        "some",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "to",
        "too",
        "up",
        "us",
        "was",
        "we",
        "were",
        "what",
        "when",
        "which",
        "who",
        "will",
        "with",
        "would",
        "you",
        "your",
        "dont",
        "don",
        "t",
        "s",
        "ll",
        "re",
        "ve",
        "m",
        "d",
        "use",
        "used",
        "using",
        "make",
        "made",
        "get",
        "got",
        "let",
        "one",
        "all",
        "any",
        "also",
        "more",
        "most",
        "only",
        "other",
        "over",
        "such",
        "very",
        "now",
        "new",
        "always",
        "never",
        "again",
        "stop",
        "should",
        "must",
        "instead",
        "told",
        "said",
        "asked",
        "wrong",
        "want",
        "need",
        "like",
        "please",
        "thanks",
        "thank",
        "yes",
        "ok",
        "okay",
    ]
)


def _terms(text: str) -> list[str]:
    """Content words, lightly stemmed.

    >>> _terms('Always use deferred disclosures!')
    ['deferr', 'disclosur']
    """
    out = []
    for w in re.findall(r"[a-z][a-z_]{2,}", re.sub(r"https?://\S+", " ", text.lower())):
        if w in _STOP:
            continue
        for suf in ("ing", "es", "s", "ed"):
            if w.endswith(suf) and len(w) - len(suf) >= 4:
                w = w[: -len(suf)]
                break
        out.append(w)
    return out


def is_correction(prompt: str, *, cues: Sequence[str] = CUES) -> bool:
    """A typed prompt that reads as a correction or a restated rule.

    >>> is_correction('Please never hardcode paths, as always')
    True
    >>> is_correction('Reply in at most five lines. Always report.')
    False
    >>> is_correction('looks good, thanks for that nice work today')
    False
    """
    p = (prompt or "").strip()
    if not (MIN_PROMPT_CHARS <= len(p) <= MAX_PROMPT_CHARS):
        return False
    if p.startswith("<") or BRIEF_MARKERS.search(p) or not is_human_prompt(p):
        return False
    low = p.lower()
    return any(re.search(c, low) for c in cues)


def _candidates(
    store: Store,
    *,
    project: str | None,
    since_days: float | None,
    cues: Sequence[str],
    first_turns: bool,
) -> list[dict[str, Any]]:
    cutoff = (
        (datetime.now(timezone.utc) - timedelta(days=float(since_days))).isoformat()
        if since_days is not None
        else None
    )
    rows = []
    for sid in store.sessions:
        s = store.sessions[sid]
        if s.get("kind", "session") != "session":
            continue
        cwd = s.get("cwd") or ""
        if project and project not in cwd and project not in (s.get("project") or ""):
            continue
        for t in store.turns.get(sid, []) if sid in store.turns else []:
            ts = t.get("timestamp") or ""
            if cutoff and ts and ts < cutoff:
                continue
            if not first_turns and not t.get("index"):
                continue  # turn 0 is the task statement or a dispatch brief
            if t.get("is_sidechain") or not is_correction(
                t.get("user_prompt") or "", cues=cues
            ):
                continue
            rows.append(
                {
                    "session_id": sid,
                    "date": ts[:10],
                    "timestamp": ts,
                    "cwd": cwd,
                    "turn_index": t.get("index"),
                    "turn_uuid": t.get("uuid"),
                    "text": t["user_prompt"].strip(),
                }
            )
    return rows


def _tfidf(docs: list[list[str]]) -> tuple[list[dict[str, float]], dict[str, float]]:
    df = Counter(w for d in docs for w in set(d))
    n = len(docs)
    idf = {w: math.log((1 + n) / (1 + c)) + 1.0 for w, c in df.items()}
    vecs = []
    for d in docs:
        v = {w: (1 + math.log(c)) * idf[w] for w, c in Counter(d).items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vecs.append({w: x / norm for w, x in v.items()})
    return vecs, idf


def _cos(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(w, 0.0) for w, x in a.items())


def pairwise_similarity(
    texts: list[str],
    *,
    embedder: Callable[[list[str]], list[list[float]]] | None = None,
) -> Callable[[int, int], float]:
    """``sim(i, j)``: cosine of ``texts[i]`` and ``texts[j]``.

    tf-idf over the texts by default; ``embedder`` (unit-norm rows) swaps in real
    embeddings. The two backends sit on different scales (embeddings of same-domain
    sentences are rarely below 0.4), so a threshold belongs to its backend.

    >>> sim = pairwise_similarity(['add edit helper', 'add edit helper', 'cache model'])
    >>> round(sim(0, 1), 2), sim(0, 2) < 0.2
    (1.0, True)
    """
    if embedder is None:
        vecs, _ = _tfidf([_terms(t) for t in texts])
        return lambda i, j: _cos(vecs[i], vecs[j])
    emb = embedder(list(texts))
    return lambda i, j: sum(x * y for x, y in zip(emb[i], emb[j]))


def _cluster(
    rows: list[dict[str, Any]],
    *,
    threshold: float,
    embedder: Callable[[list[str]], list[list[float]]] | None,
) -> tuple[list[list[int]], dict[str, float]]:
    """Single-linkage groups of row indexes; also the idf table (for theme terms)."""
    docs = [_terms(r["text"]) for r in rows]
    _, idf = _tfidf(docs)
    n = len(rows)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    sim = pairwise_similarity([r["text"] for r in rows], embedder=embedder)
    for i in range(n):
        for j in range(i + 1, n):
            if sim(i, j) >= threshold:
                parent[find(i)] = find(j)
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values()), idf


def _theme_terms(
    members: list[dict[str, Any]], idf: dict[str, float], *, n: int = N_THEME_TERMS
) -> list[str]:
    """Terms shared by the most members, ties broken by rarity across the corpus."""
    df = Counter(w for m in members for w in set(_terms(m["text"])))
    ranked = sorted(df, key=lambda w: (-df[w], -idf.get(w, 0.0), w))
    return ranked[:n]


def _iter_rule_files(paths: Iterable[str | Path]) -> Iterable[Path]:
    for p in (Path(x).expanduser() for x in paths):
        if p.is_dir():
            yield from sorted(p.rglob("*.md"))
        elif p.is_file():
            yield p


def _rule_lines(paths: Iterable[str | Path]) -> list[dict[str, Any]]:
    out = []
    for f in _iter_rule_files(paths):
        try:
            lines = f.read_text(errors="replace").splitlines()
        except OSError:
            continue
        for n, line in enumerate(lines, 1):
            text = re.sub(r"^[-*>#\d.\s]+", "", line).strip()
            if len(text) >= MIN_PROMPT_CHARS:
                out.append({"path": str(f), "line": n, "text": text})
    return out


def _rule_date(path: str, text: str) -> str:
    """When the rule line first entered ``path``: git ``-S`` first commit, else mtime."""
    p = Path(path)
    try:
        r = subprocess.run(
            ["git", "log", "--reverse", "--format=%aI", "-S", text, "--", p.name],
            cwd=p.parent,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        first = r.stdout.strip().splitlines()
        if r.returncode == 0 and first:
            return first[0][:10]
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        return datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).date().isoformat()
    except OSError:
        return ""


def match_rule(
    theme: list[str],
    idf: dict[str, float],
    rule_lines: list[dict[str, Any]],
    *,
    coverage: float = DFLT_RULE_COVERAGE,
) -> dict[str, Any] | None:
    """The rule line covering most of a theme's idf weight, if it covers enough.

    >>> rules = [{'path': 'p', 'line': 1, 'text': 'Use deferred disclosure in every readme'}]
    >>> match_rule(['deferred', 'disclosure', 'readme'], {}, rules)['line']
    1
    """
    total = sum(idf.get(w, 1.0) for w in theme) or 1.0
    best, best_score = None, 0.0
    for r in rule_lines:
        words = set(_terms(r["text"]))
        score = sum(idf.get(w, 1.0) for w in theme if w in words) / total
        if score > best_score:
            best, best_score = r, score
    if best is None or best_score < coverage:
        return None
    return {**best, "coverage": round(best_score, 2)}


def corrections(
    *,
    store: str | Store | None = None,
    project: str | None = None,
    since_days: float | None = None,
    min_sessions: int = 2,
    rules: Sequence[str | Path] | None = None,
    threshold: float = DFLT_THRESHOLD,
    embedder: Callable[[list[str]], list[list[float]]] | None = None,
    cues: Sequence[str] = CUES,
    first_turns: bool = False,
    max_quotes: int = 3,
) -> dict[str, Any]:
    """Themes the user corrected in at least ``min_sessions`` distinct sessions.

    Reads only the turn store (``astern sync`` first). Each cluster carries its theme
    terms, session count, dates, session ids, cwds, and a few short quotes with the
    turn they came from. With ``rules`` (files or folders of markdown), also the rule
    covering the theme, its date, and ``recurred_after_rule``.
    """
    store = mk_store(store)
    since_days = float(since_days) if since_days is not None else None
    rows = _candidates(
        store, project=project, since_days=since_days, cues=cues, first_turns=first_turns
    )
    if not rows:
        return {"n_candidates": 0, "n_clusters": 0, "clusters": []}
    groups, idf = _cluster(rows, threshold=float(threshold), embedder=embedder)
    rule_lines = _rule_lines(rules) if rules else []
    clusters = []
    for g in groups:
        members = sorted((rows[i] for i in g), key=lambda r: r["timestamp"])
        sids = list(dict.fromkeys(m["session_id"] for m in members))
        if len(sids) < int(min_sessions):
            continue
        theme = _theme_terms(members, idf)
        c = {
            "theme": theme,
            "n_sessions": len(sids),
            "n_corrections": len(members),
            "first": members[0]["date"],
            "last": members[-1]["date"],
            "dates": sorted({m["date"] for m in members}),
            "session_ids": sids,
            "cwds": sorted({m["cwd"] for m in members if m["cwd"]}),
            "quotes": [
                {
                    "session_id": m["session_id"],
                    "date": m["date"],
                    "turn_index": m["turn_index"],
                    "turn_uuid": m["turn_uuid"],
                    "text": m["text"][:240],
                }
                for m in members[:max_quotes]
            ],
        }
        if rules:
            rule = match_rule(theme, idf, rule_lines)
            if rule:
                rule["date"] = _rule_date(rule["path"], rule["text"])
                after = sorted(
                    {m["session_id"] for m in members if m["date"] > rule["date"]}
                )
                c["rule"] = rule
                c["recurred_after_rule"] = bool(after) and bool(rule["date"])
                c["sessions_after_rule"] = len(after)
            else:
                c["rule"] = None
                c["recurred_after_rule"] = False
        clusters.append(c)
    clusters.sort(key=lambda c: (-c["n_sessions"], c["last"]), reverse=False)
    clusters.sort(key=lambda c: -c["n_sessions"])
    return {
        "n_candidates": len(rows),
        "n_clusters": len(clusters),
        "n_recurred_after_rule": sum(1 for c in clusters if c.get("recurred_after_rule")),
        "clusters": clusters,
    }
