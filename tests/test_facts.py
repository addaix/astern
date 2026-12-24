"""The metadata index: what it keeps, what it never keeps, and that it reads a file once."""

import json
import zlib

import pytest
from fixtures import append_records, bridge_session, pr_link, write_home

from astern import facts

SECRET = "PRIVATE-WORDS-OF-SOMEONE"
CWD = "/w/proj"


def _tool(name, result="ok", is_error=False, **args):
    return {"name": name, "input": args, "result": result, "is_error": is_error}


@pytest.fixture
def home(tmp_path):
    tools = [
        _tool("Write", file_path="/w/proj/a.py", content=f"x = 1\n# {SECRET}\n"),
        _tool("Edit", file_path="/w/proj/a.py", old_string="x", new_string=f"y\n{SECRET}"),
        _tool("Skill", skill="fleet-search", args=SECRET),
        _tool("Agent", subagent_type="Explore", model="haiku", prompt=SECRET),
        _tool("Bash", f"[main abc1234] {SECRET}\n 1 file changed", command=f"git commit -m '{SECRET}'"),
        _tool("Bash", SECRET, True, command=f"rg {SECRET} /w"),
    ]  # fmt: skip
    listing = {
        "type": "attachment", "uuid": "l1", "timestamp": "2026-09-01T00:00:01Z",
        "attachment": {"type": "skill_listing", "names": ["a", "b"], "skillCount": 2,
                       "content": f"a: {SECRET}", "isInitial": True},
    }  # fmt: skip
    return write_home(
        tmp_path,
        sessions=[
            {
                "sid": "s1", "cwd": CWD, "with_subagent": True, "subagent_turns": [{"prompt": SECRET}],
                "turns": [{"prompt": SECRET, "tool_uses": tools, "repeat_usage": True,
                           "final_text": SECRET, "model": "m-1",
                           "usage": {"input_tokens": 3, "output_tokens": 7}}],
                "meta": [listing, bridge_session("s1", "cse_9"), pr_link(4, "u", "o/r")],
            }
        ],
    )  # fmt: skip


@pytest.fixture
def db(tmp_path):
    return tmp_path / "facts.sqlite"


def _session(db):
    return next(t for t in facts.transcripts(db=db) if t["kind"] == "session")


def test_scan_keeps_the_metadata(home, db):
    assert facts.scan(home.home, db=db)["read"] == 2
    t = _session(db)
    assert [(c[2], c[3], c[4]) for c in t["calls"]] == [
        ("Write", "/w/proj/a.py", 3),
        ("Edit", "/w/proj/a.py", 1),
        ("Skill", "fleet-search", 0),
        ("Agent", "Explore|haiku", 0),
        ("Bash", "git commit", 0),
        ("Bash", t["calls"][5][3], 0),
    ]
    assert [m[2:] for m in t["messages"]] == [
        ["m-1", "", 3, 0, 0, 7, 0]
    ] * 2  # repeats counted once
    assert [(k, what) for k, _, _, what, _ in t["landed"]] == [
        ("commit", "abc1234"),
        ("pr", "o/r#4"),
    ]
    assert t["landed"][0][2] == t["calls"][4][1]  # the commit joins its call
    assert t["listings"][0][2:] == [2, len(f"a: {SECRET}"), True, ["a", "b"]]
    about = t["about"]
    assert (about["bridge"], about["results"], about["errors"]) == ("cse_9", 6, 1)
    assert about["cwd"] == CWD and about["first"] < about["last"]


@pytest.mark.parametrize("split, hour", [
    ({"ephemeral_1h_input_tokens": 30, "ephemeral_5m_input_tokens": 10}, 30),
    ({"ephemeral_5m_input_tokens": 40}, 0), ({"ephemeral_1h_input_tokens": None}, 0), (None, 0), ("odd", 0),
    ({"ephemeral_1h_input_tokens": 100}, 40), ({"ephemeral_1h_input_tokens": -5}, 0),  # a part of the 40
])  # fmt: skip
def test_cache_writes_kept_an_hour_have_a_column_of_their_own(split, hour):
    usage = {
        "input_tokens": 1,
        "cache_creation_input_tokens": 40,
        "cache_read_input_tokens": 5,
        "output_tokens": 2,
    }
    if split is not None:
        usage["cache_creation"] = split
    record = {
        "type": "assistant",
        "timestamp": "2026-12-01T00:00:00Z",
        "message": {"id": "m", "usage": usage},
    }
    ((*_, new, write, read, out, kept),) = facts.messages([record])
    assert (new, write, read, out, kept) == (1, 40, 5, 2, hour)


def test_a_message_on_several_lines_has_the_last_ones_cache_writes():
    lines = [
        {"type": "assistant", "message": {"id": "m", "usage": {
            "cache_creation_input_tokens": write, "cache_creation": {"ephemeral_1h_input_tokens": hour}}}}
        for write, hour in ((40, 40), (50, 10))
    ]  # fmt: skip
    (row,) = facts.messages(lines)
    assert (row[5], row[8]) == (50, 10)


def test_no_text_of_a_transcript_reaches_the_index(home, db):
    facts.scan(home.home, db=db)
    con = facts._connect(db)
    values = [
        zlib.decompress(v).decode() for (v,) in con.execute("SELECT value FROM facts")
    ]
    con.close()
    assert values and not any(SECRET in v for v in values)


def test_a_subagent_is_its_own_transcript(home, db):
    facts.scan(home.home, db=db)
    sub = next(iter(facts.transcripts(db=db, kinds=["subagent"])))
    assert (sub["session"], sub["parent"]) == ("agent-x", "s1")
    assert {t["kind"] for t in facts.transcripts(db=db)} == {"session", "subagent"}


