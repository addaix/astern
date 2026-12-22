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
    assert e["recent_within"]["hours"] == 24.0 and e["figures"]["tokens"] == 1100
    assert len([k for k in store.events if k.startswith("spend/")]) == 1
    # same level: nothing new
    assert sp.check(store=store, settings=cfg, now=NOW)["events"] == []
    # grow to hard: one hard event
    store.turns["a"] = store.turns["a"] + [_turn("2026-09-02T11:30:00Z", 1000)]
    out = sp.check(store=store, settings=cfg, now=NOW)
    assert [(e["level"], e["previous_level"]) for e in out["events"]] == [
        ("hard", "warn")
    ]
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


def test_unconfigured_reports_so_and_clears_only_what_settings_removed(
    store, monkeypatch, tmp_path
):
    cfg = {"session": {"warn": {"tokens": 1000}}}
    assert sp.check(store=store, settings=cfg, now=NOW)["events"]
    # a run that cannot see the settings (no default file) leaves the levels alone
    monkeypatch.setenv("ASTERN_SETTINGS", str(tmp_path / "absent.json"))
    assert sp.check(store=store)["configured"] is False
    assert store.levels["spend/session/a"]["level"] == "warn"
    default = tmp_path / "xdg" / "astern" / "settings.json"
    default.parent.mkdir(parents=True)
    default.write_text(json.dumps({"other_app": {"x": 1}}))  # the default file, no spend
    monkeypatch.delenv("ASTERN_SETTINGS")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert sp.check(store=store)["configured"] is False
    assert store.levels["spend/session/a"]["level"] == "warn"
    # a spend section that sets no threshold: the thresholds were removed
    assert sp.check(store=store, settings={"prices": {"m": {}}})["configured"] is False
    assert store.levels["spend/session/a"]["level"] is None
    assert sp.check(store=store, settings=cfg, now=NOW)["events"]  # crosses again


@pytest.mark.parametrize("value", [[], 0, ""])
def test_a_spend_section_that_is_not_a_mapping_is_refused(tmp_path, value):
    f = tmp_path / "s.json"
    f.write_text(json.dumps({"spend": value}))
    with pytest.raises(ValueError, match="must be a mapping"):
        sp.load_settings(f)
    with pytest.raises(ValueError, match="must be a mapping"):
        sp.load_settings({"spend": value})


def test_unreadable_store_entries_are_reported_not_fatal(store):
    store.levels["spend/session/a"] = ["not", "an", "object"]
    store.levels["spend/project/gone"] = "nor this"
    store.sessions["b"] = {**store.sessions["b"], "cost_state": "broken"}
    store.sessions["junk"] = [1, 2]
    cfg = {"session": {"warn": {"tokens": 1000}}, "project": {"warn": {"tokens": 10**6}}}
    out = sp.check(store=store, settings=cfg, now=NOW)
    assert out["unreadable"] == [
        "levels/spend/project/gone", "levels/spend/session/a", "sessions/junk"
    ]  # fmt: skip
    assert [(e["id"], e["level"]) for e in out["events"]] == [("a", "warn")]
    assert store.levels["spend/session/a"]["level"] == "warn"  # rewritten
    assert store.levels["spend/project/gone"]["level"] is None
    assert sp.check(store=store, settings=cfg, now=NOW)["unreadable"] == ["sessions/junk"]
    assert sp.check(store=store, settings={"prices": {}})["configured"] is False


def test_token_keys_must_be_names_and_events_since_must_parse(store):
    with pytest.raises(ValueError, match="token_keys"):
        sp.load_settings({"token_keys": [""]})
    with pytest.raises(ValueError, match="not an ISO time"):
        sp.events(store=store, since="yesterday")


def test_a_back_dated_check_does_not_count_later_turns(store):
    store.turns["b"] = store.turns["b"] + [_turn("2026-09-03T09:00:00Z", 10**6)]
    t = sp.totals(store, since=sp._when("2026-09-01T12:00:00Z"), until=sp._when(NOW))
    assert t["project"]["q"]["tokens"] == 50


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
    monkeypatch.setattr(
        tools, "sync", lambda **kw: r.stamp("synced_at", store=kw["store"]) or {}
    )
    monkeypatch.setattr(sp, "datetime", _Frozen)
    monkeypatch.setattr(
        tools, "index", lambda **kw: r.stamp("indexed_at", store=kw["store"]) or {}
    )
    out = r.refresh(store=str(tmp_path / "store"), settings=str(settings))
    assert [e["id"] for e in out["spend"]["events"]] == ["a"]
    assert (tmp_path / "store" / "events" / "spend").is_dir()
    listed = tools.spend_events(store=str(tmp_path / "store"))
    assert listed["n"] == 1 and listed["events"][0]["level"] == "warn"


