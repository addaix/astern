"""A candidate keeps the start of the period it was first found in."""

from datetime import datetime, timedelta, timezone

import pytest

from astern import recurring as R
from astern.store import MemoryStore


def _store():
    st = MemoryStore()
    at = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    for sid in "abc":
        st.sessions[sid] = {"session_id": sid, "kind": "session", "started_at": at}
        evidence = {"fingerprint": "fp", "turn_index": 0, "turn_uuid": sid, "at": at}
        st.findings[f"rewrites/{sid}"] = [{"kind": "inline_script", "evidence": evidence}]
    return st


def test_a_later_run_over_another_window_does_not_move_it():
    st = _store()
    R.recurring(window_days=30, store=st)
    (cid,) = st.candidates
    since = st.candidates[cid]["mined_since"]
    ago = datetime.now(timezone.utc) - datetime.fromisoformat(since)
    assert timedelta(days=29.9) < ago < timedelta(days=30.1)
    R.recurring(window_days=7, store=st)
    assert st.candidates[cid]["window_days"] == 7
    assert st.candidates[cid]["mined_since"] == since


def test_a_record_from_before_it_was_noted_gets_it_on_the_next_run():
    st = _store()
    R.recurring(window_days=30, store=st)
    (cid,) = st.candidates
    old = {k: v for k, v in st.candidates[cid].items() if k != "mined_since"}
    st.candidates[cid] = {**old, "first_seen": "2026-11-10T00:00:00+00:00"}
    R.recurring(window_days=7, store=st)
    assert st.candidates[cid]["mined_since"] == "2026-10-11T00:00:00+00:00"


@pytest.mark.parametrize("record", [{}, {"first_seen": "soon"}, {"first_seen": None}])
def test_a_record_without_a_date_has_none(record):
    assert R.mined_since(record) is None
