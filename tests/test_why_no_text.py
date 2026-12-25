"""``why`` on a line that has no text, and which sessions count as near a commit."""

import shutil
from datetime import datetime, timedelta, timezone

import pytest
from test_provenance import BRIDGE, LINE, _git_repo

from astern import provenance as prov
from astern import tools

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


@needs_git
@pytest.mark.parametrize("line, blamed", [(3, True), (4, True), (99, False)])
def test_a_blank_or_missing_line_gets_a_note(tmp_path, store, line, blamed):
    repo = _git_repo(tmp_path, trailer=True)
    text = (repo / "mod.py").read_text(encoding="utf-8")
    (repo / "mod.py").write_text(text + "\n    \nY = 2\n", encoding="utf-8")
    prov._git(repo, "add", "mod.py")
    prov._git(
        repo, "-c", "user.name=T", "-c", "user.email=t@example.invalid",
        "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={tmp_path / 'no-hooks'}",
        "commit", "-q", "-m", "feat: two empty lines",
    )  # fmt: skip

    out = tools.why(f"{repo}/mod.py:{line}", store=store, entire=False)

    assert out["hits"] == []
    assert any(f"mod.py:{line} is blank or not there" in n for n in out["notes"])
    assert not any("no tool call" in n for n in out["notes"])
    assert out["searched"] == 0 and not any("scanned" in n for n in out["notes"])
    # the commit that added a blank line is still an answer
    subject = (out["commits"]["blame"] or {}).get("subject")
    assert subject == ("feat: two empty lines" if blamed else None)


@pytest.mark.parametrize(
    "started, ended, near",
    [
        ("2026-11-10T09:00:00Z", "2026-11-10T11:00:00Z", True),
        ("2026-11-09T09:00:00Z", "2026-11-20T09:00:00Z", True),  # went on for days after
        ("2026-10-01T09:00:00Z", "2026-12-20T09:00:00Z", True),  # around the whole window
        ("2026-10-01T09:00:00Z", "2026-10-02T09:00:00Z", False),
        ("2026-11-12T09:00:00Z", "2026-11-13T09:00:00Z", False),
        ("", "2026-11-10T11:00:00Z", True),
        ("2026-11-09T09:00:00Z", "", True),
        ("2026-11-20T09:00:00Z", "", False),
        ("", "", False),
    ],
)
def test_a_session_open_during_the_window_is_near_the_commit(
    tmp_path, store, started, ended, near
):
    store.sessions["s"] = {
        "session_id": "s", "cwd": str(tmp_path.resolve()),
        "started_at": started, "ended_at": ended,
    }  # fmt: skip
    commit = datetime(2026, 11, 10, 10, tzinfo=timezone.utc)
    found = prov.sessions_in_repo(store, str(tmp_path), around=commit, window_days=14)
    assert found == (["s"] if near else [])
    assert prov.sessions_in_repo(store, str(tmp_path)) == ["s"]


@needs_git
@pytest.mark.parametrize("trailer", [False, True])
@pytest.mark.parametrize("days, writer", [(-1, True), (0.5, True), (39, False)])
def test_a_turn_long_after_the_commit_did_not_write_it(
    tmp_path, store, monkeypatch, days, writer, trailer
):
    """The session went on for weeks and wrote the same line again: that is no answer,
    unless the trailer names the session, and it hides no better one."""
    repo = _git_repo(tmp_path, trailer=trailer)
    commit = datetime.fromisoformat(prov.commit_record(repo, "HEAD")["date"])

    def at(n):
        return (commit + timedelta(days=n)).isoformat()

    write = {"name": "Write", "input_text": LINE, "digest": "mod.py"}
    store.sessions["long"] = {
        "session_id": "long", "cwd": prov.repo_root(repo),
        "started_at": at(-2), "ended_at": at(40), "bridge_session_id": f"cse_{BRIDGE}",
    }  # fmt: skip
    store.turns["long"] = [{"index": 0, "timestamp": at(days), "tools": [write]}]
    monkeypatch.setattr("astern.tools._editor.first_seen", lambda *a, **k: [{"seen": 1}])

    out = tools.why(f"{repo}/mod.py:2", store=store, entire=False)

    assert bool(out["hits"]) == (writer or trailer)
    assert bool(out["editor"]) != bool(out["hits"])
    assert any("open at some time" in n for n in out["notes"]) != trailer
