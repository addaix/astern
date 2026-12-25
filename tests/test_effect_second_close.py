"""``effect`` after a recurrence: a second close is measured again, and a ``gh`` that fails
for one issue stops neither the others nor its own comment for good."""

import copy
import json
from datetime import timedelta

import pytest
from test_effect import NOW, Gh, _store, _ts

from astern import effect as E
from astern import improve as I
from astern.recurring import candidate_mark
from astern.store import Store

CID = "rewrite-x"


class Issues:
    """A ``gh`` over several issues; ``broken`` maps a verb to the issue numbers it fails for."""

    def __init__(self, closed_at, broken=None, error=RuntimeError):
        self.closed_at, self.broken, self.error = closed_at, broken or {}, error
        self.reason, self.calls = "COMPLETED", []

    def __call__(self, args):
        verb, number = args[1], args[2]
        self.calls.append((verb, number))
        if number in self.broken.get(verb, ()):
            raise self.error(f"{verb} {number}: not possible")
        if verb != "view":
            return ""
        at = self.closed_at.get(number)
        state = {"state": "CLOSED" if at else "OPEN", "closedAt": at}
        return json.dumps({**state, "stateReason": self.reason if at else ""})

    def sent(self, verb):
        return [n for v, n in self.calls if v == verb]


def _recurred():
    st = _store(5, 5)
    E.effect(store=st, gh=Gh(), now=NOW, min_sessions_after=5)
    assert st.candidates[CID]["status"] == "recurred"
    return st


def _later_sessions(st, n=10):
    """Sessions without the pattern, one to three days after ``NOW`` (the second fix's)."""
    for k in range(n):
        at = _ts(-1 - k % 4 * 0.5)
        st.sessions[f"later{k}"] = {
            "session_id": f"later{k}",
            "kind": "session",
            "started_at": at,
        }


def test_a_second_close_is_measured_again():
    st = _recurred()
    _later_sessions(st)
    gh = Issues({"5": _ts(-0.5)})
    out = E.effect(store=st, gh=gh, now=NOW + timedelta(days=8), min_sessions_after=5)
    assert out["synced"]["closed"] == 1
    assert [v["verdict"] for v in out["verdicts"]] == ["verified"]
    c = st.candidates[CID]
    assert (c["status"], c["closed_at"]) == ("verified", _ts(-0.5))
    assert [e["verdict"] for e in c["past_effects"]] == ["recurred"]
    assert gh.sent("comment") == ["5"] and gh.sent("reopen") == []


@pytest.mark.parametrize("closed_at", [None, _ts(10)], ids=["open", "the first close"])
def test_without_a_second_close_the_verdict_stays(closed_at):
    st = _recurred()
    before = st.candidates[CID]
    gh = Issues({"5": closed_at})
    out = E.effect(store=st, gh=gh, now=NOW, min_sessions_after=5)
    assert out["verdicts"] == [] and st.candidates[CID] == before
    assert gh.sent("comment") == []


def test_a_second_close_as_not_planned_is_noise():
    st, gh = _recurred(), Issues({"5": _ts(-0.5)})
    gh.reason = "NOT_PLANNED"
    E.effect(store=st, gh=gh, now=NOW + timedelta(days=4), min_sessions_after=5)
    assert st.candidates[CID]["status"] == "noise"


def _two_candidates():
    st = _store(5, 5)
    second = {**st.candidates[CID], "id": "rewrite-y"}
    st.candidates["rewrite-y"] = {**second, "issue": "https://github.com/o/r/issues/6"}
    return st


@pytest.mark.parametrize("error", [RuntimeError, FileNotFoundError])
@pytest.mark.parametrize("verb", ["comment", "reopen"])
def test_a_failing_gh_stops_only_its_own_issue(verb, error):
    st = _two_candidates()
    gh = Issues({"5": _ts(10), "6": _ts(10)}, broken={verb: ["5"]}, error=error)
    out = E.effect(store=st, gh=gh, now=NOW, min_sessions_after=5)
    assert len(out["verdicts"]) == 2
    assert [e["id"] for e in out["errors"]] == [CID]
    assert {st.candidates[c]["status"] for c in st.candidates} == {"recurred"}
    assert "6" in gh.sent("comment") and "6" in gh.sent("reopen")


