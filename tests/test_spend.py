"""Spend thresholds: totals, levels, one event per crossing, settings, refresh hook."""

import json

import pytest

from astern import spend as sp
from astern.store import MemoryStore

NOW = "2026-09-02T12:00:00Z"


def _turn(ts, tokens, *, model="claude-opus-x", out=0):
    return {
        "timestamp": ts,
        "models": [model],
        "usage": {"input_tokens": tokens, "output_tokens": out, "api_calls": 1},
    }


def _session(store, sid, turns, *, project="p", parent=None, ended=None):
    store.sessions[sid] = {
        "project": project,
        "parent_id": parent,
        "started_at": turns[0]["timestamp"] if turns else "",
        "ended_at": ended or (turns[-1]["timestamp"] if turns else ""),
    }
    store.turns[sid] = turns


@pytest.fixture
def store():
    s = MemoryStore()
    # a recent session with a subagent, an old session, a recent session elsewhere
    _session(s, "a", [_turn("2026-09-02T10:00:00Z", 600)])
    _session(s, "a-sub", [_turn("2026-09-02T10:30:00Z", 500)], parent="a")
    _session(s, "old", [_turn("2026-08-20T10:00:00Z", 10_000)])
    _session(s, "b", [_turn("2026-09-02T11:00:00Z", 50)], project="q")
    return s


def test_totals_roll_subagents_into_the_session_and_window_the_project(store):
    since = sp._when("2026-09-01T12:00:00Z")
    t = sp.totals(store, since=since)
    assert set(t["session"]) == {"a", "b"}  # old is out of the window, a-sub rolled in
    assert t["session"]["a"]["tokens"] == 1100
    assert t["project"]["p"]["tokens"] == 1100  # old's turns are before the window
    assert t["project"]["q"]["tokens"] == 50


def test_old_subagent_of_a_recent_session_still_counts():
    s = MemoryStore()
    _session(s, "a", [_turn("2026-09-02T10:00:00Z", 10)])
    _session(s, "a-sub", [_turn("2026-08-01T10:00:00Z", 90)], parent="a")
    t = sp.totals(s, since=sp._when("2026-09-01T12:00:00Z"))
    assert t["session"]["a"]["tokens"] == 100 and t["project"]["p"]["tokens"] == 10


def test_crossing_once_then_escalate_then_clear_then_cross_again(store):
    cfg = {"session": {"warn": {"tokens": 1000}, "hard": {"tokens": 2000}}}
    out = sp.check(store=store, settings=cfg, now=NOW)
    assert [(e["id"], e["level"], e["previous_level"]) for e in out["events"]] == [
        ("a", "warn", None)
    ]
    e = out["events"][0]
    assert e["kind"] == sp.EVENT_KIND and e["metric"] == "tokens"
    assert e["value"] == 1100 and e["limit"] == 1000
    assert e["window"]["hours"] == 24.0 and e["figures"]["tokens"] == 1100
    assert len([k for k in store.events if k.startswith("spend/")]) == 1
    # same level: nothing new
    assert sp.check(store=store, settings=cfg, now=NOW)["events"] == []
    # grow to hard: one hard event
    store.turns["a"] = store.turns["a"] + [_turn("2026-09-02T11:30:00Z", 1000)]
    out = sp.check(store=store, settings=cfg, now=NOW)
    assert [(e["level"], e["previous_level"]) for e in out["events"]] == [("hard", "warn")]
    # thresholds raised: the level clears without an event
    hi = {"session": {"warn": {"tokens": 10_000}}}
    assert sp.check(store=store, settings=hi, now=NOW)["events"] == []
    assert store.levels["spend/session/a"]["level"] is None
    # back to the old thresholds: crossing again emits again
    out = sp.check(store=store, settings=cfg, now=NOW)
    assert [(e["level"], e["previous_level"]) for e in out["events"]] == [("hard", None)]
    assert len(sp.events(store=store)) == 3


def test_project_thresholds_and_per_project_overrides(store):
    cfg = {
        "project": {"warn": {"tokens": 1000}},
        "projects": {"q": {"project": {"warn": {"tokens": 40}}}},
    }
    out = sp.check(store=store, settings=cfg, now=NOW)
    assert sorted((e["scope"], e["id"]) for e in out["events"]) == [
        ("project", "p"),
        ("project", "q"),
    ]
    assert not [e for e in out["events"] if e["scope"] == "session"]


