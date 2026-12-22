"""The ``use`` lens and its report: skills loaded, sub-agents spawned, their cost."""

import json

import pytest

from astern.lenses import load_builtin_lenses
from astern.lenses.use import use
from astern.report import aggregate, render
from astern.store import MemoryStore
from astern.turns import TURNS_VERSION, iter_turns, session_meta

load_builtin_lenses()


def _user(uuid, content, **kw):
    return {"type": "user", "uuid": uuid, "sessionId": "s", "cwd": "/p/x",
            "timestamp": f"2026-09-01T10:00:{uuid[-1]}0Z", "message": {"role": "user", "content": content}, **kw}  # fmt: skip


def _asst(uuid, mid, blocks, usage=None):
    return {"type": "assistant", "uuid": uuid, "sessionId": "s",
            "message": {"id": mid, "model": "claude-x", "usage": usage or {"input_tokens": 100, "output_tokens": 10},
                        "content": blocks}}  # fmt: skip


def _tool(tid, name, inp):
    return {"type": "tool_use", "id": tid, "name": name, "input": inp}


def _result(uuid, tid, tool_use_result):
    return _user(uuid, [{"type": "tool_result", "tool_use_id": tid, "content": "ok"}],
                 toolUseResult=tool_use_result)  # fmt: skip


NOTE = (
    "<task-notification><task-id>bg1</task-id><tool-use-id>t3</tool-use-id>"
    "<status>completed</status><summary>done</summary><result>secret words</result>"
    "<usage><subagent_tokens>400</subagent_tokens><tool_uses>7</tool_uses>"
    "<duration_ms>60000</duration_ms></usage></task-notification>"
)


def _records():
    return [
        {"type": "attachment", "uuid": "x0", "sessionId": "s",
         "attachment": {"type": "skill_listing", "isInitial": True, "skillCount": 3,
                        "names": ["ge", "deslop", "never-used"], "content": "long text"}},
        _user("u1", "<command-name>/ge</command-name> <command-args>ARGS-SENTINEL</command-args>"),
        _asst("a1", "m1", [
            _tool("t1", "Skill", {"skill": "ge"}),
            _tool("t2", "Agent", {"subagent_type": "Explore", "prompt": "find it"}),
            _tool("t3", "Agent", {"prompt": "review", "run_in_background": True}),
        ]),
        _result("u2", "t2", {"agentId": "fg1", "agentType": "Explore", "status": "completed",
                             "totalTokens": 300, "totalToolUseCount": 4, "totalDurationMs": 20000,
                             "prompt": "find it", "content": [{"type": "text", "text": "secret"}]}),
        _result("u3", "t3", {"agentId": "bg1", "status": "async_launched", "isAsync": True,
                             "prompt": "review"}),
        _asst("a2", "m2", [{"type": "text", "text": "waiting"}]),
        _user("u4", NOTE, origin={"kind": "task-notification"}),
        _asst("a3", "m3", [{"type": "text", "text": "thanks"}]),
        _user("u5", "<command-name>/compact</command-name>"),
        _asst("a4", "m4", [{"type": "text", "text": "ok"}]),
    ]  # fmt: skip


def _finding():
    recs = _records()
    session = {"session_id": "s", **session_meta(recs)}
    session["session_id"] = "s"
    return session, use(session, list(iter_turns(recs)))[0]


def test_turns_carry_commands_and_meta_the_listing_and_agent_results():
    assert TURNS_VERSION >= 3
    turns = list(iter_turns(_records()))
    assert turns[0]["commands"] == ["ge"]
    meta = session_meta(_records())
    ids = [(r["tool_use_id"], r["source"]) for r in meta["agent_results"]]
    assert ids == [("t2", "result"), ("t3", "result"), ("t3", "notification")]
    assert meta["skill_listing"] == {"count": 3, "names": ["ge", "deslop", "never-used"]}


def test_a_notification_arriving_mid_turn_is_read_once_from_its_copies():
    recs = _records()
    # the same notification, queued while the parent was busy: no user line for it
    recs[6:7] = [
        {"type": "queue-operation", "operation": "enqueue", "content": NOTE},
        {"type": "attachment", "attachment": {"type": "queued_command", "prompt": NOTE}},
        {"type": "api-request-blob", "message": {"content": NOTE.replace("400", "999")}},
    ]
    notes = [
        r for r in session_meta(recs)["agent_results"] if r["source"] == "notification"
    ]
    assert [(r["tool_use_id"], r["final_context_tokens"]) for r in notes] == [("t3", 400)]


