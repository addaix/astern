"""The nightly spend check's own store stays small, and one bad transcript stops no sync."""

import json
import os
import time
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from test_refresh import _settings
from test_refresh import delegating_home as delegating_home  # noqa: PLC0414

from astern import refresh as r
from astern import spend, tools
from astern.store import MemoryStore, mk_store

NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)
BEFORE = NOW - timedelta(days=30)
WARN = {"session": {"warn": {"tokens": 10**12}}}


def _at(days):
    return (NOW - timedelta(days=days)).isoformat()


def _stores(tmp_path, main, nested):
    """A store and its nested one; each entry is ``id: (parent, days since it ended)``."""
    st = mk_store(tmp_path / "store")
    for one, entries in ((st, main), (spend._nested_store(st), nested)):
        for sid, (parent, days) in entries.items():
            ended = None if days is None else _at(days)
            one.sessions[sid] = {"parent_id": parent, "ended_at": ended, "project": "p"}
            one.turns[sid] = [{"uuid": sid, "usage": {"input_tokens": 1}}]
            one.ledger[sid] = {}
    return st, spend._nested_store(st)


def test_only_the_transcripts_of_quiet_sessions_leave_the_nested_store(tmp_path):
    main = {"quiet": (None, 60), "resumed": (None, 1), "old": (None, 60)}
    nested = {
        "a": ("quiet", 60),
        "b": ("resumed", 60),  # its session is active again
        "c": ("old", 60),
        "d": ("c", 2),  # a subagent's own subagent, active: the whole family stays
        "e": ("gone", 60),  # its session is not in the store
        "f": ("gone-too", 3),
    }
    st, own = _stores(tmp_path, main, nested)
    since = datetime(2000, 1, 1, tzinfo=timezone.utc)
    whole = spend.totals(spend._with_nested(st), since=since)["session"]["resumed"]
    assert sorted(spend._drop_quiet(st, before=BEFORE)) == ["a", "e"]
    for kind in (own.sessions, own.turns, own.ledger):
        assert sorted(kind) == ["b", "c", "d", "f"]
    assert sorted(st.sessions) == sorted(st.turns) == ["old", "quiet", "resumed"]
    after = spend.totals(spend._with_nested(st), since=since)["session"]["resumed"]
    assert after == whole and whole["tokens"] == 2


@pytest.mark.parametrize("damage", [b"{", b"null"])
def test_a_session_that_cannot_be_read_keeps_its_subagents(tmp_path, damage):
    st, own = _stores(tmp_path, {"s": (None, 60)}, {"a": ("s", 60)})
    (st.root / "sessions" / "s.json").write_bytes(damage)
    assert spend._drop_quiet(st, before=BEFORE) == [] and list(own.sessions) == ["a"]


@pytest.mark.parametrize(
    "nested",
    [
        {"a": ("s", 60), "b": ("s", None)},  # one has no date: nobody knows how old it is
        {"a": ("b", 60), "b": ("a", 60)},  # each is the other's parent
    ],
)
def test_a_family_of_unknown_activity_stays(tmp_path, nested):
    st, own = _stores(tmp_path, {"s": (None, 60)}, nested)
    assert spend._drop_quiet(st, before=BEFORE) == [] and sorted(own.sessions) == [
        "a",
        "b",
    ]


def test_a_damaged_member_keeps_its_whole_family(tmp_path):
    st, own = _stores(tmp_path, {"s": (None, 60)}, {"a": ("s", 60), "b": ("s", None)})
    (own.root / "turns" / "b.json").write_bytes(b"{")
    assert spend._drop_quiet(st, before=BEFORE) == [] and sorted(own.sessions) == [
        "a",
        "b",
    ]


@pytest.mark.parametrize("unread", ["s", "a", "b"])
def test_a_family_the_sync_could_not_read_stays(tmp_path, unread):
    """What is stored of it is old, so it only looks quiet."""
    st, _ = _stores(tmp_path, {"s": (None, 60)}, {"a": ("s", 60), "b": ("s", 60)})
    assert spend._drop_quiet(st, before=BEFORE, unread=[unread]) == []
    assert sorted(spend._drop_quiet(st, before=BEFORE, unread=["other"])) == ["a", "b"]


def test_a_store_in_memory_or_without_a_nested_one_has_nothing_to_drop(tmp_path):
    assert spend._drop_quiet(MemoryStore(), before=BEFORE) == []
    st = mk_store(tmp_path / "store")
    assert spend._drop_quiet(st, before=BEFORE) == []
    assert not spend._nested_store(st).root.exists()


@pytest.mark.parametrize("window_hours, dropped", [(24, 1), (24 * 90, 0)])
def test_refresh_drops_them_but_never_within_the_window(
    delegating_home, tmp_path, window_hours, dropped
):
    own = spend._nested_store(mk_store(delegating_home))
    ended = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
    own.sessions["agent-ancient"] = {"parent_id": "long-gone", "ended_at": ended}
    own.turns["agent-ancient"], own.ledger["agent-ancient"] = [], {}
    settings = _settings(tmp_path, {**WARN, "window_hours": window_hours})
    out = r.refresh(store=delegating_home, settings=settings, topics=False)
    assert out["sync_nested"].get("dropped", 0) == dropped
    assert ("agent-ancient" in own.sessions) == (not dropped)
    assert "agent-x" in own.sessions


