"""``complete=True`` retires nothing when a conversations file of the export was not read."""

import json
import zipfile

import pytest

from astern import chatgpt, claude_ai

CHAT = [{"uuid": "c1", "updated_at": "2026-11-01T00:00:00Z", "chat_messages": []}]


def _zip(path, *names):
    with zipfile.ZipFile(path, "w") as z:
        for name in names:
            z.writestr(
                name, json.dumps(CHAT if name.endswith("conversations.json") else [])
            )
    return path


@pytest.mark.parametrize(
    "extra",
    ["conversations-002 (1).json", "Conversations-002.JSON", "conversations (1).json"],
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
    export = _zip(
        tmp_path / "data.zip",
        "conversations.json",
        "users.json",
        "__MACOSX/._conversations.json",
    )
    assert claude_ai.ingest(export, dest=tmp_path / "home", complete=True)["written"] == 1


def _seeded(tmp_path, ingest):
    """A home holding chat ``c0``, older than anything the tests import."""
    old = tmp_path / "old.json"
    old.write_text(
        json.dumps(
            [{"uuid": "c0", "updated_at": "2026-10-01T00:00:00Z", "chat_messages": []}]
        )
    )
    claude_ai.ingest(old, dest=tmp_path / "home")
    return tmp_path / "home"


def _write(root, *names):
    for name in names:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(
            json.dumps(CHAT) if name == "conversations.json" else "[]"
        )
    return root


@pytest.mark.parametrize(
    "ingest, names",
    [
        (claude_ai.ingest, ["conversations.json", "older/conversations.json"]),
        (chatgpt.ingest, ["conversations-000.json", "more/conversations-001.json"]),
        (chatgpt.ingest, ["conversations.json", "older/conversations.json"]),
    ],
)
def test_a_nested_conversations_file_in_a_folder_retires_nothing(tmp_path, ingest, names):
    home = _seeded(tmp_path, ingest)
    with pytest.raises(ValueError, match="were not"):
        ingest(_write(tmp_path / "export", *names), dest=home, complete=True)
    assert list((home / "projects").rglob("c0.jsonl")) and not (home / "retired").exists()


@pytest.mark.filterwarnings("ignore:Duplicate name")
def test_chatgpt_refuses_a_member_written_twice(tmp_path):
    export = _zip(tmp_path / "data.zip", "conversations.json", "conversations.json")
    with pytest.raises(ValueError, match="were not"):
        chatgpt.ingest(export, dest=tmp_path / "home", complete=True)


def test_chatgpt_refuses_a_loose_file_beside_numbered_parts(tmp_path):
    _write(tmp_path / "export", "conversations.json", "conversations-1.json")
    with pytest.raises(ValueError, match="were not"):
        chatgpt.ingest(
            tmp_path / "export" / "conversations.json",
            dest=tmp_path / "home",
            complete=True,
        )


def test_a_backslash_member_name_counts(tmp_path):
    with pytest.raises(ValueError, match="were not"):
        claude_ai.refuse_unread_conversations(["x\\conversations-1.json"], [])


@pytest.mark.parametrize("name", ["conversations-all.json", "conversations-merged.json"])
def test_chatgpt_accepts_a_loose_file_alone_in_its_folder(tmp_path, name):
    (tmp_path / "export").mkdir()
    (tmp_path / "export" / name).write_text("[]")
    chatgpt.ingest(tmp_path / "export" / name, dest=tmp_path / "home", complete=True)


@pytest.mark.parametrize("other", ["conversations (1).json", "Conversations-001.JSON"])
def test_chatgpt_refuses_a_loose_file_beside_another_conversations_file(tmp_path, other):
    export = _write(tmp_path / "export", "conversations.json", other)
    with pytest.raises(ValueError, match="were not"):
        chatgpt.ingest(
            export / "conversations.json", dest=tmp_path / "home", complete=True
        )