class _Frozen(sp.datetime):
    @classmethod
    def now(cls, tz=None):
        return sp.datetime(2026, 9, 2, 12, tzinfo=tz)


# -- the review's cases ------------------------------------------------------------


def test_a_quiet_project_clears_so_its_next_crossing_is_heard(store):
    cfg = {"project": {"warn": {"tokens": 1000}}}
    assert [e["id"] for e in sp.check(store=store, settings=cfg, now=NOW)["events"]] == [
        "p"
    ]
    # two days later nothing ran: the level clears without an event
    assert sp.check(store=store, settings=cfg, now="2026-09-04T12:00:00Z")["events"] == []
    assert store.levels["spend/project/p"]["level"] is None
    # four days later p crosses again: heard
    _session(store, "c", [_turn("2026-09-06T10:00:00Z", 2000)])
    out = sp.check(store=store, settings=cfg, now="2026-09-06T12:00:00Z")
    assert [(e["id"], e["previous_level"]) for e in out["events"]] == [("p", None)]


def test_bad_settings_cannot_stop_the_refresh(tmp_path, monkeypatch):
    from astern import refresh as r
    from astern import tools

    calls = []
    monkeypatch.setattr(
        tools,
        "sync",
        lambda **kw: (
            calls.append("sync") or r.stamp("synced_at", store=kw["store"]) or {}
        ),
    )
    monkeypatch.setattr(
        tools,
        "index",
        lambda **kw: (
            calls.append("index") or r.stamp("indexed_at", store=kw["store"]) or {}
        ),
    )
    bad = tmp_path / "settings.json"
    bad.write_text(json.dumps({"spend": {"sesion": {}}}))
    with pytest.raises(ValueError, match="unknown key"):
        r.refresh(store=str(tmp_path / "s"), settings=str(bad))
    assert calls == ["sync", "index"] and r.status(store=str(tmp_path / "s"))["ok"]


def test_project_override_merges_per_level_and_null_switches_off(store):
    cfg = {
        "session": {"warn": {"tokens": 100}, "hard": {"tokens": 100_000}},
        "projects": {
            "p": {"session": {"hard": {"tokens": 1_000_000}}},
            "q": {"session": None},
        },
    }
    out = sp.check(store=store, settings=cfg, now=NOW)
    assert [(e["id"], e["level"]) for e in out["events"]] == [("a", "warn")]  # b is off
    assert out["events"][0]["limits"]["hard"] == {"tokens": 1_000_000}
    off_warn = {
        "session": {"warn": {"tokens": 100}},
        "projects": {"p": {"session": {"warn": None}}},
    }
    assert [
        e["id"] for e in sp.check(store=MemoryStore(), settings=off_warn)["events"]
    ] == []
    with pytest.raises(ValueError, match=r"projects\.p\.session \(merged\).*below warn"):
        sp.load_settings(
            {
                "session": {"warn": {"tokens": 100}},
                "projects": {"p": {"session": {"hard": {"tokens": 50}}}},
            }
        )


def test_removing_a_scope_clears_its_levels(store):
    cfg = {"session": {"warn": {"tokens": 1000}}, "project": {"warn": {"tokens": 1}}}
    assert len(sp.check(store=store, settings=cfg, now=NOW)["events"]) == 3
    sp.check(store=store, settings={"project": {"warn": {"tokens": 1}}}, now=NOW)
    assert store.levels["spend/session/a"]["level"] is None
    assert [e["id"] for e in sp.check(store=store, settings=cfg, now=NOW)["events"]] == [
        "a"
    ]


def test_names_that_look_alike_keep_their_own_state():
    s = MemoryStore()
    _session(s, "s1", [_turn("2026-09-02T10:00:00Z", 10)], project="x y")
    _session(s, "s2", [_turn("2026-09-02T10:00:00Z", 10)], project="x_y")
    cfg = {"project": {"warn": {"tokens": 5}}}
    assert len(sp.check(store=s, settings=cfg, now=NOW)["events"]) == 2
    assert sp.check(store=s, settings=cfg, now=NOW)["events"] == []