def test_only_what_changed_is_read_again(home, db):
    facts.scan(home.home, db=db)
    assert facts.scan(home.home, db=db)["read"] == 0
    append_records(
        home.paths["s1"], "s1", CWD, turns=[{"prompt": "more"}], mtime=2_000_000_000
    )
    again = facts.scan(home.home, db=db)
    assert (again["read"], again["unchanged"]) == (1, 1)


def test_a_new_reducer_adds_its_table_and_keeps_the_others(home, db):
    facts.scan(home.home, db=db)
    n = {"n": lambda records: sum(1 for _ in records)}
    assert facts.scan(home.home, db=db, reducers=n)["read"] == 2
    t = _session(db)
    assert t["n"] > 0 and t["calls"]
    assert facts.scan(home.home, db=db, reducers=n)["read"] == 0


def test_a_new_version_reads_everything_again(home, db, monkeypatch):
    facts.scan(home.home, db=db)
    monkeypatch.setattr(facts, "FACTS_VERSION", facts.FACTS_VERSION + 1)
    assert facts.scan(home.home, db=db)["read"] == 2


def test_two_workers_find_what_one_does(tmp_path, home):
    one, two = tmp_path / "one.sqlite", tmp_path / "two.sqlite"
    sessions = [
        {"sid": f"p{i}", "cwd": CWD, "turns": [{"prompt": "x"}]} for i in range(4)
    ]
    home = write_home(tmp_path, sessions=sessions, name="many")
    facts.scan(home.home, db=one)
    facts.scan(home.home, db=two, workers=2)
    key = lambda t: t["session"]
    assert sorted(facts.transcripts(db=one), key=key) == sorted(
        facts.transcripts(db=two), key=key
    )


def test_a_budget_leaves_the_rest_for_the_next_scan(home, db):
    first = facts.scan(home.home, db=db, budget=0)
    assert (first["read"], first["left"]) == (1, 1)
    assert facts.scan(home.home, db=db)["read"] == 1


def test_rows_drops_what_a_resumed_session_repeats(tmp_path, db):
    turns = [{"prompt": "x", "tool_uses": [_tool("Read", file_path="/a")]}]
    home = write_home(tmp_path, sessions=[{"sid": "s1", "cwd": CWD, "turns": turns}])
    copy = home.paths["s1"].with_name("s2.jsonl")
    copy.write_text(home.paths["s1"].read_text())
    facts.scan(home.home, db=db)
    assert len(list(facts.transcripts(db=db))) == 2
    assert len(list(facts.rows("calls", db=db))) == 1


def test_broken_lines_are_passed_over(tmp_path, db):
    home = write_home(tmp_path, sessions=[{
        "sid": "s1", "cwd": CWD, "turns": [{"prompt": "x"}],
        "extra_lines": ['{"type":"assistant", broken', "", json.dumps(["type", "assistant"])],
    }])  # fmt: skip
    facts.scan(home.home, db=db)
    assert len(_session(db)["prompts"]) == 1


@pytest.mark.parametrize(
    "record, text, who",
    [
        ({"origin": {"kind": "human"}}, "x", "person"),
        ({"origin": {"kind": "peer"}}, "x", "session"),
        (
            {"origin": {"kind": "peer"}},
            'From "the x connector", through y: do it',
            "connector",
        ),
        ({}, '<cross-session-message from-name="a connector via y">do it', "connector"),
        ({"origin": {"kind": "peer"}}, 'From "lead": fix the connector', "session"),
        ({"turnOrigin": "scheduled", "origin": {"kind": "human"}}, "x", "schedule"),
        ({}, "<task-notification>x", "task"),
        # a report from a subagent of this session names its task; another session's message does not
        (
            {"origin": {"kind": "peer", "senderTaskId": "a1"}},
            "Another Claude session sent",
            "task",
        ),
        # the summary of a compacted context repeats the origin of the turn it cut
        ({"isCompactSummary": True, "turnOrigin": "peer"}, "x", "harness"),
        ({"isCompactSummary": True, "turnOrigin": "human"}, "x", "harness"),
        ({}, "<local-command-stdout>x", ""),
        ({"promptSource": "typed"}, "x", "person"),
        ({"entrypoint": "sdk-cli"}, "x", "program"),
        ({"isMeta": True}, "x", "harness"),
        ({}, "x", "unknown"),
    ],
)
def test_who_wrote_a_prompt(record, text, who):
    assert facts.writer(record, text) == who


def test_windows_programs_are_known_without_their_suffix(tmp_path, monkeypatch):
    (tmp_path / "git.EXE").write_text("")
    monkeypatch.setenv("PATH", str(tmp_path))
    facts.path_programs.cache_clear()
    try:
        assert "git" in facts.path_programs()
        assert facts.command_programs(r"C:\bin\git.exe commit -m x") == "git commit"
    finally:
        facts.path_programs.cache_clear()


def test_what_a_new_file_imports_is_kept_by_name_only(tmp_path, db):
    tools = [
        _tool("Write", file_path="/w/a.py", content=f"import dol\nx = '{SECRET}'\n"),
        _tool("Write", file_path="/w/a.py", content="import again\n"),  # no longer new
        _tool("Read", file_path="/w/b.py"),
        _tool("Write", file_path="/w/b.py", content="import os\n"),  # was there before
        _tool("Write", file_path="/w/notes.md", content="import nothing\n"),
    ]
    home = write_home(
        tmp_path,
        sessions=[
            {"sid": "s1", "cwd": CWD, "turns": [{"prompt": "x", "tool_uses": tools}]}
        ],
    )
    facts.scan(home.home, db=db)
    assert [row[2:] for row in _session(db)["imports"]] == [["/w/a.py", 3, ["dol"]]]