def test_lens_counts_skills_and_joins_spawns_to_their_results():
    _, f = _finding()
    ev = f["evidence"]
    assert ev["skills"] == {
        "compact": {"tool": 0, "command": 1, "turns": [2]},
        "ge": {"tool": 1, "command": 1, "turns": [0, 0]},
    }
    spawns = {s["tool_use_id"]: s for s in ev["spawns"]}
    assert (
        spawns["t2"]["type"] == "Explore" and spawns["t2"]["final_context_tokens"] == 300
    )
    assert spawns["t2"]["duration_ms"] == 20000 and spawns["t2"]["turn_index"] == 0
    # a background spawn: agent id from the launch, figures from the later notification
    bg = spawns["t3"]
    assert bg["type"] == "general-purpose" and bg["agent_id"] == "bg1"
    assert (bg["final_context_tokens"], bg["tool_uses"], bg["status"]) == (
        400,
        7,
        "completed",
    )
    assert bg["runs"] == 1
    assert ev["own_tokens"] == 4 * 110


def test_finding_holds_metadata_only():
    _, f = _finding()
    text = repr(f)
    for leaked in ("secret", "find it", "review", "long text", "ARGS-SENTINEL"):
        assert leaked not in text, leaked


def test_report_per_skill_per_type_and_never_loaded():
    session, f = _finding()
    store = MemoryStore()
    store.sessions["s"] = {**session, "kind": "session"}
    # the background spawn's own transcript was synced: what it spent comes from it
    store.turns["agent-bg1"] = [
        {
            "usage": {
                "input_tokens": 50,
                "cache_read_input_tokens": 250,
                "output_tokens": 20,
            }
        }
    ]
    agg = aggregate("use", {"s": [f]}, store=store)
    assert agg["n_sessions"] == 1
    assert agg["skills"] == [
        {"skill": "ge", "sessions": 1, "by_tool": 1, "by_command": 1}
    ]
    assert agg["listed_never_loaded"] == ["deslop", "never-used"]
    assert agg["listing_size"]["median"] == 3
    rows = {r["type"]: r for r in agg["agents"]}
    assert rows["Explore"]["median_final_context_tokens"] == 300
    assert rows["Explore"]["with_transcript"] == 0
    gp = rows["general-purpose"]
    assert (gp["tokens_in"], gp["tokens_out"], gp["with_transcript"]) == (300, 20, 1)
    assert gp["median_duration_s"] == 60
    # Explore has no transcript, so no share is computed for this session at all
    assert gp["median_share_of_session"] is None
    store.turns["agent-fg1"] = [{"usage": {"input_tokens": 1000, "output_tokens": 60}}]
    gp = {r["type"]: r for r in aggregate("use", {"s": [f]}, store=store)["agents"]}[
        "general-purpose"
    ]
    assert gp["median_share_of_session"] == pytest.approx(320 / (440 + 320 + 1060))
    text = render("use", {"s": [f]}, store=store)
    assert (
        "| ge | 1 | 1 | 1 |" in text and "`never-used`" in text and "compact" not in text
    )


def test_a_sendmessage_continuation_is_joined_by_agent_id_and_adds_up():
    recs = _records()
    more = NOTE.replace(
        "<tool-use-id>t3</tool-use-id>", "<tool-use-id>t-send</tool-use-id>"
    )
    more = (
        more.replace("400", "650")
        .replace("<tool_uses>7", "<tool_uses>2")
        .replace("60000", "5000")
    )
    bare = more.replace("<tool-use-id>t-send</tool-use-id>", "").replace("650", "700")
    recs += [_user("u6", more, origin={"kind": "task-notification"}), _asst("a5", "m5", []),
             _user("u7", bare, origin={"kind": "task-notification"}), _asst("a6", "m6", [])]  # fmt: skip
    meta = {**session_meta(recs), "session_id": "s"}
    bg = {
        s["tool_use_id"]: s
        for s in use(meta, list(iter_turns(recs)))[0]["evidence"]["spawns"]
    }["t3"]
    assert bg["runs"] == 3 and bg["final_context_tokens"] == 700
    assert (bg["tool_uses"], bg["duration_ms"]) == (7 + 2 + 2, 60000 + 5000 + 5000)