def test_cost_prices_every_named_kind_and_unknown_kinds_are_refused(store):
    prices = {"claude-opus-*": {"input_tokens": 10.0, "output_tokens": 50.0}}
    store.turns["b"] = [_turn("2026-09-02T11:00:00Z", 1000, out=1000)]
    t = sp.totals(
        store,
        since=sp._when("2026-09-01T12:00:00Z"),
        token_keys=["output_tokens"],
        prices=prices,
    )
    assert t["session"]["b"]["tokens"] == 1000
    assert t["session"]["b"]["cost_usd"] == pytest.approx((1000 * 10 + 1000 * 50) / 1e6)
    with pytest.raises(ValueError, match="unknown token kind"):
        sp.load_settings({"prices": {"m": {"input_tokns": 15}}})
    with pytest.raises(ValueError, match="too large"):
        sp.load_settings({"window_hours": 1e12})


def test_naive_now_is_utc(store):
    from datetime import datetime

    out = sp.check(
        store=store,
        settings={"session": {"warn": {"tokens": 1000}}},
        now=datetime(2026, 9, 2, 12),
    )
    assert out["window"]["until"] == NOW


def test_orphan_subagent_rolls_up_and_missing_ended_at_falls_back_to_turns():
    s = MemoryStore()
    _session(s, "sub", [_turn("2026-09-02T10:00:00Z", 500)], parent="absent")
    _session(s, "noend", [_turn("2026-09-02T10:00:00Z", 700)])
    s.sessions["noend"]["ended_at"] = s.sessions["noend"]["started_at"] = ""
    t = sp.totals(s, since=sp._when("2026-09-01T12:00:00Z"))
    assert (
        set(t["session"]) == {"absent", "noend"}
        and t["session"]["absent"]["tokens"] == 500
    )
    assert t["session"]["absent"]["project"] == "p"


def test_session_events_say_the_window_only_chose_them(store):
    (e,) = sp.check(
        store=store, settings={"session": {"warn": {"tokens": 1000}}}, now=NOW
    )["events"]
    assert "window" not in e and e["recent_within"]["hours"] == 24.0
    assert e["figures"]["counted"].startswith("whole session")


# -- review round 2 ------------------------------------------------------------------


@pytest.mark.parametrize(
    "cfg, msg",
    [
        ({"projects": [1]}, "spend.projects: expected a mapping"),
        ({"prices": [1]}, "spend.prices: expected a mapping"),
        ({"token_keys": 5}, "spend.token_keys: expected a list"),
        ({"window_hours": 2e7}, "too large"),
        ({"prices": {"m": {"input_tokens": float("inf")}}}, "expected a number"),
    ],
)
def test_round2_bad_settings_are_value_errors(cfg, msg):
    with pytest.raises(ValueError, match=msg):
        sp.load_settings(cfg)


def test_a_settings_file_lends_only_its_spend_section(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"homes": ["x"]}))
    assert sp.load_settings(str(f)) == {}
    f.write_text(
        json.dumps({"homes": ["x"], "spend": {"session": {"warn": {"tokens": 1}}}})
    )
    assert sp.load_settings(str(f)) == {"session": {"warn": {"tokens": 1}}}


def test_empty_and_underscore_project_names_keep_their_own_state():
    s = MemoryStore()
    _session(s, "s1", [_turn("2026-09-02T10:00:00Z", 10)], project="")
    _session(s, "s2", [_turn("2026-09-02T10:00:00Z", 1)], project="_")
    cfg = {"project": {"warn": {"tokens": 5}}}
    assert [e["id"] for e in sp.check(store=s, settings=cfg, now=NOW)["events"]] == [""]
    assert sp.check(store=s, settings=cfg, now=NOW)["events"] == []


def test_unconfiguring_clears_levels_so_the_next_crossing_is_heard(store):
    cfg = {"project": {"warn": {"tokens": 1000}}}
    assert [e["id"] for e in sp.check(store=store, settings=cfg, now=NOW)["events"]] == [
        "p"
    ]
    sp.check(store=store, settings={}, now=NOW)
    assert store.levels["spend/project/p"]["level"] is None
    assert [e["id"] for e in sp.check(store=store, settings=cfg, now=NOW)["events"]] == [
        "p"
    ]


