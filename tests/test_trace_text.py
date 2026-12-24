"""Tracing a text (not a line number) back: commits, sessions, editor, instructions."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime, timezone

import pytest
from fixtures import write_home

from astern import editor_history, instructions, tools

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")

TEXT = "the quick brown fox jumps\nover the very lazy dog"
SUBJECT = "Add the practice sentences to the notebook"


class Repo:
    """A throwaway repository whose commits carry the dates a test gives them."""

    def __init__(self, path, home):
        self.path = path
        path.mkdir(parents=True)
        self.env = {
            **os.environ,
            **{f"GIT_{w}_NAME": "T" for w in ("AUTHOR", "COMMITTER")},
            **{f"GIT_{w}_EMAIL": "t@example.invalid" for w in ("AUTHOR", "COMMITTER")},
            "GIT_CONFIG_GLOBAL": str(home / "none"),
            "GIT_CONFIG_SYSTEM": str(home / "none"),
        }
        self.git("init", "-q", "-b", "main")

    def git(self, *args, **env):
        done = subprocess.run(
            ["git", *args],
            cwd=self.path,
            env={**self.env, **env},
            check=True,
            capture_output=True,
            text=True,
        )
        return done.stdout.strip()

    def commit(self, message, when, **files):
        for name, body in files.items():
            target = self.path / name.replace("__", "/").replace("_dot_", ".")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", message, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
        return self.git("rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path / "repo", tmp_path)


@pytest.fixture
def needle(tmp_path):
    path = tmp_path / "needle.txt"
    path.write_text(TEXT, encoding="utf-8")
    return str(path)


def _why(repo, store, needle, **kwargs):
    kwargs = {"editor": False, "entire": False, **kwargs}
    return tools.why(str(repo.path), text_file=needle, store=store, **kwargs)


def test_a_removed_and_renamed_text_is_traced_to_both_commits(repo, store, needle):
    repo.commit("start", "2026-09-01T09:00:00Z", a_dot_txt="hello\n")
    first = repo.commit(SUBJECT, "2026-09-01T10:00:00Z", b_dot_txt=TEXT + "\n")
    repo.git("mv", "b.txt", "c.txt")
    repo.commit("rename", "2026-09-01T11:00:00Z")
    last = repo.commit("redact", "2026-09-01T12:00:00Z", c_dot_txt="gone\n")

    commits = _why(repo, store, needle)["commits"]

    assert commits["introduced"]["sha"] == first
    assert commits["removed"]["sha"] == last
    assert [(t["sha"], t["added"], t["removed"]) for t in commits["touched"]] == [
        (first, 2, 0),
        (last, 0, 2),
    ]


def test_text_inside_a_notebook_is_found_in_its_escaped_form(repo, store, tmp_path):
    line = 'print("hello to the reader")'
    cell = json.dumps({"cells": [{"source": [line]}]})
    sha = repo.commit("nb", "2026-09-01T09:00:00Z", n_dot_ipynb=cell)
    path = tmp_path / "line.txt"
    path.write_text(line, encoding="utf-8")
    assert _why(repo, store, str(path))["commits"]["introduced"]["sha"] == sha


def test_a_text_never_committed_is_said_to_be_so(repo, store, needle):
    repo.commit("start", "2026-09-01T09:00:00Z", a_dot_txt="hello\n")
    out = _why(repo, store, needle)
    assert out["commits"]["introduced"] is None
    assert any("no commit" in n for n in out["notes"])


def test_a_text_too_short_to_search_for_is_refused(repo, store, tmp_path):
    repo.commit("start", "2026-09-01T09:00:00Z", a_dot_txt="hello\n")
    (tmp_path / "s.txt").write_text("a\nb", encoding="utf-8")
    with pytest.raises(ValueError, match="long enough"):
        _why(repo, store, str(tmp_path / "s.txt"))


def _committing_session(tmp_path, store, subject):
    """A session in another folder that ran ``git commit``; returns when it did."""
    spec = {
        "sid": "s-commit",
        "cwd": "/tmp/elsewhere",
        "turns": [
            {
                "prompt": "land it",
                "tool_uses": [
                    {"name": "Bash", "input": {"command": f"git commit -m '{subject}'"}}
                ],
                "final_text": "landed",
            }
        ],
    }
    home = write_home(tmp_path / "h", sessions=[spec])
    tools.sync(str(home.home), store=store)
    return store.sessions["s-commit"]["started_at"]


def test_without_a_trailer_the_subject_finds_the_session(repo, store, needle, tmp_path):
    when = _committing_session(tmp_path, store, SUBJECT)
    repo.commit(f"{SUBJECT} (#12)", when, b_dot_txt=TEXT)
    out = _why(repo, store, needle)
    assert [h["session_id"] for h in out["committed_by"]] == ["s-commit"]


def test_a_short_subject_finds_no_session(repo, store, needle, tmp_path):
    when = _committing_session(tmp_path, store, "fix it")
    repo.commit("fix it", when, b_dot_txt=TEXT)
    assert _why(repo, store, needle)["committed_by"] == []


def test_a_commit_older_than_the_store_is_not_evidence(repo, store, needle, tmp_path):
    _committing_session(tmp_path, store, SUBJECT)
    repo.commit(SUBJECT, "2020-01-01T00:00:00Z", b_dot_txt=TEXT)
    assert any("not evidence" in n for n in _why(repo, store, needle)["notes"])


def test_a_commit_newer_than_the_store_asks_for_a_sync(repo, store, needle, tmp_path):
    _committing_session(tmp_path, store, SUBJECT)
    repo.commit(SUBJECT, "2030-01-01T00:00:00Z", b_dot_txt=TEXT)
    assert any("ask again" in n for n in _why(repo, store, needle)["notes"])


def test_redacted_repeats_neither_text_nor_prompt(repo, store, needle, tmp_path):
    when = _committing_session(tmp_path, store, SUBJECT)
    repo.commit(SUBJECT, when, b_dot_txt=TEXT)
    out = _why(repo, store, needle, redacted=True)
    said = json.dumps({**out, "commits": None})
    assert out["committed_by"] and "fox" not in said and "land it" not in said


def _history(tmp_path, resource, *saves):
    folder = tmp_path / "History" / "abc"
    folder.mkdir(parents=True)
    entries = []
    for i, (seconds, source, body) in enumerate(saves):
        (folder / f"{i}.txt").write_text(body, encoding="utf-8")
        entry = {"id": f"{i}.txt", "timestamp": seconds * 1000}
        entries.append(entry | ({"source": source} if source else {}))
    index = {"version": 1, "resource": resource, "entries": entries}
    (folder / "entries.json").write_text(json.dumps(index), encoding="utf-8")
    return [folder.parent]


def test_editor_history_separates_typing_from_ai_edits(tmp_path):
    one, two = TEXT.splitlines()
    dirs = _history(
        tmp_path,
        "file:///x/my%20notes/b.txt",
        (100, None, "nothing"),
        (200, None, one),
        (300, "Chat Edit: 'secret prompt'", TEXT),
    )
    [row] = editor_history.first_seen([one, two], filename="b.txt", history_dirs=dirs)
    assert row["path"] == "/x/my notes/b.txt"
    assert (row["needles_found"], row["in_oldest"]) == (2, False)
    assert row["grew_by"] == {"save": 1, "Chat Edit": 1}
    assert row["first"] < row["fullest"]
    assert editor_history.first_seen([one], filename="z.txt", history_dirs=dirs) == []


def _touch(path, day, body="x"):
    path.write_text(body, encoding="utf-8")
    stamp = datetime(2026, 9, day, tzinfo=timezone.utc).timestamp()
    os.utime(path, (stamp, stamp))


def test_repo_instructions_are_those_of_the_date(repo):
    repo.commit("start", "2026-09-01T09:00:00Z", a_dot_txt="x")
    repo.commit("rules", "2026-09-05T09:00:00Z", CLAUDE_dot_md="r", _dot_claude__x="y")
    at = instructions.repo_instructions
    assert at(repo.path, "2026-08-01")["commit"] is None
    assert at(repo.path, "2026-09-02")["files"] == []
    assert at(repo.path, "2026-09-05")["files"] == [".claude/x", "CLAUDE.md"]


def test_home_instructions_follow_links_and_fall_back_to_backups(repo, tmp_path):
    repo.commit("old", "2026-09-01T09:00:00Z", old__SKILL_dot_md="1")
    repo.commit("new", "2026-09-20T09:00:00Z", new__SKILL_dot_md="1")
    home = tmp_path / "home"
    (home / "skills").mkdir(parents=True)
    for name in ("old", "new", "missing"):
        (home / "skills" / name).symlink_to(repo.path / name)
    _touch(home / "CLAUDE.md", 25, "now")
    _touch(home / "CLAUDE.md.bak-1", 5, "a")
    _touch(home / "CLAUDE.md.bak-2", 15, "b")
    _touch(home / "settings.json", 2)

    rows = instructions.home_instructions(home, "2026-09-10")
    state = {r["name"]: r for r in rows}

    assert state["old"]["state"] == "versioned"
    assert state["new"]["state"] == "not yet"
    assert state["missing"]["state"] == "broken link"
    assert state["settings.json"]["state"] == "unchanged since"
    claude = state["CLAUDE.md"]
    assert claude["copy_before"]["name"] == "CLAUDE.md.bak-1"
    assert claude["copy_after"]["name"] == "CLAUDE.md.bak-2"
    assert claude["identical"] is False
    # Before the first copy, a later one proves nothing.
    [row] = [
        r
        for r in instructions.home_instructions(home, "2026-09-03")
        if r["name"] == "CLAUDE.md"
    ]
    assert (row["state"], row["copy_before"]) == ("unknown", None)


def test_instructions_verb_takes_a_commit_and_an_unknown_home(repo, tmp_path):
    sha = repo.commit("rules", "2026-09-05T09:00:00Z", AGENTS_dot_md="r")
    home = tmp_path / "home"
    home.mkdir()
    _touch(home / "CLAUDE.md", 25)
    out = tools.instructions(sha, repo=str(repo.path), homes=str(home))
    assert out["when"].startswith("2026-09-05T09:00:00")
    assert out["repo"]["files"] == ["AGENTS.md"]
    assert out["homes"][0]["counts"] == {"file": {"unknown": 1}}
