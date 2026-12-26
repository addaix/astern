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
    assert "the longer period it was found in, from 2026-09-05 on" in bodies[0]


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


def test_the_mined_period_is_the_one_of_the_first_run():
    """A later run over a shorter window does not shorten it."""
    st = _long_ago(_store(0, 1), hits=20)
    st.candidates[CID] = {
        **st.candidates[CID], "mined_since": _ts(70), "first_seen": _ts(40), "window_days": 7,
    }  # fmt: skip
    (v,) = _effect(st)["verdicts"]
    assert (v["verdict"], v["baseline_since"]) == ("verified", _ts(70))


def test_a_merged_group_was_found_when_its_first_member_was():
    st = _long_ago(_store(0, 1), hits=20)
    first = {**st.candidates[CID], "id": "member", "status": "merged"}
    st.candidates["member"] = {**first, "merged_into": CID, "issue": None}
    st.candidates[CID] = {**st.candidates[CID], "first_seen": _ts(12), "window_days": 1}
    (v,) = _effect(st)["verdicts"]
    assert (v["verdict"], v["baseline"]) == ("verified", "mined")


def test_a_mined_period_without_a_hit_is_no_baseline():
    (v,) = _effect(_long_ago(_store(0, 0), hits=0))["verdicts"]
    assert (v["verdict"], v["baseline"]) == ("inconclusive", "window")
    assert v["baseline_since"] == _ts(20)


@pytest.mark.parametrize("after, verdict", [(1, "recurred"), (0, "inconclusive")])
def test_what_an_earlier_fix_removed_is_no_baseline_for_a_later_one(after, verdict):
    """Many hits long ago, a fix that worked, none until a second close, then ``after``."""
    st = _long_ago(_store(0, after), hits=20)
    worked = {"verdict": "verified", "closed_at": _ts(25)}
    st.candidates[CID] = {**st.candidates[CID], "past_effects": [worked]}
    (v,) = _effect(st)["verdicts"]
    assert v["verdict"] == verdict
    st = _long_ago(_store(0, after), hits=20)
    failed = {"verdict": "recurred", "closed_at": _ts(25)}  # it removed nothing
    st.candidates[CID] = {**st.candidates[CID], "past_effects": [failed]}
    assert _effect(st)["verdicts"][0]["verdict"] == "verified"


def test_the_window_before_a_later_fix_starts_at_the_earlier_one():
    st = _store(6, 1)  # the hits before are 15 to 16.5 days old
    worked = {"verdict": "verified", "closed_at": _ts(14)}
    st.candidates[CID] = {**st.candidates[CID], "past_effects": [worked]}
    st.sessions["between"] = {"session_id": "b", "kind": "session", "started_at": _ts(12)}
    (v,) = _effect(st)["verdicts"]
    assert v["baseline_since"] == _ts(14) and v["before"]["n_sessions"] == 1
    assert v["verdict"] == "recurred"


@pytest.mark.parametrize("mined", [True, False])
def test_a_hit_with_no_session_to_count_it_by_is_no_rate(mined):
    """Its session started before the window, and none started in it."""
    st = _store(1, 1)
    for k in range(10):
        st.sessions[f"before{k}"] = {**st.sessions[f"before{k}"], "started_at": _ts(200)}
    if mined:
        _long_ago(st, hits=20)
    (v,) = _effect(st)["verdicts"]
    wanted = ("verified", "mined") if mined else ("inconclusive", "window")
    assert (v["verdict"], v["baseline"]) == wanted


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


def test_one_marked_closed_by_hand_with_an_unsent_verdict_is_not_ruled_out():
    st = _comment_failed(5, 5)
    candidate_mark(CID, "closed", store=st)
    st.candidates[CID] = {**st.candidates[CID], "closed_at": _ts(9.5)}
    gh = Issues({"5": _ts(10)})
    gh.reason = "NOT_PLANNED"
    assert [v["verdict"] for v in _effect(st, gh)["verdicts"]] == ["recurred"]


def test_an_inconclusive_verdict_stays_when_its_issue_is_ruled_out_later():
    st = _store(0, 0)
    _effect(st)
    gh = Issues({"5": _ts(10)})
    gh.reason = "NOT_PLANNED"
    assert _effect(st, gh)["synced"]["noise"] == 0
    assert st.candidates[CID]["effect"]["verdict"] == "inconclusive"


