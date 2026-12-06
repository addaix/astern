"""The cross-session reporters, one lens at a time, on hand-written findings.

Each reporter reads ``{session_id: [finding, ...]}``; these tests pin what the aggregate
counts and ranks, what the markdown says, and that an empty input still renders.
"""

import pytest

from astern import report as R
from astern.store import MemoryStore


@pytest.fixture
def mem():
    store = MemoryStore()
    store.sessions["aaaaaaaa-1"] = {"title": "Fix CI", "project": "p"}
    store.sessions["bbbbbbbb-2"] = {"project": "only-project"}
    return store


def f(kind, **evidence):
    return {"kind": kind, "evidence": evidence}


def test_friction_counts_errors_and_splits_retries_by_cause(mem):
    fbs = {
        "aaaaaaaa-1": [
            f("tool_error", tool="Bash"),
            f("tool_error", tool="Bash"),
            f("retry", tool="Edit", digest="d1", attempts=3, after_error=True),
        ],
        "bbbbbbbb-2": [f("retry", tool="Edit", digest="d1", attempts=2)],
    }
    agg = R.aggregate("friction", fbs, store=mem)
    assert agg["kind_counts"] == {"tool_error": 2, "retry": 2}
    assert agg["top_error_tools"] == [("Bash", 2)]
    assert agg["top_retry_digests"] == [
        {"key": "Edit: d1", "attempts": 5, "after_error": 1, "identical_input": 1}
    ]
    assert (agg["retry_after_error_count"], agg["retry_identical_input_count"]) == (1, 1)
    assert [s["session_id"] for s in agg["sessions"]] == ["aaaaaaaa-1", "bbbbbbbb-2"]
    text = R.render("friction", fbs, store=mem)
    assert "# Friction report (2 sessions)" in text and "Edit: d1 — 5 attempts" in text
    assert "| `aaaaaaaa` | Fix CI | 3 | tool_error |" in text


def test_friction_with_nothing_says_none(mem):
    text = R.render("friction", {}, store=mem)
    assert text.count("- none") == 2


def test_rewrites_keep_only_scripts_written_in_two_sessions(mem):
    script = lambda fp: f(
        "inline_script", fingerprint=fp, first_line="python - <<E", language="python"
    )
    fbs = {"s1": [script("x"), script("only-here")], "s2": [script("x")]}
    agg = R.aggregate("rewrites", fbs, store=mem)
    assert (agg["n_scripts"], agg["n_fingerprints"], agg["n_repeated_fingerprints"]) == (
        3,
        2,
        1,
    )
    (group,) = agg["groups"]
    assert group["fingerprint"] == "x" and group["sessions"] == ["s1", "s2"]
    assert "`x` | 2 | 2 | python" in R.render("rewrites", fbs, store=mem)


def test_rewrites_with_no_repeat_say_so(mem):
    assert "no fingerprint repeated" in R.render("rewrites", {"s1": []}, store=mem)


def test_timeline_lists_newest_first_with_its_pull_requests(mem):
    fbs = {
        "aaaaaaaa-1": [
            f(
                "session_timeline",
                ended_at="2026-12-01",
                project="p",
                title="old",
                prs=[{"number": 7}],
                files_touched=["a", "b"],
            )
        ],
        "bbbbbbbb-2": [
            f("session_timeline", ended_at="2026-12-05", project="q", title="new")
        ],
    }
    agg = R.aggregate("timeline", fbs, store=mem)
    assert [r["title"] for r in agg["rows"]] == ["new", "old"]
    text = R.render("timeline", fbs, store=mem)
    assert "#7" in text and "| 2026-12-05 | `bbbbbbbb` | q | new | - | 0 |" in text


def test_cost_sums_dollars_and_tokens_but_not_api_calls(mem):
    fbs = {
        "aaaaaaaa-1": [
            f(
                "session_cost",
                cost_state={"totalCostUSD": 1.5},
                usage_by_model={"m": {"input": 10, "output": 5, "api_calls": 99}},
            )
        ],
        "bbbbbbbb-2": [f("session_cost", usage_by_model={})],
    }
    agg = R.aggregate("cost", fbs, store=mem)
    assert (agg["total_usd"], agg["total_tokens"]) == (1.5, 15)
    assert [r["usd"] for r in agg["sessions"]] == [1.5, None]
    text = R.render("cost", fbs, store=mem)
    assert "Total: $1.5000, 15 tokens" in text and "| only-project | - | 0 |" in text