def test_subagent_sessions_are_not_sessions_and_empty_transcripts_are_not_spend():
    session, f = _finding()
    store = MemoryStore()
    store.sessions["s"] = {**session, "kind": "session"}
    store.sessions["agent-bg1"] = {
        "kind": "subagent",
        "parent_id": "s",
        "skill_listing": {"count": 99, "names": ["x"]},
    }
    store.turns["agent-bg1"] = [{"usage": {}}]
    sub = {**f, "evidence": {**f["evidence"], "skills_listed": 99, "spawns": [],
                             "skills": {"ge": {"tool": 1, "command": 0}}}}  # fmt: skip
    agg = aggregate("use", {"s": [f], "agent-bg1": [sub]}, store=store)
    assert agg["n_sessions"] == 1 and agg["listing_size"]["median"] == 3
    assert "x" not in agg["listed_never_loaded"]
    assert agg["skills"][0] == {
        "skill": "ge",
        "sessions": 1,
        "by_tool": 2,
        "by_command": 1,
    }
    gp = {r["type"]: r for r in agg["agents"]}["general-purpose"]
    assert gp["with_transcript"] == 0


def test_later_listings_add_their_names_and_the_count_stays_the_start_ups():
    recs = _records()
    recs.insert(5, {"type": "attachment", "attachment": {"type": "skill_listing", "isInitial": False,
                                                         "skillCount": 4, "names": ["ge", "late-skill"]}})  # fmt: skip
    listing = session_meta(recs)["skill_listing"]
    assert listing["count"] == 3 and listing["names"] == [
        "ge",
        "deslop",
        "never-used",
        "late-skill",
    ]


def test_report_on_sessions_without_use_findings_is_empty_not_broken():
    agg = aggregate("use", {"s": []}, store=MemoryStore())
    assert agg["skills"] == [] and agg["agents"] == [] and agg["listing_size"]["n"] == 0
    assert "none" in render("use", {"s": []}, store=MemoryStore())


def test_a_nested_spawn_is_joined_to_its_notification_in_the_top_level_transcript():
    session, f = _finding()
    nested_note = (
        NOTE.replace("bg1", "nest1")
        .replace("<tool-use-id>t3</tool-use-id>", "<tool-use-id>tn</tool-use-id>")
        .replace("400", "900")
    )
    store = MemoryStore()
    store.sessions["s"] = {
        **session,
        "kind": "session",
        "agent_results": session["agent_results"]
        + session_meta([_user("u9", nested_note)])["agent_results"],
    }
    store.sessions["agent-fg1"] = {"kind": "subagent", "parent_id": "s"}
    # the subagent fg1 launched nest1 in the background: its own transcript holds only
    # the launch
    sub_recs = [
        _user("v1", "go"),
        _asst("b1", "n1", [_tool("tn", "Agent", {"prompt": "dig", "run_in_background": True})]),
        _result("v2", "tn", {"agentId": "nest1", "status": "async_launched"}),
        _asst("b2", "n2", [{"type": "text", "text": "launched"}]),
    ]  # fmt: skip
    sub_meta = {**session_meta(sub_recs), "session_id": "agent-fg1"}
    sub = use(sub_meta, list(iter_turns(sub_recs)))[0]
    (nest,) = sub["evidence"]["spawns"]
    assert nest["runs"] == 0  # the subagent's own run cannot see the note
    store.turns["agent-bg1"] = [{"usage": {"input_tokens": 300, "output_tokens": 20}}]
    store.turns["agent-fg1"] = [{"usage": {"input_tokens": 1000, "output_tokens": 60}}]
    store.turns["agent-nest1"] = [{"usage": {"input_tokens": 500, "output_tokens": 40}}]
    agg = aggregate("use", {"s": [f], "agent-fg1": [sub]}, store=store)
    gp = {r["type"]: r for r in agg["agents"]}["general-purpose"]
    assert (gp["spawns"], gp["finished"], gp["runs"]) == (2, 2, 2)
    assert gp["median_duration_s"] == 60
    # shares are of the whole family: the session, fg1, bg1 and the nested nest1
    family = 440 + 1060 + 320 + 540
    shares = sorted([320 / family, 540 / family])
    assert gp["median_share_of_session"] == pytest.approx(sum(shares) / 2)