@pytest.mark.parametrize("closed_at", ["soon", 12, "0001-01-01", "9999-12-31"])
def test_a_close_date_that_is_none_is_an_error_of_its_own(closed_at):
    st = _store(5, 5)
    good = st.candidates[CID]
    bad = {**good, "id": "a-bad", "issue": None, "status": "closed"}
    st.candidates["a-bad"] = {**bad, "closed_at": closed_at}
    out = _effect(st)
    assert [e["id"] for e in out["errors"]] == ["a-bad"]
    assert "closed_at" in out["errors"][0]["error"]
    assert [v["id"] for v in out["verdicts"]] == [CID]


def test_a_hand_closed_candidate_on_an_issue_not_planned_is_judged_and_nothing_is_sent():
    st = _store(5, 5)
    candidate_mark(CID, "closed", store=st)
    st.candidates[CID] = {**st.candidates[CID], "closed_at": _ts(9.5)}
    gh = Issues({"5": _ts(10)})
    gh.reason = "NOT_PLANNED"
    assert [v["verdict"] for v in _effect(st, gh)["verdicts"]] == ["recurred"]
    assert not [call for call in gh.calls if call[0] != "view"]
    assert not st.candidates[CID]["effect"].get("to_send")


def test_a_verdict_on_an_issue_that_could_not_be_read_waits_to_be_sent():
    """It may be ruled out by now: the next run that can read it decides."""
    st = _store(5, 5)
    candidate_mark(CID, "closed", store=st)
    st.candidates[CID] = {**st.candidates[CID], "closed_at": _ts(10)}
    gh = Issues({"5": _ts(10)}, broken={"view": ["5"]})
    out = _effect(st, gh)
    assert [v["verdict"] for v in out["verdicts"]] == ["recurred"]
    again = _effect(st, gh)  # still not readable: nothing is sent, and it is said again
    assert not [call for call in gh.calls if call[0] != "view"]
    for errors in (out["errors"], again["errors"]):
        assert [e["id"] for e in errors] == [CID] and "could not be read" in str(errors)
    seen = Issues({"5": _ts(10)})
    _effect(st, seen)
    assert {call[0] for call in seen.calls} >= {"comment", "reopen"}


def _judged_quietly(st, closed_days_ago):
    """Closed by hand on an issue closed as not planned: kept here, not sent there."""
    candidate_mark(CID, "closed", store=st)
    st.candidates[CID] = {**st.candidates[CID], "closed_at": _ts(closed_days_ago)}
    gh = Issues({"5": _ts(10)})
    gh.reason = "NOT_PLANNED"
    return gh


@pytest.mark.parametrize("judged", [True, False])
def test_an_issue_closed_again_as_done_is_sent_its_verdict(judged):
    st = _store(5, 5)
    gh = _judged_quietly(st, 9.5)
    out = _effect(st, gh, min_sessions_after=5 if judged else 500)
    assert bool(out["verdicts"]) is judged
    done = Issues({"5": _ts(9)})  # reopened and closed as completed since
    assert [v["verdict"] for v in _effect(st, done, min_sessions_after=1)["verdicts"]]
    assert "comment" in {call[0] for call in done.calls}
    assert "not_planned" not in st.candidates[CID]


def test_an_unread_issue_that_turns_out_not_planned_is_no_noise_for_a_close_by_hand():
    st = _store(5, 5)
    gh = _judged_quietly(st, 9.5)
    _effect(st, Issues({"5": _ts(10)}, broken={"view": ["5"]}))
    assert _effect(st, gh)["errors"] == []
    c = st.candidates[CID]
    assert c["status"] == "recurred" and not c["effect"].get("to_send")
    assert not [call for call in gh.calls if call[0] != "view"]


def test_an_earlier_fix_counts_from_a_verdict_stored_without_its_date():
    st = _long_ago(_store(0, 0), hits=20)
    st.candidates[CID] = {
        **st.candidates[CID],
        "status": "filed",
        "closed_at": _ts(25),
        "effect": {"verdict": "verified", "checked_at": _ts(20)},
    }
    (v,) = _effect(st)["verdicts"]
    assert (v["verdict"], v["baseline_since"]) == ("inconclusive", _ts(20))
    assert st.candidates[CID]["past_effects"][0]["closed_at"] == _ts(25)


def test_the_report_says_its_shares_are_counted_otherwise_than_before():
    report = E.effect_report(store=_store(0, 0))
    assert "not comparable" in report["note"] and "0.0.98" in report["note"]