def test_hygiene_reports_medians_and_ranks_by_unread_edits(mem):
    fbs = {
        "aaaaaaaa-1": [
            f(
                "hygiene",
                read_edit_ratio=2.0,
                write_share=0.1,
                n_unread_edits=1,
                tool_calls_per_turn=3,
                version="2.1",
            )
        ],
        "bbbbbbbb-2": [f("hygiene", read_edit_ratio=4.0, n_unread_edits=5)],
    }
    agg = R.aggregate("hygiene", fbs, store=mem)
    assert agg["medians"]["read_edit_ratio"] == 3.0
    assert agg["medians"]["write_share"] == 0.1
    assert [r["session_id"] for r in agg["sessions"]] == ["bbbbbbbb-2", "aaaaaaaa-1"]
    assert "Fleet medians:" in R.render("hygiene", fbs, store=mem)


def test_hygiene_without_findings_has_no_medians(mem):
    agg = R.aggregate("hygiene", {}, store=mem)
    assert set(agg["medians"].values()) == {None}
    assert "Fleet medians: n/a" in R.render("hygiene", {}, store=mem)


def test_tooling_adds_up_each_family(mem):
    fbs = {
        "s1": [
            f(
                "tooling",
                tools={"Bash": 2},
                mcp_tools={"m__x": 1},
                skills={"deslop": 1},
                subagents={"Explore": 3},
            )
        ],
        "s2": [f("tooling", tools={"Bash": 1})],
    }
    agg = R.aggregate("tooling", fbs, store=mem)
    assert agg["top_tools"] == [("Bash", 3)]
    assert agg["top_subagents"] == [("Explore", 3)]
    text = R.render("tooling", fbs, store=mem)
    assert "- Bash: 3" in text and "## Top skills\n- deslop: 1" in text


def test_a_lens_without_a_reporter_gets_the_generic_count(mem):
    fbs = {"s1": [{"kind": "x"}, {"kind": "x"}, {"kind": "y"}]}
    assert R.aggregate("no-such-lens", fbs, store=mem) == {
        "kind_counts": {"x": 2, "y": 1},
        "n_sessions": 1,
    }
    assert "- **x**: 2" in R.render("no-such-lens", fbs, store=mem)
    assert "- no findings" in R.render("no-such-lens", {}, store=mem)


def test_reach_credits_a_subagent_to_its_parent_session(mem):
    mem.sessions["sub-1"] = {"parent_id": "aaaaaaaa-1"}
    reach = lambda **ev: {"kind": "reach", "label": "dol", "evidence": ev}
    fbs = {
        "aaaaaaaa-1": [
            reach(package="dol", signals={"read": 1}, started_at="2026-12-01T00:00:00")
        ],
        "sub-1": [
            reach(
                package="dol",
                signals={"run": 1},
                used_as_tool=True,
                started_at="2026-12-03T00:00:00",
            )
        ],
    }
    (row,) = R.aggregate("reach", fbs, store=mem)["packages"]
    assert row["sessions"] == 1  # the subagent and its parent are one session
    assert row["used_as_tool"] == 1
    assert row["by_signal"] == {"read": 1, "run": 1}
    assert row["last"].startswith("2026-12-03")
    assert "| `dol` | 1 | 1 |" in R.render("reach", fbs, store=mem)


def test_reach_with_nothing_renders_an_empty_row(mem):
    assert "| none |" in R.render("reach", {}, store=mem)


def test_stats_ranks_by_turns(mem):
    fbs = {
        "aaaaaaaa-1": [f("session_stats", n_turns=1, duration_ms=1000)],
        "bbbbbbbb-2": [
            f("session_stats", n_turns=9, n_tool_calls=4, n_errors=1, duration_ms=2000)
        ],
    }
    assert [r["n_turns"] for r in R.aggregate("stats", fbs, store=mem)["sessions"]] == [
        9,
        1,
    ]
