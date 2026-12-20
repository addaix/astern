"""``use``: which skills a session loaded and which sub-agents it spawned, at what cost.

One finding per session, kind ``use``, metadata only (names, types, counts, tokens,
times; never a prompt or a file's content):

``skills``         ``{name: {"tool": n, "command": n}}``: loads by the ``Skill`` tool
                   (the model chose it) and slash commands the person typed. A slash
                   command is a skill load only when its name is a skill; the
                   cross-session report decides that from the listings and the tool loads.
``skill_listing``  how many skills were listed at start (the ``skill_listing``
                   attachment), and their names, to relate use to listing size and find
                   the listed skills nobody loads.
``spawns``         one entry per ``Agent``/``Task`` call: its type, the turn that spawned
                   it, and what Claude Code reported when it finished (tokens, tool uses,
                   duration), from the session meta's ``agent_results``: a background
                   spawn's figures arrive later in a ``<task-notification>``, joined by
                   the tool-use id.
``own_tokens``     the session's own tokens (every usage kind), so a spawn's share of the
                   whole can be computed.

Cross-session, :mod:`astern.report` turns these into per-skill and per-type tables; a
spawn's real in/out tokens come from its own transcript when ``sync`` read the
subagents too (``--kinds session,subagent``).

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
({'ge': {'tool': 1, 'command': 1}}, 10)
>>> [(s["type"], s["total_tokens"], s["duration_ms"]) for s in f["evidence"]["spawns"]]
[('Explore', 90, 5000)]
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from astern.items import TOKEN_KEYS
from astern.lenses import finding, lens

AGENT_TOOLS = ("Agent", "Task")
#: The type Claude Code runs when a spawn names none.
DFLT_AGENT_TYPE = "general-purpose"
_RESULT_FIELDS = ("agent_id", "status", "total_tokens", "tool_uses", "duration_ms", "model")


def _merge_result(spawn: dict[str, Any], result: dict[str, Any]) -> None:
    """Fill a spawn from a result; a later, fuller result (the notification after a
    background launch) wins over an earlier one, never a blank over a value."""
    for k in _RESULT_FIELDS:
        v = result.get(k)
        if v not in (None, ""):
            spawn[k] = v
    if result.get("agent_type") and not spawn.get("type_from_input"):
        spawn["type"] = result["agent_type"]


@lens("use", version=1, kind="H")
def use(
    session: dict[str, Any], turns: list[dict[str, Any]], **ctx: Any
) -> list[dict[str, Any]]:
    """Skills loaded and sub-agents spawned, with their reported tokens and times."""
    skills: dict[str, dict[str, int]] = defaultdict(lambda: {"tool": 0, "command": 0})
    spawns: dict[str, dict[str, Any]] = {}
    own = 0
    for t in turns:
        usage = t.get("usage") or {}
        own += sum(int(usage.get(k) or 0) for k in TOKEN_KEYS)
        for name in t.get("commands") or []:
            skills[name]["command"] += 1
        for tc in t.get("tools") or []:
            if tc.get("name") == "Skill" and tc.get("digest"):
                skills[tc["digest"]]["tool"] += 1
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
                    "total_tokens": None,
                    "tool_uses": None,
                    "duration_ms": None,
                    "model": "",
                }
    for r in session.get("agent_results") or []:
        if r.get("tool_use_id") in spawns:
            _merge_result(spawns[r["tool_use_id"]], r)
    for s in spawns.values():
        s.pop("type_from_input", None)
    listing = session.get("skill_listing") or None
    ev = {
        "skills": {k: dict(v) for k, v in sorted(skills.items())},
        "skill_listing": listing,
        "spawns": list(spawns.values()),
        "own_tokens": int(own),
    }
    return [finding("use", session, kind="use", evidence=ev)]
