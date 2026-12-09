"""The ``episodes`` lens (cutting a session into topic runs) and the ``episodes`` recall grain."""

import types

import pytest

from astern import recall as R
from astern.lenses import LENSES, load_builtin_lenses
from astern.lenses.episodes import (
    COMPACT_SUMMARY_PREFIX,
    _ended,
    episodes,
    is_compact_summary,
    segment,
    turn_files,
)
from astern.store import MemoryStore


def _t(index, *, ts="2026-12-01T10:00:00Z", files=(), reads=(), system=(), prompt="p"):
    tools = [{"name": "Edit", "digest": f} for f in files]
    tools += [{"name": "Read", "digest": f} for f in reads]
    tools.append({"name": "Bash", "digest": "pytest -q"})  # never a file
    return {
        "index": index,
        "uuid": f"u{index}",
        "timestamp": ts,
        "user_prompt": prompt,
        "assistant_summary": f"answer {index}",
        "tools": tools,
        "n_tool_calls": len(tools),
        "n_errors": 0,
        "system": list(system),
    }


def _cuts(turns, **kw):
    return [
        (e["start_index"], e["end_index"], e["starts_on"]) for e in segment(turns, **kw)
    ]


def test_one_topic_is_one_episode():
    turns = [
        _t(0, files=["/a.py"]),
        _t(1, reads=["/a.py"]),
        _t(2, files=["/a.py", "/b.py"]),
    ]
    assert _cuts(turns) == [(0, 2, "start")]


def test_a_turn_touching_no_file_never_splits_on_files():
    turns = [_t(0, files=["/a.py"]), _t(1), _t(2, files=["/a.py"])]
    assert _cuts(turns) == [(0, 2, "start")]


def test_new_files_with_no_overlap_start_an_episode():
    turns = [_t(0, files=["/a.py"]), _t(1, files=["/a.py"]), _t(2, files=["/z.md"])]
    assert _cuts(turns) == [(0, 1, "start"), (2, 2, "files")]


def test_the_file_window_reaches_back_only_so_far():
    turns = [
        _t(0, files=["/a.py"]),
        _t(1, files=["/a.py", "/b.py"]),
        _t(2, files=["/b.py"]),
        _t(3, files=["/a.py"]),
    ]
    # the last turn alone (b) shares nothing with turn 3 (a): a new episode
    assert _cuts(turns, file_window=1) == [(0, 2, "start"), (3, 3, "files")]
    # three turns back, /a.py is still in view: one episode
    assert _cuts(turns, file_window=3) == [(0, 3, "start")]


def test_a_long_gap_starts_an_episode():
    turns = [
        _t(0, ts="2026-12-01T10:00:00Z"),
        _t(1, ts="2026-12-01T13:00:00Z"),
        _t(2, ts="2026-12-01T20:00:00Z"),
    ]
    assert _cuts(turns) == [(0, 1, "start"), (2, 2, "gap")]
    assert _cuts(turns, gap_hours=2) == [(0, 0, "start"), (1, 1, "gap"), (2, 2, "gap")]


def test_the_gap_is_idle_time_from_the_end_of_the_previous_turn():
    long_turn = _t(0, ts="2026-12-01T10:00:00Z")
    long_turn["system"] = [{"subtype": "turn_duration", "durationMs": 5 * 3600 * 1000}]
    turns = [long_turn, _t(1, ts="2026-12-01T15:30:00Z")]  # 30 min after it ended
    assert _cuts(turns) == [(0, 1, "start")]


def test_agent_config_files_are_not_the_topic():
    turns = [
        _t(0, files=["/p/a.py"]),
        _t(1, reads=["/home/u/.claude/skills/x/SKILL.md"]),
        _t(2, files=["/p/a.py"]),
    ]
    assert _cuts(turns) == [(0, 2, "start")]


def test_files_in_a_claude_worktree_are_the_topic():
    """A worktree Claude Code keeps under ``.claude/worktrees/`` holds the project (#57)."""
    wt = "/r/repo/.claude/worktrees/feat"
    turns = [_t(0, files=[f"{wt}/parse.py"]), _t(1, files=[f"{wt}/README.md"])]
    assert _cuts(turns) == [(0, 0, "start"), (1, 1, "files")]


def test_a_subagent_transcript_is_not_cut():
    assert episodes({"session_id": "s", "kind": "subagent"}, [_t(0), _t(1)]) == []


