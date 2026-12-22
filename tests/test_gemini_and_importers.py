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


# --- review round 1


def _ingest(tmp_path, entries, home, name):
    return gemini.ingest(_takeout(tmp_path, entries, name=name), dest=home)


def _files(home):
    return sorted(os.listdir(home / "projects" / "gemini"))


def test_a_turn_that_joins_two_sessions_retires_both_old_files(tmp_path):
    home = tmp_path / "home"
    a = _entry("2026-11-01T10:00:00Z", "Prompted a", "<p>A</p>")
    c = _entry("2026-11-01T10:40:00Z", "Prompted c", "<p>C</p>")
    b = _entry("2026-11-01T10:20:00Z", "Prompted b", "<p>B</p>")
    assert _ingest(tmp_path, [a, c], home, "t1.zip")["written"] == 2
    r = _ingest(tmp_path, [a, b, c], home, "t2.zip")
    assert (r["written"], r["retired"]) == (1, 1)  # T1040 is gone, T1000 rewritten
    assert len(_files(home)) == 1
    assert (home / "retired").is_dir()


def test_a_first_turn_aged_out_and_a_new_gap_leave_no_duplicates(tmp_path):
    home = tmp_path / "home"
    a = _entry("2026-11-01T10:00:00Z", "Prompted a", "<p>A</p>")
    b = _entry("2026-11-01T10:10:00Z", "Prompted b", "<p>B</p>")
    c = _entry("2026-11-01T10:15:00Z", "Prompted c", "<p>C</p>")
    _ingest(tmp_path, [a, b], home, "t1.zip")
    r = _ingest(tmp_path, [b, c], home, "t2.zip")
    assert r["retired"] == 1 and len(_files(home)) == 1
    r = gemini.ingest(_takeout(tmp_path, [b, c], name="t3.zip"), dest=home, gap_minutes=1)
    assert r["retired"] == 0 and len(_files(home)) == 2  # T1010 rewritten, T1015 new
    r = gemini.ingest(_takeout(tmp_path, [b, c], name="t4.zip"), dest=home)
    assert r["retired"] == 1 and len(_files(home)) == 1  # back together: T1015 retired


def test_an_older_export_leaves_newer_sessions_alone(tmp_path):
    home = tmp_path / "home"
    old = _entry("2026-10-01T10:00:00Z", "Prompted old", "<p>O</p>")
    new = _entry("2026-11-01T10:00:00Z", "Prompted new", "<p>N</p>")
    _ingest(tmp_path, [old, new], home, "t1.zip")
    r = _ingest(tmp_path, [old], home, "t0.zip")
    assert r["retired"] == 0 and len(_files(home)) == 2


def test_a_deleted_middle_turn_rewrites_its_session(tmp_path):
    home = tmp_path / "home"
    a = _entry("2026-11-01T10:00:00Z", "Prompted a", "<p>A</p>")
    b = _entry("2026-11-01T10:05:00Z", "Prompted secret b", "<p>B</p>")
    c = _entry("2026-11-01T10:10:00Z", "Prompted c", "<p>C</p>")
    _ingest(tmp_path, [a, b, c], home, "t1.zip")
    assert _ingest(tmp_path, [a, c], home, "t2.zip")["written"] == 1
    (f,) = _files(home)
    assert "secret b" not in (home / "projects" / "gemini" / f).read_text()


def test_times_without_a_zone_or_in_another_zone_are_one_clock():
    entries = [
        _entry("2026-11-01T10:00:00Z", "Prompted a", "<p>A</p>"),
        _entry("2026-11-01T10:05:00", "Prompted b", "<p>B</p>"),
        _entry("2026-11-01T11:10:00+01:00", "Prompted c", "<p>C</p>"),
        _entry("2026-11-01T10:15:00.12345Z", "Prompted d", "<p>D</p>"),
    ]
    (s,) = gemini.sessions(entries)
    assert [m["text"] for m in s["chat_messages"] if m["sender"] == "human"] == list(
        "abcd"
    )
    (again,) = gemini.sessions([_entry("2026-11-01T11:00:00+01:00", "Prompted a", "x")])
    assert again["uuid"] == gemini.sessions(entries[:1])[0]["uuid"]


