"""The claude.ai export becomes a home that grep, sync and discovery already understand."""

import json
import zipfile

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
