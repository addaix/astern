"""The nightly refresh's steps, its scheduling through ``whenthen``, and the skill installer.

``whenthen`` and the sync/index steps are replaced: nothing here schedules a real job,
reads a real transcript or touches the real ``~/.claude``.
"""

import json
from types import SimpleNamespace

import pytest

from astern import refresh as r
from astern import skills

# -- refresh() ---------------------------------------------------------------


@pytest.fixture
def steps(monkeypatch, tmp_path):
    """Replace sync and index; ``sync`` stamps like the real one does."""
    from astern import tools

    calls = []

    def sync(**kw):
        calls.append("sync")
        r.stamp("synced_at", store=kw["store"])
        return {"n": 2, "session_ids": ["a", "b"]}

    def index(**kw):
        calls.append("index")
        r.stamp("indexed_at", store=kw["store"])
        return {"built": True}

    monkeypatch.setattr(tools, "sync", sync)
    monkeypatch.setattr(tools, "index", index)
    return calls


def test_refresh_syncs_then_indexes_and_drops_the_session_ids(steps, tmp_path):
    out = r.refresh(store=str(tmp_path))
    assert steps == ["sync", "index"]
    assert out["sync"] == {"n": 2}  # a nightly log does not need every id
    assert out["index"] == {"built": True} and out["status"]["ok"]


def test_refresh_without_the_index_is_stale_and_says_so(steps, tmp_path):
    with pytest.raises(r.Stale) as stale:
        r.refresh(index=False, store=str(tmp_path))
    assert steps == ["sync"] and "indexed_at: never recorded" in str(stale.value)


# -- whenthen -----------------------------------------------------------------


def _completed(returncode=0, stdout="", stderr=""):
    return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)


def test_whenthen_parses_json_and_keeps_other_output_raw(monkeypatch):
    monkeypatch.setattr(r.shutil, "which", lambda name: "/bin/whenthen")
    seen = []
    outputs = iter([_completed(stdout='{"echo": "ok"}'), _completed(stdout="plain text")])
    monkeypatch.setattr(
        r.subprocess, "run", lambda cmd, **kw: seen.append(cmd) or next(outputs)
    )
    assert r._whenthen("list") == {"echo": "ok"}
    assert r._whenthen("list") == {"raw": "plain text"}
    assert seen[0] == ["/bin/whenthen", "list"]


def test_whenthen_falls_back_to_the_module_when_not_on_the_path(monkeypatch):
    monkeypatch.setattr(r.shutil, "which", lambda name: None)
    seen = []
    monkeypatch.setattr(
        r.subprocess, "run", lambda cmd, **kw: seen.append(cmd) or _completed(stdout="[]")
    )
    assert r._whenthen("list") == []
    assert seen[0][1:3] == ["-m", "whenthen"]


def test_whenthen_failure_names_the_command_and_the_reason(monkeypatch):
    monkeypatch.setattr(r.shutil, "which", lambda name: "/bin/whenthen")
    monkeypatch.setattr(
        r.subprocess, "run", lambda cmd, **kw: _completed(1, stderr=" no such job \n")
    )
    with pytest.raises(RuntimeError, match="whenthen add job failed: no such job"):
        r._whenthen("add", "job")


@pytest.fixture
def whenthen_calls(monkeypatch):
    calls = []

    def fake(*args):
        calls.append(args)
        return {"echo": f"echo {args[0]}", "next": "03:00"}

    monkeypatch.setattr(r, "_whenthen", fake)
    return calls


def test_install_schedule_adds_both_jobs_with_the_audit_pair(whenthen_calls):
    out = r.install_schedule(source="a-session", quote="every night")
    assert (
        set(out) == {r.INTENT_KEY, r.IMPROVE_KEY, "dry_run"} and out["dry_run"] is False
    )
    adds = [c for c in whenthen_calls if c[0] == "add"]
    assert [c[1] for c in adds] == [r.INTENT_KEY, r.IMPROVE_KEY]
    assert adds[0][adds[0].index("--times") + 1] == r.DFLT_TIME
    assert adds[1][adds[1].index("--times") + 1] == r.DFLT_IMPROVE_TIME
    for c in adds:
        assert (
            c[c.index("--source") + 1] == "a-session"
            and c[c.index("--quote") + 1] == "every night"
        )
        assert "--dry-run" not in c
    assert [c[0] for c in whenthen_calls].count("intent-add") == 2
    assert out[r.INTENT_KEY] == {"echo": "echo add", "next": "03:00"}  # the echo only


