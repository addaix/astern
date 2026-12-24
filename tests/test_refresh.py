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
    today = f"{datetime.now(timezone.utc):%Y-%m-%d}"
    for f in home.rglob("*.jsonl"):  # active today, each transcript with uuids of its own
        text = f.read_text().replace("2026-09-01", today)
        f.write_text(text.replace('"uuid": "', f'"uuid": "{f.stem}-'))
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
    # not the older one
    assert out["sync_nested"] == {"seen": 1, "read": 1, "unchanged": 0}
    st = mk_store(delegating_home)
    nested = spend._nested_store(st)
    assert list(nested.sessions) == ["agent-x"] and not list(nested.findings)
    # for the spend check only: no other verb starts to list or judge it
    assert [st.sessions[s]["kind"] for s in st.sessions] == ["session"]
    again = r.refresh(store=delegating_home, settings=settings, topics=False)
    assert again["sync_nested"] == {"seen": 1, "read": 0, "unchanged": 1}


def test_a_threshold_only_the_subagent_reaches_is_crossed(delegating_home, tmp_path):
    tools.sync(store=delegating_home)
    st = mk_store(delegating_home)
    (sid,) = st.sessions
    now = datetime.now(timezone.utc)
    alone = spend.totals(st, since=now - timedelta(days=9999))["session"][sid]["tokens"]
    settings = _settings(
        tmp_path, {"window_hours": 48, "session": {"warn": {"tokens": alone + 1}}}
    )
    out = r.refresh(store=delegating_home, settings=settings, topics=False)
    assert [(e["id"], e["level"]) for e in out["spend"]["events"]] == [(sid, "warn")]


def test_refresh_leaves_subagents_alone_without_a_threshold(delegating_home, tmp_path):
    out = r.refresh(store=delegating_home, settings=_settings(tmp_path, {}), topics=False)
    st = mk_store(delegating_home)
    assert "sync_nested" not in out and [st.sessions[s]["kind"] for s in st.sessions] == [
        "session"
    ]
    out = r.refresh(store=delegating_home, spend=False, topics=False)
    assert "sync_nested" not in out and not spend._nested_store(st).root.exists()


def test_a_nested_sync_that_fails_stops_neither_the_check_nor_the_status(
    delegating_home, tmp_path, monkeypatch
):
    settings = _settings(tmp_path, {"session": {"warn": {"tokens": 10**12}}})
    sync, seen = tools.sync, []

    def failing(**kw):
        if kw.get("kinds"):
            raise OSError("disk")
        return sync(**kw)

    monkeypatch.setattr(tools, "sync", failing)
    for mod, name in ((spend, "check"), (r, "status")):
        real = getattr(mod, name)
        monkeypatch.setattr(
            mod, name, lambda real=real, name=name, **kw: seen.append(name) or real(**kw)
        )
    with pytest.raises(OSError, match="disk"):
        r.refresh(store=delegating_home, settings=settings, topics=False)
    assert seen == ["check", "status"]


@pytest.mark.parametrize("damage", [b"{", b"\xff\xfe", b"null"])
@pytest.mark.parametrize("kind", ["sessions", "turns", "ledger"])
def test_a_damaged_nested_entry_is_read_again(delegating_home, tmp_path, kind, damage):
    settings = _settings(tmp_path, {"session": {"warn": {"tokens": 10**12}}})
    r.refresh(store=delegating_home, settings=settings, topics=False)
    nested = spend._nested_store(mk_store(delegating_home))
    (nested.root / kind / "agent-x.json").write_bytes(damage)
    out = r.refresh(store=delegating_home, settings=settings, topics=False)
    assert out["sync_nested"]["read"] == 1 and out["spend"]["configured"]
    assert nested.turns["agent-x"] and nested.sessions["agent-x"]["kind"] == "subagent"


def test_a_transcript_in_both_stores_counts_by_the_newer_copy(tmp_path):
    def session(at):
        return {"project": "p", "kind": "subagent", "parent_id": "s", "ended_at": at}

    def turn(uuid, n):
        return {
            "uuid": uuid,
            "timestamp": "2026-09-01T10:00:00Z",
            "usage": {"input_tokens": n},
        }

    cfg = {"session": {"warn": {"tokens": 1}}}
    for newer in ("main", "nested"):
        st = mk_store(tmp_path / newer)
        stores = {"main": st, "nested": spend._nested_store(st)}
        for name, one in stores.items():
            last = name == newer
            one.sessions["a"] = session(f"2026-09-01T1{int(last)}:00:00Z")
            one.sessions["old"] = one.sessions["a"]
            one.turns["a"] = (
                [turn("u1", 500), turn("u2", 7)] if last else [turn("u1", 100)]
            )
            one.turns["old"] = [{**t, "uuid": None} for t in one.turns["a"]]  # no ids
        out = spend.check(store=st, settings=cfg, now="2026-09-01T12:00:00Z")
        assert [e["figures"]["tokens"] for e in out["events"]] == [507 * 2]


def test_each_fork_of_a_turn_counts_its_own_work(tmp_path):
    st = mk_store(tmp_path)

    def turns(n):
        usage = {"input_tokens": n}
        return [{"uuid": "u1", "timestamp": "2026-09-01T10:00:00Z", "usage": usage}]

    st.sessions["s"] = {"project": "p", "ended_at": "2026-09-01T11:00:00Z"}
    st.turns["s"] = turns(1000)
    for i in range(3):
        st.sessions[f"f{i}"] = {**st.sessions["s"], "kind": "subagent", "parent_id": "s"}
        st.turns[f"f{i}"] = turns(1000 + 5000)
    got = spend.totals(st, since=datetime(2026, 9, 1, tzinfo=timezone.utc))
    assert got["session"]["s"]["tokens"] == 16000


def test_a_turn_a_fork_repeats_from_its_parent_counts_once():
    def turn(uuid, n):
        return {
            "uuid": uuid,
            "timestamp": "2026-09-01T10:00:00Z",
            "usage": {"input_tokens": n},
        }

    from astern.store import MemoryStore

    st = MemoryStore()
    at = {"project": "p", "ended_at": "2026-09-01T10:00:00Z"}
    st.sessions["fork"] = {**at, "kind": "subagent", "parent_id": "s"}
    st.sessions["s"] = {**at, "kind": "session"}
    st.turns["s"] = [turn("u1", 1000), turn("u2", 30)]
    for copied, own in ((900, 0), (1000, 0), (1000, 6000)):  # as it stood at the fork;
        # whole; and with the fork's own work in the turn it left from
        st.turns["fork"] = [turn("u1", copied + own), turn("f1", 7)]
        got = spend.totals(st, since=datetime(2026, 9, 1, tzinfo=timezone.utc))
        assert got["session"]["s"]["tokens"] == 1037 + own
        assert got["project"]["p"]["tokens"] == 1037 + own
