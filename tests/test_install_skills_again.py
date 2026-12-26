"""``install-skills`` run again where links do not work, over a changed skill or a dead link."""

import pytest

from astern import skills


@pytest.fixture
def no_links(monkeypatch):
    def refuse(*a, **kw):
        raise OSError("no symlinks here")

    monkeypatch.setattr(skills.os, "symlink", refuse)


def _install(host, **kw):
    (row,) = skills.install_skills(target=host, **kw)["actions"]
    return row


def test_a_copy_made_here_is_ours_on_the_next_run(tmp_path, no_links):
    assert _install(tmp_path)["method"] == "copy"
    assert _install(tmp_path)["action"] == "ok"


def test_a_copy_somebody_edited_is_a_conflict(tmp_path, no_links):
    row = _install(tmp_path)
    mine = tmp_path / "skills" / row["name"] / "SKILL.md"
    mine.write_text("my own words\n")
    assert _install(tmp_path)["action"] == "conflict"
    assert mine.read_text() == "my own words\n"


def test_a_copy_nobody_edited_follows_the_package(tmp_path, no_links, monkeypatch):
    source = tmp_path / "package" / "data" / "skills" / "astern-recall" / "SKILL.md"
    source.parent.mkdir(parents=True)
    (tmp_path / "package" / "__init__.py").touch()
    source.write_text("---\nname: astern-recall\ndescription: d\n---\nold\n")
    monkeypatch.setattr(skills, "_DATA_DIR", tmp_path / "package" / "data")
    host = tmp_path / "host"
    assert _install(host)["method"] == "copy"
    source.write_text(source.read_text().replace("old", "new"))
    assert _install(host)["action"] == "install"
    placed = host / "skills" / "astern-recall" / "SKILL.md"
    assert placed.read_text() == source.read_text()


@pytest.mark.filterwarnings("ignore:.*not installed at")
def test_a_skill_that_cannot_be_placed_is_an_error(tmp_path):
    (tmp_path / "skills").write_text("a file where the folder should be\n")
    with pytest.raises(OSError, match="astern-recall not installed: ."):
        skills.install_skills(target=tmp_path)
    assert (tmp_path / "skills").read_text() == "a file where the folder should be\n"


@pytest.mark.filterwarnings("ignore:.*not installed at")
@pytest.mark.parametrize("dry_run", [True, False])
def test_an_error_row_raises_in_a_dry_run_too(tmp_path, monkeypatch, dry_run):
    import skill

    row = dict.fromkeys(skills._ROW_KEYS, "") | {"name": "x", "reason": "no access"}
    rows = [{**row, "action": "error"}, {**row, "action": "ok"}]
    monkeypatch.setattr(skill, "install_bundled", lambda *a, **kw: rows)
    with pytest.raises(OSError, match="^x not installed: no access$"):
        skills.install_skills(target=tmp_path, dry_run=dry_run)


def test_a_link_whose_target_is_gone_is_replaced(tmp_path):
    (name,) = [a.name for a in skills.bundled()]
    dead = tmp_path / "skills" / name
    dead.parent.mkdir()
    try:
        dead.symlink_to(tmp_path / "gone", target_is_directory=True)
    except OSError:
        pytest.skip("no symbolic links here")
    assert _install(tmp_path)["action"] == "install"
    assert (dead / "SKILL.md").is_file()


def test_the_rows_keep_their_keys(tmp_path):
    keys = ["kind", "name", "destination", "action", "method", "reason"]
    assert list(_install(tmp_path, dry_run=True)) == keys
