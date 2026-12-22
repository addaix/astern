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
    assert [c] == list(iter_conversations(export, prompt_prefixes="Pregunta: "))


def test_a_chat_with_no_id_is_kept_and_what_is_no_chat_is_not(tmp_path):
    chat = {"name": "T", "chat_messages": [{"sender": "human", "text": "hi"}]}
    (tmp_path / "conversations.json").write_text(json.dumps([chat, None, "x", chat]))
    found = list(iter_conversations(tmp_path, source="claude-ai"))
    assert [(c.id, c.created, c.user_texts) for c in found] == [("", None, ("hi",))] * 2
    (tmp_path / "conversations.json").write_text(json.dumps([None, "x", 3]))
    assert list(iter_conversations(tmp_path, source="chatgpt")) == []


def test_a_malformed_message_does_not_lose_the_chats_after_it(tmp_path):
    odd = [None, "x", {"sender": "human", "text": 3}]
    odd += [{"sender": "human", "content": [{"type": "text", "text": None}]}]
    good = {"sender": "human", "text": "hi"}
    chats = [{"uuid": "a", "chat_messages": [*odd, good]}]
    chats += [{"uuid": "b", "chat_messages": [good]}]
    (tmp_path / "conversations.json").write_text(json.dumps(chats))
    found = list(iter_conversations(tmp_path))
    assert [(c.id, c.user_texts) for c in found] == [("a", ("hi",)), ("b", ("hi",))]


def test_a_wrong_source_or_path_is_refused_at_the_call(tmp_path):
    with pytest.raises(KeyError, match="no importer"):
        iter_conversations(EXPORTS / "chatgpt", source="nope")
    with pytest.raises(ValueError, match="not an export"):
        iter_conversations(tmp_path)


def test_an_importer_without_a_reader_says_so():
    bare = [dataclasses.replace(i, read=None) for i in IMPORTERS]
    with pytest.raises(ValueError, match="no reader"):
        iter_conversations(EXPORTS / "chatgpt", importers=bare)


def _chatgpt(id_, **odd):
    message = {
        "id": "m", "author": {"role": "user"}, "create_time": 1.0,
        "content": {"content_type": "text", "parts": ["hi"]},
    }  # fmt: skip
    nodes = {"r": {"parent": None}, "u": {"parent": "r", "message": message}}
    if "node" in odd:
        nodes["u"] = odd["node"]
    message.update(odd.get("message") or {})
    chat = {"id": id_, "title": id_, "current_node": "u", "mapping": nodes}
    return {**chat, **(odd.get("chat") or {})}


@pytest.mark.parametrize(
    "odd",
    [
        {"node": "x"},
        {"node": {"parent": ["r"], "message": "x"}},
        {"node": {"message": ["x"]}},
        {"message": {"author": "x"}},
        {"message": {"metadata": "x"}},
        {"message": {"content": "x"}},
        {"message": {"content": {"content_type": "text", "parts": 3}}},
        {"message": {"content": {"content_type": "code", "text": 3}}},
        {"chat": {"mapping": ["x"]}},
        {"chat": {"current_node": ["u"]}},
        {"chat": {"current_node": None}, "message": {"create_time": "x"}},
    ],
)
def test_a_malformed_chatgpt_record_does_not_lose_the_chats_after_it(odd, tmp_path):
    chats = [_chatgpt("first"), _chatgpt("bad", **odd), _chatgpt("after")]
    (tmp_path / "conversations.json").write_text(json.dumps(chats))
    found = {c.id: c.user_texts for c in iter_conversations(tmp_path, source="chatgpt")}
    assert list(found) == ["first", "bad", "after"]
    assert found["first"] == found["after"] == ("hi",)


@pytest.mark.parametrize("messages", [3, [{"sender": "human", "content": 3}]])
def test_what_is_no_list_is_empty(messages, tmp_path):
    chats = [{"uuid": "a", "chat_messages": messages}, {"uuid": "b", "chat_messages": []}]
    (tmp_path / "conversations.json").write_text(json.dumps(chats))
    found = iter_conversations(tmp_path, source="claude-ai")
    assert [(c.id, c.user_texts) for c in found] == [("a", ()), ("b", ())]


def _claude(uuid, **more):
    message = {"uuid": "m", "sender": "human", "text": "hi"}
    return {"uuid": uuid, "name": "t", "chat_messages": [message], **more}


@pytest.mark.parametrize(
    ("odd", "written"),
    [
        (None, 2),
        ({"uuid": ["x"]}, 2),
        (_claude("../../../esc"), 2),
        (_claude("a/b"), 2),
        (_claude("bad", updated_at=3), 3),
        (_claude("bad", updated_at=["x"]), 3),
        (_claude("bad", name="cut \ud83d", chat_messages=[{"text": "cut \ud83d"}]), 3),
    ],
)
def test_an_import_goes_on_after_a_malformed_conversation(odd, written, tmp_path):
    from astern import claude_ai

    export = tmp_path / "in" / "conversations.json"
    export.parent.mkdir()
    export.write_text(json.dumps([_claude("first"), odd, _claude("after")]))
    home = tmp_path / "a" / "b" / "home"
    done = claude_ai.ingest(export, dest=home)
    assert (done["written"], done["skipped"]) == (written, 3 - written)
    outside = [p for p in tmp_path.rglob("*.jsonl") if home not in p.parents]
    assert not outside
    assert claude_ai.ingest(export, dest=home)["unchanged"] == written


@pytest.mark.parametrize("data", [None, 3, {"conversations": None}])
def test_a_part_that_holds_no_list_does_not_lose_the_parts_after_it(data, tmp_path):
    (tmp_path / "conversations-000.json").write_text(json.dumps(data))
    (tmp_path / "conversations-001.json").write_text(json.dumps([_chatgpt("after")]))
    found = iter_conversations(tmp_path, source="chatgpt")
    assert [c.id for c in found] == ["after"]
