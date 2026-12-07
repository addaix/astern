"""The stats lens reports a session's end as its last work, not the start of its last turn (#60)."""

from astern.lenses.stats import stats


def _ended(turns):
    (finding,) = stats({"id": "s", "source": {}}, turns)
    return finding["evidence"]["ended_at"]


def test_ended_at_is_the_end_of_the_last_turn_when_known():
    turns = [{"timestamp": "2026-12-01T10:00:00Z", "ended_at": "2026-12-01T12:30:00Z"}]
    assert _ended(turns) == "2026-12-01T12:30:00Z"


def test_a_turn_stored_before_ended_at_existed_falls_back_to_its_start():
    assert _ended([{"timestamp": "2026-12-01T10:00:00Z"}]) == "2026-12-01T10:00:00Z"
    assert (
        _ended([{"timestamp": "2026-12-01T10:00:00Z", "ended_at": ""}])
        == "2026-12-01T10:00:00Z"
    )