def test_cost_is_estimated_from_prices_and_unpriced_models_are_named(store):
    store.turns["b"] = [_turn("2026-09-02T11:00:00Z", 100, model="mystery")]
    cfg = {
        "session": {"hard": {"cost_usd": 0.01}},
        "prices": {"claude-opus-*": {"input_tokens": 10.0, "output_tokens": 50.0}},
    }
    out = sp.check(store=store, settings=cfg, now=NOW)
    (e,) = out["events"]
    assert e["id"] == "a" and e["metric"] == "cost_usd"
    assert e["figures"]["cost_usd"] == pytest.approx(1100 * 10 / 1e6)
    t = sp.totals(store, since=sp._when("2026-09-01T12:00:00Z"), prices=cfg["prices"])
    assert t["session"]["b"]["unpriced_models"] == ["mystery"]
    assert t["session"]["b"]["cost_usd"] == 0.0


def test_token_keys_choose_what_counts(store):
    cfg = {"session": {"warn": {"tokens": 1}}, "token_keys": ["output_tokens"]}
    assert sp.check(store=store, settings=cfg, now=NOW)["events"] == []


def test_notify_called_once_per_event_and_its_failure_keeps_the_event(store):
    cfg = {"session": {"warn": {"tokens": 1000}}}
    got = []

    def boom(e):
        got.append(e)
        raise RuntimeError("phone off")

    out = sp.check(store=store, settings=cfg, now=NOW, notify=boom)
    assert len(got) == 1 and out["notify_errors"][0]["error"].startswith("RuntimeError")
    assert sp.check(store=store, settings=cfg, now=NOW, notify=boom)["events"] == []
    assert len(got) == 1


def test_dry_run_writes_nothing(store):
    cfg = {"session": {"warn": {"tokens": 1000}}}
    out = sp.check(store=store, settings=cfg, now=NOW, dry_run=True)
    assert len(out["events"]) == 1 and not list(store.events) and not list(store.levels)


def test_unconfigured_reads_nothing(store, monkeypatch, tmp_path):
    monkeypatch.setenv("ASTERN_SETTINGS", str(tmp_path / "absent.json"))
    assert sp.check(store=store)["configured"] is False
    assert sp.check(store=store, settings={"prices": {"m": {}}})["configured"] is False


@pytest.mark.parametrize(
    "cfg, msg",
    [
        ({"sesion": {}}, "unknown key"),
        ({"session": {"warning": {"tokens": 1}}}, "unknown level"),
        ({"session": {"warn": {"tokens": "lots"}}}, "expected a number"),
        ({"session": {"warn": {"tokens": 0}}}, "positive"),
        ({"session": {"warn": {"tokens": 9}, "hard": {"tokens": 5}}}, "below warn"),
        ({"projects": {"x": {"sessions": {}}}}, "spend.projects.x"),
        ({"token_keys": "input_tokens"}, "token_keys"),
    ],
)
def test_bad_settings_say_where(cfg, msg):
    with pytest.raises(ValueError, match=msg):
        sp.load_settings(cfg)


def test_settings_file_whole_or_section_and_env(tmp_path, monkeypatch):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"spend": {"session": {"warn": {"tokens": 3}}}}))
    assert sp.load_settings(str(f))["session"] == {"warn": {"tokens": 3}}
    monkeypatch.setenv("ASTERN_SETTINGS", str(f))
    assert sp.load_settings()["session"] == {"warn": {"tokens": 3}}
    with pytest.raises(FileNotFoundError):
        sp.load_settings(str(tmp_path / "nope.json"))
    f.write_text("{")
    with pytest.raises(ValueError, match="not valid JSON"):
        sp.load_settings(str(f))


def test_on_disk_store_and_refresh_runs_the_check(tmp_path, monkeypatch):
    from astern import refresh as r
    from astern import tools
    from astern.store import mk_store

    store = mk_store(tmp_path / "store")
    _session(store, "a", [_turn("2026-09-02T10:00:00Z", 600)])
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"spend": {"session": {"warn": {"tokens": 100}}}}))
    monkeypatch.setattr(tools, "sync", lambda **kw: r.stamp("synced_at", store=kw["store"]) or {})
    monkeypatch.setattr(sp, "datetime", _Frozen)
    monkeypatch.setattr(tools, "index", lambda **kw: r.stamp("indexed_at", store=kw["store"]) or {})
    out = r.refresh(store=str(tmp_path / "store"), settings=str(settings))
    assert [e["id"] for e in out["spend"]["events"]] == ["a"]
    assert (tmp_path / "store" / "events" / "spend").is_dir()
    listed = tools.spend_events(store=str(tmp_path / "store"))
    assert listed["n"] == 1 and listed["events"][0]["level"] == "warn"


class _Frozen(sp.datetime):
    @classmethod
    def now(cls, tz=None):
        return sp.datetime(2026, 9, 2, 12, tzinfo=tz)
