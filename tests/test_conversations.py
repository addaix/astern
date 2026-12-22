"""The plain records of an assistant's export (``astern.conversations``), on the shared fixtures."""

import dataclasses
import json
import shutil
from datetime import timezone
from pathlib import Path

import pytest

from astern.conversations import iter_conversations
from astern.importers import IMPORTERS

EXPORTS = Path(__file__).parent / "data" / "exports"
EXPECTED = json.loads((EXPORTS / "expected.json").read_text(encoding="utf-8"))


def _seen(conv, fields):
    row = {**dataclasses.asdict(conv), "user_texts": list(conv.user_texts)}
    row["created"] = conv.created.astimezone(timezone.utc).isoformat()
    return {k: row[k] for k in fields}


@pytest.mark.parametrize(
    "folder, source, options",
    [
        ("chatgpt", "chatgpt", {}),
        ("claude_ai", "claude-ai", {}),
        ("gemini", "gemini", {"gap_minutes": 0}),
    ],
)
@pytest.mark.parametrize("form", ["folder", "zip"])
def test_the_shared_fixtures(folder, source, options, form, tmp_path):
    export = EXPORTS / folder
    if form == "zip":
        root = EXPORTS if folder == "gemini" else export  # Takeout keeps its folders
        base = "gemini" if folder == "gemini" else "."
        export = shutil.make_archive(str(tmp_path / "e"), "zip", root, base)
    found = list(iter_conversations(export, **options))
    assert {c.source for c in found} == {source}
    want = EXPECTED[folder]
    assert [_seen(c, w) for c, w in zip(found, want)] == want and len(found) == len(want)


def test_gemini_prompts_close_in_time_are_one_conversation():
    first, second = iter_conversations(EXPORTS / "gemini")
    assert first.user_texts == ("Where to eat in Lyon?", "And for lunch?")
    assert first.title == "Where to eat in Lyon?" and first.id != second.id


def test_gemini_prefixes_are_an_option(tmp_path):
    entry = {
        "header": "Gemini Apps",
        "title": "Pregunta: Hola",
        "time": "2026-11-01T10:00:00Z",
    }
    (tmp_path / "MyActivity.json").write_text(json.dumps([entry]))
    export = tmp_path / "MyActivity.json"
    assert list(iter_conversations(export)) == []
    (c,) = iter_conversations(export, prompt_prefixes=["Pregunta: "])
    assert c.user_texts == ("Hola",)


def test_a_chat_with_no_id_is_kept_and_what_is_no_chat_is_not(tmp_path):
    chat = {"name": "T", "chat_messages": [{"sender": "human", "text": "hi"}]}
    (tmp_path / "conversations.json").write_text(json.dumps([chat, None, "x", chat]))
    found = list(iter_conversations(tmp_path, source="claude-ai"))
    assert [(c.id, c.created, c.user_texts) for c in found] == [("", None, ("hi",))] * 2


def test_an_importer_without_a_reader_says_so():
    bare = [dataclasses.replace(i, read=None) for i in IMPORTERS]
    with pytest.raises(ValueError, match="no reader"):
        list(iter_conversations(EXPORTS / "chatgpt", importers=bare))
