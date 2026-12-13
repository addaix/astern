"""Tests for astern.ledger: the plan/mark idempotency state machine."""

from __future__ import annotations

from astern import ledger


def _turns(n):
    return [{"uuid": f"u{i + 1}"} for i in range(n)]


# --- plan() ------------------------------------------------------------------


def test_plan_never_analyzed_is_full():
    p = ledger.plan({}, lens="stats", version=1, turns=_turns(5), incremental=False)
    assert p.action == "full"
    assert p.from_index == 0


def test_plan_skip_when_all_turns_covered():
    entry = {}
    ledger.mark(entry, lens="stats", version=1, through_index=5, through_uuid="u5")
    p = ledger.plan(entry, lens="stats", version=1, turns=_turns(5), incremental=False)
    assert p.action == "skip"


def test_plan_incremental_when_grown_and_lens_is_incremental():
    entry = {}
    ledger.mark(entry, lens="problems", version=1, through_index=10, through_uuid="u10")
    p = ledger.plan(entry, lens="problems", version=1, turns=_turns(14), incremental=True)
    assert p.action == "incremental"
    assert p.from_index == 10


def test_plan_full_when_grown_but_lens_not_incremental():
    entry = {}
    ledger.mark(entry, lens="stats", version=1, through_index=10, through_uuid="u10")
    p = ledger.plan(entry, lens="stats", version=1, turns=_turns(14), incremental=False)
    assert p.action == "full"
    assert p.from_index == 0


def test_plan_full_on_version_bump():
    entry = {}
    ledger.mark(entry, lens="problems", version=1, through_index=10, through_uuid="u10")
    p = ledger.plan(entry, lens="problems", version=2, turns=_turns(10), incremental=True)
    assert p.action == "full"
    assert p.from_index == 0
    assert "1" in p.reason and "2" in p.reason


def test_plan_full_on_version_bump_even_when_shrunk_or_equal_turns():
    entry = {}
    ledger.mark(entry, lens="problems", version=1, through_index=20, through_uuid="u20")
    # even if the "new" turn count is smaller, a version bump always forces full.
    p = ledger.plan(entry, lens="problems", version=2, turns=_turns(5), incremental=True)
    assert p.action == "full"


def test_plan_full_when_the_turn_list_changed_under_the_lens():
    """An entry with only ``through_uuid`` (before ``through_digest``) checks the last turn."""
    entry = {}
    ledger.mark(entry, lens="problems", version=1, through_index=2, through_uuid="u2")
    kw = {"lens": "problems", "version": 1, "incremental": True}
    prefix = [{"uuid": "u1"}, {"uuid": "u2"}, {"uuid": "u3"}]
    assert ledger.plan(entry, turns=prefix, **kw).action == "incremental"
    inserted = [{"uuid": "u1"}, {"uuid": "x"}, {"uuid": "u2"}, {"uuid": "u3"}]
    p = ledger.plan(entry, turns=inserted, **kw)
    assert (p.action, p.from_index) == ("full", 0) and "no longer" in p.reason
    # fewer turns, same split: an older copy of the transcript, never a reason to pay again
    shrunk = ledger.plan(entry, turns=[{"uuid": "u1"}], **kw)
    assert shrunk.action == "skip" and "older copy" in shrunk.reason
    # the same count with another turn at the anchor used to be a skip
    swapped = [{"uuid": "u1"}, {"uuid": "y"}, {"uuid": "u3"}]
    assert ledger.plan(entry, turns=swapped, **kw).action == "full"
    # without a recorded uuid there is nothing to compare
    bare = {}
    ledger.mark(bare, lens="problems", version=1, through_index=2)
    assert ledger.plan(bare, turns=inserted, **kw).action == "incremental"


def test_plan_an_older_copy_skips_only_a_judged_lens():
    """A heuristic lens re-runs on any shrink: its findings must not point past the stored turns (#84)."""
    turns3 = [{"uuid": "u1"}, {"uuid": "u2"}, {"uuid": "u3"}]
    for kind, expected in (("L", "skip"), ("H", "full")):
        entry = {}
        ledger.mark(
            entry,
            lens="stats",
            version=1,
            through_index=3,
            through_uuid="u3",
            through_digest=ledger.turns_digest(turns3),
            first_uuid="u1",
        )
        p = ledger.plan(
            entry,
            lens="stats",
            version=1,
            incremental=False,
            turns=[{"uuid": "u1"}],
            kind=kind,
        )
        assert (p.action, p.from_index) == (expected, 1 if expected == "skip" else 0), (
            kind,
            p,
        )