def test_tags_quoted_in_a_result_are_not_read_and_shell_notes_are_dropped():
    quoted = (
        "<task-notification><task-id>bg1</task-id><tool-use-id>t3</tool-use-id>"
        "<status>completed</status><result>the reviewer quoted <usage><subagent_tokens>"
        "1</subagent_tokens><tool_uses>1</tool_uses></usage> and "
        "</task-notification> in its text</result><usage><subagent_tokens>98765"
        "</subagent_tokens><tool_uses>4000</tool_uses><duration_ms>9</duration_ms>"
        "</usage></task-notification>"
    )
    shell = (
        "<task-notification><task-id>bsh1</task-id><status>completed</status>"
        "<summary>Background command finished</summary></task-notification>"
    )
    (r,) = session_meta([_user("u1", quoted), _user("u2", shell)])["agent_results"]
    assert (r["final_context_tokens"], r["tool_uses"], r["duration_ms"]) == (
        98765,
        4000,
        9,
    )


def test_each_skill_points_at_the_turns_that_loaded_it():
    _, f = _finding()
    assert f["evidence"]["skills"]["ge"]["turns"] == [0, 0]


def test_a_shell_note_with_a_tool_use_id_is_not_kept():
    shell = (
        "<task-notification><task-id>bsh2</task-id><tool-use-id>t-bash</tool-use-id>"
        "<status>completed</status><summary>Background command finished</summary>"
        "</task-notification>"
    )
    recs = _records() + [_user("u8", shell)]
    assert all(r["agent_id"] != "bsh2" for r in session_meta(recs)["agent_results"])


def test_a_killed_continuation_records_its_status():
    killed = "<task-notification><task-id>bg1</task-id><status>killed</status></task-notification>"
    recs = _records() + [_user("u8", killed), _asst("a9", "m9", [])]
    meta = {**session_meta(recs), "session_id": "s"}
    bg = {
        s["tool_use_id"]: s
        for s in use(meta, list(iter_turns(recs)))[0]["evidence"]["spawns"]
    }["t3"]
    assert bg["status"] == "killed" and bg["runs"] == 1  # a status, not another run


def test_a_continuation_only_the_top_level_saw_is_added_to_a_nested_run():
    session, f = _finding()
    nested_note = (
        NOTE.replace("bg1", "nest1")
        .replace("<tool-use-id>t3</tool-use-id>", "<tool-use-id>tn</tool-use-id>")
        .replace("400", "900")
    )
    continued = (
        nested_note.replace("<tool-use-id>tn</tool-use-id>", "")
        .replace("900", "950")
        .replace("<tool_uses>7", "<tool_uses>1")
    )
    store = MemoryStore()
    store.sessions["s"] = {
        **session,
        "kind": "session",
        "agent_results": session["agent_results"]
        + session_meta([_user("u9", nested_note), _user("u10", continued)])[
            "agent_results"
        ],
    }
    sub_recs = [
        _user("v1", "go"),
        _asst("b1", "n1", [_tool("tn", "Agent", {"prompt": "dig", "run_in_background": True})]),
        _result("v2", "tn", {"agentId": "nest1", "status": "async_launched"}),
        _asst("b2", "n2", [{"type": "text", "text": "launched"}]),
        _user("v3", nested_note),  # the subagent's own copy of the first run
        _asst("b3", "n3", []),
    ]  # fmt: skip
    sub_meta = {**session_meta(sub_recs), "session_id": "agent-fg1"}
    store.sessions["agent-fg1"] = {**sub_meta, "kind": "subagent", "parent_id": "s"}
    sub = use(sub_meta, list(iter_turns(sub_recs)))[0]
    (nest,) = sub["evidence"]["spawns"]
    assert nest["runs"] == 1
    agg = aggregate("use", {"s": [f], "agent-fg1": [sub]}, store=store)
    gp = {r["type"]: r for r in agg["agents"]}["general-purpose"]
    assert gp["runs"] == 1 + 2  # bg1 once; nest1's own run plus the continuation, not 3