def test_unparseable_or_naive_times_never_split():
    turns = [_t(0, ts=""), _t(1, ts="not a time"), _t(2, ts="2026-12-01T10:00:00")]
    assert _cuts(turns) == [(0, 2, "start")]


def _compact(trigger):
    return {"subtype": "compact_boundary", "compactMetadata": {"trigger": trigger}}


def _summary_turn(index, *, answer=""):
    t = _t(
        index, prompt=COMPACT_SUMMARY_PREFIX + " that ran out of context. Goal: fix a."
    )
    t["assistant_summary"] = answer
    return t


def test_a_manual_compaction_closes_the_episode_after_its_turn():
    turns = [_t(0), _t(1, system=[_compact("manual")]), _t(2)]
    assert _cuts(turns) == [(0, 1, "start"), (2, 2, "compact")]


def test_an_automatic_compaction_is_not_a_topic_change():
    turns = [_t(0), _t(1, system=[_compact("auto")]), _t(2)]
    assert _cuts(turns) == [(0, 2, "start")]


def test_a_compaction_summary_recaps_the_episode_it_closes_and_is_no_prompt():
    turns = [
        _t(0, prompt="fix a"),
        _t(1, system=[_compact("manual")]),
        _summary_turn(2),  # the summary, no answer: dropped as an episode of its own
        _t(3, prompt="now b"),
    ]
    eps = segment(turns)
    assert [(e["start_index"], e["end_index"]) for e in eps] == [(0, 1), (2, 3)]
    assert eps[0]["recap"].startswith("Goal: fix a")
    found = episodes({"session_id": "s"}, turns)
    assert found[1]["evidence"]["prompts"] == ["now b"]


def test_an_episode_of_only_a_summary_is_dropped_and_its_recap_kept():
    turns = [_t(0, prompt="fix a"), _t(1, system=[_compact("manual")]), _summary_turn(2)]
    eps = segment(turns)
    assert [(e["start_index"], e["end_index"]) for e in eps] == [(0, 1)]
    assert eps[0]["recap"].startswith("Goal: fix a")


def test_a_summary_after_an_automatic_compaction_recaps_the_ongoing_episode():
    turns = [
        _t(0),
        _t(1, system=[_compact("auto")]),
        _summary_turn(2, answer="carried on"),
    ]
    [ep] = segment(turns)
    assert ep["recap"].startswith("Goal: fix a") and ep["end_index"] == 2


def test_is_compact_summary_reads_the_turn_flag():
    assert is_compact_summary({"is_compact_summary": True, "user_prompt": "x"})


def test_an_away_summary_closes_the_episode_and_becomes_its_recap():
    away = {"subtype": "away_summary", "content": "Goal: ship recall. Next: tests."}
    turns = [_t(0), _t(1, system=[{"subtype": "turn_duration"}, away]), _t(2)]
    eps = segment(turns)
    assert _cuts(turns) == [(0, 1, "start"), (2, 2, "away")]
    assert eps[0]["recap"] == "Goal: ship recall. Next: tests." and eps[1]["recap"] == ""
    assert all("_recap" not in t for e in eps for t in e["turns"])


def test_no_turns_no_episodes():
    assert segment([]) == []


def test_the_lens_is_heuristic_and_its_findings_point_at_turns():
    load_builtin_lenses()
    assert LENSES["episodes"].kind == "H"
    turns = [
        _t(0, files=["/a.py"], prompt="fix a"),
        _t(1, files=["/z.md"], prompt="docs"),
    ]
    found = episodes({"session_id": "s"}, turns)
    assert [f["kind"] for f in found] == ["episode", "episode"]
    ev = found[1]["evidence"]
    assert (ev["turn_index"], ev["turn_uuid"], ev["end_uuid"]) == (1, "u1", "u1")
    assert (ev["starts_on"], ev["files"], ev["prompts"]) == ("files", ["/z.md"], ["docs"])
    assert ev["closing_summary"] == "answer 1" and ev["n_turns"] == 1


# --- the recall grain -----------------------------------------------------------


