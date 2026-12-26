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
