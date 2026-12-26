"""``complete=True`` judges a linked file at each place the link leads through; the dates a
file's name may hold; and a manifest that is itself a link."""

import json
import os
from pathlib import Path

import pytest
from test_complete_import_hidden_parts import PARTS, _gpt, _one, _put, _refused, both
from test_complete_import_hidden_parts import home as home  # noqa: PLC0414

from astern import chatgpt, claude_ai


def _link(link, target):
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("no symbolic links here")
    return link


@both
@pytest.mark.parametrize("relative", [True, False])
def test_a_link_in_between_is_judged(tmp_path, home, importer, relative):
    _put(tmp_path, {"store/x": _one(importer), "b/conversations-001.json": "[]"})
    middle = _link(tmp_path / "b" / "conversations.json", tmp_path / "store" / "x")
    target = Path("..", "b", middle.name) if relative else middle
    given = _link(tmp_path / "a" / "chats.json", target)
    assert "conversations-001.json" in _refused(importer, given, home)


@both
def test_a_numbered_link_in_between_is_one_part(tmp_path, home, importer):
    _put(tmp_path, {"store/x": _one(importer)})
    middle = _link(tmp_path / "b" / "conversations-001.json", tmp_path / "store" / "x")
    given = _link(tmp_path / "a" / "chats.json", middle)
    assert "conversations-001.json is one part" in _refused(importer, given, home)


@both
def test_links_with_nothing_unread_on_the_way_retire(tmp_path, home, importer):
    _put(tmp_path, {"store/x": _one(importer), "store/notes.txt": ""})
    middle = _link(tmp_path / "b" / "conversations.json", tmp_path / "store" / "x")
    given = _link(tmp_path / "a" / "chats.json", middle)
    assert importer.ingest(given, dest=home, complete=True)["retired"] == 1


@both
def test_a_link_in_a_folder_is_judged_where_the_file_is(tmp_path, home, importer):
    names = ("conversations.json", "conversations-001.json")
    store = _put(tmp_path / "store", dict.fromkeys(names, _one(importer)))
    folder = _put(tmp_path / "in", {"chat.html": ""})
    _link(folder / "conversations.json", store / "conversations.json")
    assert "conversations-001.json" in _refused(importer, folder, home)


@both
def test_a_link_in_a_folder_to_one_part_is_refused(tmp_path, home, importer):
    store = _put(tmp_path / "store", {"conversations-001.json": _one(importer)})
    folder = _put(tmp_path / "in", {"chat.html": ""})
    _link(folder / "conversations.json", store / "conversations-001.json")
    assert "one part" in _refused(importer, folder, home)


@pytest.mark.parametrize("linked", [1, 2])
def test_a_folder_of_linked_parts_is_whole(tmp_path, home, linked):
    """Each part is read through its link, so none lies unread beside another."""
    parts = {**PARTS, "conversations-001.json": json.dumps([_gpt("g2")])}
    names = sorted(n for n in parts if n.startswith("conversations"))[-linked:]
    store = _put(tmp_path / "store", {n: parts[n] for n in names})
    folder = _put(tmp_path / "in", {n: t for n, t in parts.items() if n not in names})
    for name in names:
        _link(folder / name, store / name)
    result = chatgpt.ingest(folder, dest=home, complete=True)
    assert (result["written"], result["retired"]) == (2, 1)


@both
def test_a_link_to_itself_is_an_error_and_ends(tmp_path, home, importer):
    folder = _put(tmp_path / "in", {"chat.html": ""})
    _link(folder / "conversations.json", folder / "conversations.json")
    with pytest.raises((OSError, RuntimeError)):
        importer.ingest(folder, dest=home, complete=True)
    assert "old" in claude_ai.read_manifest(home)


@both
def test_a_path_typed_in_another_case_is_the_same_file(
    tmp_path, home, importer, monkeypatch
):
    """Windows and macOS open ``conversations.json`` when the folder lists another case."""
    folder = _put(tmp_path / "in", {"conversations.json": _one(importer)})
    listed = claude_ai._names_beside
    monkeypatch.setattr(
        claude_ai, "_names_beside", lambda file: [n.title() for n in listed(file)]
    )
    given = folder / "conversations.json"
    assert importer.ingest(given, dest=home, complete=True)["retired"] == 1


@both
@pytest.mark.parametrize("date", ["20261101", "2026-11", "2026-10-01-2026-11-01"])
def test_a_date_in_a_name_is_no_part_number(tmp_path, home, importer, date):
    folder = _put(tmp_path / "in", {f"chats-{date}.json": _one(importer)})
    given = folder / f"chats-{date}.json"
    assert importer.ingest(given, dest=home, complete=True)["retired"] == 1


@both
@pytest.mark.parametrize(
    "name",
    [
        "conversations-2026-11-01.json",
        "conversations-20261101.json",
        "chats-2026-11-2.json",
        "chats-20261101-2.json",
        "chats-20261301.json",
        "chats-2026-111.json",
        "chats-12026-11.json",
    ],
)
def test_a_number_that_is_no_date_is_a_part_number(tmp_path, home, importer, name):
    folder = _put(tmp_path / "in", {name: _one(importer)})
    assert "one part" in _refused(importer, folder / name, home)


def test_a_linked_manifest_stays_a_link(tmp_path, home):
    kept = tmp_path / "kept" / "manifest.json"
    kept.parent.mkdir()
    manifest = home / ".manifest.json"
    manifest.replace(kept)
    _link(manifest, kept)
    kept.chmod(0o600)
    claude_ai.ingest(conversations=[{"uuid": "c1"}], dest=home)
    assert manifest.is_symlink()
    assert claude_ai.read_manifest(home).keys() == {"old", "c1"}
    if os.name == "posix":
        assert kept.stat().st_mode & 0o777 == 0o600
    assert os.listdir(kept.parent) == ["manifest.json"]


def test_a_manifest_whose_link_leads_nowhere_is_written_anew(tmp_path, home):
    manifest = home / ".manifest.json"
    manifest.unlink()
    _link(manifest, tmp_path / "gone" / "manifest.json")
    claude_ai.ingest(conversations=[{"uuid": "c1"}], dest=home)
    assert claude_ai.read_manifest(home).keys() == {"c1"}