def _store(*, stored: bool):
    store = MemoryStore()
    store.sessions["s1"] = {
        "session_id": "s1",
        "title": "Parser work",
        "project": "demo",
        "kind": "session",
    }
    store.sessions["sub"] = {"session_id": "sub", "kind": "subagent"}
    turns = [
        _t(0, files=["/a.py"], prompt="fix the parser"),
        _t(1, files=["/z.md"], prompt=""),
    ]
    store.turns["s1"] = turns
    store.turns["sub"] = turns
    if stored:
        store.findings["episodes/s1"] = episodes(store.sessions["s1"], turns)
    return store


@pytest.mark.parametrize("stored", [True, False])
def test_episode_records_from_stored_findings_or_cut_on_the_fly(stored):
    recs = list(R.records("episodes", store=_store(stored=stored)))
    assert [r["id"] for r in recs] == ["s1:ep0", "s1:ep1"]  # no subagent records
    first = recs[0]
    assert first["text"] == "Asked:\n- fix the parser\nEnded with: answer 0"
    assert first["turn_index"] == 0
    assert (first["session_id"], first["title"], first["files"]) == (
        "s1",
        "Parser work",
        ["/a.py"],
    )
    assert first["pointer"] == "astern show s1 --from-turn 0 --turns 1"
    assert recs[1]["text"] == "Ended with: answer 1" and recs[1]["starts_on"] == "files"


def test_episode_records_carry_every_metadata_key_ir_filters_on():
    rec = next(R.records("episodes", store=_store(stored=True)))
    assert set(R.METADATA_KEYS["episodes"]) <= set(rec)


def test_episodes_is_a_default_recall_grain_since_it_proved_itself():
    """#55: it matched or beat synopses + turns on real questions, so it is searched by default."""
    assert "episodes" in R.GRAINS and "episodes" in R.CORPUS_SPECS
    assert R.CORPUS_SPECS["episodes"]["fetcher"] == "astern.recall:episode_records"
    assert "episodes" in R._recall_grain_names("all", include_subagents=False)
    assert R._recall_grain_names("episodes", include_subagents=False) == ["episodes"]


def test_episode_text_puts_the_recap_first_and_no_part_can_crowd_it_out():
    ev = {"prompts": ["x" * 300] * 30, "closing_summary": "y" * 9000, "recap": "the gist"}
    text = R.episode_text(ev)
    assert text.startswith("Recap: the gist\nAsked:")
    assert len(text) <= R.EPISODE_TEXT_CHARS and "Ended with: yyy" in text


def test_a_stale_stored_cut_is_never_served():
    store = _store(stored=True)
    store.findings["episodes/s1"] = [
        {"kind": "episode", "evidence": {"start_index": 0, "prompts": ["stale"]}}
    ]
    assert "stale" not in "".join(r["text"] for r in R.records("episodes", store=store))


def test_the_pointer_survives_into_a_recall_hit():
    rec = next(R.records("episodes", store=_store(stored=False)))
    meta = {k: rec[k] for k in R.METADATA_KEYS["episodes"]}
    hit = R._hit(
        types.SimpleNamespace(
            metadata=meta,
            summary=rec["text"],
            pointer="",
            source="episodes",
            score=1.0,
            name="x",
        )
    )
    assert hit["pointer"] == rec["pointer"] and hit["turn_index"] == 0


def test_show_from_turn_shows_the_turns_a_pointer_names(tmp_path):
    from astern import tools

    store = _store(stored=False)
    got = tools.show("s1", store=store, from_turn=1, turns=1)
    assert [t["index"] for t in got["turns"]] == [1]
    assert [t["index"] for t in tools.show("s1", store=store, turns=1)["turns"]] == [1]
    assert [t["index"] for t in tools.show("s1", store=store, from_turn=0)["turns"]] == [
        0,
        1,
    ]


@pytest.mark.parametrize("grain", ["session_turns", "subagent_turns"])
def test_a_turns_pointer_survives_into_a_recall_hit(grain):
    """A turn hit opens that turn, not the session's last ones (#57)."""
    rec = next(R.records(grain, store=_store(stored=False)))
    meta = {k: rec[k] for k in R.METADATA_KEYS[grain] if k in rec}
    hit = R._hit(
        types.SimpleNamespace(
            metadata=meta,
            summary=rec["user_prompt"],
            pointer="",
            source=grain,
            score=1.0,
            name="x",
        )
    )
    assert hit["pointer"] == rec["pointer"]
    assert hit["pointer"].endswith(f"--from-turn {rec['turn_index']} --turns 1")


