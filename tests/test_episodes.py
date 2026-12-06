"""The ``episodes`` lens (cutting a session into topic runs) and the ``episodes`` recall grain."""

import pytest

from astern import recall as R
from astern.lenses import LENSES, load_builtin_lenses
from astern.lenses.episodes import episodes, segment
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


def test_unparseable_times_never_split():
    turns = [_t(0, ts=""), _t(1, ts="not a time")]
    assert _cuts(turns) == [(0, 1, "start")]


def test_a_compaction_closes_the_episode_after_its_turn():
    turns = [_t(0), _t(1, system=[{"subtype": "compact_boundary"}]), _t(2)]
    assert _cuts(turns) == [(0, 1, "start"), (2, 2, "compact")]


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
    assert (first["session_id"], first["title"], first["files"]) == (
        "s1",
        "Parser work",
        ["/a.py"],
    )
    assert first["pointer"] == "astern show s1 --turns 1"
    assert recs[1]["text"] == "Ended with: answer 1" and recs[1]["starts_on"] == "files"


def test_episode_records_carry_every_metadata_key_ir_filters_on():
    rec = next(R.records("episodes", store=_store(stored=True)))
    assert set(R.METADATA_KEYS["episodes"]) <= set(rec)


def test_episodes_is_a_grain_but_not_a_default_recall_grain():
    assert "episodes" in R.GRAINS and "episodes" in R.CORPUS_SPECS
    assert R.CORPUS_SPECS["episodes"]["fetcher"] == "astern.recall:episode_records"
    assert "episodes" not in R._recall_grain_names("all", include_subagents=True)
    assert R._recall_grain_names("episodes", include_subagents=False) == ["episodes"]


def test_episode_text_is_capped():
    ev = {"prompts": ["x" * 300] * 30, "closing_summary": "", "recap": ""}
    assert len(R.episode_text(ev, max_chars=500)) == 500