def test_install_schedule_can_skip_improve_and_dry_run(whenthen_calls):
    out = r.install_schedule(improve_at=None, dry_run=True)
    assert set(out) == {r.INTENT_KEY, "dry_run"} and out["dry_run"] is True
    adds = [c for c in whenthen_calls if c[0] == "add"]
    assert len(adds) == 1 and "--dry-run" in adds[0]
    assert "--source" not in adds[0] and "--quote" not in adds[0]


def test_both_shipped_intents_are_json_with_their_key():
    for key in (r.INTENT_KEY, r.IMPROVE_KEY):
        assert json.loads(r._intent_text(key))["key"] == key


# -- the skill installer --------------------------------------------------------


def test_claude_home_prefers_the_argument_then_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "env"))
    assert skills.claude_home(tmp_path / "arg") == tmp_path / "arg"
    assert skills.claude_home() == tmp_path / "env"
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    assert skills.claude_home().name == ".claude"


def test_install_links_then_is_idempotent(tmp_path):
    first = skills.install_skills(target=tmp_path)
    assert first["counts"] == {"install": 1, "ok": 0, "conflict": 0}
    (row,) = first["actions"]
    assert row["method"] in {"symlink", "copy"}
    assert (tmp_path / "skills" / row["name"] / "SKILL.md").is_file()
    again = skills.install_skills(target=tmp_path)
    if row["method"] == "symlink":
        assert again["counts"] == {"install": 0, "ok": 1, "conflict": 0}
    else:  # a copy is not "ours" by link: it reads as something else already there
        assert again["counts"]["install"] == 0


def test_a_dry_run_changes_nothing(tmp_path):
    plan = skills.install_skills(target=tmp_path, dry_run=True)
    assert plan["dry_run"] and plan["counts"]["install"] == 1
    assert not (tmp_path / "skills").exists()


def test_something_else_at_the_destination_is_a_conflict_until_forced(tmp_path):
    (name,) = [a.name for a in skills.bundled()]
    mine = tmp_path / "skills" / name
    mine.mkdir(parents=True)
    (mine / "SKILL.md").write_text("someone else's\n")
    plan = skills.install_skills(target=tmp_path)
    assert plan["counts"]["conflict"] == 1
    assert (mine / "SKILL.md").read_text() == "someone else's\n"  # left as it was
    forced = skills.install_skills(target=tmp_path, force=True)
    assert forced["counts"]["install"] == 1
    assert (mine / "SKILL.md").read_text() != "someone else's\n"


def test_a_copy_is_made_where_symlinks_are_unavailable(tmp_path, monkeypatch):
    def refuse(*a, **kw):
        raise OSError("no symlinks here")

    monkeypatch.setattr(skills.os, "symlink", refuse)
    (row,) = skills.install_skills(target=tmp_path)["actions"]
    dest = tmp_path / "skills" / row["name"]
    assert row["method"] == "copy" and dest.is_dir() and not dest.is_symlink()


def test_a_failed_symlink_falls_back_to_a_copy(tmp_path, monkeypatch):
    def refuse(*a, **kw):
        raise OSError("no symlinks here")

    monkeypatch.setattr(skills.os, "symlink", refuse)
    (row,) = skills.install_skills(target=tmp_path)["actions"]
    assert row["method"] == "copy"


def test_only_selects_by_name_and_refuses_an_unknown_one(tmp_path):
    (name,) = [a.name for a in skills.bundled()]
    assert (
        skills.install_skills(target=tmp_path, only=f" {name} ,", dry_run=True)["counts"][
            "install"
        ]
        == 1
    )
    with pytest.raises(ValueError, match="no bundled .*nope"):
        skills.install_skills(target=tmp_path, only="nope")


def test_a_file_in_the_way_is_replaced_when_forced(tmp_path):
    (name,) = [a.name for a in skills.bundled()]
    (tmp_path / "skills").mkdir()
    (tmp_path / "skills" / name).write_text("a file, not a directory\n")
    assert skills.install_skills(target=tmp_path)["counts"]["conflict"] == 1
    assert skills.install_skills(target=tmp_path, force=True)["counts"]["install"] == 1
    assert (tmp_path / "skills" / name).is_dir()


def test_symlink_probe_reports_a_platform_that_refuses(monkeypatch, tmp_path):
    def refuse(*a, **kw):
        raise NotImplementedError

    monkeypatch.setattr(skills.os, "symlink", refuse)
    (row,) = skills.install_skills(target=tmp_path)["actions"]
    assert (row["action"], row["method"]) == ("install", "copy")


def test_points_here_is_false_for_a_plain_directory(tmp_path):
    (name,) = [a.name for a in skills.bundled()]
    (tmp_path / "skills" / name).mkdir(parents=True)
    assert skills.install_skills(target=tmp_path)["counts"]["ok"] == 0
