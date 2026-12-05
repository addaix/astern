"""Tests for astern.effect: issue-state sync, before/after verdicts, comment and reopen."""

import json
from datetime import datetime, timedelta, timezone

from astern import effect as E
from astern.store import MemoryStore

NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)


def _ts(d):
    return (NOW - timedelta(days=d)).isoformat()


def _store(hits_before, hits_after, n_each=10):
    """Sessions evenly in [-20d, now); closed 10 days ago; hits placed by count."""
    st = MemoryStore()
    for window, hits in (("before", hits_before), ("after", hits_after)):
        base = 15 if window == "before" else 5
        for k in range(n_each):
            sid = f"{window}{k}"
            st.sessions[sid] = {
                "session_id": sid,
                "kind": "session",
                "started_at": _ts(base + k % 4 * 0.5),
            }
            if k < hits:
                st.findings[f"rewrites/{sid}"] = [
                    {
                        "kind": "inline_script",
                        "evidence": {
                            "fingerprint": "fp",
                            "turn_index": 0,
                            "turn_uuid": "u",
                            "at": _ts(base),
                        },
                    }
                ]
    st.candidates["rewrite-x"] = {
        "id": "rewrite-x",
        "status": "filed",
        "issue": "https://github.com/o/r/issues/5",
        "detector": {"signal": "rewrite", "key": "fp"},
        "signal": "rewrite",
    }
    return st


class Gh:
    def __init__(self, state="CLOSED", reason="COMPLETED"):
        self.calls, self.state, self.reason = [], state, reason

    def __call__(self, args):
        self.calls.append(args)
        if args[:2] == ["issue", "view"]:
            return json.dumps(
                {"state": self.state, "stateReason": self.reason, "closedAt": _ts(10)}
            )
        return ""


def test_fell_is_verified_and_commented():
    st, gh = _store(6, 1), Gh()
    out = E.effect(store=st, gh=gh, now=NOW, min_sessions_after=5)
    assert out["verdicts"][0]["verdict"] == "verified"
    assert any(c[:2] == ["issue", "comment"] for c in gh.calls)
    assert not any(c[:2] == ["issue", "reopen"] for c in gh.calls)
    assert st.candidates["rewrite-x"]["status"] == "verified"
    assert E.effect_report(store=st)["share_reduced"] == 1.0


def test_not_fallen_reopens():
    st, gh = _store(5, 5), Gh()
    out = E.effect(store=st, gh=gh, now=NOW, min_sessions_after=5)
    assert out["verdicts"][0]["verdict"] == "recurred"
    assert any(c[:2] == ["issue", "reopen"] for c in gh.calls)
    assert st.candidates["rewrite-x"]["status"] == "recurred"


def test_waits_for_enough_sessions_and_dry_run_changes_nothing():
    st, gh = _store(5, 5), Gh()
    out = E.effect(store=st, gh=gh, now=NOW, min_sessions_after=500)
    assert out["verdicts"] == [] and out["waiting"]
    st2 = _store(5, 5)
    E.effect(store=st2, gh=Gh(), now=NOW, min_sessions_after=5, dry_run=True)
    assert st2.candidates["rewrite-x"]["status"] == "filed"


def test_closed_not_planned_becomes_noise():
    st = _store(5, 5)
    E.effect(store=st, gh=Gh(reason="NOT_PLANNED"), now=NOW, min_sessions_after=5)
    assert st.candidates["rewrite-x"]["status"] == "noise"


def _two_spec_store(hits_before, hits_after):
    """Two fingerprints, each hitting the same sessions: a merged group's detectors overlap."""
    st = _store(0, 0)
    for window, hits in (("before", hits_before), ("after", hits_after)):
        base = 15 if window == "before" else 5
        for k in range(hits):
            sid = f"{window}{k}"
            st.findings[f"rewrites/{sid}"] = [
                {
                    "kind": "inline_script",
                    "evidence": {
                        "fingerprint": fp,
                        "turn_index": 0,
                        "turn_uuid": f"{fp}{k}",
                        "at": _ts(base),
                    },
                }
                for fp in ("fp", "fp2")
            ]
    c = st.candidates["rewrite-x"]
    c["detectors"] = [c["detector"], {"signal": "rewrite", "key": "fp2"}]
    st.candidates["rewrite-x"] = c
    return st


def test_a_merged_group_is_measured_as_one_pattern_with_sessions_counted_once():
    st = _two_spec_store(6, 1)
    out = E.effect(store=st, gh=Gh(), now=NOW, min_sessions_after=5)
    v = out["verdicts"][0]
    assert v["verdict"] == "verified"
    assert v["before"]["n_sessions_hit"] == 6  # not 12: both specs hit the same sessions
    assert v["before"]["n_hits"] == 12


def test_a_merged_group_whose_rate_did_not_fall_recurs():
    st = _two_spec_store(6, 6)
    out = E.effect(store=st, gh=Gh(), now=NOW, min_sessions_after=5)
    assert out["verdicts"][0]["verdict"] == "recurred"