def test_plan_a_legacy_entry_resplit_into_fewer_turns_reruns_a_heuristic_lens():
    entry = {}
    ledger.mark(entry, lens="episodes", version=3, through_index=4)  # no uuid, no digest
    p = ledger.plan(
        entry,
        lens="episodes",
        version=3,
        incremental=False,
        turns=[{"uuid": "n1"}, {"uuid": "n2"}],
        kind="H",
    )
    assert p.action == "full"


def test_plan_zero_turns_reruns_a_heuristic_lens_on_a_version_bump_or_lost_turns():
    kw = {"lens": "stats", "turns": [], "incremental": False, "kind": "H"}
    entry = {}
    ledger.mark(entry, lens="stats", version=1, through_index=0)
    assert ledger.plan(entry, version=1, **kw).action == "skip"
    seen3 = {}
    ledger.mark(seen3, lens="stats", version=1, through_index=3)
    gone = ledger.plan(seen3, version=1, **kw)  # 3 turns seen, none left: findings dangle
    assert gone.action == "full" and "re-analyzing" in gone.reason
    assert ledger.plan(seen3, version=1, **{**kw, "kind": "L"}).action == "skip"
    bumped = ledger.plan(entry, version=2, **kw)
    assert bumped.action == "full" and "1 → 2" in bumped.reason
    assert ledger.plan({}, version=2, **kw).action == "full"
    # a judged lens never runs on no turns, whatever its version
    judged = {**kw, "kind": "L"}
    assert ledger.plan(entry, version=2, **judged).action == "skip"
    assert ledger.plan({}, version=1, **judged).action == "skip"


# --- mark(): usage accumulation ------------------------------------------------


def test_mark_usage_accumulates_across_incremental_runs_same_version():
    entry = {}
    ledger.mark(
        entry, lens="problems", version=1, through_index=5, usage={"input_tokens": 100}
    )
    ledger.mark(
        entry, lens="problems", version=1, through_index=10, usage={"input_tokens": 50}
    )
    assert entry["lenses"]["problems"]["usage"]["input_tokens"] == 150
    assert entry["lenses"]["problems"]["runs"] == 2
    assert entry["lenses"]["problems"]["through_index"] == 10


def test_mark_usage_resets_on_version_change():
    entry = {}
    ledger.mark(
        entry, lens="problems", version=1, through_index=5, usage={"input_tokens": 100}
    )
    ledger.mark(
        entry, lens="problems", version=2, through_index=5, usage={"input_tokens": 7}
    )
    assert entry["lenses"]["problems"]["usage"]["input_tokens"] == 7
    assert entry["lenses"]["problems"]["version"] == 2
    assert entry["lenses"]["problems"]["runs"] == 1


def test_mark_without_usage_leaves_empty_usage_dict():
    entry = {}
    ledger.mark(entry, lens="stats", version=1, through_index=1)
    assert entry["lenses"]["stats"]["usage"] == {}


def test_mark_ignores_non_numeric_usage_values():
    entry = {}
    ledger.mark(
        entry,
        lens="problems",
        version=1,
        through_index=1,
        usage={"note": "n/a", "input_tokens": 3},
    )
    assert entry["lenses"]["problems"]["usage"] == {"input_tokens": 3}


def test_mark_two_different_lenses_are_independent():
    entry = {}
    ledger.mark(entry, lens="stats", version=1, through_index=5)
    ledger.mark(entry, lens="friction", version=1, through_index=3)
    assert set(entry["lenses"]) == {"stats", "friction"}
    assert entry["lenses"]["stats"]["through_index"] == 5
    assert entry["lenses"]["friction"]["through_index"] == 3


# --- source_changed() / touch_source() ------------------------------------------


def test_source_changed_true_when_no_prior_source():
    assert ledger.source_changed({}, {"size": 10, "mtime": 1.0}) is True


def test_touch_source_then_unchanged_fingerprint_is_not_changed():
    entry = {}
    fp = {"size": 10, "mtime": 123.456}
    ledger.touch_source(
        entry, path="/p/s.jsonl", home="claude", fingerprint=fp, n_turns=3, last_uuid="u3"
    )
    assert ledger.source_changed(entry, fp) is False
    assert entry["n_turns"] == 3
    assert entry["last_turn_uuid"] == "u3"
    assert entry["source"]["path"] == "/p/s.jsonl"
    assert entry["source"]["home"] == "claude"


