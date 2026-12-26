"""``propose``: triage new ``recurring`` candidates and file them where they belong.

A candidate list nobody reads is the same as no list. For each of the top K ``new``
candidates, one headless judge call (the ``judge=`` seam; default Sonnet) decides:

- ``component_gap``  code to write once (a function, a CLI verb, a seam);
- ``setup_gap``      a skill, rule, hook or routing document failed to fire or to route;
- ``inferred_rule``  a behavioural rule nobody stated (goes to a human; never installed);
- ``noise``          not a pattern worth acting on. Recorded on the candidate and
                     never judged again.

The judge is tool-less (see :mod:`astern.judge`): instead of letting it explore, this
module hands it what an explorer would have fetched — the evidence turns' text, and the
open issues of the target repository that already mention the pattern.

**One pattern, one issue.** Fingerprints differ per file shape, so one underlying pattern
can arrive as several candidates. After judging, candidates of the same kind whose
judged title, need and proposal read alike *and* that hit the same sessions, with the same
signal, kind and owning repository (:func:`group_alike`: tf-idf cosine, or the
``embedder=`` seam, at ``merge_threshold``) become one group: one issue in the owner of
its highest-scoring member, listing the others; the others are marked ``merged`` (with
``merged_into`` and the issue link) so a second run files nothing, and the group's
detector specs are kept together in ``detectors`` so ``effect`` measures the whole
pattern. ``merge_threshold`` above 1 turns grouping off.

A candidate that only appears in a later run is checked against the candidates already
``filed`` (their judged verdicts are **anchors**, compared pair by pair under the
same rule). One that joins an anchor's group files nothing: it is marked ``merged`` into
the anchor, its detector joins the anchor's ``detectors``, and a comment on the existing
issue (the ``comment=`` seam) says so. The comment carries only counts, never evidence.

Filing is a separate step through ``ge file-batch``: one batch per repository, label
``mined``, the candidate id as the idempotency key *and* as a hidden marker in the body
(so a lost map file cannot file a pattern twice). At most ``max_issues`` per run; the
remaining candidates stay ``new`` for the next run.

**Privacy.** Target repositories may be public. :func:`propose` sends a public, an
unverifiable or an outside repository nothing: what is meant for one is filed in
``private_repo`` instead, titled ``[owner/repo] ...``, for a human to promote. A body
carries ``astern show`` pointers and the signature because it stays private
(:func:`render_issue` with ``private=False`` leaves them out), and every body passes
``openloops.egress.scrub`` (home paths rewritten, credentials raise).

Seams (keyword arguments): ``judge``, ``file`` (a callable ``(repo, records) -> {key: url}``),
``visibility`` (a callable ``repo -> 'public'|'private'``), ``owner_of`` (a callable
``(kind, verdict, candidate) -> repo``), ``open_issues`` (a callable
``(repo, terms) -> [str]``), ``comment`` (a callable ``(issue_url, body) -> None``).

>>> classify_prompt_key = 'x'
>>> marker('rewrite-abc')
'<!-- astern-candidate:rewrite-abc -->'
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from astern.recurring import _iso, _now
from astern.store import Store, mk_store

KINDS = ("component_gap", "setup_gap", "inferred_rule", "noise")
DFLT_MODEL = "sonnet"
DFLT_MAX_ISSUES = 5
DFLT_TOP_K = 10
DFLT_SETUP_REPO = "thorwhalen/my_skills"
#: Where a finding about a public or foreign repository goes instead: private, titled ``[owner/repo] ...``.
DFLT_PRIVATE_REPO = "thorwhalen/_private-issues"
#: Only these owners' repositories receive a direct issue; anything else is redirected.
DFLT_OWNERS = (
    "thorwhalen",
    "reeleehq",
    "i2mint",
    "addaix",
    "Trufflepig-Travel",
)
#: Cosine (tf-idf) of the judged texts above which two candidates may be one pattern...
DFLT_MERGE_THRESHOLD = 0.3
#: ...when also at least this share of the smaller one's sessions is shared...
DFLT_MERGE_OVERLAP = 0.5
#: ...and a group never holds more than this many candidates.
DFLT_MAX_GROUP = 6
DFLT_MIN_SESSIONS = 5
DFLT_PER_REPO = 3
DFLT_OPEN_MINED_LIMIT = 10
LABEL = "mined"
MAX_EVIDENCE_TURNS = 3
SNIPPET_CHARS = 700

SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"enum": list(KINDS)},
        "title": {"type": "string", "description": "imperative, generic, under 90 chars"},
        "need": {
            "type": "string",
            "description": "what any user of the target would want, generic",
        },
        "proposal": {
            "type": "string",
            "description": "smallest change that removes the pattern",
        },
        "done_when": {"type": "string"},
        "home": {
            "type": "string",
            "description": "package or repo that should own it, '' if unsure",
        },
        "reason": {"type": "string", "description": "one sentence: why this kind"},
    },
    "required": ["kind", "reason"],
}

SYSTEM = (
    "You triage recurring patterns mined from many coding-agent sessions. Decide whether a "
    "pattern is a component gap (code that should exist once), a setup gap (a skill, rule, "
    "hook or routing document that should have prevented it), an inferred rule (a "
    "behavioural rule nobody stated), or noise (a normal, harmless repetition). Prefer "
    "noise when the evidence shows ordinary work. Write title/need/proposal generically: "
    "what any user of the target repository would want; never names of people, clients or "
    "private projects. Answer with JSON only."
)


#: a candidate's id, as :mod:`astern.recurring` makes it
_ID = re.compile(r"[a-z_]+-[0-9a-f]{10}")


def marker(candidate_id: str) -> str:
    return f"<!-- astern-candidate:{candidate_id} -->"


#: The opening line of a fenced code block (in a list item too), and how :func:`render_issue` starts the line
#: above the markers.
_FENCE_RE = re.compile(
    r"(?: {0,3}(?:[-*+]|\d+[.)])(?= ))* {0,3}(?P<fence>`{3,}(?=[^`]*$)|~{3,})"
)
_FILED_BY = "_Filed by `astern propose`"


def _outside_code(lines: list[str]) -> tuple[list[str], bool]:
    """The lines outside fenced code blocks, and whether every fence that opens is closed.
    One that never closes is no block: its lines count as text."""
    out, never_closed = [], {}
    i = 0
    while i < len(lines):
        if opened := _FENCE_RE.match(lines[i]):
            fence = opened["fence"]
            closing = re.compile(rf" {{0,3}}{fence}{fence[0]}*\s*")
            if len(fence) < never_closed.get(fence[0], len(fence) + 1):
                after = range(i + 1, len(lines))
                end = next((j for j in after if closing.fullmatch(lines[j])), None)
                if end is not None:
                    i = end + 1
                    continue
                never_closed[fence[0]] = len(fence)
        out.append(lines[i])
        i += 1
    return out, not never_closed


def _has_marker(body: str, candidate_id: str) -> bool:
    """Whether an issue was filed for a candidate: a line outside a code block starts with
    its marker, as :func:`render_issue` writes it, or with other markers before it. One quoted in a sentence or a code block is
    not it. Half a fence in the text above our own lines hides nothing below them.

    >>> m = marker("rewrite-abc")
    >>> bodies = (f"text\\n{m}", f"see {m}", f"```\\n{m}\\n```", f"```\\nhalf\\n{m}")
    >>> [_has_marker(b, "rewrite-abc") for b in bodies]
    [True, False, False, True]
    """
    others = r"(?:<!-- astern-candidate:\S+ -->\s*)*"
    own = re.compile(
        rf"(?: {{0,3}}{others}|{re.escape(_FILED_BY)}.*){re.escape(marker(candidate_id))}"
    )
    lines = body.split("\n")
    if any(own.match(line) for line in _outside_code(lines)[0]):
        return True
    filed = [n for n, line in enumerate(lines) if line.startswith(_FILED_BY)]
    if not filed:
        return False
    # an issue quoted whole in a block leaves the end of that block here, a fence of its own
    below, whole = _outside_code(lines[filed[-1] :])
    return whole and any(own.match(line) for line in below)


def _matching_calls(cand: dict[str, Any], turn: dict[str, Any], chars: int) -> list[str]:
    """The turn's tool calls that actually carry the pattern (else its first three)."""
    from astern.lenses.commands import fingerprint, heredoc_body
    from astern.recurring import _command_key

    det, calls = cand.get("detector", {}), turn.get("tools") or []
    texts = [(tc, tc.get("input_text") or tc.get("digest") or "") for tc in calls]

    def hit(tc, text):
        if det.get("signal") == "rewrite":
            return fingerprint(heredoc_body(text) or text) == det.get("key")
        if det.get("signal") in ("error", "retry"):
            return _command_key(tc.get("name", ""), tc.get("digest", "")) == det.get(
                "key"
            )
        return False

    chosen = [t for tc, t in texts if hit(tc, t)] or [t for _, t in texts[:3]]
    return [t[:chars] for t in chosen[:2]]


