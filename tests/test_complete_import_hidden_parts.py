"""``complete=True`` stops before anything is retired when a part of the export was not read
as a list of chats: beside a loose file, inside another archive, unfinished, or unlistable."""

import io
import json
import os
import zipfile
from pathlib import Path

import pytest

from astern import chatgpt, claude_ai

NEW = "2026-11-01T00:00:00Z"


def _claude(uuid, updated=NEW):
    return {"uuid": uuid, "updated_at": updated, "chat_messages": []}


def _gpt(uuid, when=1793491200.0):
    return {"id": uuid, "title": uuid, "update_time": when, "mapping": {}}


def _zip(files):
    """The bytes of a ZIP holding ``{name: text or bytes}``."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return buffer.getvalue()


def _put(root, files):
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
    return root


@pytest.fixture
def home(tmp_path):
    """A home holding ``old``, a chat last changed before anything the tests import."""
    old = _claude("old", "2026-10-01T00:00:00Z")
    claude_ai.ingest(conversations=[old], dest=tmp_path / "home")
    return tmp_path / "home"


def _refused(importer, export, home):
    """The refusal, once it is sure that the home still holds its chat."""
    with pytest.raises(ValueError) as refusal:
        importer.ingest(export, dest=home, complete=True)
    assert claude_ai.read_manifest(home).keys() >= {"old"}
    assert not (home / "retired").exists()
    # without `complete` the same export is imported, and nothing leaves the home
    assert importer.ingest(export, dest=home)["retired"] == 0
    return str(refusal.value)


LIST = json.dumps([_claude("c1")])
PARTS = {"conversations-000.json": json.dumps([_gpt("g1")]), "chat.html": ""}


@pytest.mark.parametrize(
    "given, beside",
    [
        ("conversations.json", "conversations (1).json"),
        ("conversations-001.json", "conversations-000.json"),
        ("conversations.json", "conversations-001.json.crdownload"),
        ("conversations.json", ".conversations-001.json.icloud"),
        ("conversations.json", "conversations.json.1"),
    ],
)
def test_claude_refuses_a_loose_file_beside_another(tmp_path, home, given, beside):
    folder = _put(tmp_path / "in", {given: LIST, beside: LIST})
    assert beside in _refused(claude_ai, folder / given, home)


@pytest.mark.parametrize("name", ["conversations-001.json", "conversations-001 (1).json"])
def test_claude_refuses_one_numbered_file_alone(tmp_path, home, name):
    folder = _put(tmp_path / "in", {name: LIST})
    assert "one part" in _refused(claude_ai, folder / name, home)


def _one(importer):
    return LIST if importer is claude_ai else json.dumps([_gpt("g1")])


both = pytest.mark.parametrize("importer", [claude_ai, chatgpt])


@both
def test_a_link_to_a_loose_file_is_judged_where_the_file_is(tmp_path, home, importer):
    names = ("conversations.json", "conversations-1.json")
    folder = _put(tmp_path / "in", dict.fromkeys(names, _one(importer)))
    link = tmp_path / "latest.json"
    try:
        link.symlink_to(folder / "conversations.json")
    except OSError:
        pytest.skip("no symbolic links here")
    assert "conversations-1.json" in _refused(importer, link, home)


@both
@pytest.mark.parametrize("given", ["conversations.json", "conversations-001.json"])
def test_a_link_is_judged_where_it_is_too(tmp_path, home, importer, given):
    """A folder of links into a store of files named otherwise, as git-annex keeps them."""
    folder = _put(tmp_path / "in", {".store/aa": _one(importer), ".store/bb": "[]"})
    try:
        (folder / "conversations.json").symlink_to(folder / ".store" / "aa")
        (folder / "conversations-001.json").symlink_to(folder / ".store" / "bb")
    except OSError:
        pytest.skip("no symbolic links here")
    assert "conversations" in _refused(importer, folder / given, home)
    (folder / "conversations.json").unlink()
    if given != "conversations.json":
        assert "one part" in _refused(importer, folder / given, home)


@both
def test_a_date_in_the_name_of_a_loose_file_is_no_part_number(tmp_path, home, importer):
    name = "chats-2026-11-01.json"
    folder = _put(tmp_path / "in", {name: _one(importer)})
    assert importer.ingest(folder / name, dest=home, complete=True)["retired"] == 1


@both
def test_a_mistyped_path_is_said_to_be_missing(tmp_path, home, importer):
    folder = _put(tmp_path / "in", {"conversations.json": _one(importer)})
    with pytest.raises(FileNotFoundError, match="conversation.json"):
        importer.ingest(folder / "conversation.json", dest=home, complete=True)


def _cut_after(*convs):
    yield from convs
    raise ValueError("the next part is cut")


def test_a_failed_import_on_a_full_disk_keeps_the_manifest(home, monkeypatch):
    before = claude_ai.read_manifest(home)
    write = Path.write_text

    def full(self, text, *args, **kwargs):
        if "manifest" in self.name:
            write(self, text[:5])
            raise OSError(28, "No space left on device")
        return write(self, text, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", full)
    with pytest.raises(ValueError, match="cut"):
        claude_ai.ingest(conversations=_cut_after(_claude("c1")), dest=home)
    assert claude_ai.read_manifest(home) == before != {}
    assert [p.name for p in home.glob(".manifest*")] == [".manifest.json"]
    with pytest.raises(OSError, match="No space"):  # an import that worked says so
        claude_ai.ingest(conversations=[_claude("c1")], dest=home)
    assert claude_ai.read_manifest(home) == before


def test_a_failed_first_import_does_not_pass_for_an_imported_home(tmp_path):
    """`sync` drops the stored chats that an imported home lacks: a partial one lacks many."""
    with pytest.raises(ValueError, match="cut"):
        claude_ai.ingest(conversations=_cut_after(_claude("c1")), dest=tmp_path / "new")
    assert not claude_ai.is_imported_home(tmp_path / "new")


@both
@pytest.mark.parametrize("name", ["conversations.json.txt", "conversations", "chats.1"])
def test_a_loose_file_of_any_name_is_judged(tmp_path, home, importer, name):
    beside = {"conversations-001.json": "[]"}
    folder = _put(tmp_path / "in", {name: _one(importer), **beside})
    assert "conversations-001.json" in _refused(importer, folder / name, home)


@both
def test_an_unfinished_download_kept_as_a_folder_is_seen(tmp_path, home, importer):
    inner = "conversations-1.json.download/conversations-1.json"
    folder = _put(tmp_path / "in", {"conversations.json": _one(importer), inner: "["})
    message = _refused(importer, folder / "conversations.json", home)
    assert "conversations-1.json.download" in message


@pytest.mark.parametrize("answer", ["{}", '{"error": "try again"}'])
def test_claude_refuses_an_object_that_names_no_conversations(tmp_path, home, answer):
    folder = _put(tmp_path / "in", {"conversations.json": answer})
    assert "no list" in _refused(claude_ai, folder, home)


def test_what_a_refused_import_wrote_can_be_retired_later(tmp_path, home):
    """The chats of the parts before the bad one are written: a later import knows them."""
    bad = _put(tmp_path / "bad", {**PARTS, "conversations-001.json": "null"})
    with pytest.raises(ValueError):
        chatgpt.ingest(bad, dest=home, complete=True)
    assert set(claude_ai.read_manifest(home)) == {"old", "g1"}
    late = json.dumps([_gpt("g2", 1793577600.0)])  # g1 was deleted from the account
    good = _put(tmp_path / "good", {**PARTS, "conversations-000.json": late})
    assert chatgpt.ingest(good, dest=home, complete=True)["retired"] == 2
    assert [p.stem for p in (home / "projects" / "chatgpt").iterdir()] == ["g2"]


def test_files_that_only_look_like_a_part_are_no_part(tmp_path, home):
    others = {
        "conversations.json.bak": "", "conversations.json~": "", "._photos.zip": "\0",
        "conversations.json.sha256": "", "conversations_notes.json.md": "",
        "conversations.json.old": "", "conversations.json.bak1": "",
        "conversations.json.sha256sum": "", ".conversations.json.swp": "",
        "conversations.json:Zone.Identifier": "",
        "album.zip": _zip({"a.png": "", "__MACOSX/._more.zip": "\0"}),
    }  # fmt: skip
    export = _put(tmp_path / "in", {"conversations.json": LIST, **others})
    assert claude_ai.ingest(export, dest=home, complete=True)["retired"] == 1


def test_claude_retires_from_a_loose_file_among_other_files(tmp_path, home):
    others = {"users.json": "[]", "data-1.zip": _zip({"conversations.json": LIST})}
    others |= {"film.mkv.part": "", "conversations.jsonl": "", "conversations.txt": ""}
    folder = _put(tmp_path / "in", {"conversations.json": LIST, **others})
    done = claude_ai.ingest(folder / "conversations.json", dest=home, complete=True)
    assert (done["written"], done["retired"]) == (1, 1)


@pytest.mark.parametrize(
    "part", ["null", "{}", '{"error": "try again"}', '"text"', '{"conversations": null}']
)
@pytest.mark.parametrize("folder", [True, False], ids=["folder", "zip"])
def test_chatgpt_refuses_a_part_that_is_no_list(tmp_path, home, part, folder):
    files = {**PARTS, "conversations-001.json": part}
    if folder:
        export = _put(tmp_path / "in", files)
    else:
        export = _put(tmp_path, {"in.zip": _zip(files)}) / "in.zip"
    assert "conversations-001.json" in _refused(chatgpt, export, home)


@pytest.mark.parametrize("part", ["[]", '{"conversations": []}'])
def test_chatgpt_retires_when_a_part_is_an_empty_list(tmp_path, home, part):
    export = _put(tmp_path / "in", {**PARTS, "conversations-001.json": part})
    assert chatgpt.ingest(export, dest=home, complete=True)["retired"] == 1


MORE = _zip({"conversations-001.json": "[]"})


def _named(case):
    return case if isinstance(case, str) and case.isprintable() else ""


@pytest.mark.parametrize(
    "name, content",
    [
        ("more.zip", MORE),
        ("sub/MORE.ZIP", MORE),
        ("outer.zip", _zip({"a/more.ZIP": MORE})),
        ("broken.zip", b"PK\x03\x04 cut short"),
        ("conversations-001.json.crdownload", "["),
        ("conversations-001.json.part2", "["),
        ("Unconfirmed 1234.crdownload", "["),
        ("more.zip.part", "PK"),
        (".conversations-001.json.AbC123", "["),
    ],
    ids=_named,
)
def test_chatgpt_refuses_a_part_in_a_place_it_does_not_read(
    tmp_path, home, name, content
):
    export = _put(tmp_path / "in", {**PARTS, name: content})
    assert name.rsplit("/", 1)[-1] in _refused(chatgpt, export, home)


@pytest.mark.parametrize("importer", [claude_ai, chatgpt])
@pytest.mark.parametrize(
    "name, content",
    [("more.zip", MORE), ("conversations.json.part2", "[")],
    ids=_named,
)
def test_a_zip_with_a_part_it_does_not_read_is_refused(
    tmp_path, home, importer, name, content
):
    one = LIST if importer is claude_ai else json.dumps([_gpt("g1")])
    export = tmp_path / "in.zip"
    export.write_bytes(_zip({"conversations.json": one, name: content}))
    assert name in _refused(importer, export, home)


def test_an_archive_with_no_conversations_is_no_part(tmp_path, home):
    export = _put(tmp_path / "in", {**PARTS, "photos.zip": _zip({"a.png": "x"})})
    assert chatgpt.ingest(export, dest=home, complete=True)["retired"] == 1


@pytest.mark.parametrize("importer", [claude_ai, chatgpt])
def test_a_subfolder_that_cannot_be_listed_is_refused(
    tmp_path, home, importer, monkeypatch
):
    one = LIST if importer is claude_ai else json.dumps([_gpt("g1")])
    export = _put(tmp_path / "in", {"conversations.json": one, "locked/x.txt": ""})
    scandir = os.scandir

    def guarded(path="."):
        if os.path.basename(os.fspath(path)) == "locked":
            raise PermissionError(13, "Permission denied", os.fspath(path))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", guarded)
    assert "locked" in _refused(importer, export, home)


def _counted(scandir, walked):
    def counted(path="."):
        walked.append(path)
        return scandir(path)

    return counted


def test_a_linked_subfolder_is_looked_into(tmp_path, home, monkeypatch):
    export = _put(tmp_path / "in", PARTS)
    more = _put(tmp_path / "elsewhere", {"conversations-001.json": "[]"})
    walked = []
    monkeypatch.setattr(os, "scandir", _counted(os.scandir, walked))
    try:
        (export / "more").symlink_to(more, target_is_directory=True)
        (export / "loop").symlink_to(export, target_is_directory=True)
    except OSError:
        pytest.skip("no symbolic links here")
    message = _refused(chatgpt, export, home)
    assert "more/conversations-001.json" in message
    assert (
        message.count("conversations-001.json") == 1
    )  # a link to itself is not followed
    assert len(walked) < 10


def test_archives_too_deep_to_look_into_count_as_unread(tmp_path, home):
    deep = _zip({"a.png": "x"})
    for _ in range(claude_ai._MAX_ZIP_DEPTH):
        deep = _zip({"in.zip": deep})
    export = _put(tmp_path / "in", {**PARTS, "deep.zip": deep})
    assert "deep.zip/in.zip" in _refused(chatgpt, export, home)
