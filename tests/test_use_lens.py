"""The ``use`` lens and its report: skills loaded, sub-agents spawned, their cost."""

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
        _user("u1", "<command-name>/ge</command-name> <command-args>42</command-args>"),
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
    notes = [r for r in session_meta(recs)["agent_results"] if r["source"] == "notification"]
    assert [(r["tool_use_id"], r["total_tokens"]) for r in notes] == [("t3", 400)]


def test_lens_counts_skills_and_joins_spawns_to_their_results():
    _, f = _finding()
    ev = f["evidence"]
    assert ev["skills"] == {"compact": {"tool": 0, "command": 1}, "ge": {"tool": 1, "command": 1}}
    spawns = {s["tool_use_id"]: s for s in ev["spawns"]}
    assert spawns["t2"]["type"] == "Explore" and spawns["t2"]["total_tokens"] == 300
    assert spawns["t2"]["duration_ms"] == 20000 and spawns["t2"]["turn_index"] == 0
    # a background spawn: agent id from the launch, figures from the later notification
    bg = spawns["t3"]
    assert bg["type"] == "general-purpose" and bg["agent_id"] == "bg1"
    assert (bg["total_tokens"], bg["tool_uses"], bg["status"]) == (400, 7, "completed")
    assert ev["own_tokens"] == 4 * 110


def test_finding_holds_metadata_only():
    _, f = _finding()
    text = repr(f)
    for leaked in ("secret", "find it", "review", "long text", "42"):
        assert leaked not in text, leaked


def test_report_per_skill_per_type_and_never_loaded():
    session, f = _finding()
    store = MemoryStore()
    store.sessions["s"] = session
    # the background spawn's own transcript was synced: in/out come from it
    store.turns["agent-bg1"] = [{"usage": {"input_tokens": 50, "cache_read_input_tokens": 250, "output_tokens": 20}}]
    agg = aggregate("use", {"s": [f]}, store=store)
    assert agg["skills"] == [{"skill": "ge", "sessions": 1, "by_tool": 1, "by_command": 1}]
    assert agg["listed_never_loaded"] == ["deslop", "never-used"]
    assert agg["listing_size"]["median"] == 3
    rows = {r["type"]: r for r in agg["agents"]}
    assert rows["Explore"]["reported_tokens"] == 300 and rows["Explore"]["with_transcript"] == 0
    gp = rows["general-purpose"]
    assert (gp["tokens_in"], gp["tokens_out"], gp["with_transcript"]) == (300, 20, 1)
    assert gp["median_duration_s"] == 60
    # share: the spawn's tokens over the session's own plus every spawn's
    family = 440 + 300 + 320
    assert abs(gp["median_share_of_session"] - 320 / family) < 1e-9
    text = render("use", {"s": [f]}, store=store)
    assert "| ge | 1 | 1 | 1 |" in text and "`never-used`" in text and "compact" not in text


def test_report_on_sessions_without_use_findings_is_empty_not_broken():
    agg = aggregate("use", {"s": []}, store=MemoryStore())
    assert agg["skills"] == [] and agg["agents"] == [] and agg["listing_size"]["n"] == 0
    assert "none" in render("use", {"s": []}, store=MemoryStore())