def _on_disk(memory, root):
    """The same store on disk: a change that is not written back is lost, as in real use."""
    st = Store(root=root / "store")
    for name in ("sessions", "findings", "candidates"):
        source, target = getattr(memory, name), getattr(st, name)
        for key in source:
            target[key] = source[key]
    return st


@pytest.mark.parametrize("verb, sent_before", [("comment", []), ("reopen", ["comment"])])
def test_what_was_not_sent_is_sent_once_by_a_later_run(tmp_path, verb, sent_before):
    st = _on_disk(_store(5, 5), tmp_path)
    E.effect(
        store=st,
        gh=Issues({"5": _ts(10)}, broken={verb: ["5"]}),
        now=NOW,
        min_sessions_after=5,
    )
    gh = Issues({"5": _ts(10)})
    out = E.effect(store=st, gh=gh, now=NOW, min_sessions_after=5)
    assert out["errors"] == [] and out["verdicts"] == []
    want = [v for v in ("comment", "reopen") if v not in sent_before]
    assert [v for v, _ in gh.calls if v != "view"] == want
    again = Issues({"5": None})
    E.effect(store=st, gh=again, now=NOW, min_sessions_after=5)
    assert again.calls == [("view", "5")]
    assert "to_send" not in st.candidates[CID]["effect"]


def test_a_dry_run_sends_nothing_left_over():
    st = _store(5, 5)
    broken = Issues({"5": _ts(10)}, broken={"comment": ["5"]})
    E.effect(store=st, gh=broken, now=NOW, min_sessions_after=5)
    gh = Issues({"5": _ts(10)})
    E.effect(store=st, gh=gh, now=NOW, min_sessions_after=5, dry_run=True)
    assert gh.calls == []


def test_a_missing_gh_counts_as_an_error_of_each_issue():
    st = _two_candidates()
    gh = Issues({}, broken={"view": ["5", "6"]}, error=FileNotFoundError)
    out = E.effect(store=st, gh=gh, now=NOW, min_sessions_after=5)
    assert out["synced"]["errors"] == 2
    assert ["FileNotFoundError" in e["error"] for e in out["errors"]] == [True]


def _comment_failed(hits_before=5, hits_after=5):
    st = _store(hits_before, hits_after)
    broken = Issues({"5": _ts(10)}, broken={"comment": ["5"]})
    E.effect(store=st, gh=broken, now=NOW, min_sessions_after=5)
    assert st.candidates[CID]["effect"]["to_send"][0] == "comment"
    return st


@pytest.mark.parametrize(
    "status, issue",
    [
        ("noise", None),
        ("recurred", "#5"),
        ("recurred", "https://github.com/o/r/issues/7"),
    ],
)
def test_nothing_is_sent_for_a_candidate_marked_otherwise_since(status, issue):
    st = _comment_failed()
    candidate_mark(CID, status, issue=issue, store=st)
    gh = Issues({"5": _ts(10)})
    out = E.effect(store=st, gh=gh, now=NOW, min_sessions_after=5)
    assert [v for v, _ in gh.calls if v != "view"] == [] and out["errors"] == []
    assert "to_send" not in st.candidates[CID]["effect"]


@pytest.mark.parametrize(
    "hits, verdict", [((6, 1), "verified"), ((0, 0), "inconclusive")]
)
def test_a_verdict_that_reopens_nothing_is_still_sent_later(hits, verdict):
    st = _comment_failed(*hits)
    gh = Issues({"5": _ts(10)})
    E.effect(store=st, gh=gh, now=NOW, min_sessions_after=5)
    assert st.candidates[CID]["effect"]["verdict"] == verdict
    assert gh.sent("comment") == ["5"] and gh.sent("reopen") == []


