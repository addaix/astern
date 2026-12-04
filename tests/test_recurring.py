"""Tests for astern.recurring on a synthetic store: ids, scores, noise stickiness, detect."""

from datetime import datetime, timedelta, timezone

import pytest

from astern import recurring as R
from astern.store import MemoryStore


def _ts(days_ago):
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()


def _store(n_sessions=4, fp="fp1", days_ago=2):
    st = MemoryStore()
    for i in range(n_sessions):
        sid = f"s{i}"
        st.sessions[sid] = {
            "session_id": sid,
            "kind": "session",
            "started_at": _ts(days_ago),
        }
        st.turns[sid] = [{"index": 0, "usage": {"input_tokens": 10, "output_tokens": 90}}]
        st.findings[f"rewrites/{sid}"] = [
            {
                "kind": "inline_script",
                "evidence": {
                    "fingerprint": fp,
                    "first_line": "p='x'",
                    "language": "python",
                    "turn_index": 0,
                    "turn_uuid": f"u{i}",
                    "at": _ts(days_ago),
                },
            }
        ]
    return st


def test_candidate_scored_and_stable():
    st = _store()
    a = R.recurring(store=st, signals="rewrite")
    assert a["n_new"] == 1
    c = a["top"][0]
    assert c["n_sessions"] == 4 and c["score"] == 4 * 100 and c["status"] == "new"
    assert c["detector"] == {"signal": "rewrite", "key": "fp1"}
    b = R.recurring(store=st, signals="rewrite")
    assert b["n_new"] == 0 and b["top"][0]["id"] == c["id"]


def test_below_min_sessions_is_not_a_candidate():
    assert R.recurring(store=_store(2), signals="rewrite")["n_candidates"] == 0


def test_noise_is_sticky_and_filterable():
    st = _store()
    cid = R.recurring(store=st, signals="rewrite")["top"][0]["id"]
    R.candidate_mark(cid[:12], "noise", note="not a gap", store=st)
    R.recurring(store=st, signals="rewrite")
    assert R.candidates(status="noise", store=st)[0]["id"] == cid
    assert R.candidates(status="new", store=st) == []
    with pytest.raises(ValueError):
        R.candidate_mark(cid, "bogus", store=st)


def test_detect_windows_before_and_after():
    st = _store(days_ago=2)
    spec = {"signal": "rewrite", "key": "fp1"}
    now = _ts(0)
    recent = R.detect(spec, since=_ts(5), until=now, store=st)
    assert recent["n_sessions_hit"] == 4 and recent["rate_per_100"] == 100.0
    older = R.detect(spec, since=_ts(20), until=_ts(10), store=st)
    assert older["n_hits"] == 0
