"""``why`` counts the matching calls it left out for being later than the commit."""

import shutil
from datetime import timedelta

import pytest
from test_provenance import LINE, _git_repo

from astern import provenance as prov
from astern import tools

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None, reason="git is not installed"
)


def _why(tmp_path, store, *days, target="mod.py:2", input_text=LINE, **kw):
    """``why`` over a session with one ``Write`` of the line at each of *days* after the commit."""
    repo = _git_repo(tmp_path, trailer=False)
    commit = prov._iso(prov.commit_record(repo, "HEAD")["date"])

    def at(n):
        return (commit + timedelta(days=n)).isoformat()

    write = {"name": "Write", "input_text": input_text, "digest": "mod.py"}
    store.sessions["long"] = {
        "session_id": "long", "cwd": str(repo.resolve()),
        "started_at": at(-2), "ended_at": at(40),
    }  # fmt: skip
    store.turns["long"] = [
        {"index": i, "timestamp": at(n), "tools": [write]} for i, n in enumerate(days)
    ]
    where = {"repo": str(repo)} if kw.get("commit") else {}
    target = target if kw.get("commit") else f"{repo}/{target}"
    kw = {"entire": False, "no_editor": True, **where, **kw}
    return tools.why(target, store=store, **kw)


def _notes(out, words):
    return [n for n in out["notes"] if words in n]


def test_calls_later_than_the_commit_are_counted(tmp_path, store):
    out = _why(tmp_path, store, 7, 8)
    assert out["hits"] == []
    assert _notes(out, "left out at least 2 matching tool call(s)")
    assert not _notes(out, "contains the line")


def test_with_a_hit_the_later_calls_are_still_named(tmp_path, store):
    out = _why(tmp_path, store, -1, 8)
    assert len(out["hits"]) == 1
    assert _notes(out, "left out at least 1 matching tool call(s)")


def test_a_line_in_no_call_at_all_is_said_so(tmp_path, store):
    out = _why(tmp_path, store, 7, input_text="something else altogether, not that line")
    assert _notes(out, "contains the line") and not _notes(out, "left out")


def test_a_call_that_wrote_several_of_the_lines_counts_once(tmp_path, store):
    other = "THE_SECOND_LINE = compute_the_second_line()"
    asked = tmp_path / "asked.txt"
    asked.write_text(f"{LINE}\n{other}\n", encoding="utf-8")
    out = _why(
        tmp_path, store, 7, target="", input_text=f"{LINE}\n{other}", text_file=str(asked)
    )
    assert _notes(out, "left out at least 1 matching tool call(s)")


def test_a_commit_asked_about_names_them_too(tmp_path, store):
    out = _why(tmp_path, store, 7, target="HEAD", commit=True)
    assert out["hits"] == [] and _notes(out, "left out at least 1 matching tool call(s)")


def test_a_folder_in_another_case_is_the_repository_on_windows(
    tmp_path, store, monkeypatch
):
    """With the path rules of Windows, where the disk letter may be stored in either case."""
    store.sessions["s"] = {
        "session_id": "s",
        "cwd": str(tmp_path.resolve() / "Src").upper(),
    }
    here = ["s"] if prov.os.name == "nt" else []
    assert prov.sessions_in_repo(store, str(tmp_path)) == here
    monkeypatch.setattr(prov.os.path, "normcase", str.lower)
    assert prov.sessions_in_repo(store, str(tmp_path)) == ["s"]