def test_a_whole_settings_mapping_without_spend_is_told_where_thresholds_go():
    with pytest.raises(ValueError, match="under 'spend'"):
        sp.load_settings({"other_app": {"x": 1}})


@pytest.mark.parametrize("whole", [{"spend": None}, {"spend": {}}, {"other_app": {}}])
def test_a_named_file_that_switches_thresholds_off_clears_levels(store, tmp_path, whole):
    sp.check(store=store, settings={"session": {"warn": {"tokens": 1000}}}, now=NOW)
    f = tmp_path / "s.json"
    f.write_text(json.dumps(whole))
    assert sp.check(store=store, settings=f)["configured"] is False
    assert store.levels["spend/session/a"]["level"] is None


def test_a_level_entry_that_is_not_json_is_reported_and_rewritten(store, tmp_path):
    from astern.store import mk_store

    js = mk_store(tmp_path / "st")
    for sid in store.sessions:
        js.sessions[sid], js.turns[sid] = store.sessions[sid], store.turns[sid]
    cfg = {"session": {"warn": {"tokens": 1000}}}
    sp.check(store=js, settings=cfg, now=NOW)
    bad = [f for f in (tmp_path / "st").rglob("*.json") if "levels" in f.parts]
    assert bad
    for f in bad:
        f.write_text('{"id": "a", "lev')  # an interrupted write
    out = sp.check(store=js, settings=cfg, now=NOW)
    assert out["unreadable"] and [e["id"] for e in out["events"]] == ["a"]
    assert sp.check(store=js, settings=cfg, now=NOW)["unreadable"] == []


@pytest.mark.parametrize(
    "damage",
    [
        lambda st: st.turns.__setitem__("b", {"not": "a list"}),
        lambda st: st.turns.__setitem__("b", ["a string turn", *st.turns["b"]]),
        lambda st: st.sessions.__setitem__("b", {**st.sessions["b"], "parent_id": ["x"]}),
        lambda st: st.turns.__setitem__(
            "b",
            [{**st.turns["b"][0], "usage": {"input_tokens": "lots"}, "models": {"m": 1}}],
        ),
        lambda st: st.turns.__setitem__("b", [{**st.turns["b"][0], "usage": "broken"}]),
    ],
)
def test_malformed_turn_data_is_reported_not_fatal(store, damage):
    damage(store)
    cfg = {"session": {"warn": {"tokens": 1000}}}
    out = sp.check(store=store, settings=cfg, now=NOW)
    assert [(e["id"], e["level"]) for e in out["events"]] == [("a", "warn")]


def test_malformed_turns_are_named_in_unreadable(store):
    store.turns["b"] = {"not": "a list"}
    store.sessions["a-sub"] = {**store.sessions["a-sub"], "parent_id": 7}
    out = sp.check(
        store=store, settings={"project": {"warn": {"tokens": 10**9}}}, now=NOW
    )
    assert {"turns/b", "sessions/a-sub"} <= set(out["unreadable"])


def test_a_named_settings_file_that_is_missing_is_said(store, monkeypatch, tmp_path):
    monkeypatch.setenv("ASTERN_SETTINGS", str(tmp_path / "gone.json"))
    out = sp.check(store=store)
    assert out["configured"] is False and out["settings_missing"].endswith("gone.json")


def test_store_entries_that_cannot_be_read_are_named(tmp_path):
    from astern.store import mk_store

    st = mk_store(tmp_path / "st")
    ts = "2026-09-02T10:00:00Z"
    for sid, n in (("a", 1100), ("b", 50), ("c", 10)):
        st.sessions[sid] = {"project": "p", "started_at": ts, "ended_at": ts}
        st.turns[sid] = [{"timestamp": ts, "models": ["m"], "usage": {"input_tokens": n}}]
    files = {f.stem: f for f in (tmp_path / "st").rglob("*.json")}
    sess = [f for f in (tmp_path / "st").rglob("b.json") if "sessions" in f.parts]
    turns = [f for f in (tmp_path / "st").rglob("c.json") if "turns" in f.parts]
    assert sess and turns and files
    sess[0].write_bytes(b"\xff\xfe binary")
    turns[0].write_bytes(b"\xff\xfe binary")
    out = sp.check(store=st, settings={"session": {"warn": {"tokens": 1000}}}, now=NOW)
    assert [e["id"] for e in out["events"]] == ["a"]
    assert {"sessions/b", "turns/c"} <= set(out["unreadable"])