def test_touch_source_then_changed_fingerprint_is_changed():
    entry = {}
    fp1 = {"size": 10, "mtime": 100.0}
    fp2 = {"size": 20, "mtime": 200.0}
    ledger.touch_source(
        entry,
        path="/p/s.jsonl",
        home="claude",
        fingerprint=fp1,
        n_turns=3,
        last_uuid="u3",
    )
    assert ledger.source_changed(entry, fp2) is True


# --- get_entry() ---------------------------------------------------------------


def test_get_entry_missing_returns_empty_dict():
    assert ledger.get_entry({}, "nope") == {}


def test_get_entry_returns_a_copy_not_a_live_reference():
    store = {"sid": {"n_turns": 1}}
    e = ledger.get_entry(store, "sid")
    e["n_turns"] = 999
    assert store["sid"]["n_turns"] == 1


def _seen(uuids, **kw):
    entry, turns = {}, [{"uuid": u} for u in uuids]
    ledger.mark(
        entry,
        lens="problems",
        version=1,
        through_index=len(turns),
        through_uuid=turns[-1]["uuid"],
        through_digest=ledger.turns_digest(turns),
        **kw,
    )
    return entry


_KW = {"lens": "problems", "version": 1, "incremental": True}


def test_the_digest_catches_a_re_split_that_keeps_the_last_turn_in_place():
    entry = _seen(["u1", "u2", "u3"])
    moved = [{"uuid": "u1"}, {"uuid": "x"}, {"uuid": "u3"}, {"uuid": "u4"}]  # u2 → x
    p = ledger.plan(entry, turns=moved, **_KW)
    assert p.action == "full" and "no longer" in p.reason
    grown = [{"uuid": u} for u in ("u1", "u2", "u3", "u4")]
    assert ledger.plan(entry, turns=grown, **_KW).action == "incremental"


def test_an_empty_turn_list_never_pays_a_judge():
    entry = _seen(["u1", "u2", "u3"])
    assert ledger.plan(entry, turns=[], **_KW).action == "skip"
    assert ledger.plan({}, turns=[], **_KW).action == "skip"


def test_a_heuristic_lens_still_reports_on_a_session_without_turns():
    assert ledger.plan({}, turns=[], kind="H", **_KW).action == "full"
    entry = _seen(["u1"])
    # the lens saw a turn that is gone: it re-runs, free, rather than keep findings about it (#84)
    assert ledger.plan(entry, turns=[], kind="H", **_KW).action == "full"
    assert ledger.plan(entry, turns=[], kind="L", **_KW).action == "skip"


def test_a_source_that_does_not_say_its_split_is_version_1():
    older = [{"uuid": "u1"}, {"uuid": "u2"}]
    entry = _seen(["u1", "u2", "u3"], first_uuid="u1", turns_version=1)
    entry["source"] = {"size": 1}  # written before turns_version was recorded
    assert ledger.plan(entry, turns=older, **_KW).action == "skip"
    entry = _seen(["u1", "u2", "u3"], first_uuid="u1", turns_version=2)
    entry["source"] = {"size": 1}
    assert ledger.plan(entry, turns=older, **_KW).action == "full"


def test_fewer_turns_are_a_re_split_only_when_the_stored_split_changed():
    entry = _seen(["u1", "u2", "u3"], first_uuid="u1", turns_version=2)
    entry["source"] = {"turns_version": 2}
    older = [{"uuid": "u1"}, {"uuid": "u2"}]
    assert ledger.plan(entry, turns=older, **_KW).action == "skip"
    entry["source"]["turns_version"] = 3  # sync re-split the stored turns
    p = ledger.plan(entry, turns=older, **_KW)
    assert p.action == "full" and "split" in p.reason


def test_fewer_turns_from_another_session_are_not_an_older_copy():
    entry = _seen(["u1", "u2", "u3"], first_uuid="u1")
    other = [{"uuid": "zz"}, {"uuid": "yy"}]
    p = ledger.plan(entry, turns=other, **_KW)
    assert p.action == "full" and "not the session" in p.reason


def test_the_digest_keeps_the_order_of_the_turns():
    entry = _seen(["u1", "u2", "u3"])
    swapped = [{"uuid": "u2"}, {"uuid": "u1"}, {"uuid": "u3"}, {"uuid": "u4"}]
    assert ledger.plan(entry, turns=swapped, **_KW).action == "full"


def test_a_lens_kind_other_than_h_or_l_is_refused():
    import pytest

    from astern.lenses import lens

    with pytest.raises(ValueError, match="kind is one of"):
        lens("paid_lens", kind="l")


# --- #82: a growing last turn, a new split, turns required -----------------------------


def _live(n, ended="2026-12-01T10:00:00Z"):
    turns = [
        {"uuid": f"u{i + 1}", "ended_at": f"2026-12-01T09:0{i}:00Z"} for i in range(n)
    ]
    turns[-1]["ended_at"] = ended
    return turns


