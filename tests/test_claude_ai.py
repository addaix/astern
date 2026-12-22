"""The claude.ai export becomes a home that grep, sync and discovery already understand."""

import json
import zipfile

import pytest

from astern import claude_ai, tools
from astern.sources import discover_homes

CONV = [
    {
        "uuid": "c1",
        "name": "Trip plan",
        "created_at": "2026-11-01T10:00:00Z",
        "updated_at": "2026-11-01T10:05:00Z",
        "chat_messages": [
            {
                "uuid": "m1",
                "sender": "human",
                "text": "Where to eat in Lyon?",
                "created_at": "2026-11-01T10:00:00Z",
            },
            {
                "uuid": "m2",
                "sender": "assistant",
                "text": "",
                "content": [{"type": "text", "text": "Try a bouchon near Croix-Rousse."}],
                "created_at": "2026-11-01T10:01:00Z",
            },
        ],
    },
    {
        "uuid": "c2",
        "name": "",
        "updated_at": "2026-11-02T09:00:00Z",
        "messages": [{"sender": "human", "text": "hello zebra"}],
    },
]


def _zip(tmp_path, name="data-2026-11-30.zip"):
    z = tmp_path / name
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("export/conversations.json", json.dumps(CONV))
    return z


def test_ingest_is_idempotent_and_upserts_on_updated_at(tmp_path):
    z, dest = _zip(tmp_path), tmp_path / "home"
    assert claude_ai.ingest(z, dest=dest)["written"] == 2
    again = claude_ai.ingest(z, dest=dest)
    assert (again["written"], again["unchanged"]) == (0, 2)
    CONV[0]["updated_at"] = "2026-11-03T00:00:00Z"
    try:
        assert claude_ai.ingest(conversations=CONV, dest=dest)["written"] == 1
    finally:
        CONV[0]["updated_at"] = "2026-11-01T10:05:00Z"


def test_the_newest_export_in_a_folder_is_the_default(tmp_path):
    _zip(tmp_path)
    r = claude_ai.ingest(folder=tmp_path, dest=tmp_path / "home")
    assert r["n_conversations"] == 2 and r["export"].endswith("data-2026-11-30.zip")


def test_the_home_is_discoverable_and_grep_and_sync_see_it(tmp_path, monkeypatch):
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("ASTERN_HOME", raising=False)
    tools.claude_ai_import(str(_zip(tmp_path)))
    names = [
        h.name
        for h in discover_homes(
            root=tmp_path / "empty",
            mirrors=tmp_path / "nomirrors",
            imported=tmp_path / "data" / "homes",
        )
    ]
    assert names == ["claude-ai"]
    hit = tools.grep(
        "bouchon", home=str(tmp_path / "data" / "homes" / "claude-ai"), offline=True
    )
    s = hit["sessions"][0]
    assert s["home"] == "claude-ai" and s["title"] == "Trip plan"
    out = tools.sync(str(tmp_path / "data" / "homes" / "claude-ai"), offline=True)
    assert out["read"] == 2, out
    listing = tools.sessions()["sessions"]
    assert {r["title"] for r in listing} >= {"Trip plan"}


def _conv(uuid, day):
    at = f"2026-11-{day:02}T10:00:00Z"
    said = {
        "uuid": f"{uuid}-1",
        "sender": "human",
        "text": f"about {uuid}",
        "created_at": at,
    }
    return {"uuid": uuid, "name": uuid, "created_at": at, "updated_at": at, "chat_messages": [said]}  # fmt: skip


def _stored(home):
    return sorted(p.stem for p in (home / "projects" / "claude-ai").glob("*.jsonl"))


def test_a_chat_missing_from_an_export_is_counted_and_retired_only_when_it_is_complete(
    tmp_path,
):
    """astern#108: an export can cover a time range, so a missing chat may still exist."""
    home = tmp_path / "home"
    kept, deleted = _conv("kept", 9), _conv("deleted", 2)
    claude_ai.ingest(conversations=[kept, deleted], dest=home)
    r = claude_ai.ingest(conversations=[kept], dest=home)
    assert (r["absent"], r["retired"]) == (1, 0) and _stored(home) == ["deleted", "kept"]
    r = claude_ai.ingest(conversations=[kept], dest=home, complete=True)
    assert (r["absent"], r["retired"]) == (0, 1) and _stored(home) == ["kept"]
    assert (home / "retired" / "deleted.jsonl").is_file()
    r = claude_ai.ingest(conversations=[kept], dest=home, complete=True)
    assert (r["absent"], r["retired"]) == (0, 0)


@pytest.mark.parametrize("odd", [None, "text", 3, ["x"]])
def test_an_entry_that_is_no_conversation_is_skipped_and_retires_nothing(tmp_path, odd):
    home, f = tmp_path / "home", tmp_path / "conversations.json"
    claude_ai.ingest(conversations=[_conv("kept", 9), _conv("other", 2)], dest=home)
    f.write_text(json.dumps([_conv("kept", 9), odd]))
    r = claude_ai.ingest(f, dest=home, complete=True)
    assert (r["skipped"], r["retired"], r["absent"]) == (1, 0, 1)
    assert claude_ai.read_conversations(f) == [_conv("kept", 9), {}]


@pytest.mark.parametrize("data", [None, "text", {"conversations": None}])
def test_a_file_that_holds_no_list_of_conversations_says_so(tmp_path, data):
    f = tmp_path / "conversations.json"
    f.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="no list of conversations"):
        claude_ai.ingest(f, dest=tmp_path / "home")


def test_an_older_complete_export_retires_no_chat_newer_than_it(tmp_path):
    home = tmp_path / "home"
    old, new = _conv("old", 2), _conv("new", 9)
    claude_ai.ingest(conversations=[old, new], dest=home)
    r = claude_ai.ingest(conversations=[old], dest=home, complete=True)
    assert (r["absent"], r["retired"]) == (0, 0) and _stored(home) == ["new", "old"]
    claude_ai.ingest(
        conversations=[], dest=home, complete=True
    )  # nothing says how old it is
    assert _stored(home) == ["new", "old"]


def test_a_chat_retired_by_a_complete_import_leaves_the_store(tmp_path, monkeypatch):
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("ASTERN_HOME", raising=False)

    def chat_import(*convs):
        f = tmp_path / "conversations.json"
        f.write_text(json.dumps(list(convs)))
        return tools.chat_import(str(f), complete=True)

    kept, deleted = _conv("kept", 9), _conv("deleted", 2)
    home = chat_import(kept, deleted)["home"]
    tools.sync(home, offline=True)
    assert chat_import(kept)["retired"] == 1
    dropped = tools.sync(home, offline=True)["dropped"]
    assert len(dropped) == 1 and "deleted" in dropped[0]
    assert [s for s in tools.mk_store(None).sessions if "kept" in s]


def test_a_complete_export_with_a_chat_without_an_id_retires_nothing(tmp_path):
    kept, gone = _conv("u-1", 9), _conv("u-2", 2)
    home = tmp_path / "h"
    claude_ai.ingest(conversations=[kept, gone], dest=home)
    nameless = {k: v for k, v in gone.items() if k != "uuid"}
    r = claude_ai.ingest(conversations=[kept, nameless], dest=home, complete=True)
    assert (r["skipped"], r["retired"], r["absent"]) == (1, 0, 1)