def test_a_recurred_candidate_closed_by_hand_is_measured_again():
    st = _recurred()
    candidate_mark(CID, "closed", store=st)
    st.candidates[CID]["closed_at"] = _ts(-0.5)
    _later_sessions(st)
    later = {
        "now": NOW + timedelta(days=8),
        "min_sessions_after": 5,
        "sync_issues": False,
    }
    before = copy.deepcopy(st.candidates[CID])
    E.effect(store=st, gh=Issues({}), dry_run=True, **later)
    assert st.candidates[CID] == before
    out = E.effect(store=st, gh=Issues({}), **later)
    assert [v["verdict"] for v in out["verdicts"]] == ["verified"]
    assert [e["verdict"] for e in st.candidates[CID]["past_effects"]] == ["recurred"]


def test_a_second_close_after_no_conclusion_is_measured_again():
    st = _store(0, 0)
    E.effect(store=st, gh=Gh(), now=NOW, min_sessions_after=5)
    assert st.candidates[CID]["effect"]["verdict"] == "inconclusive"
    out = E.effect(store=st, gh=Issues({"5": _ts(-0.5)}), now=NOW + timedelta(days=8))
    assert out["synced"]["closed"] == 1 and [w["id"] for w in out["waiting"]] == [CID]
    assert "effect" not in st.candidates[CID]


def test_a_close_date_without_a_zone_is_read_as_utc():
    st = _recurred()
    st.candidates[CID]["closed_at"] = "2026-11-20"
    E.effect(store=st, gh=Issues({"5": _ts(-0.5)}), now=NOW + timedelta(days=8))
    assert st.candidates[CID]["status"] == "closed"


@pytest.mark.parametrize("errors, fails", [([], False), ([{"error": "x"}], True)])
def test_improve_fails_when_gh_did(monkeypatch, errors, fails):
    monkeypatch.setattr("astern.recurring.recurring", lambda **k: {"n": 1})
    monkeypatch.setattr("astern.propose.propose", lambda **k: {"n": 1})
    monkeypatch.setattr("astern.effect.effect", lambda **k: {"errors": errors})
    if not fails:
        assert I.improve(store="x")["effect"] == {"errors": []}
        return
    with pytest.raises(I.StepFailed, match=r"\['effect'\]"):
        I.improve(store="x")


@pytest.mark.parametrize("closes_before", [1, 2])
@pytest.mark.parametrize("on_disk", [True, False], ids=["disk", "memory"])
def test_an_issue_ruled_out_while_waiting_is_left_alone(tmp_path, on_disk, closes_before):
    """Closed, waiting for its sessions, then closed again by a person as not planned."""
    st = _store(5, 5) if closes_before == 1 else _recurred()
    if on_disk:
        st = _on_disk(st, tmp_path)
    first = _ts(10) if closes_before == 1 else _ts(-0.5)
    now = {"now": NOW + timedelta(days=8)}
    out = E.effect(store=st, gh=Issues({"5": first}), min_sessions_after=500, **now)
    assert [w["id"] for w in out["waiting"]] == [CID]
    _later_sessions(st)
    gh = Issues({"5": _ts(-0.75)})
    gh.reason = "NOT_PLANNED"
    E.effect(store=st, gh=gh, min_sessions_after=5, **now)
    assert st.candidates[CID]["status"] == "noise"
    assert gh.sent("comment") == gh.sent("reopen") == []


def test_a_verdict_not_sent_yet_is_dropped_when_the_issue_is_ruled_out():
    st = _comment_failed()
    gh = Issues({"5": _ts(10)})  # the same date, another reason
    gh.reason = "NOT_PLANNED"
    E.effect(store=st, gh=gh, now=NOW, min_sessions_after=5)
    assert st.candidates[CID]["status"] == "noise"
    assert gh.sent("comment") == gh.sent("reopen") == []


def test_one_close_is_commented_on_once():
    st = _store(5, 5)
    broken = Issues({"5": _ts(10)}, broken={"reopen": ["5"]})
    E.effect(store=st, gh=broken, now=NOW, min_sessions_after=5)
    candidate_mark(CID, "filed", store=st)
    gh = Issues({"5": _ts(10)})
    E.effect(store=st, gh=gh, now=NOW, min_sessions_after=5)
    assert broken.sent("comment") == ["5"] and gh.sent("comment") == []