def test_a_turn_without_turn_duration_ends_at_its_last_record():
    """``ended_at`` (the turn's last record), not its start, is where idle time begins (#57)."""
    busy = _t(0, ts="2026-12-01T10:00:00Z")
    busy["ended_at"] = "2026-12-01T15:00:00Z"
    assert _cuts([busy, _t(1, ts="2026-12-01T15:01:00Z")]) == [(0, 1, "start")]


def test_a_stored_turn_without_ended_at_ends_at_its_last_system_record():
    """Turns stored before ``ended_at`` existed: their kept system records carry times (#57)."""
    busy = _t(
        0,
        ts="2026-12-01T10:00:00Z",
        system=[{"subtype": "stop_hook_summary", "timestamp": "2026-12-01T15:00:00Z"}],
    )
    assert _cuts([busy, _t(1, ts="2026-12-01T15:01:00Z")]) == [(0, 1, "start")]


def test_lines_written_on_return_are_not_the_end_of_the_turn():
    """An away recap or an idle compaction can come hours later: not the turn's work (#57)."""
    late = "2026-12-01T19:00:00Z"
    t0 = _t(
        0,
        ts="2026-12-01T10:00:00Z",
        system=[
            {"subtype": "away_summary", "content": "r", "timestamp": late},
            {"subtype": "compact_boundary", "timestamp": late},
        ],
    )
    assert _ended(t0).hour == 10


def test_agent_config_inside_a_worktree_is_not_a_topic_file():
    """A worktree keeps its project files, not the agent configuration inside it (#66)."""
    turn = {
        "tools": [
            {
                "name": "Read",
                "digest": "/r/repo/.claude/worktrees/feat/.claude/skills/x/SKILL.md",
            },
            {"name": "Read", "digest": "/r/repo/.claude/worktrees/feat/src/a.py"},
        ]
    }
    assert turn_files(turn) == {"/r/repo/.claude/worktrees/feat/src/a.py"}


# --- a message injected hours into a turn (#60) ---------------------------------------


def _late(
    index, *, inj_at="2026-12-01T19:00:00Z", ended="2026-12-01T20:00:00Z", text="redo it"
):
    """A turn whose work stopped at 10:05, then another session's message at ``inj_at``."""
    turn = _t(index, ts="2026-12-01T10:00:00Z", files=["/a.py"], prompt="fix a")
    turn["ended_at"] = ended
    turn["injected"] = [
        {"uuid": "m1", "after": "2026-12-01T10:05:00Z", "timestamp": inj_at, "text": text}
    ]
    return turn


def test_a_message_hours_into_a_turn_starts_an_episode_there():
    turns = [_t(0, ts="2026-12-01T09:50:00Z", files=["/a.py"]), _late(1)]
    eps = segment(turns)
    assert [(e["start_index"], e["end_index"], e["starts_on"]) for e in eps] == [
        (0, 1, "start"),
        (1, 1, "gap"),
    ]
    assert eps[0]["end"]["uuid"] == "m1" and eps[1]["start"]["uuid"] == "m1"


@pytest.mark.parametrize(
    "inj_at,ended",
    [
        ("2026-12-01T11:00:00Z", "2026-12-01T20:00:00Z"),  # within gap_hours of the work
        ("2026-12-01T19:00:00Z", "2026-12-01T19:00:00Z"),  # nothing followed it
    ],
)
def test_a_message_soon_after_work_or_setting_nothing_off_does_not_cut(inj_at, ended):
    assert _cuts([_late(0, inj_at=inj_at, ended=ended)]) == [(0, 0, "start")]


def test_a_turn_stored_before_injected_existed_is_cut_as_before():
    turn = _late(0)
    del turn["injected"]
    assert _cuts([turn]) == [(0, 0, "start")]


def test_the_episodes_on_both_sides_of_a_mid_turn_cut_say_so():
    found = episodes({"session_id": "s"}, [_late(0, text="Another session: redo it")])
    before, after = (f["evidence"] for f in found)
    assert (
        before["ended_at"] == "2026-12-01T10:05:00Z" and before["closing_summary"] == ""
    )
    assert before["prompts"] == ["fix a"] and "start_uuid" not in before
    assert after["started_at"] == "2026-12-01T19:00:00Z" and after["start_uuid"] == "m1"
    assert after["prompts"] == ["Another session: redo it"]
    assert (
        after["closing_summary"] == "answer 0"
        and after["ended_at"] == "2026-12-01T20:00:00Z"
    )


