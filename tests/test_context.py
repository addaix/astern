"""The size of a live session, read from the end of its transcript."""

import json
import os

import pytest

from astern.context import SESSION_ID_VAR, context_size, last_request, lines_from_end


def answer(tokens, *, model="claude-x", **extra):
    usage = {
        "input_tokens": 1,
        "cache_creation_input_tokens": 9,
        "cache_read_input_tokens": tokens - 10,
        "output_tokens": 777,
    }
    message = {"role": "assistant", "model": model, "usage": usage}
    return {
        "type": "assistant",
        "timestamp": "2026-01-01T00:00:00Z",
        "message": message,
        **extra,
    }


def write(path, records, tail=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(r) for r in records) + "\n" + tail, encoding="utf-8"
    )
    return path


def test_the_last_request_counts_not_the_largest(tmp_path):
    path = write(
        tmp_path / "s.jsonl", [answer(300_000), answer(120_000), {"type": "user"}]
    )
    assert last_request(path)["tokens"] == 120_000


def test_what_is_not_the_sessions_own_answer_is_passed_over(tmp_path):
    silent = answer(10, model="<synthetic>")
    silent["message"]["usage"] = dict.fromkeys(silent["message"]["usage"], 0)
    quoted = {"type": "user", "message": {"content": '"usage"'}}
    records = [answer(50_000), answer(9_000, isSidechain=True), silent, quoted]
    path = write(
        tmp_path / "s.jsonl", records, tail='{"type":"assistant","message":{"usage"'
    )
    assert last_request(path)["tokens"] == 50_000


def test_a_transcript_with_no_answer(tmp_path):
    assert last_request(write(tmp_path / "s.jsonl", [{"type": "user"}])) is None


@pytest.mark.parametrize("block", [1, 2, 7, 1000])
@pytest.mark.parametrize(
    "text", [b"", b"a", b"a\n", b"a\n\nbb\nccc", b"\xc3\xa9t\xc3\xa9\nx\n"]
)
def test_lines_from_end_agrees_with_reading_it_whole(tmp_path, block, text):
    path = tmp_path / "f"
    path.write_bytes(text)
    assert (
        list(lines_from_end(path, block=block))
        == [x for x in text.split(b"\n") if x][::-1]
    )


def test_the_session_that_asks_is_the_default(tmp_path, monkeypatch):
    path = write(tmp_path / "projects" / "-p" / "abc.jsonl", [answer(210_000)])
    write(tmp_path / "projects" / "-q" / "abc.jsonl", [answer(90_000)])
    os.utime(path, (4e9, 4e9))
    monkeypatch.setenv("ASTERN_HOME", str(tmp_path))
    monkeypatch.setenv(SESSION_ID_VAR, "abc")
    assert context_size()["tokens"] == 210_000
    with pytest.raises(ValueError, match="No transcript"):
        context_size("*")
    monkeypatch.delenv(SESSION_ID_VAR)
    with pytest.raises(ValueError, match="Which session"):
        context_size()