def test_odd_answer_shapes_are_tolerated():
    for item in ({"html": {"x": 1}}, "<p>raw</p>", 7, None):
        e = _entry("2026-11-01T10:00:00Z", "Prompted q")
        e["safeHtmlItem"] = item
        gemini.sessions([e])
    e = _entry("2026-11-01T10:00:00Z", "Prompted q")
    e["safeHtmlItem"] = {"html": "<p>one dict</p>"}
    (s,) = gemini.sessions([e])
    assert s["chat_messages"][-1]["text"] == "one dict"


def test_an_empty_prompt_keeps_its_answer():
    (s,) = gemini.sessions(
        [_entry("2026-11-01T10:00:00Z", "Prompted ", "<p>still here</p>")]
    )
    assert s["chat_messages"][-1]["text"] == "still here" and s["name"] == "Gemini"


def test_html_keeps_code_and_cells_and_drops_scripts():
    html = "<style>.x{}</style><pre>if x:\n    y()</pre><table><tr><th>a</th><th>b</th></tr><tr><td>1</td><td>2</td></tr></table><script>evil()</script>"
    assert gemini.html_text(html) == "if x:\n    y()\na | b\n1 | 2"


def test_a_newer_unrelated_data_zip_does_not_shadow_a_takeout(tmp_path, monkeypatch):
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "data"))
    dl = tmp_path / "dl"
    dl.mkdir()
    take = _takeout(dl)
    os.utime(take, (1, 1))
    with zipfile.ZipFile(dl / "data-backup.zip", "w") as f:
        f.writestr("photos/x.jpg", "")
    assert tools.chat_import(folder=str(dl))["source"] == "gemini"


def test_a_folder_of_other_activity_is_not_gemini_and_html_gets_a_hint(tmp_path):
    yt = tmp_path / "Takeout" / "My Activity" / "YouTube"
    yt.mkdir(parents=True)
    (yt / "MyActivity.json").write_text("[]")
    with pytest.raises(ValueError, match="not an export"):
        importers.detect(tmp_path)
    gem = tmp_path / "Takeout" / "My Activity" / "Gemini Apps"
    gem.mkdir(parents=True)
    (gem / "MyActivity.html").write_text("<html></html>")
    with pytest.raises(ValueError, match="choosing JSON"):
        importers.detect(tmp_path)
    z = tmp_path / "takeout-html.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("Takeout/My Activity/Gemini Apps/MyActivity.html", "")
    with pytest.raises(ValueError, match="choosing JSON"):
        importers.detect(z)


def test_a_loose_activity_file_is_gemini_without_being_parsed_as_chatgpt(
    tmp_path, monkeypatch
):
    f = tmp_path / "MyActivity.json"
    f.write_text(json.dumps(ENTRIES))
    monkeypatch.setattr(importers, "_looks_like_chatgpt", lambda p: pytest.fail("read"))
    assert importers.detect(f).name == "gemini"


# --- review round 2


def test_an_older_export_never_downgrades_a_session_a_newer_one_wrote(tmp_path):
    home = tmp_path / "home"
    x1 = _entry("2026-11-01T10:00:00Z", "Prompted x1", "<p>1</p>")
    x2 = _entry("2026-11-01T10:05:00Z", "Prompted x2", "<p>2</p>")
    late = _entry("2026-11-01T10:20:00Z", "Prompted late", "<p>3</p>")
    _ingest(tmp_path, [x1, x2, late], home, "new.zip")
    r = _ingest(tmp_path, [x1, x2], home, "old.zip")
    assert (r["written"], r["retired"], r["kept_newer"]) == (0, 0, 1)
    (f,) = _files(home)
    assert "late" in (home / "projects" / "gemini" / f).read_text()


def test_a_retired_copy_is_never_overwritten(tmp_path):
    home = tmp_path / "home"
    a = _entry("2026-11-01T10:00:00Z", "Prompted a", "<p>A</p>")
    b = _entry("2026-11-01T10:40:00Z", "Prompted b", "<p>B</p>")
    mid = _entry("2026-11-01T10:20:00Z", "Prompted mid", "<p>M</p>")
    _ingest(tmp_path, [a, b], home, "t1.zip")
    _ingest(tmp_path, [a, mid, b], home, "t2.zip")  # T1040 retired
    _ingest(tmp_path, [a, b], home, "t3.zip")  # T1040 back
    _ingest(tmp_path, [a, mid, b], home, "t4.zip")  # retired again
    assert len(os.listdir(home / "retired")) == 2


