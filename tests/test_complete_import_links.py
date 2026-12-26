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
@pytest.mark.parametrize("date", ["20261101", "2026-11", "20261001-20261101"])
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
        "chats-2026-1101.json",
        "chats-18991101.json",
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


@pytest.mark.parametrize("target", ["gone/manifest.json", "home/.manifest.json"])
def test_a_manifest_whose_link_leads_nowhere_is_written_anew(tmp_path, home, target):
    manifest = home / ".manifest.json"
    manifest.unlink()
    _link(manifest, tmp_path / target)  # a folder that is not there, or itself
    claude_ai.ingest(conversations=[{"uuid": "c1"}], dest=home)
    assert claude_ai.read_manifest(home).keys() == {"c1"}


def test_a_manifest_linked_to_where_nothing_can_be_written_becomes_a_file(
    tmp_path, home, monkeypatch
):
    kept = tmp_path / "kept" / "manifest.json"
    kept.parent.mkdir()
    manifest = home / ".manifest.json"
    manifest.replace(kept)
    _link(manifest, kept)
    write = Path.write_text

    def refused(self, *args, **kwargs):
        if self.parent == kept.parent:
            raise PermissionError(13, "Permission denied")
        return write(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", refused)
    claude_ai.ingest(conversations=[{"uuid": "c1"}], dest=home)
    assert not manifest.is_symlink()
    assert claude_ai.read_manifest(home).keys() == {"old", "c1"}


@both
def test_a_file_that_cannot_be_examined_stops_nothing(tmp_path, home, importer):
    """A stray link with a target too long for the system, beside the file and its target."""
    store = _put(tmp_path / "store", {"conversations.json": _one(importer)})
    folder = _put(tmp_path / "in", {"chat.html": ""})
    _link(folder / "conversations.json", store / "conversations.json")
    for place in (store, folder):
        _link(place / "lock", "x" * 300)
    assert importer.ingest(folder, dest=home, complete=True)["retired"] == 1


@both
def test_a_folder_on_the_way_that_cannot_be_listed_is_refused(
    tmp_path, home, importer, monkeypatch
):
    store = _put(tmp_path / "store", {"conversations.json": _one(importer)})
    folder = _put(tmp_path / "in", {"chat.html": ""})
    _link(folder / "conversations.json", store / "conversations.json")
    listdir = os.listdir

    def closed(path="."):
        if Path(path) == store:
            raise PermissionError(13, "Permission denied", str(path))
        return listdir(path)

    monkeypatch.setattr(os, "listdir", closed)
    assert "cannot be listed" in _refused(importer, folder, home)


@both
@pytest.mark.parametrize("alias", ["conversations-latest.json", "conversations (1).json"])
def test_another_link_to_a_file_that_is_read_is_no_unread_part(
    tmp_path, home, importer, alias
):
    store = _put(tmp_path / "store", {"conversations.json": _one(importer)})
    _link(store / alias, "conversations.json")
    folder = _put(tmp_path / "in", {"chat.html": ""})
    _link(folder / "conversations.json", store / "conversations.json")
    for given in (folder, store / "conversations.json"):
        importer.ingest(given, dest=home, complete=True)
    assert "old" not in claude_ai.read_manifest(home)


@both
def test_a_link_to_the_whole_beside_it_and_a_numbered_name_in_between(
    tmp_path, home, importer
):
    """Neither the link's own name nor a run's number says that there are more parts."""
    _put(tmp_path, {"store/x": _one(importer)})
    middle = _link(tmp_path / "b" / "run-3.json", tmp_path / "store" / "x")
    whole = _link(tmp_path / "b" / "conversations.json", middle)
    given = _link(tmp_path / "b" / "latest.json", whole)
    assert importer.ingest(given, dest=home, complete=True)["retired"] == 1


@both
@pytest.mark.parametrize(
    "name",
    [
        "conversations-2026-11-01.json",
        "conversations-2026-11-01-093000.json",
        "conversations-1793491200.json",
        "conversations-000.json",
        "run-3.json",
    ],
)
def test_a_folder_may_link_to_what_is_no_later_part(tmp_path, home, importer, name):
    store = _put(tmp_path / "store", {name: _one(importer)})
    folder = _put(tmp_path / "in", {"chat.html": ""})
    _link(folder / "conversations.json", store / name)
    assert importer.ingest(folder, dest=home, complete=True)["retired"] == 1


@both
def test_a_dated_name_in_between_is_no_part(tmp_path, home, importer):
    store = _put(tmp_path / "store", {"x": _one(importer)})
    dated = _link(tmp_path / "b" / "conversations-2026-11-01.json", store / "x")
    given = _link(tmp_path / "a" / "latest.json", dated)
    assert importer.ingest(given, dest=home, complete=True)["retired"] == 1


@both
def test_an_unread_part_is_seen_where_files_have_no_number(
    tmp_path, home, importer, monkeypatch
):
    """Some drives give every file the number 0: that does not make them one file."""
    parts = {"conversations.json": _one(importer), "conversations-001.json": "[]"}
    folder = _put(tmp_path / "in", parts)
    stat = Path.stat

    def without_number(self, **kwargs):
        fields = list(stat(self, **kwargs))
        fields[1] = 0
        return os.stat_result(fields)

    monkeypatch.setattr(Path, "stat", without_number)
    refused = _refused(importer, folder / "conversations.json", home)
    assert "conversations-001.json" in refused


def test_parts_named_otherwise_than_their_links_are_whole(tmp_path, home):
    names = ("conversations-000.json", "conversations-001.json")
    texts = [json.dumps([_gpt("g1")]), json.dumps([_gpt("g2")])]
    store = _put(tmp_path / "store", dict(zip(names, texts, strict=True)))
    folder = _put(tmp_path / "in", {"chat.html": ""})
    _link(folder / "conversations.json", store / names[0])
    _link(folder / "conversations-001.json", store / names[1])
    result = chatgpt.ingest(folder, dest=home, complete=True)
    assert (result["written"], result["retired"]) == (2, 1)


def test_a_first_part_that_links_to_a_later_one_is_refused(tmp_path, home):
    text = json.dumps([_gpt("g1")])
    store = _put(tmp_path / "store", {"conversations-003.json": text})
    folder = _put(tmp_path / "in", {"chat.html": ""})
    _link(folder / "conversations-000.json", store / "conversations-003.json")
    assert "one part" in _refused(chatgpt, folder, home)
