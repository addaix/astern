"""Tests for the ``routing`` lens and the human-vs-brief predicate, on hand-built turns."""

from astern.lenses.routing import routing
from astern.turns import is_human_prompt


def _t(i, prompt, *tools):
    return {
        "index": i, "uuid": f"u{i}", "user_prompt": prompt,
        "tools": [{"name": n, "digest": d} for n, d in tools],
    }  # fmt: skip


def test_is_human_prompt_rejects_briefs_relays_and_blanks():
    assert is_human_prompt("what is blocked?")
    assert not is_human_prompt("Go do it. Reply in at most five lines.")
    assert not is_human_prompt("<task-notification>agent done</task-notification>")
    assert not is_human_prompt("")


def test_routing_follows_continuation_turns_and_reads_the_next_prompt():
    turns = [
        _t(0, "what needs me right now?", ("Bash", "gh issue list")),
        _t(1, "<task-notification>agent finished", ("Bash", "ol owed")),  # continuation
        _t(2, "that is wrong, try again"),
        _t(
            3, "Do X. Reply in at most five lines", ("Bash", "gh pr list")
        ),  # a brief: ignored
    ]
    [f] = routing({"session_id": "s"}, turns)
    ev = f["evidence"]
    assert f["label"] == "attention" and ev["turn_index"] == 0
    assert ev["expected_used"] is True and ev["expected"] == ["Bash: ol owed"]
    assert ev["improvised"] == ["Bash: gh issue list"]
    assert ev["continuation_turns"] == 1
    assert ev["next_prompt"] == "that is wrong, try again"


def test_routing_kinds_and_expected_are_seams():
    turns = [_t(0, "deploy status?", ("Bash", "kubectl get pods"))]
    ctx = {"kinds": {"deploy": r"deploy"}, "expected": {"deploy": r"kubectl"}}
    [f] = routing({"session_id": "s"}, turns, **ctx)
    assert f["label"] == "deploy" and f["evidence"]["expected_used"] is True
    assert routing({"session_id": "s"}, [_t(0, "hello")]) == []