def test_since_keeps_a_subagent_with_its_session():
    from astern.tools import _findings_by_session

    store = MemoryStore()
    store.sessions["s"] = {"kind": "session", "ended_at": "2999-01-01T00:00:00Z"}
    store.sessions["agent-x"] = {"kind": "subagent", "parent_id": "s",
                                 "ended_at": "2000-01-01T00:00:00Z"}  # fmt: skip
    store.sessions["old"] = {"kind": "session", "ended_at": "2000-01-01T00:00:00Z"}
    store.sessions["agent-y"] = {"kind": "subagent", "parent_id": "old",
                                 "ended_at": "2999-01-01T00:00:00Z"}  # fmt: skip
    for sid in store.sessions:
        store.findings[f"use/{sid}"] = [{"kind": "use"}]
    got = _findings_by_session(store, "use", project=None, since_days=1)
    assert sorted(got) == ["agent-x", "s"]


@pytest.mark.parametrize("late_minutes, kept", [(5, True), (600, False)])
def test_since_keeps_a_session_whose_subagent_ended_just_after_it(late_minutes, kept):
    """A cut between the two ends keeps the whole family, or drops it whole (#111)."""
    from datetime import datetime, timedelta, timezone

    from astern.tools import _findings_by_session

    cut = datetime.now(timezone.utc) - timedelta(days=1)
    ends = {
        "s": cut - timedelta(minutes=2),
        "agent-late": cut + timedelta(minutes=late_minutes),
        "agent-later": cut - timedelta(minutes=1),
        "agent-early": cut - timedelta(minutes=30),
        "old": cut - timedelta(minutes=2),
    }
    store = MemoryStore()
    for sid, end in ends.items():
        store.sessions[sid] = {
            "parent_id": "s" if sid.startswith("agent") else None,
            "ended_at": end.isoformat(),
        }
        store.findings[f"use/{sid}"] = [{"kind": "use"}]
    store.sessions["damaged"] = {"ended_at": 7}  # it has no findings to list
    got = _findings_by_session(store, "use", project=None, since_days=1)
    assert sorted(got) == (
        ["agent-early", "agent-late", "agent-later", "s"] if kept else []
    )


def test_a_nested_spawn_s_failed_note_is_kept_by_its_agent_shaped_id():
    from astern.turns import agent_results

    failed = ("<task-notification><task-id>a0123456789abcdef</task-id>"
              "<tool-use-id>toolu_nested</tool-use-id><status>failed</status></task-notification>")  # fmt: skip
    shell = ("<task-notification><task-id>b7k2m9x1q</task-id>"
             "<tool-use-id>toolu_sh</tool-use-id><status>completed</status></task-notification>")  # fmt: skip
    got = agent_results([{"type": "user", "message": {"content": failed + shell}}])
    assert [(r["agent_id"], r["status"]) for r in got] == [
        ("a0123456789abcdef", "failed")
    ]


_FIGS = "<usage><subagent_tokens>70</subagent_tokens><tool_uses>7</tool_uses></usage>"


@pytest.mark.parametrize(
    "text, want",
    [
        (  # a cut-off result that quotes a closing tag and an opening one, without figures
            "<task-notification><task-id>a1111111111111111</task-id><tool-use-id>t1</tool-use-id>"
            "<result>I saw </task-notification>\n<task-notification><task-id>a9999999999999999</task-id>"
            "<tool-use-id>tq</tool-use-id> in the log, then it was cut "
            + _FIGS
            + "</task-notification>",
            [("a1111111111111111", "t1", 7)],
        ),
        (  # a whole note whose result quotes an unmatched <result> and such a pair
            "<task-notification><task-id>a2222222222222222</task-id><tool-use-id>t2</tool-use-id>"
            "<result>it reads <result> tags, e.g. </task-notification><task-notification>"
            "<task-id>a3333333333333333</task-id><tool-use-id>t3</tool-use-id></result>"
            + _FIGS
            + "</task-notification>",
            [("a2222222222222222", "t2", 7)],
        ),
    ],
)
def test_a_quoted_pair_of_tags_is_not_taken_for_the_next_note(text, want):
    from astern.turns import agent_results

    got = agent_results([{"type": "user", "message": {"content": text}}])
    assert [(r["agent_id"], r["tool_use_id"], r["tool_uses"]) for r in got] == want