def test_odd_products_and_a_negative_gap():
    e = _entry("2026-11-01T10:00:00Z", "Prompted q", "<p>x</p>")
    e["products"], e["header"] = 5, "Gemini Apps"
    assert len(list(gemini._entries_of([e]))) == 1
    e["products"], e["header"] = "Gemini Apps", None
    assert len(list(gemini._entries_of([e]))) == 1
    with pytest.raises(ValueError, match="minutes"):
        gemini.sessions([], gap_minutes=-1)


def test_split_chatgpt_zips_and_the_gemini_folder_itself_are_detected(tmp_path):
    z = tmp_path / "split.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("chat.html", "")
        f.writestr("conversations-000.json", "[]")
    assert importers.detect(z).name == "chatgpt"
    gem = tmp_path / "Takeout" / "My Activity" / "Gemini Apps"
    gem.mkdir(parents=True)
    (gem / "MyActivity.json").write_text(json.dumps(ENTRIES))
    assert importers.detect(gem).name == "gemini"


def test_imported_homes_are_discovered_by_default(tmp_path, monkeypatch):
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    gemini.ingest(_takeout(tmp_path))
    names = [h.name for h in discover_homes(mirrors=tmp_path / "nomirrors")]
    assert "gemini" in names


def test_sync_drops_a_session_a_reimport_retired_and_keeps_local_ones(
    tmp_path, monkeypatch
):
    """astern#102: a retired session leaves the store, so ``recall`` stops finding it."""
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("ASTERN_HOME", raising=False)
    home = tmp_path / "data" / "homes" / "gemini"
    a = _entry("2026-11-01T10:00:00Z", "Prompted a", "<p>A</p>")
    c = _entry("2026-11-01T10:40:00Z", "Prompted secret c", "<p>C</p>")
    b = _entry("2026-11-01T10:20:00Z", "Prompted b", "<p>B</p>")
    _ingest(tmp_path, [a, c], home, "t1.zip")
    first = tools.sync(str(home), offline=True)
    assert first["read"] == 2 and first["dropped"] == []
    store = tools.mk_store(None)
    before = set(store.sessions)
    lensed = {k for k in store.findings if k.rpartition("/")[2] in before}
    assert lensed, "the heuristic lenses wrote findings for both sessions"
    # a local home whose transcript is gone stays in the store (Claude Code cleans them up)
    local = tmp_path / ".claude" / "projects" / "p"
    local.mkdir(parents=True)
    (local / "loc.jsonl").write_text(
        json.dumps({"type": "user", "uuid": "u1", "sessionId": "loc", "timestamp": "2026-11-01T09:00:00Z",
                    "message": {"role": "user", "content": "hello"}}) + "\n"
    )  # fmt: skip
    tools.sync([str(tmp_path / ".claude")], offline=True)
    (local / "loc.jsonl").unlink()

    _ingest(
        tmp_path, [a, b, c], home, "t2.zip"
    )  # one session now: the T1040 one is retired
    second = tools.sync(str(home), offline=True)
    (gone,) = before - set(store.sessions)
    assert second["dropped"] == [gone]
    assert gone not in store.turns and gone not in store.ledger
    assert not [k for k in store.findings if k.rpartition("/")[2] == gone]
    # its turn is in the regrouped session now, once, not also in the retired one
    assert json.dumps([store.turns[s] for s in store.turns]).count("secret c") == 1
    assert (
        tools.sync([str(tmp_path / ".claude"), str(home)], offline=True)["dropped"] == []
    )
    assert "loc" in store.sessions


def _two_sessions(tmp_path, home):
    a = _entry("2026-11-01T10:00:00Z", "Prompted a", "<p>A</p>")
    c = _entry("2026-11-01T10:40:00Z", "Prompted c", "<p>C</p>")
    _ingest(tmp_path, [a, c], home, "t1.zip")


def test_a_session_whose_stored_path_went_stale_is_not_dropped(tmp_path, monkeypatch):
    """The data dir moved, or the home was given by a relative path: the files are still
    in the home, so nothing is dropped (astern#102, review round 1)."""
    monkeypatch.delenv("ASTERN_HOME", raising=False)
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "old"))
    _two_sessions(tmp_path, tmp_path / "old" / "homes" / "gemini")
    monkeypatch.chdir(tmp_path / "old")
    assert tools.sync("homes/gemini", offline=True)["read"] == 2  # a relative home
    monkeypatch.chdir(tmp_path)  # Windows renames no folder that is a working directory
    (tmp_path / "old").rename(tmp_path / "new")
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "new"))
    out = tools.sync(
        str(tmp_path / "new" / "homes" / "gemini"), offline=True, since_days=1
    )
    assert out["dropped"] == [] and len(tools.mk_store(None).sessions) == 2


