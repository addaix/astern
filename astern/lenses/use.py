"""``use``: which skills a session loaded and which sub-agents it spawned, at what cost.

One finding per session, kind ``use``, metadata only (names, types, counts, tokens,
times; never a prompt or a file's content):

``skills``         ``{name: {"tool": n, "command": n}}``: loads by the ``Skill`` tool
                   (the model chose it) and slash commands the person typed. A slash
                   command is a skill load only when its name is a skill; the
                   cross-session report decides that from the listings and the tool loads.
``skills_listed``  how many skills were listed at start (the ``skill_listing``
                   attachment), to relate use to listing size; the names stay in the
                   session meta, where the report finds the listed skills nobody loads.
``spawns``         one entry per ``Agent``/``Task`` call: its type, the turn that spawned
                   it, and what Claude Code reported of its runs (tool uses and duration
                   summed over runs, the last run's final context size), from the session
                   meta's ``agent_results``: a background spawn's figures arrive later in
                   a ``<task-notification>``, joined by tool-use id, and a ``SendMessage``
                   continuation's by agent id. An agent id the transcript never gives is
                   added by the report, from the subagent's own meta file.
``own_tokens``     the session's own tokens (every usage kind), so a spawn's share of the
                   whole can be computed.

This lens owns skill loads and subagent spawns; the ``tooling`` lens
(:mod:`astern.lenses.tooling`) keeps only raw tool-call tallies of them beside the other
tools. Cross-session, :mod:`astern.report` turns these into per-skill and per-type tables. What
a spawn *spent* (in/out tokens, its share of the session) comes only from its own
transcript, when ``sync`` read the subagents too (``--kinds session,subagent``): Claude
Code's own figure is the size of the run's last call, not a sum.

>>> from astern.turns import iter_turns
>>> recs = [
...   {"type": "user", "uuid": "u1", "sessionId": "s", "cwd": "/p/x", "timestamp": "t0",
...    "message": {"role": "user", "content": "<command-name>/ge</command-name>"}},
...   {"type": "assistant", "uuid": "a1", "sessionId": "s", "message": {"id": "m1", "model": "x",
...    "usage": {"input_tokens": 10}, "content": [
...     {"type": "tool_use", "id": "t1", "name": "Skill", "input": {"skill": "ge"}},
...     {"type": "tool_use", "id": "t2", "name": "Agent", "input": {"subagent_type": "Explore"}}]}},
...   {"type": "user", "uuid": "u2", "sessionId": "s", "toolUseResult": {"agentId": "ab",
...    "agentType": "Explore", "status": "completed", "totalTokens": 90, "totalDurationMs": 5000},
...    "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t2"}]}},
... ]
>>> from astern.turns import session_meta
>>> f = use({**session_meta(recs), "session_id": "s"}, list(iter_turns(recs)))[0]
>>> f["evidence"]["skills"], f["evidence"]["own_tokens"]
({'ge': {'tool': 1, 'command': 1, 'turns': [0, 0]}}, 10)
>>> [(s["type"], s["final_context_tokens"], s["duration_ms"]) for s in f["evidence"]["spawns"]]
[('Explore', 90, 5000)]
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from astern.items import TOKEN_KEYS
from astern.lenses import finding, lens
from astern.turns import AGENT_TOOLS, DFLT_AGENT_TYPE


def merge_result(spawn: dict[str, Any], result: dict[str, Any]) -> None:
    """Fold one result into its spawn. A launch gives the agent id; each run's result
    (the foreground result, or a notification, one more per ``SendMessage``
    continuation) adds its tool uses and duration; the final context and the status
    are the latest run's."""
    for k in ("agent_id", "model", "status"):
        if result.get(k):
            spawn[k] = result[k]
    if result.get("agent_type") and not spawn.get("type_from_input"):
        spawn["type"] = result["agent_type"]
    ran = False
    for k in ("tool_uses", "duration_ms"):
        if result.get(k) is not None:
            spawn[k] = (spawn.get(k) or 0) + int(result[k])
            ran = True
    if result.get("final_context_tokens") is not None:
        spawn["final_context_tokens"] = int(result["final_context_tokens"])
        ran = True
    spawn["runs"] += int(ran)


@lens("use", version=1, kind="H")
def use(
    session: dict[str, Any], turns: list[dict[str, Any]], **ctx: Any
) -> list[dict[str, Any]]:
    """Skills loaded and sub-agents spawned, with what Claude Code reported of each run."""
    skills: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"tool": 0, "command": 0, "turns": []}
    )
    spawns: dict[str, dict[str, Any]] = {}
    own = 0
    for t in turns:
        usage = t.get("usage") or {}
        own += sum(int(usage.get(k) or 0) for k in TOKEN_KEYS)
        for name in t.get("commands") or []:
            skills[name]["command"] += 1
            skills[name]["turns"].append(t.get("index"))
        for tc in t.get("tools") or []:
            if tc.get("name") == "Skill" and tc.get("digest"):
                skills[tc["digest"]]["tool"] += 1
                skills[tc["digest"]]["turns"].append(t.get("index"))
            elif tc.get("name") in AGENT_TOOLS:
                typ = tc.get("subagent_type") or ""
                spawns[tc.get("id") or f"anon{len(spawns)}"] = {
                    "type": typ or DFLT_AGENT_TYPE,
                    "type_from_input": bool(typ),
                    "tool_use_id": tc.get("id") or "",
                    "turn_index": t.get("index"),
                    "at": t.get("timestamp") or "",
                    "agent_id": "",
                    "status": "",
                    "runs": 0,
                    "final_context_tokens": None,
                    "tool_uses": None,
                    "duration_ms": None,
                    "model": "",
                }
    by_agent: dict[str, dict[str, Any]] = {}
    for r in session.get("agent_results") or []:  # in transcript order: launch first
        spawn = spawns.get(r.get("tool_use_id") or "") or by_agent.get(
            r.get("agent_id") or ""
        )
        if spawn is None:
            continue  # a SendMessage to an agent this transcript did not spawn
        merge_result(spawn, r)
        if spawn.get("agent_id"):
            by_agent[spawn["agent_id"]] = spawn
    for s in spawns.values():
        s.pop("type_from_input", None)
    listing = session.get("skill_listing") or {}
    ev = {
        "skills": {k: dict(v) for k, v in sorted(skills.items())},
        # the count only: the names stay in the session meta, read by the report
        "skills_listed": listing.get("count"),
        "spawns": list(spawns.values()),
        "own_tokens": int(own),
    }
    return [finding("use", session, kind="use", evidence=ev)]