def test_an_absurd_count_is_damage_not_spend(store):
    store.turns["b"] = [{**store.turns["b"][0], "usage": {"input_tokens": 10**400}}]
    cfg = {
        "session": {"warn": {"tokens": 1000}},
        "prices": {"claude-opus-x": {"input_tokens": 1}},
    }
    out = sp.check(store=store, settings=cfg, now=NOW)
    assert [e["id"] for e in out["events"]] == ["a"]


def test_refresh_shows_a_missing_settings_file(tmp_path, monkeypatch):
    from astern import refresh

    monkeypatch.setenv("ASTERN_SETTINGS", str(tmp_path / "gone.json"))
    monkeypatch.setattr(refresh, "_summarize", lambda s: {})
    from astern import tools

    monkeypatch.setattr(tools, "sync", lambda store=None: {})
    monkeypatch.setattr(refresh, "status", lambda **kw: {})
    out = refresh.refresh(store=MemoryStore(), index=False, spend=True, topics=False)
    assert out["spend"]["settings_missing"].endswith("gone.json")


def test_a_level_file_dol_cannot_decode_and_a_directory_in_place_are_named(tmp_path):
    from astern.store import mk_store

    st = mk_store(tmp_path / "st")
    ts = "2026-09-02T10:00:00Z"
    for sid, n in (("a", 1100), ("b", 50)):
        st.sessions[sid] = {"project": "p", "started_at": ts, "ended_at": ts}
        st.turns[sid] = [{"timestamp": ts, "models": ["m"], "usage": {"input_tokens": n}}]
    cfg = {"session": {"warn": {"tokens": 1000}}}
    sp.check(store=st, settings=cfg, now=NOW)
    (level,) = [f for f in (tmp_path / "st" / "levels").rglob("*.json") if "a" in f.stem]
    level.write_bytes(b"\xff\xfe binary")
    turns_b = next((tmp_path / "st" / "turns").rglob("b.json"))
    turns_b.unlink()
    turns_b.mkdir()  # a directory where the file was
    out = sp.check(store=st, settings=cfg, now=NOW)
    assert "turns/b" in out["unreadable"]
    assert any(u.startswith("levels/spend/session/") for u in out["unreadable"])
    assert [e["id"] for e in out["events"]] == ["a"]  # the level read as none: re-armed
    assert not any(
        u.startswith("levels/")
        for u in sp.check(store=st, settings=cfg, now=NOW)["unreadable"]
    )  # and rewritten


def test_a_directory_in_place_of_a_level_that_crosses_is_named_not_fatal(tmp_path):
    from astern.store import mk_store

    st = mk_store(tmp_path / "st")
    ts = "2026-09-02T10:00:00Z"
    st.sessions["a"] = {"project": "p", "started_at": ts, "ended_at": ts}
    st.turns["a"] = [{"timestamp": ts, "models": ["m"], "usage": {"input_tokens": 1100}}]
    cfg = {"session": {"warn": {"tokens": 1000}}}
    sp.check(store=st, settings=cfg, now=NOW)
    (level,) = (tmp_path / "st" / "levels").rglob("*.json")
    level.unlink()
    level.mkdir()
    for _ in range(2):  # no crash, no event repeated run after run
        out = sp.check(store=st, settings=cfg, now=NOW)
        assert out["events"] == [] and any(
            u.startswith("levels/") for u in out["unreadable"]
        )
    assert (
        sp.check(store=st, settings={"prices": {}})["configured"] is False
    )  # clear: no crash


def test_a_directory_in_place_of_an_event_file_is_passed_over_or_named(tmp_path):
    from astern.store import mk_store

    def store_with_a_crossing(root):
        st = mk_store(root)
        ts = "2026-09-02T10:00:00Z"
        st.sessions["a"] = {"project": "p", "started_at": ts, "ended_at": ts}
        st.turns["a"] = [
            {"timestamp": ts, "models": ["m"], "usage": {"input_tokens": 1100}}
        ]
        return st

    cfg = {"session": {"warn": {"tokens": 1000}}}
    key = sp._event_key(sp._when(NOW), "session", "a", "warn")
    events_dir = tmp_path / "one" / "events"
    (events_dir / f"{key}.json").mkdir(parents=True)  # its own key is a directory
    st = store_with_a_crossing(tmp_path / "one")
    out = sp.check(store=st, settings=cfg, now=NOW)
    assert [e["id"] for e in out["events"]] == ["a"]
    assert out["unreadable"] == [f"events/{key}"]  # the directory is named, every run
    assert (events_dir / f"{key}-2.json").is_file()  # the next suffix took it

    events_dir = tmp_path / "all" / "events"
    for suffix in ["", *(f"-{n}" for n in range(2, sp.EVENT_WRITE_TRIES + 1))]:
        (events_dir / f"{key}{suffix}.json").mkdir(parents=True)
    st = store_with_a_crossing(tmp_path / "all")
    out = sp.check(store=st, settings=cfg, now=NOW)  # no crash
    assert [e["id"] for e in out["events"]] == ["a"]
    assert f"events/{key}" in out["unreadable"]
    assert sp.check(store=st, settings=cfg, now=NOW)["events"] == []  # not repeated


