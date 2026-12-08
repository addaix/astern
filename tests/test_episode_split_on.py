"""``segment(split_on=...)``: an extra cut signal, from vectors computed elsewhere (#54)."""

from astern.lenses.episodes import COMPACT_SUMMARY_PREFIX, segment, vector_jump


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
    split = vector_jump({0: [1, 0], 1: [1, 0], 2: [0, 1], 3: [0, 1]}, max_distance=0.5)
    assert _cuts(turns) == [(0, 3, "start")]
    assert _cuts(turns, split_on=split) == [(0, 1, "start"), (2, 3, "topic")]


def test_missing_and_zero_vectors_never_cut():
    turns = [_turn(i) for i in range(3)]
    split = vector_jump({0: [1, 0], 2: [0, 0]}, max_distance=0.0)
    assert _cuts(turns, split_on=split) == [(0, 2, "start")]


def test_a_compaction_summary_is_not_compared():
    turns = [_turn(0), _turn(1, COMPACT_SUMMARY_PREFIX + ". Summary."), _turn(2)]
    asked = []

    def spy(prev, turn):
        asked.append((prev["index"], turn["index"]))
        return False

    segment(turns, split_on=spy)
    assert asked == [(0, 2)]