def test_recall_ids_stay_unique_when_an_episode_starts_inside_a_turn():
    store = MemoryStore()
    store.sessions["s1"] = {"session_id": "s1", "kind": "session"}
    store.turns["s1"] = [_late(0)]
    ids = [r["id"] for r in R.records("episodes", store=store)]
    assert ids == ["s1:ep0", "s1:ep0-m1"]


# --- review round 1 of #70: stale times, several messages, recaps, compaction ---------


def test_a_stale_prompt_time_is_not_idle_time():
    """The turn's prompt says 02:00, but the turn before ended at 17:00: no work came before
    the 19:00 message, so only two hours were idle, not seventeen."""
    before = _t(0, ts="2026-12-01T16:00:00Z")
    before["ended_at"] = "2026-12-01T17:00:00Z"
    turn = _t(1, ts="2026-12-01T02:00:00Z")
    turn["ended_at"] = "2026-12-01T20:00:00Z"
    turn["injected"] = [
        {
            "uuid": "m1",
            "after": "2026-12-01T02:00:00Z",
            "timestamp": "2026-12-01T19:00:00Z",
        }
    ]
    assert [c[2] for c in _cuts([before, turn])] == ["start"]


def test_several_messages_with_no_work_between_cut_once():
    turn = _late(0)
    turn["injected"].append(
        {
            "uuid": "m2",
            "after": "2026-12-01T10:05:00Z",
            "timestamp": "2026-12-01T19:30:00Z",
        }
    )
    eps = segment([turn])
    assert [e["starts_on"] for e in eps] == ["start", "gap"] and eps[1]["start"][
        "uuid"
    ] == "m1"


def test_two_late_messages_with_work_between_cut_twice_in_order():
    turn = _late(0, ended="2026-12-02T09:00:00Z")
    turn["injected"].append(
        {
            "uuid": "m2",
            "after": "2026-12-01T20:00:00Z",
            "timestamp": "2026-12-02T08:00:00Z",
        }
    )
    found = [f["evidence"] for f in episodes({"session_id": "s"}, [turn])]
    assert [e.get("start_uuid", "") for e in found] == [
        "",
        "m1",
        "m2",
    ]
    for e in found:  # no episode ends before it starts
        assert e["ended_at"] >= e["started_at"]


def test_an_away_recap_written_before_the_message_recaps_the_episode_it_closes():
    turn = _late(0)
    turn["system"] = [
        {
            "subtype": "away_summary",
            "timestamp": "2026-12-01T12:00:00Z",
            "content": "fixed a",
        }
    ]
    eps = segment([turn])
    assert eps[0]["recap"] == "fixed a" and eps[1]["recap"] == ""


def test_a_compaction_summary_cut_mid_turn_keeps_the_next_turns_prompt():
    from astern.lenses.episodes import COMPACT_SUMMARY_PREFIX

    turn = _late(0)
    turn["user_prompt"] = COMPACT_SUMMARY_PREFIX + " the summary."
    turn["assistant_summary"] = "resumed"
    after = _t(1, ts="2026-12-01T20:30:00Z", files=["/a.py"], prompt="and then b")
    found = [f["evidence"] for f in episodes({"session_id": "s"}, [turn, after])]
    assert found[-1]["prompts"] == ["redo it", "and then b"]


def test_an_older_turns_version_is_read_again():
    from astern import ledger
    from astern.turns import TURNS_VERSION

    fp = {"size": 10, "mtime": 1.0}
    entry = {"source": {"fingerprint": fp}}  # stored before turns had a version
    assert ledger.source_changed(entry, fp) is True
    ledger.touch_source(
        entry, path="p", home="h", fingerprint=fp, n_turns=1, last_uuid="u"
    )
    assert entry["source"]["turns_version"] == TURNS_VERSION
    assert ledger.source_changed(entry, fp) is False


# --- review round 2 of #70 ------------------------------------------------------------


@pytest.mark.parametrize(
    "rec",
    [
        {
            "subtype": "away_summary",
            "timestamp": "2026-12-01T12:00:00Z",
            "content": "fixed a",
        },
        {
            "subtype": "compact_boundary",
            "timestamp": "2026-12-01T12:00:00Z",
            "compactMetadata": {"trigger": "manual"},
        },
    ],
)
def test_a_recap_or_compact_used_by_a_mid_turn_cut_does_not_cut_again(rec):
    turn = _late(0)
    turn["system"] = [rec]
    follow = _t(1, ts="2026-12-01T20:10:00Z", files=["/a.py"])
    assert [c[2] for c in _cuts([turn, follow])] == ["start", "gap"]