def test_a_session_whose_level_entry_is_blocked_is_still_listed_at_its_level(tmp_path):
    from astern.store import mk_store

    st = mk_store(tmp_path / "st")
    ts = "2026-09-02T10:00:00Z"
    st.sessions["a"] = {"project": "p", "started_at": ts, "ended_at": ts}
    st.turns["a"] = [{"timestamp": ts, "models": ["m"], "usage": {"input_tokens": 1100}}]
    cfg = {"session": {"warn": {"tokens": 1000}}}
    sp.check(store=st, settings=cfg, now=NOW)
    (level,) = (tmp_path / "st" / "levels").rglob("*.json")
    level.unlink()
    level.mkdir()
    out = sp.check(store=st, settings=cfg, now=NOW)
    assert [(a["scope"], a["id"], a["level"]) for a in out["at_level"]] == [
        ("session", "a", "warn")
    ]


def test_a_write_error_that_is_not_a_directory_is_raised_not_lost(tmp_path, monkeypatch):
    import errno

    from astern.store import mk_store

    st = mk_store(tmp_path / "st")
    ts = "2026-09-02T10:00:00Z"
    st.sessions["a"] = {"project": "p", "started_at": ts, "ended_at": ts}
    st.turns["a"] = [{"timestamp": ts, "models": ["m"], "usage": {"input_tokens": 1100}}]
    events = st.events

    write = type(events).__setitem__

    def full(self, key, value):  # only an event write fails: levels and the rest are fine
        if key.startswith(f"{sp.SECTION}/2"):
            raise KeyError(OSError(errno.ENOSPC, "No space left on device"))
        write(self, key, value)

    monkeypatch.setattr(type(events), "__setitem__", full)
    with pytest.raises(KeyError, match="No space"):
        sp.check(store=st, settings={"session": {"warn": {"tokens": 1000}}}, now=NOW)
    assert (
        list(st.levels) == []
    )  # nothing claims the crossing was kept: the next run retries


def test_an_event_kept_before_a_later_write_fails_is_still_told(tmp_path, monkeypatch):
    import errno

    from astern.store import mk_store

    st = mk_store(tmp_path / "st")
    ts = "2026-09-02T10:00:00Z"
    for sid in ("a", "b"):
        st.sessions[sid] = {"project": "p", "started_at": ts, "ended_at": ts}
        st.turns[sid] = [
            {"timestamp": ts, "models": ["m"], "usage": {"input_tokens": 1100}}
        ]
    write = type(st.events).__setitem__
    written, failed = [], []

    def full_on_the_second(self, key, value):
        if key.startswith(f"{sp.SECTION}/2") and written:  # the second event of the run
            failed.append(key)
            raise KeyError(OSError(errno.ENOSPC, "No space left on device"))
        if key.startswith(f"{sp.SECTION}/2"):
            written.append(value["id"])
        write(self, key, value)

    monkeypatch.setattr(type(st.events), "__setitem__", full_on_the_second)
    told = []
    cfg = {"session": {"warn": {"tokens": 1000}}}
    with pytest.raises(KeyError, match="No space"):
        sp.check(store=st, settings=cfg, now=NOW, notify=told.append)
    first, second = written[0], ({"a", "b"} - set(written)).pop()
    assert failed and [e["id"] for e in told] == [
        first
    ]  # kept, so told before the failure
    monkeypatch.setattr(type(st.events), "__setitem__", write)
    out = sp.check(store=st, settings=cfg, now=NOW, notify=told.append)
    assert [e["id"] for e in out["events"]] == [
        second
    ]  # the failed one comes again, once
    assert [e["id"] for e in told] == [first, second]
