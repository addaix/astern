"""``hooks``: which hooks fired in a session, and whether the session acted on the ones that blocked.

Hooks are the strongest rung for changing an agent's behaviour, and the hooks keep
(or do not keep) their own logs. The transcript already records what they did, so this
lens needs no log: it reads the observations :func:`astern.turns._hooks` puts on each turn
(``Stop`` summary lines, ``hook_success``, ``hook_blocking_error`` and
``hook_additional_context`` attachments) and tallies them per hook.

One ``hooks`` finding per session with hook activity: per hook label, how often it was
seen to fire, block, or add context, and when. One ``hook_block`` finding per block (capped):
the message the agent was shown, and ``acted`` — a hint, not a proof: did a command or path
the message put in backticks (a multi-word ``priv branches tidy ...``) appear in the tool calls that followed,
in the same turn or the next two (``None``: the message named nothing to look for).

A hook that runs and prints nothing leaves no record outside a ``Stop`` summary, so counts for
other events are a lower bound ("seen", not "fired").

>>> hook_label('[ -f "$HOME/.claude/hooks/fe_recall.py" ] && /usr/bin/python3 "$HOME/.claude/hooks/fe_recall.py" || true')
'fe_recall.py'
>>> hook_label('crowsnest hook stop')
'crowsnest hook stop'
>>> _spans('Run `priv branches tidy --apply` now, then `ls` on `main-branch`')
['priv branches tidy --apply']
"""

from __future__ import annotations

import re
from typing import Any

from astern.lenses import finding, lens

#: Backticked spans shorter than this name nothing worth looking for in later tool calls.
MIN_SPAN_CHARS = 6
#: Leading words of a span that must reappear in a later tool call for "acted".
SPAN_WORDS = 3
#: How many turns after the block (the same turn included) the action may appear in.
ACT_WINDOW_TURNS = 3
MAX_BLOCK_FINDINGS = 20
BLOCK_TEXT_CHARS = 240
COMMAND_CHARS = 200

_SCRIPT = re.compile(r"[\w.\-]+\.(?:py|sh|js|ts|mjs|rb|pl)\b")
_SPAN = re.compile(r"`([^`\n]+)`")


def hook_label(command: str, name: str = "") -> str:
    """A short, stable name for a hook: its script's file name, else the command's start."""
    scripts = _SCRIPT.findall(command or "")
    if scripts:
        return scripts[0]
    return (command or name or "?").strip()[:60]


def _spans(text: str) -> list[str]:
    # only commands (several words): a bare branch or file name reappears in later calls by chance
    return [
        s
        for s in _SPAN.findall(text or "")
        if len(s) >= MIN_SPAN_CHARS and len(s.split()) > 1
    ]


def _key(span: str) -> str:
    return " ".join(span.split()[:SPAN_WORDS]).lower()


def _acted(hook: dict[str, Any], turns: list[dict[str, Any]], at: int) -> bool | None:
    keys = [_key(s) for s in _spans(hook.get("text", ""))]
    if not keys:
        return None
    for j in range(at, min(len(turns), at + ACT_WINDOW_TURNS)):
        tools = turns[j].get("tools") or []
        for tool in tools[hook.get("pos", 0) if j == at else 0 :]:
            text = (tool.get("input_text") or tool.get("digest") or "").lower()
            if any(k in " ".join(text.split()) for k in keys):
                return True
    return False


@lens("hooks", version=1, kind="H")
def hooks(
    session: dict[str, Any], turns: list[dict[str, Any]], **ctx: Any
) -> list[dict[str, Any]]:
    """Which hooks were seen firing, blocking or adding context, and whether blocks were acted on."""
    seen: dict[str, dict[str, Any]] = {}
    blocks: list[dict[str, Any]] = []
    for i, t in enumerate(turns):
        for h in t.get("hooks") or []:
            label = hook_label(h.get("command", ""), h.get("name", ""))
            row = seen.setdefault(
                label,
                {
                    "event": h.get("event", ""),
                    "command": (h.get("command") or "")[:COMMAND_CHARS],
                    "fired": 0,
                    "blocked": 0,
                    "context": 0,
                    "first": h.get("at", ""),
                    "last": h.get("at", ""),
                },
            )
            kind = h["kind"]
            if kind == "fired":
                row["fired"] += 1
                if h.get("context"):
                    row["context"] += 1
            elif kind == "blocked":
                row["blocked"] += 1
                # a Stop hook always leaves a summary line (counted above); other events do not
                if h.get("event") != "Stop":
                    row["fired"] += 1
                blocks.append((label, i, t, h))
            elif kind == "context":
                row["context"] += 1
            row["last"] = h.get("at") or row["last"]
    if not seen:
        return []
    out = [finding("hooks", session, kind="hooks", evidence={"hooks": seen})]
    for label, i, t, h in blocks[:MAX_BLOCK_FINDINGS]:
        out.append(
            finding(
                "hooks",
                session,
                kind="hook_block",
                turn=t,
                label=label,
                text=(h.get("text") or "")[:BLOCK_TEXT_CHARS],
                evidence={
                    "event": h.get("event", ""),
                    "acted": _acted(h, turns, i),
                    "at": h.get("at", ""),
                },
            )
        )
    return out