def test_a_session_another_imported_home_holds_stays_and_judge_answers_go(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("ASTERN_HOME", raising=False)
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "data"))
    one, two = (tmp_path / "data" / "homes" / n for n in ("gemini", "gemini-2"))
    _two_sessions(tmp_path, one)
    _two_sessions(tmp_path, two)
    tools.sync(str(two), offline=True)
    store = tools.mk_store(None)
    sid = min(store.sessions)
    store.judgments[f"synopsis/{sid}/0"] = {
        "text": "goal: plan a trip",
        "data": {"goal": "trip"},
        "usage": {"output_tokens": 3},
        "error": "bad JSON: goal: plan a trip",
    }
    (next(two.rglob(f"{sid}.jsonl"))).unlink()
    assert tools.sync(str(two), offline=True)["dropped"] == []  # gemini still holds it
    (next(one.rglob(f"{sid}.jsonl"))).unlink()
    assert tools.sync(str(two), offline=True)["dropped"] == [sid]
    kept = store.judgments[f"synopsis/{sid}/0"]
    assert (
        kept["usage"] == {"output_tokens": 3}
        and not kept["text"]
        and kept["data"] is None
    )
    assert kept["error"] == "dropped"


def _local_session(home, sid):
    folder = home / "projects" / "p"
    folder.mkdir(parents=True)
    path = folder / f"{sid}.jsonl"
    path.write_text(
        json.dumps({"type": "user", "uuid": "u1", "sessionId": sid, "timestamp": "2026-11-01T09:00:00Z",
                    "message": {"role": "user", "content": "hello"}}) + "\n"
    )  # fmt: skip
    return path


def test_a_home_of_the_same_name_elsewhere_is_never_pruned(tmp_path, monkeypatch):
    """An import into a folder named like a local account (review round 2)."""
    monkeypatch.delenv("ASTERN_HOME", raising=False)
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "data"))
    local = _local_session(tmp_path / ".claude", "loc")
    tools.sync([str(tmp_path / ".claude")], offline=True)
    local.unlink()  # Claude Code cleaned it up; the store keeps its history
    imported = tmp_path / "exports" / "claude"  # an imported home also named "claude"
    _two_sessions(tmp_path, imported)
    assert tools.sync(str(imported), offline=True)["dropped"] == []
    assert "loc" in tools.mk_store(None).sessions


def test_a_home_that_cannot_be_listed_drops_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv("ASTERN_HOME", raising=False)
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "data"))
    home = tmp_path / "data" / "homes" / "gemini"
    _two_sessions(tmp_path, home)
    tools.sync(str(home), offline=True)
    for p in home.rglob("*.jsonl"):  # unreadable, as far as sync can tell
        p.unlink()

    def refused(top, onerror=None, **kw):
        onerror(PermissionError(13, "Permission denied", str(top)))
        return iter(())

    monkeypatch.setattr(tools.os, "walk", refused)
    assert tools.sync(str(home), offline=True)["dropped"] == []
    monkeypatch.undo()
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "data"))
    assert (
        tools.sync(str(home), offline=True)["dropped"] == []
    )  # lists empty: nothing either
    assert len(tools.mk_store(None).sessions) == 2


def test_a_copy_in_a_home_found_only_through_the_ledger_keeps_the_session(
    tmp_path, monkeypatch
):
    """The same export also imported with dest= outside the data dir, which the store knows
    from a session only it holds (review round 3)."""
    monkeypatch.delenv("ASTERN_HOME", raising=False)
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "data"))
    home, backup = tmp_path / "data" / "homes" / "gemini", tmp_path / "backup" / "gemini"
    _two_sessions(tmp_path, home)
    a = _entry("2026-11-01T10:00:00Z", "Prompted a", "<p>A</p>")
    c = _entry("2026-11-01T10:40:00Z", "Prompted c", "<p>C</p>")
    d = _entry("2026-11-05T10:00:00Z", "Prompted d", "<p>D</p>")
    _ingest(tmp_path, [a, c, d], backup, "t9.zip")
    tools.sync(str(home), offline=True)
    tools.sync([str(backup)], offline=True)  # reads only d: a and c are unchanged
    sid = min(p.stem for p in home.rglob("*.jsonl"))
    next(home.rglob(f"{sid}.jsonl")).unlink()
    assert tools.sync(str(home), offline=True)["dropped"] == []  # the backup holds it