def test_plan_reanalyzes_a_last_turn_that_grew_after_it_was_read():
    seen = _live(3)
    entry = {}
    ledger.mark(
        entry,
        lens="problems",
        version=1,
        through_index=3,
        through_uuid="u3",
        through_digest=ledger.turns_digest(seen),
        through_ended_at=seen[-1]["ended_at"],
    )
    assert ledger.plan(entry, turns=seen, **_KW).action == "skip"
    later = _live(3, ended="2026-12-01T10:05:00Z")  # same uuids, the turn got its answer
    p = ledger.plan(entry, turns=later, **_KW)
    assert (p.action, p.from_index) == ("incremental", 2) and "turn 3 grew" in p.reason
    more = later + [{"uuid": "u4", "ended_at": "2026-12-01T10:09:00Z"}]
    p = ledger.plan(entry, turns=more, **_KW)
    assert (p.action, p.from_index) == ("incremental", 2) and "1 new turns" in p.reason
    whole = ledger.plan(entry, turns=later, **{**_KW, "incremental": False})
    assert whole.action == "full"
    # an entry from before through_ended_at cannot tell: it keeps its skip
    old = {}
    ledger.mark(old, lens="problems", version=1, through_index=3, through_uuid="u3")
    assert ledger.plan(old, turns=later, **_KW).action == "skip"


def test_plan_reruns_a_heuristic_lens_on_a_new_turn_split_but_never_pays_a_judge_for_it():
    turns = _turns(3)
    for kind, expected in (("H", "full"), ("L", "skip")):
        entry = {"source": {"turns_version": 3}}
        ledger.mark(
            entry,
            lens="stats",
            version=1,
            through_index=3,
            through_uuid="u3",
            through_digest=ledger.turns_digest(turns),
            turns_version=2,
        )
        p = ledger.plan(
            entry, lens="stats", version=1, turns=turns, incremental=False, kind=kind
        )
        assert p.action == expected, (kind, p)
        entry["source"]["turns_version"] = 2  # the split the lens saw: nothing to redo
        assert (
            ledger.plan(
                entry, lens="stats", version=1, turns=turns, incremental=False, kind=kind
            ).action
            == "skip"
        )


def test_plan_takes_the_turns_and_derives_their_count():
    import inspect

    import pytest

    params = inspect.signature(ledger.plan).parameters
    assert "n_turns" not in params and params["turns"].default is inspect.Parameter.empty
    with pytest.raises(TypeError):
        ledger.plan({}, lens="stats", version=1, incremental=False)


def test_plan_takes_only_a_later_end_for_growth():
    seen = _live(3, ended="2026-12-01T10:00:00Z")
    entry = {}
    ledger.mark(
        entry,
        lens="problems",
        version=1,
        through_index=3,
        through_uuid="u3",
        through_digest=ledger.turns_digest(seen),
        through_ended_at=seen[-1]["ended_at"],
        turns_version=2,
    )
    for ended in (
        "2026-12-01T09:59:00Z",
        "2026-12-01T10:00:00+00:00",
        "2026-12-01T10:00:00.000Z",
        "garbled",
    ):
        # a lagging copy, another spelling of the same time, or no time: never paid again
        assert ledger.plan(entry, turns=_live(3, ended=ended), **_KW).action == "skip", (
            ended
        )
    # a re-split may compute ended_at another way: a judged lens does not pay for that
    entry["source"] = {"turns_version": 3}
    later = _live(3, ended="2026-12-01T10:05:00Z")
    assert ledger.plan(entry, turns=later, **_KW).action == "skip"


def test_a_run_new_turns_make_anyway_takes_a_grown_anchor_even_after_a_resplit():
    seen = _live(3, ended="2026-12-01T10:00:00Z")
    entry = {"source": {"turns_version": 3}}
    ledger.mark(
        entry,
        lens="problems",
        version=1,
        through_index=3,
        through_uuid="u3",
        through_digest=ledger.turns_digest(seen),
        through_ended_at=seen[-1]["ended_at"],
        turns_version=2,
    )
    grown = _live(3, ended="2026-12-01T10:05:00Z")
    assert (
        ledger.plan(entry, turns=grown, **_KW).action == "skip"
    )  # growth alone: not paid
    more = grown + [{"uuid": "u4", "ended_at": "2026-12-01T10:09:00Z"}]
    p = ledger.plan(entry, turns=more, **_KW)
    assert (p.action, p.from_index) == ("incremental", 2)
