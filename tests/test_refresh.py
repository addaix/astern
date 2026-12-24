"""Tests for astern.refresh: heartbeat, status, strict failure, the shipped intent."""

import json
import os
import time
from datetime import datetime, timedelta, timezone

import pytest
from fixtures import write_home

from astern import refresh as r
from astern import spend, tools
from astern.store import mk_store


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


# -- the subagents of the spend window -------------------------------------------------


@pytest.fixture
def delegating_home(tmp_path, monkeypatch):
    """A home with a session whose subagent did most of the work, and one subagent
    transcript last written before the spend window. Returns the store's path."""
    spec = {
        "sid": "s1",
        "cwd": "/tmp/proj-a",
        "turns": [{"prompt": "delegate it"}],
        "with_subagent": True,
        "subagent_turns": [{"prompt": "do it", "usage": {"input_tokens": 5000}}],
    }
    home = write_home(tmp_path, sessions=[spec]).home
    recent = next(home.rglob("agent-x.jsonl"))
    old = recent.with_name("agent-old.jsonl")
    old.write_bytes(recent.read_bytes())
    os.utime(old, (time.time() - 3 * 86400,) * 2)
    monkeypatch.setenv("ASTERN_HOME", str(home))
    monkeypatch.setattr(
        tools, "index", lambda **kw: r.stamp("indexed_at", store=kw["store"]) or {}
    )
    return str(tmp_path / "store")


def _settings(tmp_path, section):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"spend": section}))
    return str(p)


def test_refresh_syncs_the_subagents_of_the_spend_window(delegating_home, tmp_path):
    settings = _settings(tmp_path, {"session": {"warn": {"tokens": 10**12}}})
    out = r.refresh(store=delegating_home, settings=settings, topics=False)
    st = mk_store(delegating_home)
    kinds = {sid: st.sessions[sid]["kind"] for sid in st.sessions}
    assert sorted(kinds.values()) == ["session", "subagent"]
    assert "agent-old" not in kinds  # written before the window
    assert out["sync_nested"] == {"seen": 1, "read": 1, "unchanged": 0}
    assert not [k for k in st.findings if k.endswith("/agent-x")]  # no lens ran on it


def test_a_threshold_only_the_subagent_reaches_is_crossed(delegating_home, tmp_path):
    tools.sync(store=delegating_home)
    st = mk_store(delegating_home)
    (sid,) = st.sessions
    now = datetime.now(timezone.utc)
    alone = spend.totals(st, since=now - timedelta(days=9999))["session"][sid]["tokens"]
    settings = _settings(tmp_path, {"window_hours": 48, "session": {"warn": {"tokens": alone + 1}}})
    st.sessions[sid] = {**st.sessions[sid], "ended_at": now.isoformat()}
    out = r.refresh(store=delegating_home, settings=settings, topics=False)
    assert [(e["id"], e["level"]) for e in out["spend"]["events"]] == [(sid, "warn")]


def test_refresh_leaves_subagents_alone_without_a_threshold(delegating_home, tmp_path):
    out = r.refresh(store=delegating_home, settings=_settings(tmp_path, {}), topics=False)
    st = mk_store(delegating_home)
    assert "sync_nested" not in out and [st.sessions[s]["kind"] for s in st.sessions] == ["session"]
    out = r.refresh(store=delegating_home, spend=False, topics=False)
    assert "sync_nested" not in out