def test_a_relative_or_looping_stored_path_keeps_its_session(tmp_path, monkeypatch):
    monkeypatch.delenv("ASTERN_HOME", raising=False)
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "data"))
    home = tmp_path / "data" / "homes" / "gemini"
    _two_sessions(tmp_path, home)
    tools.sync(str(home), offline=True)
    store = tools.mk_store(None)
    (loop := tmp_path / "loop").symlink_to(loop)
    two = sorted(store.sessions)
    for sid, path in zip(two, ("projects/gemini/x.jsonl", str(loop / "x.jsonl"))):
        entry = dict(store.ledger[sid])
        entry["source"] = dict(entry["source"], path=path)
        store.ledger[sid] = entry
    for p in home.rglob("*.jsonl"):
        p.unlink()
    _local_session(home, "unrelated")  # the home still lists a session
    monkeypatch.chdir(home)  # where the relative path would resolve inside the home
    assert tools.sync(str(home), offline=True)["dropped"] == []
    assert set(two) <= set(store.sessions)


def test_a_stale_entry_under_a_deleted_home_does_not_stop_pruning(tmp_path, monkeypatch):
    monkeypatch.delenv("ASTERN_HOME", raising=False)
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "data"))
    home = tmp_path / "data" / "homes" / "gemini"
    _two_sessions(tmp_path, home)
    tools.sync(str(home), offline=True)
    store = tools.mk_store(None)
    store.ledger["old"] = {
        "source": {
            "path": str(tmp_path / "gone" / "projects" / "p" / "old.jsonl"),
            "home": "gone",
        }
    }
    store.ledger["odd"] = {"source": {"path": 123, "home": "gemini"}}
    sid = min(store.sessions)
    next(home.rglob(f"{sid}.jsonl")).unlink()
    assert tools.sync(str(home), offline=True)["dropped"] == [sid]


def test_an_ancestor_folder_named_gemini_does_not_make_a_takeout_gemini(tmp_path):
    root = tmp_path / "gemini-notes" / "bard-stuff"
    yt = root / "Takeout" / "My Activity" / "YouTube"
    yt.mkdir(parents=True)
    (yt / "MyActivity.json").write_text("[]")
    with pytest.raises(ValueError, match="not an export"):
        importers.detect(root / "Takeout")
    (yt / "MyActivity.html").write_text("<html></html>")
    with pytest.raises(ValueError, match="not an export"):  # no Gemini HTML hint either
        importers.detect(root / "Takeout")


def test_a_relative_dot_inside_the_gemini_folder_is_still_gemini(tmp_path, monkeypatch):
    gem = tmp_path / "Takeout" / "My Activity" / "Gemini Apps"
    gem.mkdir(parents=True)
    (gem / "MyActivity.json").write_text(json.dumps(ENTRIES))
    monkeypatch.chdir(gem)
    assert importers.detect(".").name == "gemini"
    (gem / "sub").mkdir()
    monkeypatch.chdir(gem / "sub")
    assert importers.detect("..").name == "gemini"


# ------------------------------------------------------------------ #113: the export's own time

_NEW = "takeout-20261210T100000Z-001.zip"
_OLD = "takeout-20261201T100000Z-001.zip"


def test_a_newer_export_whose_last_turn_was_deleted_shortens_that_session(tmp_path):
    home = tmp_path / "home"
    x1 = _entry("2026-11-01T10:00:00Z", "Prompted x1", "<p>1</p>")
    x2 = _entry("2026-11-01T10:05:00Z", "Prompted x2", "<p>2</p>")
    late = _entry("2026-11-01T10:20:00Z", "Prompted late secret", "<p>3</p>")
    assert (
        _ingest(tmp_path, [x1, x2, late], home, _OLD)["order"] == "unknown"
    )  # the first
    r = _ingest(tmp_path, [x1, x2], home, _NEW)
    assert (r["order"], r["written"], r["kept_newer"]) == ("newer", 1, 0)
    (f,) = _files(home)
    assert "late secret" not in (home / "projects" / "gemini" / f).read_text()


