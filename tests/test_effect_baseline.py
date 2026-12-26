"""``effect`` when the time just before the fix has no hit, and the small cases around a
second close: marked by hand, ruled out, or a close date that is none."""

from datetime import timedelta

import pytest
from test_effect import NOW, _store, _ts
from test_effect_second_close import CID, Issues, _comment_failed, _later_sessions

from astern import effect as E
from astern.recurring import candidate_mark


def _long_ago(st, *, hits=6, sessions=40):
    """Sessions 30 to 70 days ago, the first of them with the pattern, which was mined then."""
    for k in range(sessions):
        sid, at = f"old{k}", _ts(70 - k)
        st.sessions[sid] = {"session_id": sid, "kind": "session", "started_at": at}
        if k < hits:
            evidence = {"fingerprint": "fp", "turn_index": 0, "turn_uuid": "u", "at": at}
            st.findings[f"rewrites/{sid}"] = [
                {"kind": "inline_script", "evidence": evidence}
            ]
    st.candidates[CID] = {
        **st.candidates[CID],
        "first_seen": _ts(60),
        "window_days": 30,
        "evidence": [{"at": _ts(66)}, {"at": _ts(5)}],
    }
    return st


def _effect(st, gh=None, **kw):
    gh = gh or Issues({"5": _ts(10)})
    kw = {"now": NOW, "min_sessions_after": 5, **kw}
    return E.effect(store=st, gh=gh, **kw)


def test_the_baseline_is_the_mined_period_when_the_window_before_has_no_hit():
    st, bodies = _long_ago(_store(0, 0)), []
    issues = Issues({"5": _ts(10)})

    def gh(args):
        bodies.extend(args[args.index("--body") + 1 :] if "--body" in args else [])
        return issues(args)

    (v,) = _effect(st, gh)["verdicts"]
    assert (v["verdict"], v["baseline"]) == ("verified", "mined")
    # 40 old sessions and the 10 of the window before the close, 6 of them with the pattern
    assert (v["before"]["n_sessions"], v["before"]["n_sessions_hit"]) == (50, 6)
    assert v["baseline_since"] == _ts(90)  # 30 days before it was first stored
    assert "whole period since it was found, from 2026-09-05" in bodies[0]


def test_a_window_with_hits_stays_the_baseline():
    (v,) = _effect(_long_ago(_store(6, 1)))["verdicts"]
    assert (v["verdict"], v["baseline"]) == ("verified", "window")
    assert v["before"]["n_sessions"] == 10


def test_a_pattern_still_there_after_the_fix_recurs_against_the_mined_period():
    (v,) = _effect(_long_ago(_store(0, 5)))["verdicts"]
    assert (v["verdict"], v["baseline"]) == ("recurred", "mined")


def test_a_pattern_never_seen_before_its_fix_recurs_and_says_so():
    st, gh = _store(0, 3), Issues({"5": _ts(10)})
    (v,) = _effect(st, gh)["verdicts"]
    assert (v["verdict"], v["baseline"]) == ("recurred", "window")
    assert gh.sent("reopen") == ["5"]
    assert "No baseline" in E._comment(st.candidates[CID], v)


def test_evidence_after_the_close_starts_no_baseline():
    st = _store(0, 0)
    st.candidates[CID] = {**st.candidates[CID], "evidence": [{"at": _ts(5)}, {}]}
    (v,) = _effect(st)["verdicts"]
    assert (v["verdict"], v["baseline"]) == ("inconclusive", "window")


@pytest.mark.parametrize("hits, status", [((6, 1), "verified"), ((0, 0), "closed")])
def test_one_marked_filed_and_closed_again_is_measured_again(hits, status):
    st = _store(*hits)
    _effect(st)
    assert st.candidates[CID]["status"] == status
    first = st.candidates[CID]["effect"]["verdict"]
    candidate_mark(CID, "filed", store=st)
    _later_sessions(st)
    out = _effect(st, Issues({"5": _ts(-0.5)}), now=NOW + timedelta(days=8))
    assert out["synced"]["closed"] == 1 and len(out["verdicts"]) == 1
    assert [e["verdict"] for e in st.candidates[CID]["past_effects"]] == [first]


def test_a_verdict_stored_without_its_close_date_counts_for_the_candidates_own():
    st = _store(6, 1)
    _effect(st)
    c = st.candidates[CID]
    del c["effect"]["closed_at"]
    st.candidates[CID] = c
    candidate_mark(CID, "filed", store=st)
    assert _effect(st)["verdicts"] == []


def test_a_verified_one_ruled_out_before_its_comment_gets_none():
    st = _comment_failed(6, 1)
    assert st.candidates[CID]["status"] == "verified"
    gh = Issues({"5": _ts(9)})
    gh.reason = "NOT_PLANNED"
    _effect(st, gh)
    assert st.candidates[CID]["status"] == "noise"
    assert gh.sent("comment") == []


@pytest.mark.parametrize("status", ["noise", "verified"])
def test_one_marked_by_hand_is_not_moved_by_an_unsent_verdict(status):
    st = _comment_failed(5, 5)
    candidate_mark(CID, status, store=st)
    _effect(st, Issues({"5": _ts(9)}))
    assert st.candidates[CID]["status"] == status


def test_an_issue_ruled_out_with_the_same_close_date_is_not_measured():
    st = _store(5, 5)
    assert _effect(st, min_sessions_after=500)["waiting"]
    gh = Issues({"5": _ts(10)})
    gh.reason = "NOT_PLANNED"
    out = _effect(st, gh)
    assert out["verdicts"] == [] and out["synced"]["noise"] == 1
    assert st.candidates[CID]["status"] == "noise"


def test_one_marked_closed_by_hand_is_measured_though_its_issue_was_not_planned():
    st = _store(5, 5)
    candidate_mark(CID, "closed", store=st)
    st.candidates[CID] = {**st.candidates[CID], "closed_at": _ts(9.5)}
    gh = Issues({"5": _ts(10)})
    gh.reason = "NOT_PLANNED"
    assert [v["verdict"] for v in _effect(st, gh)["verdicts"]] == ["recurred"]


@pytest.mark.parametrize("closed_at", ["soon", 12])
def test_a_close_date_that_is_none_is_an_error_of_its_own(closed_at):
    st = _store(5, 5)
    good = st.candidates[CID]
    bad = {**good, "id": "a-bad", "issue": None, "status": "closed"}
    st.candidates["a-bad"] = {**bad, "closed_at": closed_at}
    out = _effect(st)
    assert [e["id"] for e in out["errors"]] == ["a-bad"]
    assert "closed_at" in out["errors"][0]["error"]
    assert [v["id"] for v in out["verdicts"]] == [CID]
