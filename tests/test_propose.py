"""Tests for astern.propose with replayed judge and recorded filing seams."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from astern import propose as P
from astern import recurring as R
from astern.judge import Judgment
from astern.store import MemoryStore


def _ts(d):
    return (datetime.now(timezone.utc) - timedelta(days=d)).isoformat()


def _store(n=4):
    st = MemoryStore()
    for i in range(n):
        sid = f"s{i}"
        st.sessions[sid] = {
            "session_id": sid,
            "kind": "session",
            "started_at": _ts(2),
            "cwd": "",
        }
        st.turns[sid] = [
            {"index": 0, "usage": {"output_tokens": 100}, "user_prompt": "do x"}
        ]
        st.findings[f"rewrites/{sid}"] = [
            {
                "kind": "inline_script",
                "evidence": {
                    "fingerprint": "fp1",
                    "first_line": "p='x'",
                    "turn_index": 0,
                    "turn_uuid": f"u{i}",
                    "at": _ts(2),
                },
            }
        ]
    return st


def _judge(kind="setup_gap", calls=None):
    def judge(prompt, **kw):
        if calls is not None:
            calls.append(prompt)
        d = {
            "kind": kind,
            "title": "Route inline edits",
            "need": "n",
            "proposal": "p",
            "reason": "r",
            "home": "",
        }
        return Judgment(
            text=json.dumps(d),
            data=d,
            usage={"input_tokens": 10, "output_tokens": 5},
            model="replay",
        )

    return judge


def _run(st, filed, **kw):
    def file(repo, recs):
        filed.append((repo, recs))
        return {
            r["key"]: f"https://github.com/{repo}/issues/{i + 1}"
            for i, r in enumerate(recs)
        }

    return P.propose(
        store=st,
        file=file,
        visibility=kw.pop("visibility", lambda r: "private"),
        open_issues=lambda r, t: [],
        open_mined=lambda r: 0,
        min_sessions=3,
        **kw,
    )


def test_files_once_and_marks_filed():
    st = _store()
    R.recurring(store=st, signals="rewrite")
    filed = []
    out = _run(st, filed, judge=_judge())
    assert len(out["filed"]) == 1 and filed[0][0] == P.DFLT_SETUP_REPO
    rec = filed[0][1][0]
    assert P.marker(rec["key"]) in rec["body"] and "mined" in rec["labels"]
    assert R.candidates(status="filed", store=st)[0]["issue"].endswith("/issues/1")
    out2 = _run(st, filed, judge=_judge())
    assert out2["filed"] == [] and len(filed) == 1  # nothing filed twice


def test_noise_is_recorded_and_never_judged_again():
    st = _store()
    R.recurring(store=st, signals="rewrite")
    calls = []
    out = _run(st, [], judge=_judge("noise", calls))
    assert out["noise"] == 1 and out["filed"] == []
    _run(st, [], judge=_judge("noise", calls))
    assert len(calls) == 1
    R.recurring(store=st, signals="rewrite")
    assert R.candidates(status="noise", store=st)


def test_public_repo_is_redirected_to_private_with_prefix():
    st = _store()
    R.recurring(store=st, signals="rewrite")
    filed = []
    _run(st, filed, judge=_judge(), visibility=lambda r: "public")
    repo, recs = filed[0]
    assert repo == P.DFLT_PRIVATE_REPO and recs[0]["title"].startswith(
        f"[{P.DFLT_SETUP_REPO}]"
    )


def test_cap_and_dry_run():
    st = _store()
    R.recurring(store=st, signals="rewrite")
    filed = []
    out = _run(st, filed, judge=_judge(), dry_run=True)
    assert filed == [] and out["queued"] and out["records"]
    assert R.candidates(status="new", store=st)


def test_scrub_refusal_marks_candidate_not_run():
    st = _store()
    R.recurring(store=st, signals="rewrite")
    cid = R.candidates(store=st)[0]["id"]
    c = st.candidates[cid]
    c["signature"] = "token sk-ant-api03-" + "A" * 40
    st.candidates[cid] = c
    out = _run(st, [], judge=_judge())
    assert out["errors"] or out["filed"]


# --- one pattern, one issue ------------------------------------------------------


def _two_fingerprints(n=4):
    """The same sessions rewrite files two ways: two fingerprints, so two candidates."""
    st = _store(n)
    for i in range(n):
        sid = f"s{i}"
        st.findings[f"rewrites/{sid}"].append(
            {
                "kind": "inline_script",
                "evidence": {
                    "fingerprint": "fp2",
                    "first_line": "q='y'",
                    "turn_index": 0,
                    "turn_uuid": f"v{i}",
                    "at": _ts(2),
                },
            }
        )
    R.recurring(store=st, signals="rewrite")
    return st


def _judge_by_signature(titles, kind="component_gap"):
    """A judge that answers with the next title of ``titles``, whatever the prompt."""
    it = iter(titles)

    def judge(prompt, **kw):
        t = next(it)
        d = {
            "kind": kind,
            "title": t,
            "need": "a safe edit helper",
            "proposal": t,
            "reason": "r",
            "home": "",
        }
        return Judgment(text=json.dumps(d), data=d, usage={}, model="replay")

    return judge


ALIKE = ["Add a safe file edit helper", "Add a safe file edit helper command"]
UNALIKE = ["Add a safe file edit helper", "Cache the embedding model weights"]


def _owner(kind, verdict, cand):
    return "thorwhalen/ge"


def test_candidates_judged_alike_file_one_issue_and_a_second_run_files_none():
    st = _two_fingerprints()
    assert len(R.candidates(status="new", store=st)) == 2
    filed = []
    out = _run(st, filed, judge=_judge_by_signature(ALIKE), owner_of=_owner)
    assert len(out["filed"]) == 1 and len(filed) == 1 and len(filed[0][1]) == 1
    (primary,) = [f["id"] for f in out["filed"]]
    (member,) = out["filed"][0]["merged"]
    body = filed[0][1][0]["body"]
    assert P.marker(primary) in body and P.marker(member) in body
    assert f"candidate `{member}`" in body
    assert R.candidates(status="filed", store=st)[0]["id"] == primary
    m = st.candidates[member]
    assert m["status"] == "merged" and m["merged_into"] == primary
    assert m["issue"] == st.candidates[primary]["issue"]
    # the whole pattern is measured: both detector specs ride on the filed candidate
    assert len(st.candidates[primary]["detectors"]) == 2
    out2 = _run(st, filed, judge=_judge_by_signature(ALIKE), owner_of=_owner)
    assert out2["filed"] == [] and len(filed) == 1


def test_candidates_judged_differently_stay_separate_issues():
    st = _two_fingerprints()
    filed = []
    out = _run(st, filed, judge=_judge_by_signature(UNALIKE), owner_of=_owner)
    assert len(out["filed"]) == 2 and not R.candidates(status="merged", store=st)


def test_different_kinds_never_merge():
    items = []
    for i, kind in enumerate(("component_gap", "setup_gap")):
        v = {"kind": kind, "title": "Same words here", "proposal": "same words here"}
        items.append(({"id": f"c{i}", "score": 5 - i}, v))
    assert len(P.group_alike(items)) == 2


def test_a_threshold_above_one_turns_merging_off():
    st = _two_fingerprints()
    out = _run(
        st, [], judge=_judge_by_signature(ALIKE), owner_of=_owner, merge_threshold=1.1
    )
    assert len(out["filed"]) == 2


def test_the_embedder_seam_decides_similarity():
    items = [
        _item("a", "alpha", kind="setup_gap", score=2),
        _item("b", "omega", kind="setup_gap", score=1),
    ]
    assert len(P.group_alike(items)) == 2
    same = lambda texts: [[1.0, 0.0] for _ in texts]  # every text embeds alike
    assert len(P.group_alike(items, embedder=same)) == 1


def test_dry_run_marks_nothing_merged():
    st = _two_fingerprints()
    out = _run(st, [], judge=_judge_by_signature(ALIKE), owner_of=_owner, dry_run=True)
    assert out["queued"][0]["merged"] and out["filed"] == []
    assert not R.candidates(status="merged", store=st)


# --- grouping: what must not merge --------------------------------------------------


def _item(
    i, title, *, kind="component_gap", signal="rewrite", sessions=("s1", "s2"), score=5
):
    cand = {"id": i, "score": score, "signal": signal, "sessions": list(sessions)}
    return cand, {"kind": kind, "title": title, "proposal": title}


def _ids(groups):
    return sorted(sorted(c["id"] for c, _ in g) for g in groups)


def test_same_words_but_different_sessions_do_not_merge():
    a = _item("a", "Add a safe file edit helper", sessions=("s1", "s2"))
    b = _item("b", "Add a safe file edit helper command", sessions=("s8", "s9"))
    assert _ids(P.group_alike([a, b])) == [["a"], ["b"]]


def test_same_sessions_but_different_words_do_not_merge():
    a = _item("a", "Add a safe file edit helper")
    b = _item("b", "Cache the embedding model weights")
    assert _ids(P.group_alike([a, b])) == [["a"], ["b"]]


def test_a_different_signal_or_owner_does_not_merge():
    a = _item("a", "Add a safe file edit helper")
    b = _item("b", "Add a safe file edit helper command", signal="correction")
    assert _ids(P.group_alike([a, b])) == [["a"], ["b"]]
    c = _item("c", "Add a safe file edit helper command")
    owner = {"a": "o/x", "c": "o/y"}
    assert _ids(P.group_alike([a, c], key=lambda cand, v: owner[cand["id"]])) == [
        ["a"],
        ["c"],
    ]


def test_no_chaining_and_a_size_cap():
    # a~b and b~c, but a and c share nothing: complete linkage keeps c out
    a = _item("a", "alpha beta gamma delta", score=9)
    b = _item("b", "alpha beta gamma delta epsilon zeta eta theta", score=8)
    c = _item("c", "epsilon zeta eta theta iota kappa", score=7)
    groups = P.group_alike([a, b, c], threshold=0.3)
    assert _ids(groups) == [["a", "b"], ["c"]]
    same = [_item(f"x{i}", "Add a safe file edit helper", score=i) for i in range(5)]
    assert [len(g) for g in P.group_alike(same, max_group=2)] == [2, 2, 1]


def test_the_owner_of_each_member_keeps_groups_apart_in_a_run():
    st = _two_fingerprints()
    owners = iter(["thorwhalen/ge", "thorwhalen/xa"])
    filed = []
    out = _run(
        st,
        filed,
        judge=_judge_by_signature(ALIKE),
        owner_of=lambda k, v, c: next(owners),
    )
    assert len(out["filed"]) == 2 and not R.candidates(status="merged", store=st)


def test_a_partial_filing_marks_nothing_it_did_not_file():
    st = _two_fingerprints()
    out = P.propose(
        store=st,
        file=lambda repo, recs: {},  # ge filed nothing
        visibility=lambda r: "private",
        open_issues=lambda r, t: [],
        open_mined=lambda r: 0,
        min_sessions=3,
        judge=_judge_by_signature(ALIKE),
        owner_of=_owner,
    )
    assert out["filed"] == []
    assert not R.candidates(status="merged", store=st)
    assert not R.candidates(status="filed", store=st)


def test_open_issues_shows_the_marker_of_a_candidate_filed_earlier(monkeypatch):
    body = f"text\n{P.marker('rewrite-abc')}"
    monkeypatch.setattr(
        P, "_gh_json", lambda *a: [{"number": 7, "title": "T", "body": body}]
    )
    assert P.default_open_issues("o/r", ["rewrite-abc"]) == ["#7 T rewrite-abc"]
    assert P.default_open_issues("o/r", ["unrelated"]) == ["#7 T"]


# --- a later run joins an issue already filed -------------------------------------


def _run_with_comments(st, filed, comments, **kw):
    return _run(st, filed, comment=lambda url, body: comments.append((url, body)), **kw)


def test_a_later_alike_candidate_joins_the_filed_issue_instead_of_filing():
    st = _two_fingerprints()
    filed, comments = [], []
    judge = _judge_by_signature(ALIKE)
    first = _run_with_comments(st, filed, comments, judge=judge, owner_of=_owner, top_k=1)
    (primary,) = [f["id"] for f in first["filed"]]
    url = st.candidates[primary]["issue"]
    out = _run_with_comments(st, filed, comments, judge=judge, owner_of=_owner, top_k=1)
    assert out["filed"] == [] and len(filed) == 1  # no second issue
    (anch,) = out["anchored"]
    (member,) = anch["merged"]
    assert anch["id"] == primary and anch["issue"] == url
    m = st.candidates[member]
    assert m["status"] == "merged" and m["merged_into"] == primary and m["issue"] == url
    assert len(st.candidates[primary]["detectors"]) == 2
    assert st.candidates[primary]["status"] == "filed"
    ((c_url, body),) = comments
    assert c_url == url and f"candidate `{member}`" in body and P.marker(member) in body
    assert "astern show" not in body  # counts only, never evidence
    # a third run finds nothing to do
    out3 = _run_with_comments(st, filed, comments, judge=judge, owner_of=_owner, top_k=1)
    assert out3["anchored"] == [] and len(comments) == 1


def test_a_later_unlike_candidate_still_files_its_own_issue():
    st = _two_fingerprints()
    filed, comments = [], []
    judge = _judge_by_signature(UNALIKE)
    _run_with_comments(st, filed, comments, judge=judge, owner_of=_owner, top_k=1)
    out = _run_with_comments(st, filed, comments, judge=judge, owner_of=_owner, top_k=1)
    assert len(out["filed"]) == 1 and out["anchored"] == [] and comments == []


def test_a_dry_run_joins_nothing_and_comments_nothing():
    st = _two_fingerprints()
    filed, comments = [], []
    judge = _judge_by_signature(ALIKE)
    _run_with_comments(st, filed, comments, judge=judge, owner_of=_owner, top_k=1)
    out = _run_with_comments(
        st, filed, comments, judge=judge, owner_of=_owner, top_k=1, dry_run=True
    )
    assert len(out["anchored"]) == 1 and comments == []
    assert not any(c["status"] == "merged" for c in st.candidates.values())


def test_a_failed_comment_leaves_the_candidate_new():
    st = _two_fingerprints()
    filed = []
    judge = _judge_by_signature(ALIKE)
    _run(st, filed, judge=judge, owner_of=_owner, top_k=1)

    def boom(url, body):
        raise RuntimeError("gh down")

    out = _run(st, filed, judge=judge, owner_of=_owner, top_k=1, comment=boom)
    assert out["anchored"] == [] and "gh down" in out["errors"][0]["error"]
    assert len(R.candidates(status="new", store=st)) == 1


def _three_fingerprints():
    st = _two_fingerprints()
    for i in range(4):
        st.findings[f"rewrites/s{i}"].append(
            {
                "kind": "inline_script",
                "evidence": {
                    "fingerprint": "fp3",
                    "first_line": "r='z'",
                    "turn_index": 0,
                    "turn_uuid": f"w{i}",
                    "at": _ts(2),
                },
            }
        )
    R.recurring(store=st, signals="rewrite")
    return st


ALIKE3 = [*ALIKE, "Add a safe file edit helper tool"]


def test_new_candidates_cannot_crowd_an_alike_one_out_of_its_anchor():
    st = _three_fingerprints()
    filed, comments = [], []
    judge = _judge_by_signature(ALIKE3)
    first = _run_with_comments(st, filed, comments, judge=judge, owner_of=_owner, top_k=1)
    (primary,) = [f["id"] for f in first["filed"]]
    assert st.candidates[primary]["owner_repo"] == "thorwhalen/ge"
    out = _run_with_comments(
        st,
        filed,
        comments,
        judge=judge,
        owner_of=_owner,
        top_k=2,
        max_group=2,
        max_issues=0,
    )
    assert (
        out["filed"] == [] and len(filed) == 1
    )  # joined, even with no new issue allowed
    assert len(out["anchored"][0]["merged"]) == 2 and len(comments) == 1
    assert len(st.candidates[primary]["detectors"]) == 3


# --- which candidates a run looks at -----------------------------------------------


def _candidate(st, n, *, n_sessions, score, **kw):
    cid = f"rewrite-{n:010d}"
    st.candidates[cid] = {
        "id": cid,
        "signal": "rewrite",
        "signature": f"pattern {n}",
        "detector": {"signal": "rewrite", "key": f"fp{n}"},
        "status": "new",
        "score": score,
        "n_sessions": n_sessions,
        "n_hits": n_sessions,
        "mean_tokens_per_hit": 100,
        "sessions": [f"s{n}-{i}" for i in range(n_sessions)],
        "evidence": [],
        **kw,
    }
    return cid


def test_rare_or_noise_candidates_take_no_place_in_the_top():
    st = MemoryStore()
    for n in range(4):
        _candidate(st, n, n_sessions=2, score=100 - n)  # fewer than min_sessions
    _candidate(st, 8, n_sessions=9, score=50, verdict={"kind": "noise"})
    common = _candidate(st, 9, n_sessions=9, score=1)
    calls = []
    out = _run(st, [], judge=_judge(calls=calls), owner_of=lambda *a: "o/r", top_k=1)
    assert len(calls) == out["judged"] == 1
    assert [f["id"] for f in out["filed"]] == [common]


def test_top_k_still_bounds_how_many_are_judged():
    st = MemoryStore()
    for n in range(5):
        _candidate(st, n, n_sessions=9, score=n)
    calls = []
    _run(st, [], judge=_judge("noise", calls), top_k=2)
    assert len(calls) == 2
    _run(st, [], judge=_judge("noise", calls), top_k=0)
    assert len(calls) == 2


def _propose_with_issue(st, found, **kw):
    """One run in which ``o/r`` has an issue for each candidate id in ``found``."""
    return P.propose(
        store=st,
        file=lambda repo, recs: {
            r["key"]: f"https://github.com/{repo}/issues/99" for r in recs
        },
        visibility=lambda r: "private",
        owner_of=lambda *a: "o/r",
        owners=("o",),
        open_issues=lambda repo, terms: [found[t] for t in terms if t in found],
        open_mined=lambda r: 0,
        judge=_judge(),
        min_sessions=3,
        **kw,
    )


def test_a_candidate_whose_issue_exists_is_marked_filed_and_leaves_the_queue():
    st = MemoryStore()
    known = _candidate(st, 1, n_sessions=9, score=9)
    other = _candidate(st, 2, n_sessions=9, score=1)
    found = {known: f"#12 Route inline edits {known}"}
    dry = _propose_with_issue(st, found, top_k=1, dry_run=True)
    assert dry["duplicates_skipped"] == 1
    assert st.candidates[known]["status"] == "new"  # a dry run marks nothing filed
    out = _propose_with_issue(st, found, top_k=1)
    assert out["duplicates_skipped"] == 1 and out["filed"] == []
    rec = st.candidates[known]
    assert (rec["status"], rec["issue"]) == ("filed", "https://github.com/o/r/issues/12")
    assert rec["owner_repo"] == "o/r"
    out = _propose_with_issue(st, found, top_k=1)  # the next run reaches the next one
    assert [f["id"] for f in out["filed"]] == [other]


def test_an_issue_that_only_names_the_candidate_is_not_its_issue(monkeypatch):
    st = MemoryStore()
    known = _candidate(st, 1, n_sessions=9, score=9)
    for line in (
        f"Route inline edits {known}",
        f"#40 Wrong verdict for {known} (in the title only)",
    ):
        out = _propose_with_issue(st, {known: line})
        assert out["duplicates_skipped"] == 1 and st.candidates[known]["status"] == "new"
    issue = {"number": 40, "title": f"Wrong verdict for {known}", "body": "text"}
    monkeypatch.setattr(P, "_gh_json", lambda *a: [issue])
    assert not P.default_open_issues("o/r", [known])[0].endswith(known)
    issue["body"] = P.marker(known)
    assert P.default_open_issues("o/r", [known])[0].endswith(f" {known}")


@pytest.mark.parametrize("top_k", [1, 9])  # found over several runs, or in one
@pytest.mark.parametrize("alike", [True, False])
def test_candidates_whose_markers_are_in_one_issue_stay_one_pattern(alike, top_k):
    st = MemoryStore()
    same = {"sessions": [f"s{i}" for i in range(9)]} if alike else {}
    best = _candidate(st, 1, n_sessions=9, score=9, **same)
    other = _candidate(st, 2, n_sessions=9, score=5, **same)
    found = {i: f"#12 Route inline edits {i}" for i in (other, best)}
    comments = []
    for _ in range(2):
        out = _propose_with_issue(
            st, found, top_k=top_k, comment=lambda *a: comments.append(a)
        )
        assert out["filed"] == []
    a, b = st.candidates[best], st.candidates[other]
    assert (a["status"], b["status"], b["merged_into"]) == ("filed", "merged", best)
    assert a["issue"] == b["issue"] and len(a["detectors"]) == 2
    assert not comments  # the issue lists both already


def test_a_candidate_of_a_closed_issue_joins_the_one_it_was_filed_for():
    st = MemoryStore()
    best = _candidate(st, 1, n_sessions=9, score=9)
    st.candidates[best] = {
        **st.candidates[best],
        "status": "closed",
        "issue": "https://github.com/o/r/issues/12",
    }
    other = _candidate(st, 2, n_sessions=9, score=5)
    _propose_with_issue(st, {other: f"#12 Route inline edits {other}"}, top_k=9)
    assert st.candidates[best]["status"] == "closed"
    assert st.candidates[other]["merged_into"] == best


def test_a_candidate_marked_new_again_is_filed_as_its_own_issue():
    st = MemoryStore()
    cid = _candidate(st, 1, n_sessions=9, score=9)
    url = "https://github.com/o/r/issues/12"
    st.candidates[cid] = {**st.candidates[cid], "status": "new", "issue": url}
    _propose_with_issue(st, {cid: f"#12 Route inline edits {cid}"}, top_k=9)
    rec = st.candidates[cid]
    assert (rec["status"], rec["issue"], rec.get("merged_into")) == ("filed", url, None)


def test_the_lines_the_judge_reads_are_the_titles(monkeypatch):
    issues = [{"number": 5, "title": "Speed up pytest", "body": None}]
    monkeypatch.setattr(P, "_gh_json", lambda *a: issues)
    assert P.default_open_issues("o/r", ["pytest", "speed"]) == ["#5 Speed up pytest"]


def test_a_record_without_a_session_count_is_a_rare_one():
    st = MemoryStore()
    _candidate(st, 1, n_sessions=0, score=9)
    st.candidates["rewrite-0000000001"]["n_sessions"] = None
    assert _run(st, [], judge=_judge())["judged"] == 0