def test_a_message_without_a_time_for_the_work_before_is_measured_from_the_turn_before():
    before = _t(0, ts="2026-12-01T09:00:00Z")
    before["ended_at"] = "2026-12-01T09:30:00Z"
    turn = _t(1, ts="")
    turn["ended_at"] = "2026-12-01T20:00:00Z"
    turn["injected"] = [{"uuid": "m1", "after": "", "timestamp": "2026-12-01T19:00:00Z"}]
    assert [c[2] for c in _cuts([before, turn])] == ["start", "gap"]


def test_a_long_turn_duration_does_not_hide_a_late_message_in_the_next_turn():
    before = _t(
        0,
        ts="2026-12-01T09:00:00Z",
        system=[{"subtype": "turn_duration", "durationMs": 36_000_000}],
    )
    turn = _t(1, ts="2026-12-01T09:40:00Z")
    turn["ended_at"] = "2026-12-01T22:00:00Z"
    turn["injected"] = [
        {
            "uuid": "m1",
            "after": "2026-12-01T09:45:00Z",
            "timestamp": "2026-12-01T21:00:00Z",
        }
    ]
    assert "gap" in [c[2] for c in _cuts([before, turn])]


def test_no_episode_ends_before_it_starts_even_with_stale_times():
    first = _t(0, ts="2026-12-01T15:00:00Z", files=["/a.py"])
    stale = _t(1, ts="2026-12-01T02:00:00Z", files=["/a.py"])  # a stale, earlier stamp
    (ev,) = (f["evidence"] for f in episodes({"session_id": "s"}, [first, stale]))
    assert ev["ended_at"] >= ev["started_at"]


# --- review round 3 of #70 ------------------------------------------------------------


def test_an_episode_ending_at_a_message_closes_on_what_was_said_before_it():
    turn = _late(0)
    turn["injected"][0]["before_text"] = "a is fixed"
    before, after = (f["evidence"] for f in episodes({"session_id": "s"}, [turn]))
    assert (
        before["closing_summary"] == "a is fixed"
        and after["closing_summary"] == "answer 0"
    )


def test_injected_records_keep_the_last_words_before_them():
    from astern.turns import _injected

    turn = [
        {
            "type": "assistant",
            "timestamp": "t1",
            "message": {"content": [{"type": "text", "text": "done with a"}]},
        },
        {
            "type": "user",
            "isMeta": True,
            "uuid": "m",
            "timestamp": "t9",
            "message": {"content": "go on"},
        },
    ]
    (inj,) = _injected({"timestamp": "t0"}, turn)
    assert inj["before_text"] == "done with a"


def test_a_cut_without_a_time_for_the_work_before_ends_at_the_message():
    before = _t(0, ts="2026-12-01T09:00:00Z")
    before["ended_at"] = "2026-12-01T09:30:00Z"
    turn = _t(1, ts="", prompt="q")
    turn["ended_at"] = "2026-12-01T20:00:00Z"
    turn["injected"] = [
        {"uuid": "m1", "after": "", "timestamp": "2026-12-01T19:00:00Z", "text": "go"}
    ]
    found = [f["evidence"] for f in episodes({"session_id": "s"}, [before, turn])]
    assert found[0]["ended_at"] <= found[1]["started_at"] == "2026-12-01T19:00:00Z"


def test_a_compaction_turn_cut_mid_turn_leaves_no_empty_episode():
    from astern.lenses.episodes import COMPACT_SUMMARY_PREFIX

    turn = _late(0)
    turn["user_prompt"] = COMPACT_SUMMARY_PREFIX + " the summary."
    found = [f["evidence"] for f in episodes({"session_id": "s"}, [turn])]
    assert [e.get("start_uuid", "") for e in found] == ["m1"]


def test_an_untimed_recap_after_a_cut_belongs_to_the_new_episode():
    turn = _late(0)
    turn["system"] = [{"subtype": "away_summary", "content": "redid a"}]
    eps = segment([turn])
    assert eps[0]["recap"] == "" and eps[-1]["recap"] == "redid a"