def test_an_older_export_after_a_newer_one_changes_nothing_inside_the_newer_span(
    tmp_path,
):
    home = tmp_path / "home"
    aged = _entry("2026-10-01T10:00:00Z", "Prompted aged out", "<p>A</p>")
    b_old = _entry("2026-11-01T10:00:00Z", "Prompted b", "<p>old answer</p>")
    b_new = _entry("2026-11-01T10:00:00Z", "Prompted b", "<p>new answer</p>")
    c = _entry("2026-11-01T10:20:00Z", "Prompted c", "<p>C</p>")
    _ingest(tmp_path, [b_new, c], home, _NEW)
    before = {f: (home / "projects" / "gemini" / f).read_text() for f in _files(home)}
    r = _ingest(tmp_path, [aged, b_old], home, _OLD)
    assert (r["order"], r["written"], r["retired"]) == (
        "older",
        1,
        0,
    )  # only what it aged out
    after = {f: (home / "projects" / "gemini" / f).read_text() for f in _files(home)}
    assert {f: t for f, t in after.items() if f in before} == before
    assert len(after) == len(before) + 1 and any("aged out" in t for t in after.values())


def test_an_export_of_unknown_time_keeps_today_s_rule_and_resets_the_record(tmp_path):
    home = tmp_path / "home"
    x1 = _entry("2026-11-01T10:00:00Z", "Prompted x1", "<p>1</p>")
    late = _entry("2026-11-01T10:20:00Z", "Prompted late", "<p>3</p>")
    _ingest(tmp_path, [x1, late], home, _OLD)
    r = _ingest(tmp_path, [x1], home, "renamed.zip")
    assert (r["order"], r["kept_newer"]) == ("unknown", 1)  # never downgraded
    r = _ingest(tmp_path, [x1], home, _NEW)  # compared to nothing: today's rule again
    assert (r["order"], r["kept_newer"]) == ("unknown", 1)
    (f,) = _files(home)
    assert "late" in (home / "projects" / "gemini" / f).read_text()


def test_a_newer_export_never_shortens_a_session_with_a_turn_after_it_was_made(tmp_path):
    home = tmp_path / "home"
    x1 = _entry("2026-12-15T09:50:00Z", "Prompted x1", "<p>1</p>")
    after = _entry("2026-12-15T10:15:00Z", "Prompted after the export", "<p>2</p>")
    loose = tmp_path / "MyActivity.json"
    loose.write_text(json.dumps([after, x1]))
    gemini.ingest(loose, dest=home)  # a later activity file, of unknown time
    _ingest(tmp_path, [x1], home, "takeout-20261205T100000Z-001.zip")
    r = _ingest(tmp_path, [x1], home, "takeout-20261215T100000Z-001.zip")
    assert (r["order"], r["kept_newer"]) == ("newer", 1)
    (f,) = _files(home)
    assert "after the export" in (home / "projects" / "gemini" / f).read_text()


def test_a_newer_export_with_no_gemini_turn_keeps_the_older_fence(tmp_path):
    home = tmp_path / "home"
    b_new = _entry("2026-11-01T10:00:00Z", "Prompted b", "<p>new answer</p>")
    b_old = _entry("2026-11-01T10:00:00Z", "Prompted b", "<p>old answer</p>")
    other = _entry("2026-11-02T10:00:00Z", "Searched for x", product="Search")
    _ingest(tmp_path, [b_new], home, _NEW)
    _ingest(tmp_path, [other], home, "takeout-20261212T100000Z-001.zip")
    r = _ingest(tmp_path, [b_old], home, _OLD)
    assert r["order"] == "older"
    (f,) = _files(home)
    assert "new answer" in (home / "projects" / "gemini" / f).read_text()


def test_the_newest_export_is_found_by_the_time_in_its_name(tmp_path):
    new = _takeout(tmp_path, name=_NEW)
    old = _takeout(tmp_path, name=_OLD)  # written last, exported first
    assert gemini.find_exports(tmp_path)[:2] == [new, old]


