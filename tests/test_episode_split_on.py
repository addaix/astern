"""``segment(split_on=...)``: an extra cut signal, from vectors computed elsewhere (#54)."""

import pytest

from astern.lenses.episodes import (
    COMPACT_SUMMARY_PREFIX,
    episodes,
    segment,
    vector_jump,
)


def _turn(i, prompt="q"):
    return {
        "index": i,
        "uuid": f"u{i}",
        "timestamp": f"2026-12-01T10:0{i}:00Z",
        "user_prompt": prompt,
    }


def _cuts(turns, **kwargs):
    return [
        (e["start_index"], e["end_index"], e["starts_on"])
        for e in segment(turns, **kwargs)
    ]


def test_a_jump_between_vectors_starts_a_topic_episode():
    turns = [_turn(i) for i in range(4)]
    split = vector_jump(
        {"u0": [1, 0], "u1": [1, 0], "u2": [0, 1], "u3": [0, 1]}, max_distance=0.5
    )
    assert _cuts(turns) == [(0, 3, "start")]
    assert _cuts(turns, split_on=split) == [(0, 1, "start"), (2, 3, "topic")]


def test_missing_and_zero_vectors_never_cut():
    turns = [_turn(i) for i in range(3)]
    split = vector_jump({"u0": [1, 0], "u2": [0, 0]}, max_distance=0.0)
    assert _cuts(turns, split_on=split) == [(0, 2, "start")]


def test_a_compaction_summary_is_not_compared():
    turns = [_turn(0), _turn(1, COMPACT_SUMMARY_PREFIX + ". Summary."), _turn(2)]
    asked = []

    def spy(prev, turn):
        asked.append((prev["index"], turn["index"]))
        return False

    segment(turns, split_on=spy)
    assert asked == [(0, 2)]


def test_a_turn_without_prose_does_not_hide_the_jump():
    turns = [_turn(0), _turn(1, ""), _turn(2)]
    split = vector_jump({"u0": [1, 0], "u2": [0, 1]}, max_distance=0.5)
    assert _cuts(turns, split_on=split) == [(0, 1, "start"), (2, 2, "topic")]


def test_vectors_of_different_lengths_do_not_cut():
    split = vector_jump({"u0": [1, 0], "u1": [0, 1, 0]}, max_distance=0.0)
    assert _cuts([_turn(0), _turn(1)], split_on=split) == [(0, 1, "start")]


def test_the_lens_passes_the_signal_it_is_handed():
    turns = [_turn(0), _turn(1)]
    found = episodes({"session_id": "s"}, turns, split_on=lambda a, b: True)
    assert [f["evidence"]["starts_on"] for f in found] == ["start", "topic"]


# --- turn vectors from recall's corpus (astern#54) -----------------------------------


def _stored(**by_uuid):
    from types import SimpleNamespace as R

    return {
        f"s:{u}": [R(surface_kind=k, vector=v) for k, v in surfaces]
        for u, surfaces in by_uuid.items()
    }


def test_turn_vectors_average_the_prompt_surfaces_and_skip_what_was_not_indexed():
    from astern.recall import turn_vectors

    stored = _stored(
        u1=[("user_prompt", [1.0, 0.0]), ("user_prompt", [0.0, 1.0])],
        u2=[("assistant_summary", [0.0, 1.0])],  # a continuation: no prompt, no vector
    )
    turns = [{"uuid": u} for u in ("u1", "u2", "u3", "u4")] + [{"index": 9}]
    got = turn_vectors("s", turns, records_of=lambda a: stored.get(a, []), carry=False)
    assert got == {"u1": [0.5, 0.5]}
    # carried: a turn without a prompt of its own stands for the last prompt before it
    carried = turn_vectors("s", turns, records_of=lambda a: stored.get(a, []))
    assert carried == {k: [0.5, 0.5] for k in ("u1", "u2", "u3", "u4", 9)}
    both = turn_vectors(
        "s",
        turns,
        kinds=("user_prompt", "assistant_summary"),
        records_of=lambda a: stored.get(a, []),
    )
    assert both["u2"] == [0.0, 1.0]