def test_cut_off_notes_in_one_record_run_together_as_documented():
    from astern.turns import _notifications

    one = ("<task-notification><task-id>a1234567890abcdef</task-id><result>cut "
           + _FIGS + "</task-notification> ")  # fmt: skip
    # a cut-off note runs into the next (the docstring's limit, #111): one note, no error
    assert len(_notifications(one * 3000)) == 1


def _synced(tmp_path, *, meta_file, records=None):
    """A home with one session and the transcript of the subagent it spawned as ``t3``,
    synced; the session's records never name the subagent. Returns ``(store, sync, meta path)``."""
    from astern import tools

    parent = records or [r for r in _records() if r.get("uuid") not in ("u3", "u4")]
    project = tmp_path / ".claude" / "projects" / "p"
    subs = project / "s" / "subagents"
    subs.mkdir(parents=True)
    own = [_user("v1", "review"),
           _asst("b1", "n1", [{"type": "text", "text": "fine"}], {"input_tokens": 300, "output_tokens": 20})]  # fmt: skip
    for path, recs in ((project / "s.jsonl", parent), (subs / "agent-bg1.jsonl", own)):
        path.write_text("\n".join(json.dumps(r) for r in recs) + "\n")
    meta = subs / "agent-bg1.meta.json"
    if meta_file is not None:
        meta.write_text(meta_file)
    store = MemoryStore()

    def sync():
        return tools.sync(str(tmp_path / ".claude"), kinds="session,subagent", offline=True, store=store)  # fmt: skip

    sync()
    return store, sync, meta


def _by_type(store):
    rows = aggregate("use", {s: store.findings[f"use/{s}"] for s in store.sessions}, store=store)  # fmt: skip
    return {r["type"]: r for r in rows["agents"]}


SPAWNED_BY = json.dumps(
    {"toolUseId": "t3", "agentType": "reviewer", "parentAgentId": "fg1", "model": "x"}
)


def test_a_spawn_is_joined_to_its_transcript_by_the_subagents_meta_file(tmp_path):
    """astern#107: the session's records name no agent id for the spawn."""
    store, _, _ = _synced(tmp_path, meta_file=SPAWNED_BY)
    assert store.sessions["agent-bg1"]["spawned_by"] == {
        "tool_use_id": "t3",
        "agent_type": "reviewer",
        "parent_agent_id": "fg1",
    }
    row = _by_type(store)["reviewer"]
    assert (row["with_transcript"], row["tokens_in"], row["tokens_out"]) == (1, 300, 20)


@pytest.mark.parametrize("meta_file", [None, "{not json", "[]", '{"toolUseId": 3}'])
def test_without_a_readable_meta_file_the_join_is_the_transcripts(tmp_path, meta_file):
    store, _, _ = _synced(tmp_path, meta_file=meta_file)
    assert "spawned_by" not in store.sessions["agent-bg1"]
    assert _by_type(store)["general-purpose"]["with_transcript"] == 0
    # the launch result names the agent: joined as before
    store, _, _ = _synced(tmp_path / "2", meta_file=meta_file, records=_records())
    row = _by_type(store)["general-purpose"]
    assert (row["with_transcript"], row["runs"]) == (1, 1)


def test_a_meta_file_is_read_for_a_transcript_already_in_the_store(tmp_path):
    store, sync, meta = _synced(tmp_path, meta_file=None)
    meta.write_text(SPAWNED_BY)
    assert sync()["read"] == 0
    assert _by_type(store)["reviewer"]["with_transcript"] == 1


def test_a_note_that_names_only_the_agent_counts_once_the_meta_file_names_it(tmp_path):
    bare = NOTE.replace("<tool-use-id>t3</tool-use-id>", "")
    records = [r for r in _records() if r.get("uuid") != "u3"]
    next(r for r in records if r.get("uuid") == "u4")["message"]["content"] = bare
    store, _, _ = _synced(tmp_path, meta_file=SPAWNED_BY, records=records)
    row = _by_type(store)["reviewer"]
    assert (row["runs"], row["median_final_context_tokens"]) == (1, 400)
    # and once only when the launch names the agent too
    store, _, _ = _synced(tmp_path / "2", meta_file=SPAWNED_BY, records=_records())
    assert _by_type(store)["reviewer"]["runs"] == 1