@pytest.mark.parametrize("at", ["2026-12-15T10:00:00Z", "2026-12-15T10:15:00Z"])
def test_a_session_newer_than_the_export_is_neither_rewritten_nor_retired(tmp_path, at):
    home = tmp_path / "home"
    x1 = _entry("2026-12-15T09:50:00Z", "Prompted x1", "<p>1</p>")
    late = _entry(at, "Prompted at or after the export", "<p>2</p>")
    loose = tmp_path / "MyActivity.json"
    loose.write_text(json.dumps([late, x1]))
    gemini.ingest(loose, dest=home)
    _ingest(tmp_path, [x1], home, "takeout-20261205T100000Z-001.zip")
    # the newer export was gathered after its name's time, and regroups the turns
    r = gemini.ingest(
        _takeout(tmp_path, [late, x1], name="takeout-20261215T100000Z-001.zip"),
        dest=home,
        gap_minutes=1,
    )
    assert (r["order"], r["retired"]) == ("newer", 0)
    texts = [(home / "projects" / "gemini" / f).read_text() for f in _files(home)]
    assert any("at or after the export" in t for t in texts)


def test_an_older_export_never_retires_a_session_it_leaves_out(tmp_path):
    home = tmp_path / "home"
    t0 = _entry("2026-11-01T10:00:00Z", "Prompted T0", "<p>T0</p>")
    t1 = _entry("2026-11-01T10:10:00Z", "Prompted T1", "<p>T1</p>")
    t4 = _entry("2026-11-01T10:20:00Z", "Prompted T4", "<p>T4</p>")
    x = _entry("2026-11-01T10:25:00Z", "Prompted X", "<p>X</p>")
    later = _entry("2026-12-01T10:00:00Z", "Prompted later", "<p>L</p>")
    _ingest(tmp_path, [x, later], home, "takeout-20261210T100000Z-001.zip")
    _ingest(
        tmp_path, [t0, t1], home, "takeout-20261101T101500Z-001.zip"
    )  # older: a prefix
    # older still, holding the whole session, which runs past the newest export's first turn
    r = _ingest(tmp_path, [t0, t1, t4, x], home, "takeout-20261101T104000Z-001.zip")
    assert (r["order"], r["retired"]) == ("older", 0)
    texts = " ".join((home / "projects" / "gemini" / f).read_text() for f in _files(home))
    assert "T0" in texts and "T1" in texts  # left out, so kept as it was


def test_a_newer_export_gathered_past_its_name_rewrites_what_it_holds(tmp_path):
    home = tmp_path / "home"
    a = _entry("2026-12-15T09:50:00Z", "Prompted a", "<p>A</p>")
    b = _entry("2026-12-15T10:10:00Z", "Prompted b", "<p>B</p>")  # after Q's name time
    c = _entry("2026-12-15T10:20:00Z", "Prompted only in E", "<p>C</p>")
    _ingest(tmp_path, [a, b], home, "takeout-20261215T100000Z-001.zip")
    r = _ingest(tmp_path, [a, b, c], home, "takeout-20261215T100500Z-001.zip")
    assert (r["order"], r["written"]) == (
        "newer",
        1,
    )  # on the first import, not the second
    (f,) = _files(home)
    assert "only in E" in (home / "projects" / "gemini" / f).read_text()


def _texts(home):
    folder = home / "projects" / "gemini"
    return {f: (folder / f).read_text() for f in _files(home)}


def _day(*times):
    return [_entry(f"2026-11-01T{t}:00Z", f"Prompted at {t}", f"<p>A{t}</p>") for t in times]  # fmt: skip


@pytest.mark.parametrize("oldest_first", [False, True])
def test_an_older_export_adds_the_turns_before_the_newest_one_s_first(
    tmp_path, oldest_first
):
    """The session both hold is split at the newest export's first turn (#127)."""
    home = tmp_path / "home"
    old, new = _day("10:00", "10:10", "10:20"), _day("10:20", "10:30")
    if oldest_first:  # the newer import then retires the whole session
        _ingest(tmp_path, old, home, _OLD)
    _ingest(tmp_path, new, home, _NEW)
    before = _texts(home)
    r = _ingest(tmp_path, old, home, _OLD)
    assert (r["order"], r["written"], r["retired"]) == ("older", 1, 0)
    after = _texts(home)
    assert {f: after[f] for f in before} == before
    (added,) = set(after) - set(before)
    assert "at 10:00" in after[added] and "at 10:10" in after[added]
    for t in ("10:00", "10:10", "10:20", "10:30"):  # each turn in one session
        assert sum(f"at {t}" in text for text in after.values()) == 1
    r = _ingest(tmp_path, old, home, _OLD)
    assert (r["written"], r["retired"]) == (0, 0) and _texts(home) == after