def test_topic_split_cuts_where_two_prompts_are_far_apart():
    from astern.lenses.episodes import segment
    from astern.recall import topic_split

    stored = _stored(
        a=[("user_prompt", [1.0, 0.0])],
        b=[("user_prompt", [0.9, 0.1])],
        c=[("user_prompt", [0.0, 1.0])],
    )
    turns = [
        {
            "index": i,
            "uuid": u,
            "user_prompt": f"prompt {u}",
            "timestamp": f"2026-12-01T10:0{i}:00Z",
        }
        for i, u in enumerate("abc")
    ]
    split = topic_split("s", turns, records_of=lambda a: stored.get(a, []))
    episodes = segment(turns, split_on=split)
    assert [e["starts_on"] for e in episodes] == ["start", "topic"]
    assert [e["start_index"] for e in episodes] == [0, 2]
    assert segment(turns) == segment(turns, split_on=None)  # off by default


def test_a_continuation_between_two_prompts_does_not_hide_the_topic_change():
    """The lens compares a turn with the last earlier one with prose, often a continuation
    (a summary, no prompt): carried, it stands for the prompt before it."""
    from astern.lenses.episodes import segment
    from astern.recall import topic_split

    stored = _stored(a=[("user_prompt", [1.0, 0.0])], c=[("user_prompt", [0.0, 1.0])])
    turns = [
        {
            "index": 0,
            "uuid": "a",
            "user_prompt": "about x",
            "timestamp": "2026-12-01T10:00:00Z",
        },
        {
            "index": 1,
            "uuid": "b",
            "assistant_summary": "went on",
            "timestamp": "2026-12-01T10:01:00Z",
        },
        {
            "index": 2,
            "uuid": "c",
            "user_prompt": "about y",
            "timestamp": "2026-12-01T10:02:00Z",
        },
    ]
    split = topic_split("s", turns, records_of=lambda a: stored.get(a, []))
    assert [e["starts_on"] for e in segment(turns, split_on=split)] == ["start", "topic"]


def test_a_corpus_never_built_is_an_error_and_is_not_created(tmp_path, monkeypatch):
    pytest.importorskip("ir")
    from astern.recall import turn_vectors

    monkeypatch.setenv("IR_DATA_DIR", str(tmp_path))
    with pytest.raises(FileNotFoundError, match="astern index"):
        turn_vectors("s", [{"uuid": "u"}])
    assert not (tmp_path / "corpora").exists()


def test_a_compaction_summary_neither_has_a_vector_nor_passes_one_on():
    from astern.lenses.episodes import COMPACT_SUMMARY_PREFIX
    from astern.recall import turn_vectors

    stored = _stored(a=[("user_prompt", [1.0, 0.0])], s=[("user_prompt", [0.0, 1.0])])
    turns = [
        {"uuid": "a", "user_prompt": "about x"},
        {"uuid": "s", "user_prompt": COMPACT_SUMMARY_PREFIX + " the summary"},
        {"uuid": "b", "assistant_summary": "went on"},
    ]
    got = turn_vectors("s", turns, records_of=lambda a: stored.get(a, []))
    assert got == {"a": [1.0, 0.0], "b": [1.0, 0.0]}


def test_a_built_but_empty_corpus_is_an_error_and_is_left_as_it_was(
    tmp_path, monkeypatch
):
    pytest.importorskip("ir")
    import ir.config

    from astern.recall import turn_vectors

    monkeypatch.setenv("IR_DATA_DIR", str(tmp_path))
    corpus = tmp_path / "corpora" / ir.config.safe_name("session_turns")
    (corpus / "ledger").mkdir(parents=True)
    with pytest.raises(FileNotFoundError, match="astern index"):
        turn_vectors("s", [{"uuid": "u"}])
    assert [p.name for p in corpus.iterdir()] == [
        "ledger"
    ]  # nothing opened, nothing made


def test_kinds_must_be_a_sequence_not_one_string():
    from astern.recall import turn_vectors

    with pytest.raises(TypeError, match="sequence"):
        turn_vectors("s", [], kinds="user_prompt", records_of=lambda a: [])


def test_vectors_of_different_lengths_are_an_error_not_a_silent_carry():
    from astern.recall import turn_vectors

    stored = _stored(a=[("user_prompt", [1.0, 0.0]), ("user_prompt", [1.0, 0.0, 0.0])])
    with pytest.raises(ValueError, match="re-index"):
        turn_vectors("s", [{"uuid": "a"}], records_of=lambda a: stored.get(a, []))
