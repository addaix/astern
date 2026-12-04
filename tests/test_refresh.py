"""Tests for astern.refresh: heartbeat, status, strict failure, the shipped intent."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from astern import refresh as r


def test_status_never_built(tmp_path):
    s = r.status(store=str(tmp_path))
    assert not s["ok"] and len(s["problems"]) == 2


def test_status_fresh_then_stale(tmp_path):
    r.stamp("synced_at", store=str(tmp_path))
    r.stamp("indexed_at", store=str(tmp_path))
    assert r.status(store=str(tmp_path))["ok"]
    p = tmp_path / r.HEARTBEAT
    old = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat()
    state = json.loads(p.read_text())
    state["indexed_at"] = old
    p.write_text(json.dumps(state))
    with pytest.raises(r.Stale):
        r.status(store=str(tmp_path), strict=True)
    assert not r.status(store=str(tmp_path))["ok"]
    assert r.status(store=str(tmp_path), max_age_hours=48)["ok"]


def test_sync_stamps(tmp_path, monkeypatch):
    from astern import tools

    monkeypatch.setenv("ASTERN_HOME", str(tmp_path / "home"))
    (tmp_path / "home" / "projects").mkdir(parents=True)
    tools.sync(store=str(tmp_path / "s"), offline=True)
    assert r.status(store=str(tmp_path / "s"))["synced_at"]


def test_intent_is_valid_whenthen_vocabulary():
    e = json.loads(r._intent_text())
    assert (
        e["key"] == r.INTENT_KEY
        and "astern" in e["command"]
        and "{python}" in e["command"]
    )


def test_improve_intent_ships_and_improve_sequences_steps(monkeypatch):
    e = json.loads(r._intent_text(r.IMPROVE_KEY))
    assert e["key"] == r.IMPROVE_KEY and "improve" in e["command"]
    from astern import improve as I

    calls = []
    import astern.effect as eff
    import astern.propose as pro
    import astern.recurring as rec

    monkeypatch.setattr(
        rec, "recurring", lambda **k: calls.append("recurring") or {"top": [], "n": 1}
    )
    monkeypatch.setattr(pro, "propose", lambda **k: calls.append("propose") or {})
    monkeypatch.setattr(
        eff, "effect", lambda **k: (_ for _ in ()).throw(RuntimeError("gh down"))
    )
    with pytest.raises(I.StepFailed):
        I.improve(store="x")
    assert calls == ["recurring", "propose"]