def test_an_older_export_adds_no_turn_that_a_kept_session_holds(tmp_path):
    home = tmp_path / "home"
    loose = tmp_path / "MyActivity.json"
    whole = _day("10:00", "10:10", "10:20", "10:30")
    loose.write_text(json.dumps(whole))
    gemini.ingest(loose, dest=home)  # of unknown time: it holds the session whole
    record = {"exported_at": "2026-12-10T10:00:00Z", "first": "2026-11-01T10:20:00Z"}
    (home / gemini._EXPORTS).write_text(json.dumps(record))
    before = _texts(home)
    r = _ingest(tmp_path, whole[:3], home, _OLD)  # the same first turn
    assert (r["order"], r["written"], r["retired"]) == ("older", 0, 0)
    r = _ingest(tmp_path, whole[1:3], home, _OLD)  # another first turn
    assert (r["order"], r["written"], r["retired"]) == ("older", 0, 0)
    assert _texts(home) == before


def _older(day):
    return f"takeout-202612{day:02d}T100000Z-001.zip"


def test_a_session_the_same_import_shortens_does_not_hold_the_next_one_back(tmp_path):
    home = tmp_path / "home"
    _ingest(tmp_path, _day("10:20", "10:30"), home, _NEW)
    _ingest(tmp_path, _day("09:30", "09:50", "10:10"), home, _older(4))
    less = _day("09:30", "10:10", "10:20")  # 09:50 was deleted: two sessions now
    _ingest(tmp_path, less, home, _older(5))
    after = _texts(home)
    for t in ("09:30", "10:10", "10:20", "10:30"):
        assert sum(f"at {t}" in text for text in after.values()) == 1, t
    assert _ingest(tmp_path, less, home, _older(5))["written"] == 0
    assert _texts(home) == after


def test_a_session_left_out_retires_nothing_at_its_own_time(tmp_path):
    home = tmp_path / "home"
    _ingest(tmp_path, _day("10:20", "10:30"), home, _NEW)
    _ingest(tmp_path, _day("09:30", "10:10", "10:20"), home, _older(5))
    before = _texts(home)
    r = _ingest(tmp_path, _day("09:30", "09:50", "10:10", "10:20"), home, _older(4))
    assert (r["written"], r["retired"]) == (0, 0)
    assert _texts(home) == before
    assert any("at 10:10" in text for text in before.values())


def test_a_session_the_import_retires_does_not_hold_the_next_one_back(tmp_path):
    home = tmp_path / "home"
    _ingest(tmp_path, _day("10:20", "10:30"), home, _NEW)
    _ingest(tmp_path, _day("10:10", "10:15"), home, _older(4))
    r = _ingest(tmp_path, _day("10:00", "10:10", "10:15", "10:20"), home, _older(5))
    assert (r["written"], r["retired"]) == (1, 1)
    for t in ("10:00", "10:10", "10:15", "10:20", "10:30"):
        assert sum(f"at {t}" in text for text in _texts(home).values()) == 1, t


def test_an_older_export_never_replaces_the_answers_of_a_session_that_straddled(tmp_path):
    home = tmp_path / "home"
    _ingest(tmp_path, _day("10:00", "10:10", "10:41"), home, _older(5))
    _ingest(tmp_path, _day("10:41", "10:50"), home, _NEW)
    before = _texts(home)
    old = _day("10:00", "10:10", "10:25", "10:41")
    for e in old:
        e["safeHtmlItem"] = [{"html": "<p>an older answer</p>"}]
    _ingest(tmp_path, old, home, _older(2))
    assert _texts(home) == before


def test_prompt_prefixes_may_be_read_only_once(tmp_path):
    home = tmp_path / "home"
    _ingest(tmp_path, _day("10:20", "10:30"), home, _NEW)
    z = _takeout(tmp_path, _day("10:00", "10:10", "10:20"), name=_OLD)
    r = gemini.ingest(z, dest=home, prompt_prefixes=(p for p in ["Prompted "]))
    assert r["written"] == 1
    assert not any("Prompted" in text for text in _texts(home).values())


def test_complete_is_refused_for_an_export_that_covers_a_span_of_time(tmp_path):
    with pytest.raises(ValueError, match="span of time"):
        importers.chat_import(_takeout(tmp_path), complete=True)