def _bad(home, name, *, like):
    """A transcript with a line whose message is a text, beside a good one."""
    good = next(home.rglob(like))
    bad = good.with_name(name)
    line = {"type": "user", "uuid": "u1", "message": "only a text", "sessionId": "x"}
    bad.write_text(json.dumps(line) + "\n" + good.read_text(), encoding="utf-8")
    return bad


def test_a_transcript_that_cannot_be_parsed_is_named_and_the_others_are_read(
    delegating_home, tmp_path
):
    home = tmp_path / os.path.relpath(os.environ["ASTERN_HOME"], tmp_path)
    for name, like in (("s0.jsonl", "s1.jsonl"), ("agent-0.jsonl", "agent-x.jsonl")):
        _bad(home, name, like=like)
    settings = _settings(tmp_path, WARN)
    out = r.refresh(store=delegating_home, settings=settings, topics=False)
    st = mk_store(delegating_home)
    for part, sid in ((out["sync"], "s0"), (out["sync_nested"], "agent-0")):
        (named,) = part["unreadable"]
        assert named["session_id"] == sid and named["path"].endswith(f"{sid}.jsonl")
        assert named["error"] and part["read"] == 1
    assert list(st.sessions) == ["s1"] and "s0" not in st.ledger
    # mended, it is read by the next sync
    bad = next(home.rglob("s0.jsonl"))
    bad.write_text("\n".join(bad.read_text().splitlines()[1:]), encoding="utf-8")
    assert tools.sync(store=delegating_home)["read"] == 1 and "s0" in st.sessions


def test_what_the_store_holds_of_an_unreadable_transcript_stays(delegating_home):
    tools.sync(store=delegating_home)
    st = mk_store(delegating_home)
    kept = st.turns["s1"]
    home = tools.homes("all")[0].path
    path = next(home.rglob("s1.jsonl"))
    path.write_text('{"type": "user", "message": "only a text"}\n' + path.read_text())
    os.utime(path, (time.time() + 5,) * 2)
    out = tools.sync(store=delegating_home)
    assert [u["session_id"] for u in out["unreadable"]] == ["s1"] and out["seen"] == 1
    assert st.turns["s1"] == kept and out["dropped"] == []


def test_a_transcript_that_cannot_be_opened_keeps_its_turns(delegating_home, monkeypatch):
    tools.sync(store=delegating_home)
    st = mk_store(delegating_home)
    kept = st.turns["s1"]
    path = next(tools.homes("all")[0].path.rglob("s1.jsonl"))
    os.utime(path, (time.time() + 5,) * 2)
    read = Path.read_text

    def denied(self, *a, **k):
        if self.name == "s1.jsonl":
            raise PermissionError(13, "Permission denied")
        return read(self, *a, **k)

    with monkeypatch.context() as m:
        m.setattr(Path, "read_text", denied)
        out = tools.sync(store=delegating_home)
    assert "PermissionError" in out["unreadable"][0]["error"] and st.turns["s1"] == kept
    assert tools.sync(store=delegating_home)["read"] == 1  # readable again: read again


def test_refresh_fails_when_no_new_transcript_could_be_read(delegating_home, monkeypatch):
    """As after a change of format: a fresh status alone would hide it."""

    def changed(records):
        raise KeyError("message")

    monkeypatch.setattr(tools, "iter_turns", changed)
    with pytest.raises(ValueError, match="none of the 1 new or changed transcripts"):
        r.refresh(store=delegating_home, spend=False, topics=False)


def test_one_file_that_stays_unreadable_fails_only_the_first_refresh(delegating_home):
    """On a quiet night nothing new is read either, and that is no fault."""

    def refresh():
        return r.refresh(store=delegating_home, spend=False, topics=False)

    refresh()
    bad = _bad(tools.homes("all")[0].path, "s0.jsonl", like="s1.jsonl")
    os.utime(bad, (time.time() + 1,) * 2)
    with pytest.raises(ValueError, match="none of the 1 new or changed transcripts"):
        refresh()
    os.utime(bad, (time.time() - 86400,) * 2)
    out = refresh()["sync"]
    assert out["read"] == 0 and [u["session_id"] for u in out["unreadable"]] == ["s0"]


@pytest.mark.parametrize("bad", ["s1.jsonl", "agent-x.jsonl"])
def test_refresh_keeps_the_family_of_a_transcript_it_cannot_read(
    delegating_home, tmp_path, bad
):
    """The stored records are old, but one of its transcripts is being written right now."""
    st = mk_store(delegating_home)
    own = spend._nested_store(st)
    settings = _settings(tmp_path, WARN)
    r.refresh(store=st, settings=settings, topics=False)
    ended = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
    for kind, sid in ((st.sessions, "s1"), (own.sessions, "agent-x")):
        kind[sid] = {**kind[sid], "started_at": ended, "ended_at": ended}
    own.sessions["agent-ancient"] = {"parent_id": "s1", "ended_at": ended}
    own.turns["agent-ancient"], own.ledger["agent-ancient"] = [], {}
    home = tools.homes("all")[0].path
    path = next(home.rglob(bad))
    path.write_text('{"type": "user", "message": "only a text"}\n' + path.read_text())
    os.utime(path, (time.time() + 5,) * 2)
    with suppress(ValueError):  # it read nothing else that is new
        r.refresh(store=st, settings=settings, topics=False)
    assert {"agent-ancient", "agent-x"} <= set(own.sessions)


def test_a_store_that_cannot_be_written_still_stops_the_sync(
    delegating_home, monkeypatch
):
    def full(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(tools._ledger, "touch_source", full)
    with pytest.raises(OSError, match="disk full"):
        tools.sync(store=delegating_home)