def _add_subagent(tmp_path, agent, tokens, meta):
    subs = tmp_path / ".claude" / "projects" / "p" / "s" / "subagents"
    own = [_user("w1", "x"), _asst("c1", "o1", [{"type": "text", "text": "y"}], {"input_tokens": tokens, "output_tokens": 1})]  # fmt: skip
    (subs / f"{agent}.jsonl").write_text("\n".join(json.dumps(r) for r in own) + "\n")
    (subs / f"{agent}.meta.json").write_text(meta)


def test_the_transcripts_own_agent_id_goes_before_a_meta_file(tmp_path):
    store, sync, meta = _synced(tmp_path, meta_file=None, records=_records())
    _add_subagent(tmp_path, "agent-other", 9000, SPAWNED_BY)
    sync()
    row = _by_type(store)["general-purpose"]
    assert (row["with_transcript"], row["tokens_in"]) == (1, 300)


def test_a_call_two_meta_files_claim_is_joined_to_neither(tmp_path):
    store, sync, _ = _synced(tmp_path, meta_file=SPAWNED_BY)
    _add_subagent(tmp_path, "agent-other", 9000, SPAWNED_BY)
    sync()
    assert _by_type(store)["general-purpose"]["with_transcript"] == 0


def test_another_calls_note_is_not_counted_again_through_the_meta_file(tmp_path):
    records = [r for r in _records() if r.get("uuid") != "u3"]
    note = next(r for r in records if r.get("uuid") == "u4")["message"]
    note["content"] = NOTE.replace("t3", "t9")
    store, _, _ = _synced(tmp_path, meta_file=SPAWNED_BY, records=records)
    assert _by_type(store)["reviewer"]["runs"] == 0


@pytest.mark.parametrize(
    "agent_type", ['"' + "x" * 5000 + '"', '"\\ud800"', "[" * 200_000]
)
def test_a_meta_value_that_is_no_name_is_left_out(tmp_path, agent_type):
    meta_file = '{"toolUseId": "t3", "agentType": ' + agent_type + "}"
    store, _, _ = _synced(tmp_path, meta_file=meta_file)
    spawn = store.sessions["agent-bg1"].get("spawned_by") or {}
    assert "agent_type" not in spawn


def test_what_a_meta_file_said_stays_when_a_later_copy_has_none(tmp_path):
    store, sync, meta = _synced(tmp_path, meta_file=SPAWNED_BY)
    meta.rename(meta.with_suffix(".gone"))
    transcript = meta.parent / "agent-bg1.jsonl"
    transcript.write_text(transcript.read_text() + json.dumps(_user("v9", "more")) + "\n")
    assert sync()["read"] == 1
    assert store.sessions["agent-bg1"]["spawned_by"]["tool_use_id"] == "t3"


def test_a_damaged_stored_record_is_written_again(tmp_path):
    from astern.tools import _stored_spawned_by

    class Damaged:
        class sessions:
            @staticmethod
            def get(key):
                raise json.JSONDecodeError("cut short", "", 0)

    assert _stored_spawned_by(Damaged, "agent-bg1") == {}


def test_an_agent_the_transcript_names_for_another_call_is_not_counted_twice(tmp_path):
    named_by = SPAWNED_BY.replace("t3", "t1")  # t3's launch names bg1, its file says t1
    store, _, _ = _synced(tmp_path, meta_file=named_by, records=_records())
    plain, _, _ = _synced(tmp_path / "2", meta_file=None, records=_records())

    def totals(st):
        rows = _by_type(st).values()
        return sum(r["runs"] for r in rows), sum(r["with_transcript"] for r in rows)

    assert totals(store) == totals(plain)


def test_a_call_a_fork_repeats_from_its_parent_is_counted_once(tmp_path):
    store, sync, meta = _synced(tmp_path, meta_file=SPAWNED_BY)
    transcript = meta.parent / "agent-bg1.jsonl"
    parent = [r for r in _records() if r.get("uuid") not in ("u3", "u4")]
    copied = "\n".join(json.dumps(r) for r in parent) + "\n"
    transcript.write_text(copied + transcript.read_text())
    before = _by_type(store)
    sync()
    after = _by_type(store)
    assert sum(r["with_transcript"] for r in after.values()) == 1
    assert set(after) == set(before)  # the repeated call has the type the file gives


