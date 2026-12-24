"""Tracing a text (not a line number) back: commits, sessions, editor, instructions."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import unicodedata
from datetime import datetime, timezone

import pytest
from fixtures import write_home

from astern import editor_history, instructions, text_history, tools
from astern import provenance as prov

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
    kwargs = {"no_editor": True, "entire": False, **kwargs}
    return tools.why(str(repo.path), text_file=needle, store=store, **kwargs)


def _events(commits):
    return [(t["sha"], t["added"], t["removed"]) for t in commits["touched"]]


def test_a_removed_and_renamed_text_is_traced_to_both_commits(repo, store, needle):
    repo.commit("start", "2026-09-01T09:00:00Z", a_dot_txt="hello\n")
    first = repo.commit(SUBJECT, "2026-09-01T10:00:00Z", b_dot_txt=TEXT + "\n")
    repo.git("mv", "b.txt", "c.txt")
    repo.commit("rename", "2026-09-01T11:00:00Z")
    last = repo.commit("redact", "2026-09-01T12:00:00Z", c_dot_txt="gone\n")

    commits = _why(repo, store, needle)["commits"]

    assert commits["introduced"]["sha"] == first
    assert commits["removed"]["sha"] == last
    assert _events(commits) == [(first, 2, 0), (last, 0, 2)]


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
    return _session_running(tmp_path, store, f"git commit -m '{subject}'")


def _session_running(tmp_path, store, command):
    """A session in another folder that ran one command; returns when it started."""
    spec = {
        "sid": "s-commit",
        "cwd": "/tmp/elsewhere",
        "turns": [
            {
                "prompt": "land it",
                "tool_uses": [{"name": "Bash", "input": {"command": command}}],
                "final_text": "landed",
            }
        ],
    }
    home = write_home(tmp_path / "h", sessions=[spec])
    tools.sync(str(home.home), store=store)
    return store.sessions["s-commit"]["started_at"]


def test_the_text_is_never_an_argument_of_a_process(repo, store, needle, monkeypatch):
    repo.commit(SUBJECT, "2026-09-01T09:00:00Z", b_dot_txt=TEXT)
    calls, real = [], subprocess.Popen.__init__

    def spy(self, args, *rest, **kwargs):
        calls.append(" ".join(map(str, args)))
        real(self, args, *rest, **kwargs)

    monkeypatch.setattr(subprocess.Popen, "__init__", spy)
    assert _why(repo, store, needle)["commits"]["introduced"]
    assert calls and not any("fox" in c or "lazy" in c for c in calls)


def test_a_history_that_cannot_be_read_is_an_error_not_a_no(repo, tmp_path):
    needles, _ = text_history.needles_of(TEXT)
    with pytest.raises(text_history.HistoryError, match="git log failed"):
        text_history.text_history(repo.path, needles)  # no commit yet
    repo.commit(SUBJECT, "2026-09-01T09:00:00Z", b_dot_txt=TEXT)
    with pytest.raises(text_history.HistoryError, match="more than"):
        text_history.text_history(repo.path, needles, seconds=0)


def test_a_very_long_line_is_traced(repo, store, tmp_path):
    line = "x1y2" * 50_000
    sha = repo.commit("long", "2026-09-01T09:00:00Z", b_dot_txt=line)
    (tmp_path / "l.txt").write_text(line, encoding="utf-8")
    out = _why(repo, store, str(tmp_path / "l.txt"))
    assert out["commits"]["introduced"]["sha"] == sha


def _branch_and_merge(repo, on_main, on_side, merged, base="base\n"):
    """``b.txt`` on two branches and what the merge made of it; returns the shas."""
    shas = {"base": repo.commit("base", "2026-09-01T08:00:00Z", b_dot_txt=base)}
    repo.git("checkout", "-qb", "side")
    for n, body in enumerate(on_side):
        shas[f"side{n}"] = repo.commit(
            f"side {n}", f"2026-09-01T09:0{n}:00Z", b_dot_txt=body
        )
    repo.git("checkout", "-q", "main")
    shas["main"] = repo.commit(
        "main", "2026-09-01T10:00:00Z", b_dot_txt=on_main, z_dot_txt="z"
    )
    stamp = "2026-09-01T11:00:00Z"
    dates = {"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
    repo.git("merge", "-q", "--no-commit", "-s", "ours", "side", **dates)
    shas["merge"] = repo.commit("merge", stamp, b_dot_txt=merged)
    return shas


@pytest.mark.parametrize(
    "base, on_main, on_side, merged, expected, left",
    [
        # carried over by the merge: the side commit's doing, not the merge's
        ("b\n", "b\n", [TEXT], TEXT, [("side0", 2, 0)], 2),
        (TEXT, TEXT, ["b\n"], "b\n", [("base", 2, 0), ("side0", 0, 2)], 0),
        # decided by the merge itself
        ("b\n", "b\n", ["c\n"], TEXT, [("merge", 2, 0)], 2),
        (TEXT, TEXT, [TEXT + "\nmore"], "b\n", [("base", 2, 0), ("merge", 0, 2)], 0),
        ("b\n", "b\n", [TEXT], "b\n", [("side0", 2, 0), ("merge", 0, 2)], 0),
        # a side copy that comes and goes does not take main's away
        (
            "b\n",
            TEXT,
            [TEXT, "b\n"],
            TEXT,
            [("side0", 2, 0), ("side1", 0, 2), ("main", 2, 0)],
            2,
        ),
    ],
)
def test_merges_are_credited_only_with_what_they_did(
    repo, store, needle, base, on_main, on_side, merged, expected, left
):
    shas = _branch_and_merge(repo, on_main, on_side, merged, base=base)
    out = _why(repo, store, needle)
    want = {(shas[name], added, removed) for name, added, removed in expected}
    assert set(_events(out["commits"])) == want
    assert out["in_tree_now"] == [left, 2]
    assert (out["commits"]["removed"] is None) == (left == 2)


def test_a_common_line_does_not_decide_the_origin(repo, store, tmp_path):
    common, own = "from __future__ import annotations", 'ENDPOINT = "alpha-beta"'
    also = 'OTHER = "gamma-delta"'
    repo.commit("start", "2026-09-01T09:00:00Z", a_dot_py=common)
    sha = repo.commit("own", "2026-09-01T10:00:00Z", b_dot_py=f"{own}\n{also}")
    (tmp_path / "t.txt").write_text(f"{common}\n{own}\n{also}", encoding="utf-8")
    out = _why(repo, store, str(tmp_path / "t.txt"))
    assert out["commits"]["introduced"]["sha"] == sha
    assert any("were there earlier" in n for n in out["notes"])


def test_a_path_is_followed_through_renames_and_after_deletion(
    repo, store, needle, monkeypatch
):
    first = repo.commit(SUBJECT, "2026-09-01T09:00:00Z", d__a_dot_txt=TEXT)
    repo.git("mv", "d/a.txt", "d/b.txt")
    repo.commit("rename", "2026-09-01T10:00:00Z")
    target = f"{repo.path}/d/b.txt"
    ask = {"text_file": needle, "store": store, "no_editor": True, "entire": False}
    assert _events(tools.why(target, **ask)["commits"]) == [(first, 2, 0)]
    old = tools.why(f"{repo.path}/d/a.txt", **ask)
    assert any("renamed to d/b.txt" in n for n in old["notes"])

    repo.git("rm", "-q", "d/b.txt")
    last = repo.commit("delete", "2026-09-01T11:00:00Z", a_dot_txt="x")
    monkeypatch.chdir(repo.path)
    for gone in (target, "d/b.txt"):
        out = tools.why(gone, **ask)
        assert _events(out["commits"]) == [(first, 2, 0), (last, 0, 2)]


def test_a_target_outside_any_repository_is_refused(tmp_path, store, needle):
    with pytest.raises(ValueError, match="not inside a git repository"):
        tools.why(str(tmp_path / "nowhere"), text_file=needle, store=store)


def test_a_shallow_clone_says_so(repo, store, needle, tmp_path):
    repo.commit(SUBJECT, "2026-09-01T09:00:00Z", b_dot_txt=TEXT)
    repo.commit("later", "2026-09-01T10:00:00Z", c_dot_txt="c")
    repo.git("clone", "-q", "--depth", "1", repo.path.as_uri(), str(tmp_path / "cut"))
    out = tools.why(str(tmp_path / "cut"), text_file=needle, store=store, no_editor=True)
    assert any("shallow" in n for n in out["notes"])


@pytest.mark.parametrize("form", ["NFC", "NFD"])
def test_either_unicode_form_is_found(repo, store, tmp_path, form):
    line = "un caf\u00e9 cr\u00e8me tr\u00e8s chaud"
    body = unicodedata.normalize("NFD", line)
    sha = repo.commit("accents", "2026-09-01T09:00:00Z", b_dot_txt=body)
    (tmp_path / "t.txt").write_text(unicodedata.normalize(form, line), encoding="utf-8")
    out = _why(repo, store, str(tmp_path / "t.txt"))
    assert out["commits"]["introduced"]["sha"] == sha


def test_lines_left_out_are_counted(repo, store, tmp_path):
    repo.commit(SUBJECT, "2026-09-01T09:00:00Z", b_dot_txt=TEXT)
    (tmp_path / "t.txt").write_text(TEXT + "\nx = 1", encoding="utf-8")
    out = _why(repo, store, str(tmp_path / "t.txt"))
    assert any(n.startswith("1 line(s) of the text") for n in out["notes"])


def test_a_number_is_not_found_in_every_call_with_digits(tmp_path, store):
    _committing_session(tmp_path, store, "sleep 10 20 30 40 50")
    for number in ("06 12 34 56 78", "0612345678"):
        assert list(prov.iter_hits(store, ["s-commit"], number)) == []


def test_a_session_that_only_searched_for_the_subject_did_not_commit(
    repo, store, needle, tmp_path
):
    when = _session_running(tmp_path, store, f"git log --grep '{SUBJECT}'")
    repo.commit(SUBJECT, when, b_dot_txt=TEXT)
    assert _why(repo, store, needle)["committed_by"] == []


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


def test_redacted_repeats_neither_text_nor_prompt(repo, store, tmp_path):
    subject = "Remove the token tok_a1b2c3d4 from the config"
    when = _committing_session(tmp_path, store, subject)
    repo.commit(subject, when, notes__tok_a1b2c3d4_dot_txt="tok_a1b2c3d4")
    (tmp_path / "t.txt").write_text("tok_a1b2c3d4", encoding="utf-8")
    out = _why(repo, store, str(tmp_path / "t.txt"), redacted=True)
    said = json.dumps(out)
    assert out["committed_by"] and "a1b2" not in said and "land it" not in said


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
    [row] = editor_history.first_seen([one, two], filenames=["b.txt"], history_dirs=dirs)
    assert row["path"] == "/x/my notes/b.txt"
    assert (row["needles_found"], row["in_oldest"]) == (2, False)
    assert row["grew_by"] == {"save": 1, "Chat Edit": 1}
    assert row["first"] < row["fullest"]
    assert editor_history.first_seen([one], filenames=["z.txt"], history_dirs=dirs) == []


def test_an_unknown_editor_label_is_not_repeated():
    assert editor_history.label_kind("Edited: my secret") == "other"
    assert editor_history.label_kind("a sentence") == "other"
    assert editor_history.label_kind("Chat Edit 'secret'") == "Chat Edit"


def test_the_editor_is_asked_about_the_files_that_held_the_text(
    repo, store, needle, tmp_path, monkeypatch
):
    repo.commit(SUBJECT, "2026-09-01T09:00:00Z", root_dot_txt=TEXT)
    dirs = _history(tmp_path, "file:///x/root.txt", (100, None, TEXT))
    monkeypatch.setattr(editor_history, "default_history_dirs", lambda: dirs)
    [row] = _why(repo, store, needle, no_editor=False)["editor"]
    assert row["path"] == "/x/root.txt"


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


def test_a_branch_merged_after_the_date_was_not_in_force(repo):
    repo.commit("rules", "2026-09-01T09:00:00Z", CLAUDE_dot_md="r")
    repo.git("checkout", "-qb", "side")
    repo.commit("side", "2026-09-03T09:00:00Z", AGENTS_dot_md="r")
    repo.git("checkout", "-q", "main")
    repo.commit("main", "2026-09-10T09:00:00Z", a_dot_txt="x")
    stamp = "2026-09-11T09:00:00Z"
    dates = {"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
    repo.git("merge", "-q", "--no-ff", "-m", "merge", "side", **dates)
    files = instructions.repo_instructions(repo.path, "2026-09-05")["files"]
    assert files == ["CLAUDE.md"]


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
    assert state["new"]["state"] == "not at this path yet"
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
    assert (row["state"], row["copy_before"], row["identical"]) == ("unknown", None, None)


def test_instructions_verb_takes_a_commit_and_an_unknown_home(repo, tmp_path):
    (repo.path / "AGENTS.md").write_text("r", encoding="utf-8")
    repo.git("add", "-A")
    # Authored days before it was committed: the commit's own tree is still the answer.
    dates = {
        "GIT_AUTHOR_DATE": "2026-09-01T09:00:00Z",
        "GIT_COMMITTER_DATE": "2026-09-05T09:00:00Z",
    }
    repo.git("commit", "-qm", "rules", **dates)
    sha = repo.git("rev-parse", "HEAD")
    home = tmp_path / "home"
    home.mkdir()
    _touch(home / "CLAUDE.md", 25)
    out = tools.instructions(sha, repo=str(repo.path), homes=str(home))
    assert out["when"].startswith("2026-09-05T09:00:00")
    assert out["repo"]["files"] == ["AGENTS.md"]
    assert out["homes"][0]["counts"] == {"file": {"unknown": 1}}
