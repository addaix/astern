"""Tests for astern.items: the join rules, the per-item record, the distribution floor."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from astern import items as it
from astern import tools
from astern.store import MemoryStore

T0 = datetime(2026, 9, 1, 10, 0, tzinfo=timezone.utc)


def _turn(i, minutes, prompt="do it", model="m1", out=100):
    return {
        "index": i,
        "timestamp": (T0 + timedelta(minutes=minutes)).isoformat(),
        "user_prompt": prompt,
        "models": [model],
        "usage": {"input_tokens": 10, "output_tokens": out, "api_calls": 1},
    }


def _store():
    s = MemoryStore()
    s.sessions["a"] = {"git_branch": "fix/issue-12-thing", "bridge_session_id": "cse_BR1"}
    s.turns["a"] = [_turn(0, 0), _turn(1, 2, "again"), _turn(2, 60)]  # a 58-minute gap
    s.sessions["a-sub"] = {"parent_id": "a", "git_branch": ""}
    s.turns["a-sub"] = [
        _turn(0, 1, "sub brief", model="m2"),
        _turn(1, 2, "x", model="m2"),
    ]
    s.sessions["b"] = {"git_branch": "other", "bridge_session_id": ""}
    s.turns["b"] = [_turn(0, 0)]
    return s


def test_trailer_beats_branch_and_includes_subagents():
    item = {"id": "pr1", "branch": "other", "trailer_sessions": ["BR1"]}
    rule, ids = it.join_item(_store(), item)
    assert rule == "trailer" and ids == ["a", "a-sub"]


def test_branch_then_issue_rules_and_no_match():
    s = _store()
    assert it.join_item(s, {"branch": "fix/issue-12-thing"})[0] == "branch"
    assert it.join_item(s, {"branch": "feat/x", "text": "closes #12"})[0] == "issue"
    assert it.join_item(s, {"branch": "feat/x", "text": "nothing"}) == (None, [])


def test_record_caps_idle_gaps_sums_models_and_excludes_subagent_prompts():
    item = {
        "id": "pr1",
        "trailer_sessions": ["BR1"],
        "merged_at": (T0 + timedelta(hours=3)).isoformat(),
    }
    r = it.item_record(_store(), item, idle=300)
    # parent: 2 min + capped 5 min; subagent: 1 min
    assert r["agent_seconds"] == 120 + 300 + 60
    assert r["tokens_by_model"]["m1"]["output_tokens"] == 300
    assert r["tokens_by_model"]["m2"]["output_tokens"] == 200
    assert r["owner_prompts"] == 3  # the subagent's prompts are briefs, not the owner
    assert r["owner_minutes"] == 5 + 2 + 5  # first prompt = window, then min(window, gap)
    assert r["elapsed_seconds"] == 3 * 3600


def test_dispatch_briefs_are_not_owner_prompts():
    s = _store()
    s.turns["a"][1]["user_prompt"] = "Reply in at most five lines: go"
    r = it.item_record(s, {"trailer_sessions": ["BR1"]})
    assert r["owner_prompts"] == 2


def test_distribution_refuses_small_samples_and_skips_unjoined():
    rows = [
        {"kind": {"s": "small"}, "sessions": ["x"], "agent_seconds": 10 * i}
        for i in range(1, 6)
    ]
    rows += [{"kind": {"s": "small"}, "sessions": [], "agent_seconds": 0}]
    rows += [{"kind": {"s": "big"}, "sessions": ["x"], "agent_seconds": 1}]
    d = it.distribution(rows, by="s", min_n=5)
    assert d["unjoined"] == 1
    assert d["groups"]["small"]["median"] == 30.0 and d["groups"]["small"]["p90"] == 46.0
    assert d["groups"]["big"] == {"n": 1, "refused": "n < 5"}


def test_tools_items_and_item_stats_round_trip(tmp_path, monkeypatch):
    from astern.store import Store

    st = Store(root=tmp_path / "st")
    st.sessions["a"] = {"git_branch": "b1"}
    st.turns["a"] = [_turn(0, 0), _turn(1, 3)]
    f = tmp_path / "items.json"
    f.write_text(json.dumps([{"id": "1", "branch": "b1", "kind": {"size": "s"}}]))
    out = tools.items(str(f), store=str(st.root))
    assert out["records"][0]["join_rule"] == "branch"
    assert out["records"][0]["agent_seconds"] == 180
    r = tmp_path / "records.json"
    r.write_text(json.dumps(out))
    assert tools.item_stats(str(r), by="size")["groups"]["s"]["refused"] == "n < 5"
