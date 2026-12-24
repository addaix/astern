"""``complete=True`` retires nothing when a conversations file of the export was not read."""

import json
import zipfile

import pytest

from astern import chatgpt, claude_ai

CHAT = [{"uuid": "c1", "updated_at": "2026-11-01T00:00:00Z", "chat_messages": []}]


def _zip(path, *names):
    with zipfile.ZipFile(path, "w") as z:
        for name in names:
            z.writestr(name, json.dumps(CHAT if name.endswith("conversations.json") else []))
    return path


@pytest.mark.parametrize(
    "extra", ["conversations-002 (1).json", "Conversations-002.JSON", "conversations (1).json"]
)
def test_chatgpt_refuses_a_part_it_did_not_read(tmp_path, extra):
    export = tmp_path / "export"
    export.mkdir()
    for name in ("conversations-000.json", "conversations-001.json", extra):
        (export / name).write_text("[]")
    with pytest.raises(ValueError, match="were not"):
        chatgpt.ingest(export, dest=tmp_path / "home", complete=True)
    assert chatgpt.ingest(export, dest=tmp_path / "home")["retired"] == 0


@pytest.mark.filterwarnings("ignore:Duplicate name")
@pytest.mark.parametrize("second", ["b/conversations.json", "a/conversations.json"])
def test_claude_refuses_a_second_conversations_file(tmp_path, second):
    export = _zip(tmp_path / "data.zip", "a/conversations.json", second)
    with pytest.raises(ValueError, match="were not"):
        claude_ai.ingest(export, dest=tmp_path / "home", complete=True)
    assert claude_ai.ingest(export, dest=tmp_path / "home")["written"] == 1


def test_claude_accepts_one_conversations_file_among_other_files(tmp_path):
    export = _zip(tmp_path / "data.zip", "conversations.json", "users.json", "__MACOSX/._conversations.json")
    assert claude_ai.ingest(export, dest=tmp_path / "home", complete=True)["written"] == 1