def _turn_snippets(
    store: Store, cand: dict[str, Any], *, n=MAX_EVIDENCE_TURNS, chars=SNIPPET_CHARS
) -> list[dict[str, Any]]:
    out = []
    for ev in cand.get("evidence", [])[-n:]:
        sid = ev.get("session_id")
        turns = store.turns.get(sid) if sid in store.turns else None
        t = next((t for t in turns or [] if t.get("index") == ev.get("turn_index")), None)
        if not t:
            continue
        out.append(
            {
                "session_id": sid,
                "turn_index": ev.get("turn_index"),
                "user": (t.get("user_prompt") or "")[:chars],
                "assistant": (t.get("assistant_summary") or "")[:chars],
                "tool_calls": _matching_calls(cand, t, chars),
            }
        )
    return out


def _terms(cand: dict[str, Any]) -> list[str]:
    det = cand.get("detector", {})
    if det.get("terms"):
        return list(det["terms"])[:5]
    return re.findall(r"[A-Za-z_]{4,}", cand.get("signature", ""))[:4]


def build_prompt(
    cand: dict[str, Any], snippets: list[dict[str, Any]], related: list[str]
) -> str:
    rel = "\n".join(f"- {r}" for r in related) or "(none found)"
    ev = json.dumps(snippets, indent=1)[:6000]
    return (
        f"Pattern signal: {cand['signal']}\nSignature: {cand.get('signature', '')}\n"
        f"Seen in {cand['n_sessions']} sessions, {cand['n_hits']} times; mean tokens per hit "
        f"turn {cand.get('mean_tokens')}; score {cand.get('score')}.\n"
        "Note: the signature is only the first line; the pattern is the SAME SHAPE of tool call or "
        "script with quoted strings and digits normalized away, so different file names across "
        "sessions are expected. Judge the shape in 'tool_calls', not the surrounding prose.\n"
        f"Evidence turns:\n{ev}\n\nOpen issues that may already cover it:\n{rel}\n\n"
        "Classify it and, unless noise, describe the fix generically."
    )