def _nested_call_store(*, holders, parent="pp"):
    """A store where subagent ``nest1`` was spawned by a call ``tn`` of subagent ``pp``
    (*parent*, as its meta file says), and each of *holders* holds that call; only ``pp`` has
    the note with the run's figures. Returns ``(store, findings by session)``."""
    session, top = _finding()
    note = (
        NOTE.replace("bg1", "nest1")
        .replace("<tool-use-id>t3</tool-use-id>", "")
        .replace("400", "900")
    )
    call = [
        _user("v1", "go"),
        _asst("b1", "n1", [_tool("tn", "Agent", {"prompt": "dig", "subagent_type": "digger"})]),
    ]  # fmt: skip
    store, found = MemoryStore(), {"s": [top]}
    store.sessions["s"] = {**session, "kind": "session"}
    for agent in holders:
        records = [*call, _user("v2", note)] if agent == "pp" else call
        meta = {
            **session_meta(records),
            "session_id": f"agent-{agent}",
            "kind": "subagent",
            "parent_id": "s",
        }
        store.sessions[f"agent-{agent}"] = meta
        found[f"agent-{agent}"] = use(meta, list(iter_turns(records)))
    spawn = {"tool_use_id": "tn", "agent_type": "digger"}
    if parent:
        spawn["parent_agent_id"] = parent
    store.sessions["agent-nest1"] = {
        "kind": "subagent",
        "parent_id": "s",
        "spawned_by": spawn,
    }
    return store, found


@pytest.mark.parametrize("fork", ["fork", "zfork"])  # read before and after the parent
def test_a_nested_call_a_fork_holds_too_is_joined_in_its_parent(fork):
    """astern#132: only the parent's transcript has the note with the run's figures."""
    store, found = _nested_call_store(holders=["pp", fork])
    reports = [
        aggregate("use", dict(order), store=store)
        for order in (found.items(), reversed(found.items()))
    ]
    assert reports[0] == reports[1]
    row = {r["type"]: r for r in reports[0]["agents"]}["digger"]
    assert (row["runs"], row["finished"]) == (1, 1)
    assert row["median_final_context_tokens"] == 900


def test_a_nested_call_is_joined_in_the_fork_when_its_parent_is_not_in_the_store():
    store, found = _nested_call_store(holders=["fork"])
    store.turns["agent-nest1"] = [{"usage": {"input_tokens": 500, "output_tokens": 40}}]
    row = {r["type"]: r for r in aggregate("use", found, store=store)["agents"]}
    assert row["digger"]["with_transcript"] == 1


@pytest.mark.parametrize("fork", ["fork", "zfork"])
@pytest.mark.parametrize("parent", [None, "elsewhere"])
def test_without_a_named_parent_the_call_is_joined_where_its_note_is(fork, parent):
    store, found = _nested_call_store(holders=["pp", fork], parent=parent)
    there, back = dict(found.items()), dict(reversed(found.items()))
    report = aggregate("use", there, store=store)
    assert report == aggregate("use", back, store=store)
    assert {r["type"]: r["runs"] for r in report["agents"]}["digger"] == 1


@pytest.mark.parametrize("change", [{"tool_use_id": "other"}, {"agent_id": "other"}])
def test_a_parent_that_does_not_hold_the_call_leaves_it_to_the_fork(change):
    store, found = _nested_call_store(holders=["pp", "fork"])
    found["agent-pp"][0]["evidence"]["spawns"][0].update(change)
    store.turns["agent-nest1"] = [{"usage": {"input_tokens": 500, "output_tokens": 40}}]
    rows = aggregate("use", found, store=store)["agents"]
    assert {r["type"]: r["with_transcript"] for r in rows}["digger"] == 1


@pytest.mark.parametrize("stored", ["zz", [1], 3])
def test_a_stored_spawn_that_is_no_mapping_is_not_carried_over(stored):
    from types import SimpleNamespace

    from astern.report import _spawned
    from astern.tools import _stored_spawned_by

    session = {"spawned_by": stored, "parent_id": "s"}
    store = SimpleNamespace(sessions={"agent-x": session, "subagent:x": session})
    assert _stored_spawned_by(store, "agent-x") == {}
    assert _spawned(store) == {}
