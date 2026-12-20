"""A Gemini Takeout export becomes a home; the importer registry tells exports apart."""

import json
import os
import zipfile

import pytest

from astern import gemini, importers, tools
from astern.sources import discover_homes


def _entry(t, title, html=None, product="Gemini Apps"):
    e = {"header": product, "title": title, "time": t, "products": [product]}
    if html is not None:
        e["safeHtmlItem"] = [{"html": html}]
    return e


ENTRIES = [  # Takeout lists newest first
    _entry("2026-11-02T09:00:00.000Z", "Prompted Next day: museums?", "<p>Musée des Confluences.</p>"),
    _entry("2026-11-01T10:20:00.000Z", "Gave feedback: Good response"),
    _entry("2026-11-01T10:10:00.000Z", "Prompted And for dessert?", "<p>A <i>praline</i> tart.</p>"),
    _entry("2026-11-01T10:00:00.000Z", "Prompted Where to eat in Lyon?", "<p>Try a bouchon.</p><ul><li>Daniel et Denise</li></ul>"),
    _entry("2026-11-01T10:05:00.000Z", "Eingegebener Prompt: Wo parken?", "<p>Parking Saint-Jean.</p>"),
    _entry("2026-11-01T10:06:00.000Z", "Searched for lyon", product="Search"),
]  # fmt: skip


def _takeout(tmp_path, entries=ENTRIES, name="takeout-20261216T100000Z-001.zip"):
    z = tmp_path / name
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("Takeout/My Activity/Gemini Apps/MyActivity.json", json.dumps(entries))
        f.writestr("Takeout/archive_browser.html", "<html></html>")
    return z


def test_turns_group_into_sessions_by_time_and_only_words_are_kept():
    first, second = gemini.sessions(ENTRIES)
    assert [m["text"] for m in first["chat_messages"]] == [
        "Where to eat in Lyon?",
        "Try a bouchon.\nDaniel et Denise",
        "Wo parken?",
        "Parking Saint-Jean.",
        "And for dessert?",
        "A praline tart.",
    ]
    assert first["name"] == "Where to eat in Lyon?"
    assert first["updated_at"] == "2026-11-01T10:10:00Z"
    assert [m["sender"] for m in second["chat_messages"]] == ["human", "assistant"]
    assert "feedback" not in json.dumps([first, second]) and "Searched" not in json.dumps(
        first
    )
    # a shorter gap splits the first morning too
    assert len(gemini.sessions(ENTRIES, gap_minutes=4)) == 4


def test_an_unknown_prefix_with_an_answer_is_kept_whole_and_prefixes_are_a_seam():
    e = [_entry("2026-11-01T10:00:00Z", "Requête : salut", "<p>Bonjour.</p>")]
    (s,) = gemini.sessions(e)
    assert s["chat_messages"][0]["text"] == "Requête : salut"
    (s,) = gemini.sessions(e, prompt_prefixes=("Requête : ",))
    assert s["chat_messages"][0]["text"] == "salut"


def test_ingest_is_idempotent_and_a_new_turn_rewrites_only_its_session(tmp_path):
    home = tmp_path / "home"
    r = gemini.ingest(_takeout(tmp_path), dest=home)
    assert (r["written"], r["unchanged"]) == (2, 0)
    assert gemini.ingest(_takeout(tmp_path), dest=home)["written"] == 0
    later = [
        _entry("2026-11-02T09:15:00.000Z", "Prompted Opening hours?", "<p>10–18.</p>"),
        *ENTRIES,
    ]
    r = gemini.ingest(_takeout(tmp_path, later, name="takeout-2.zip"), dest=home)
    assert (r["written"], r["unchanged"]) == (1, 1)
    files = sorted(os.listdir(home / "projects" / "gemini"))
    assert len(files) == 2 and all(f.startswith("gemini-") for f in files)


def test_the_registry_tells_the_three_exports_apart(tmp_path):
    claude = tmp_path / "data-2026-12-01.zip"
    with zipfile.ZipFile(claude, "w") as f:
        f.writestr("conversations.json", "[]")
    chatgpt = tmp_path / "abc-2026-12-01.zip"
    with zipfile.ZipFile(chatgpt, "w") as f:
        f.writestr("conversations.json", "[]")
        f.writestr("chat.html", "")
    loose_chatgpt = tmp_path / "loose"
    loose_chatgpt.mkdir()
    (loose_chatgpt / "conversations.json").write_text(
        json.dumps([{"id": "c", "mapping": {}}])
    )
    loose_claude = tmp_path / "loose2"
    loose_claude.mkdir()
    (loose_claude / "conversations.json").write_text(
        json.dumps([{"uuid": "c", "chat_messages": []}])
    )
    cases = {
        claude: "claude-ai",
        chatgpt: "chatgpt",
        _takeout(tmp_path): "gemini",
        loose_chatgpt: "chatgpt",
        loose_claude: "claude-ai",
        loose_chatgpt / "conversations.json": "chatgpt",
    }
    for path, name in cases.items():
        assert importers.detect(path).name == name, path
    nothing = tmp_path / "x.zip"
    with zipfile.ZipFile(nothing, "w") as f:
        f.writestr("readme.txt", "")
    with pytest.raises(ValueError, match="Google Takeout"):
        importers.detect(nothing)
    with pytest.raises(KeyError):
        importers.importer_for("bard")


def test_chat_import_takes_the_newest_export_and_its_home_is_searchable(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("ASTERN_HOME", raising=False)
    downloads = tmp_path / "dl"
    downloads.mkdir()
    old = downloads / "data-2026-01-01.zip"
    with zipfile.ZipFile(old, "w") as f:
        f.writestr("conversations.json", "[]")
    os.utime(old, (1, 1))
    _takeout(downloads)
    r = tools.chat_import(folder=str(downloads))
    assert r["source"] == "gemini" and r["written"] == 2
    names = [
        h.name
        for h in discover_homes(root=tmp_path / "empty", mirrors=tmp_path / "nomirrors",
                                imported=tmp_path / "data" / "homes")
    ]  # fmt: skip
    assert names == ["gemini"]
    hit = tools.grep(
        "praline", home=str(tmp_path / "data" / "homes" / "gemini"), offline=True
    )
    assert hit["sessions"][0]["home"] == "gemini"
    assert tools.chat_import(str(_takeout(tmp_path)), source="gemini")["unchanged"] == 2


def test_no_export_anywhere_says_what_is_known(tmp_path):
    with pytest.raises(FileNotFoundError, match="claude.ai"):
        importers.chat_import(folder=tmp_path)