def _gh_json(*args: str):
    r = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None


def default_visibility(repo: str) -> str:
    """``'private'`` only when GitHub says so; anything else (including failure) is public."""
    d = _gh_json("repo", "view", repo, "--json", "visibility")
    return (
        "private" if d and str(d.get("visibility", "")).lower() == "private" else "public"
    )


def default_open_issues(repo: str, terms: list[str]) -> list[str]:
    if not terms:
        return []
    d = _gh_json(
        "issue",
        "list",
        "-R",
        repo,
        "--state",
        "all",
        "--search",
        " ".join(terms),
        "--limit",
        "5",
        "--json",
        "number,title,body",
    )
    # a candidate id lives in the body's hidden marker, not in the title: show it, last
    lines = []
    for i in d or []:
        marked = [t for t in terms if _has_marker(i.get("body") or "", t)]
        line = f"#{i['number']} {i['title']}"
        if not marked and any(_ID.fullmatch(t) and line.endswith(t) for t in terms):
            line += " (in the title only)"
        lines.append(" ".join([line, *marked]))
    return lines


def _git_remote_repo(path: str) -> str | None:
    if not path or not os.path.isdir(path):
        return None
    r = subprocess.run(
        ["git", "-C", path, "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
        check=False,
    )
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", r.stdout.strip())
    return m.group(1) if r.returncode == 0 and m else None


def _registry() -> dict[str, str]:
    pth = os.environ.get("PTH_FILEPATH")
    if not pth or not os.path.exists(pth):
        return {}
    paths = [
        ln.strip()
        for ln in Path(pth).read_text().splitlines()
        if ln.strip() and not ln.startswith("#")
    ]
    return {Path(p).name: p for p in paths}


def default_owner_of(
    store: Store, *, setup_repo: str = DFLT_SETUP_REPO
) -> Callable[..., Any]:
    """Setup gaps and inferred rules → ``setup_repo``; component gaps → the named package's
    checkout's remote, else the repo of the evidence sessions' dominant working directory."""

    def owner_of(kind: str, verdict: dict[str, Any], cand: dict[str, Any]) -> str | None:
        if kind in ("setup_gap", "inferred_rule"):
            return setup_repo
        home = (verdict.get("home") or "").strip()
        reg = _registry()
        if home:
            hit = home if "/" in home else _git_remote_repo(reg.get(home, ""))
            if hit:
                return hit
        cwds = Counter(
            (store.sessions[s].get("cwd") or "")
            for s in cand.get("sessions", [])
            if s in store.sessions
        )
        for cwd, _ in cwds.most_common(3):
            top = (
                subprocess.run(
                    ["git", "-C", cwd, "rev-parse", "--show-toplevel"],
                    capture_output=True,
                    text=True,
                    check=False,
                ).stdout.strip()
                if os.path.isdir(cwd)
                else ""
            )
            repo = _git_remote_repo(top)
            if repo:
                return repo
        return None

    return owner_of


def _overlap(a: dict[str, Any], b: dict[str, Any]) -> float:
    """Share of the smaller candidate's sessions that the other one also hit."""
    x, y = set(a.get("sessions") or ()), set(b.get("sessions") or ())
    return len(x & y) / min(len(x), len(y)) if x and y else 0.0


def group_alike(
    items: list[tuple[dict[str, Any], dict[str, Any]]],
    *,
    threshold: float = DFLT_MERGE_THRESHOLD,
    min_overlap: float = DFLT_MERGE_OVERLAP,
    max_group: int = DFLT_MAX_GROUP,
    embedder: Callable[[list[str]], list[list[float]]] | None = None,
    key: Callable[[dict[str, Any], dict[str, Any]], object] = lambda cand, verdict: None,
) -> list[list[tuple[dict[str, Any], dict[str, Any]]]]:
    """Group judged ``(candidate, verdict)`` pairs that describe one pattern.

    Wording alone cannot tell "a safe edit helper for files" from "a safe edit helper
    for git commits" (the same words) nor the same pattern in two file shapes (other
    words), so two candidates merge only when **all** of these hold: the same ``kind``,
    the same detector ``signal`` and the same ``key(cand, verdict)`` (the caller passes
    the owning repository), their sessions overlap by ``min_overlap`` of the smaller
    set (the same sessions doing it two ways), and the judge's title, need and proposal
    are alike (cosine at ``threshold``; ``embedder`` swaps tf-idf for embeddings, whose
    scale is higher). A candidate joins a group only if it is similar to **every**
    member (no chaining), and groups hold at most ``max_group``. Each group is ordered by
    score, highest first (its first member files); groups keep the order of their best.

    >>> v = lambda t: {'kind': 'component_gap', 'title': t, 'proposal': t}
    >>> c = lambda i, s, ses: {'id': i, 'score': s, 'signal': 'rewrite', 'sessions': ses}
    >>> g = group_alike([(c('a', 5, ['s1', 's2']), v('Add a safe file edit helper')),
    ...                  (c('b', 9, ['s2', 's3']), v('Add a safe file edit helper command')),
    ...                  (c('c', 1, ['s9']), v('Add a safe file edit helper tool'))])
    >>> [[x[0]['id'] for x in grp] for grp in g]
    [['b', 'a'], ['c']]
    """
    from astern.corrections import pairwise_similarity

    texts = [
        " ".join(str(v.get(k) or "") for k in ("title", "need", "proposal"))
        for _, v in items
    ]
    text_sim = pairwise_similarity(texts, embedder=embedder)
    order = sorted(range(len(items)), key=lambda i: -items[i][0].get("score", 0))

    def alike(i: int, j: int) -> bool:
        (ci, vi), (cj, vj) = items[i], items[j]
        return (
            vi["kind"] == vj["kind"]
            and ci.get("signal") == cj.get("signal")
            and key(ci, vi) == key(cj, vj)
            and _overlap(ci, cj) >= float(min_overlap)
            and text_sim(i, j) >= float(threshold)
        )

    groups: list[list[int]] = []
    for i in order:
        for g in groups:
            if len(g) < int(max_group) and all(alike(i, j) for j in g):
                g.append(i)
                break
        else:
            groups.append([i])
    return [[items[i] for i in g] for g in groups]


def render_issue(
    cand: dict[str, Any],
    verdict: dict[str, Any],
    *,
    private: bool,
    merged: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """The record ``ge file-batch`` takes: key, title, body, labels. Scrubbed.

    ``merged``: the other candidates of the group this issue stands for. Each gets a
    hidden marker (so a lost map file cannot file it again) and one evidence line.
    """
    from openloops.egress import scrub

    kind = verdict["kind"]
    head = (
        "Component"
        if kind == "component_gap"
        else "Setup"
        if kind == "setup_gap"
        else "Rule"
    )
    title = f"{head}: {verdict.get('title') or cand.get('signature', '')[:80]}"
    lines = [
        f"**{(verdict.get('need') or '').strip()}**" if verdict.get("need") else "",
        "",
        "**Proposal (shape open)**",
        (verdict.get("proposal") or "").strip(),
        "",
        f"**Done when**: {(verdict.get('done_when') or 'the pattern stops recurring in later sessions').strip()}",
        "",
        "**Evidence**",
        (
            f"Seen in {cand['n_sessions']} sessions ({cand['n_hits']} times, signal `{cand['signal']}`); "
            f"mean {cand.get('mean_tokens')} tokens per affected turn, score {cand.get('score')}. "
            f"Mined candidate `{cand['id']}`; its detector is re-run after the fix to check the pattern fell."
        ),
    ]
    for m in merged or []:
        lines += [
            "",
            (
                f"Also judged the same pattern: candidate `{m['id']}` "
                f"({m['n_sessions']} sessions, {m['n_hits']} times, signal `{m['signal']}`)."
            ),
        ]
    if private:
        lines += ["", f"Signature: `{cand.get('signature', '')[:160]}`", ""]
        lines += [
            f"- `astern show {e['session_id'][:8]}` turn {e['turn_index']}"
            for e in cand.get("evidence", [])[:MAX_EVIDENCE_TURNS]
        ]
    lines += [
        "",
        f"{_FILED_BY} ({verdict['kind'].replace('_', ' ')}): {verdict.get('reason', '')}_",
        marker(cand["id"]),
        *(marker(m["id"]) for m in merged or []),
    ]
    labels = [LABEL] + (["inferred-rule"] if kind == "inferred_rule" else [])
    return {
        "key": cand["id"],
        "title": scrub(title, where=cand["id"]),
        "body": scrub("\n".join(lines), where=cand["id"]),
        "labels": labels,
    }


def default_open_mined(repo: str) -> int:
    d = _gh_json(
        "issue",
        "list",
        "-R",
        repo,
        "--state",
        "open",
        "--label",
        LABEL,
        "--limit",
        "100",
        "--json",
        "number",
    )
    return len(d or [])


def ge_file(repo: str, records: list[dict[str, Any]], *, map_dir: Path) -> dict[str, str]:
    """File with ``ge file-batch`` (idempotent through its map file); return ``{key: url}``."""
    subprocess.run(
        [
            "gh",
            "label",
            "create",
            LABEL,
            "-R",
            repo,
            "--force",
            "--color",
            "BFD4F2",
            "--description",
            "mined by astern",
        ],
        capture_output=True,
        check=False,
    )
    map_dir.mkdir(parents=True, exist_ok=True)
    rec_path = map_dir / f"{repo.replace('/', '__')}.json"
    rec_path.write_text(json.dumps(records, indent=1))
    map_path = rec_path.with_suffix(".filed.json")
    r = subprocess.run(
        ["ge", "file-batch", str(rec_path), repo, "--map-file", str(map_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode != 0 and not map_path.exists():
        raise RuntimeError(
            f"ge file-batch failed for {repo}: {r.stderr.strip() or r.stdout.strip()}"
        )
    m = json.loads(map_path.read_text()) if map_path.exists() else {}
    entries = m.get("issues", m) if isinstance(m, dict) else {}
    out = {}
    for key, v in entries.items():
        n = v.get("number") if isinstance(v, dict) else v
        out[key] = f"https://github.com/{repo}/issues/{n}" if n else ""
    return out


def default_comment(issue_url: str, body: str) -> None:
    """Comment on an existing issue with ``gh``; raises when it fails."""
    r = subprocess.run(
        ["gh", "issue", "comment", issue_url, "--body", body],
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode != 0:
        raise RuntimeError(f"gh issue comment failed: {r.stderr.strip()[:200]}")


def render_anchor_comment(anchor: dict[str, Any], joined: list[dict[str, Any]]) -> str:
    """The comment for an issue already filed: counts only, plus a marker per candidate."""
    from openloops.egress import scrub

    lines = [
        f"Also judged the same pattern as candidate `{anchor['id']}`, seen later:",
        "",
        *(
            f"- candidate `{m['id']}` ({m['n_sessions']} sessions, {m['n_hits']} times, "
            f"signal `{m['signal']}`, score {round(float(m.get('score') or 0), 2)})"
            for m in joined
        ),
        "",
        "_Added by `astern propose`: its detector now counts toward this pattern._",
        *(marker(m["id"]) for m in joined),
    ]
    return scrub("\n".join(lines), where=anchor["id"])


def _merge_into(
    store: Store, primary_id: str, others: list[dict[str, Any]], url: str
) -> None:
    """Record a filed group: the primary keeps every member's detector; members point at it."""
    if not others:
        return
    primary = store.candidates[primary_id]
    primary["detectors"] = list(primary.get("detectors") or [primary["detector"]])
    for m in others:
        if m["detector"] not in primary["detectors"]:
            primary["detectors"].append(m["detector"])
    store.candidates[primary_id] = primary
    for m in others:
        rec = store.candidates[m["id"]]
        rec.update(
            status="merged",
            merged_into=primary_id,
            issue=url,
            note=f"merged into {primary_id}",
        )
        store.candidates[m["id"]] = rec


def _issue_of(cid: str, repo: str, lines: list[str]) -> str | None:
    """The issue ``cid`` was filed as: the first numbered one of ``lines`` (what
    ``open_issues`` gave for it) that ends with the id, where :func:`default_open_issues`
    puts the id of a marker in the body. One that only names the id is not it."""
    for line in lines:
        number = re.match(r"#(\d+)\b", line)
        if number and line.endswith(f" {cid}"):
            return f"https://github.com/{repo}/issues/{number[1]}"
    return None


def _mark_already_filed(store: Store, cand: dict[str, Any], url: str, repo: str) -> None:
    """Record that ``cand`` was filed as the issue ``url`` of ``repo``. An issue is one
    pattern: when a stored candidate is that issue's already (closed or not), ``cand`` is merged into it."""
    from astern.recurring import candidate_mark

    for i in store.candidates:
        other = store.candidates[i]
        if (
            i != cand["id"]
            and other.get("status") != "merged"
            and other.get("issue") == url
        ):
            return _merge_into(store, i, [cand], url)
    own = store.candidates[cand["id"]]
    own["owner_repo"] = repo  # later runs anchor on it
    store.candidates[cand["id"]] = own
    note = "its issue existed already"
    candidate_mark(cand["id"], "filed", issue=url, note=note, store=store)


def _join_filed(
    ready: list[tuple[dict[str, Any], dict[str, Any]]],
    filed: list[dict[str, Any]],
    *,
    owners_of: dict[str, str],
    owner_of: Callable[..., Any],
    store: Store,
    dry_run: bool,
    comment: Callable[..., Any],
    anchored: list[dict[str, Any]],
    errors: list[dict[str, Any]],
    threshold: float,
    min_overlap: float,
    embedder: Callable[..., Any] | None,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Attach judged ``ready`` pairs to the filed candidate (an anchor) they read alike to.

    Each attached candidate is merged into its anchor and one comment per anchor says so
    (a dry run only reports); the pairs that matched no anchor are returned for grouping.
    An anchor is compared only after the cheap checks (kind, signal, owner, sessions),
    pair by pair with the same rule as :func:`group_alike`, so a new candidate cannot be
    kept from its anchor by other new candidates taking the group's places.
    """
    anchors = []
    for a in filed:
        if a.get("verdict") and a.get("issue") and a.get("detector"):
            repo = a.get("owner_repo") or owner_of(a["verdict"]["kind"], a["verdict"], a)
            if repo:
                anchors.append((a, a["verdict"], repo))
    joined: dict[str, list[dict[str, Any]]] = {}
    rest = []
    for cand, verdict in ready:
        for a, a_verdict, repo in anchors:
            if (
                a_verdict["kind"] == verdict["kind"]
                and a.get("signal") == cand.get("signal")
                and repo == owners_of[cand["id"]]
                and _overlap(a, cand) >= float(min_overlap)
                and len(
                    group_alike(
                        [(a, a_verdict), (cand, verdict)],
                        threshold=threshold,
                        min_overlap=min_overlap,
                        max_group=2,
                        embedder=embedder,
                        key=lambda c, v: repo,
                    )
                )
                == 1
            ):
                joined.setdefault(a["id"], []).append(cand)
                break
        else:
            rest.append((cand, verdict))
    for a, _, _ in anchors:
        members = joined.get(a["id"])
        if not members:
            continue
        if not dry_run:
            try:
                comment(a["issue"], render_anchor_comment(a, members))
            except Exception as e:  # noqa: BLE001  the candidates stay new for the next run
                errors.append({"id": a["id"], "error": f"{type(e).__name__}: {e}"[:200]})
                continue
            _merge_into(store, a["id"], members, a["issue"])
        anchored.append(
            {"id": a["id"], "issue": a["issue"], "merged": [m["id"] for m in members]}
        )
    return rest


def propose(
    *,
    top_k: int = DFLT_TOP_K,
    max_issues: int = DFLT_MAX_ISSUES,
    model: str = DFLT_MODEL,
    dry_run: bool = False,
    setup_repo: str = DFLT_SETUP_REPO,
    private_repo: str = DFLT_PRIVATE_REPO,
    owners: tuple[str, ...] = DFLT_OWNERS,
    min_sessions: int = DFLT_MIN_SESSIONS,
    per_repo: int = DFLT_PER_REPO,
    open_mined_limit: int = DFLT_OPEN_MINED_LIMIT,
    store: str | Store | None = None,
    judge: Callable[..., Any] | None = None,
    file: Callable[..., Any] | None = None,
    visibility: Callable[..., Any] = default_visibility,
    owner_of: Callable[..., Any] | None = None,
    open_issues: Callable[..., Any] = default_open_issues,
    open_mined: Callable[..., Any] | None = None,
    merge_threshold: float = DFLT_MERGE_THRESHOLD,
    merge_overlap: float = DFLT_MERGE_OVERLAP,
    max_group: int = DFLT_MAX_GROUP,
    embedder: Callable[..., Any] | None = None,
    comment: Callable[..., Any] = default_comment,
) -> dict[str, Any]:
    """Judge the top ``top_k`` new candidates seen in at least ``min_sessions`` sessions;
    file at most ``max_issues`` issues.

    All ``top_k`` are judged before anything is filed, because candidates the judge
    describes alike are filed as one issue (see the module docstring).

    Backpressure instead of a bare cap: a candidate needs ``min_sessions``; at most
    ``per_repo`` issues per repository per run; no filing into a repository already
    holding ``open_mined_limit`` open ``mined`` issues. A repository that is public, or
    owned outside ``owners``, receives nothing: the issue goes to ``private_repo``
    titled ``[owner/repo] ...`` with the full evidence, for a human to promote.

    ``dry_run`` judges and writes the records but files nothing and marks nothing filed
    (noise verdicts are still recorded: they cost tokens and are not worth buying twice).

    A candidate whose issue exists already (its marker is in the body) is not filed again:
    it becomes ``filed``, linked to that issue, and stops taking one of the ``top_k``.

    A new candidate judged alike to one already ``filed`` is not filed: it is merged into
    that one and ``comment(issue_url, body)`` is called (``anchored`` in the result).
    """
    from astern.recurring import candidate_mark, candidates
    from astern.tools import _mk_claude_judge

    store = mk_store(store)
    top_k, max_issues = int(top_k), int(max_issues)
    judge = judge or _mk_claude_judge(model=model, effort=None)
    owner_of = owner_of or default_owner_of(store, setup_repo=setup_repo)
    file = file or (lambda repo, recs: ge_file(repo, recs, map_dir=store.root / "filed"))
    pending: dict[str, list[dict[str, Any]]] = {}
    judged, noise, errors, skipped_dup, tokens = 0, 0, [], 0, 0
    queued: list[dict[str, Any]] = []
    owner_for: dict[
        str, str
    ] = {}  # primary id -> its owning repository (not where it is filed)
    members: dict[
        str, list[dict[str, Any]]
    ] = {}  # primary id -> the candidates merged into it
    open_mined = open_mined or default_open_mined
    ready: list[tuple[dict[str, Any], dict[str, Any]]] = []
    owners_of: dict[str, str] = {}
    eligible = [
        c
        for c in candidates(status="new", top=10**9, store=store)
        if (c.get("n_sessions") or 0) >= int(min_sessions)
        and (c.get("verdict") or {}).get("kind") != "noise"
    ]
    for cand in eligible[: max(top_k, 0)]:
        verdict = cand.get("verdict")
        if verdict is None:
            # first pass: owner of a component gap is unknown until judged, so look up
            # related issues in the setup repo only (the cheap, always-valid scope)
            related = open_issues(setup_repo, _terms(cand))
            j = judge(
                build_prompt(cand, _turn_snippets(store, cand), related),
                schema=SCHEMA,
                system=SYSTEM,
            )
            tokens += sum(
                int(v or 0)
                for v in (j.usage or {}).values()
                if isinstance(v, (int, float))
            )
            judged += 1
            if j.error or not isinstance(j.data, dict) or j.data.get("kind") not in KINDS:
                errors.append(
                    {"id": cand["id"], "error": j.error or "unparseable verdict"}
                )
                continue
            verdict = j.data
            cand["verdict"] = {**verdict, "model": j.model, "judged_at": _iso(_now())}
            store.candidates[cand["id"]] = cand
        if verdict["kind"] == "noise":
            noise += 1
            candidate_mark(
                cand["id"], "noise", note=verdict.get("reason", ""), store=store
            )
            continue
        repo = owner_of(verdict["kind"], verdict, cand)
        if not repo:
            errors.append({"id": cand["id"], "error": "no owning repository resolved"})
            continue
        owners_of[cand["id"]] = repo
        ready.append((cand, verdict))
    # those an earlier run filed without recording it come first: the others may join them
    found: dict[str, list[str]] = {}
    unfiled = []
    for cand, verdict in ready:
        cid, repo = cand["id"], owners_of[cand["id"]]
        found[cid] = open_issues(repo, [cid])
        if url := _issue_of(cid, repo, found[cid]):
            skipped_dup += 1
            if not dry_run:
                _mark_already_filed(store, cand, url, repo)
        else:
            unfiled.append((cand, verdict))
    ready = unfiled
    anchored: list[dict[str, Any]] = []
    if ready:
        ready = _join_filed(
            ready,
            candidates(status="filed", top=10**9, store=store),
            owners_of=owners_of,
            owner_of=owner_of,
            store=store,
            dry_run=dry_run,
            comment=comment,
            anchored=anchored,
            errors=errors,
            threshold=merge_threshold,
            min_overlap=merge_overlap,
            embedder=embedder,
        )
    for group in group_alike(
        ready,
        threshold=merge_threshold,
        min_overlap=merge_overlap,
        max_group=max_group,
        embedder=embedder,
        key=lambda c, v: owners_of[c["id"]],
    ):
        if len(queued) >= max_issues:
            break
        (cand, verdict), others = group[0], [c for c, _ in group[1:]]
        repo = owners_of[cand["id"]]
        ids = [cand["id"], *(m["id"] for m in others)]
        if any(i in t for i in ids for t in found[i]):  # an issue names one of them
            skipped_dup += 1
            continue
        vis = visibility(repo)
        target, shown = repo, repo
        if vis != "private" or repo.split("/")[0] not in owners:
            target = private_repo  # public or foreign: keep the evidence private, let a human promote it
        if len(pending.get(target, [])) >= int(per_repo) or open_mined(target) >= int(
            open_mined_limit
        ):
            continue
        try:
            rec = render_issue(
                cand,
                verdict,
                private=True if target == private_repo else vis == "private",
                merged=others,
            )
        except Exception as e:  # noqa: BLE001  a credential in one snippet must not stop the run
            errors.append({"id": cand["id"], "error": f"{type(e).__name__}: {e}"[:200]})
            candidate_mark(
                cand["id"],
                "noise",
                note="egress scrub refused this evidence",
                store=store,
            )
            continue
        if target != repo:
            rec["title"] = f"[{shown}] {rec['title']}"
        pending.setdefault(target, []).append(rec)
        members[cand["id"]] = others
        owner_for[cand["id"]] = repo
        queued.append(
            {
                "id": cand["id"],
                "repo": target,
                "for": shown,
                "kind": verdict["kind"],
                "title": rec["title"],
                "merged": [m["id"] for m in others],
            }
        )
    filed = []
    if not dry_run:
        for repo, recs in pending.items():
            urls = file(repo, recs)
            for rec in recs:
                url = urls.get(rec["key"])
                if url:
                    # members first: a run that dies between the two leaves the
                    # primary ``new``, and ``ge`` adopts its issue again by key
                    _merge_into(store, rec["key"], members.get(rec["key"], []), url)
                    own = store.candidates[rec["key"]]
                    own["owner_repo"] = owner_for[rec["key"]]  # later runs anchor on it
                    store.candidates[rec["key"]] = own
                    candidate_mark(rec["key"], "filed", issue=url, store=store)
                    filed.append(
                        {
                            "id": rec["key"],
                            "repo": repo,
                            "issue": url,
                            "merged": [m["id"] for m in members.get(rec["key"], [])],
                        }
                    )
    return {
        "dry_run": dry_run,
        "judged": judged,
        "noise": noise,
        "tokens": tokens,
        "duplicates_skipped": skipped_dup,
        "queued": queued,
        "filed": filed,
        "anchored": anchored,
        "errors": errors,
        "records": pending if dry_run else None,
    }
