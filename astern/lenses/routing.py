"""``routing``: when the owner asked a question of kind K, what answered it?

Per matching owner prompt, one finding: the tools of that turn **and its continuation turns**
(background agents' results arrive as separate non-human turns, until the next human prompt),
split into *expected* commands (the purpose-built ones for that kind) and *improvised* ones
(raw ``gh``, inline Python, ad hoc file reads), plus the next human prompt as the only evidence
of whether the answer was accepted. Deterministic: whether the ask was real or the answer
accepted is a judgement this lens leaves to the reader, with the evidence in hand.

Three seams, all through ``ctx`` so the same lens serves any fleet:

- ``kinds``: ``{kind: regex}`` over human prompts (default :data:`DFLT_KINDS`);
- ``expected``: ``{kind: regex}`` over a tool's name and digest (default :data:`DFLT_EXPECTED`);
- ``improvised``: one regex over the same (default :data:`DFLT_IMPROVISED`).

>>> from astern.turns import iter_turns
>>> recs = [
...   {"type": "user", "uuid": "u1", "sessionId": "s", "cwd": "/p", "timestamp": "t0",
...    "message": {"role": "user", "content": "what needs me right now?"}},
...   {"type": "assistant", "uuid": "a1", "sessionId": "s", "message": {"id": "m1", "model": "x",
...    "usage": {}, "content": [{"type": "tool_use", "id": "t1", "name": "Bash",
...    "input": {"command": "gh issue list"}}]}},
...   {"type": "user", "uuid": "u2", "sessionId": "s", "message": {"role": "user", "content":
...    [{"type": "tool_result", "tool_use_id": "t1", "is_error": False, "content": "ok"}]}},
... ]
>>> f = routing({"session_id": "s"}, list(iter_turns(recs)))[0]
>>> f["label"], f["evidence"]["expected_used"], f["evidence"]["improvised"]
('attention', False, ['Bash: gh issue list'])
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from astern.lenses import finding, lens
from astern.turns import BRIEF_MARKERS, is_human_prompt

DFLT_KINDS = {
    "attention": r"what (needs|do i owe|is blocked|am i blocked)|what('s| is| are) (my )?(sessions|agents) doing|anything waiting on me",
}
DFLT_EXPECTED = {"attention": r"\b(ol|openloops|crowsnest)\b"}
DFLT_IMPROVISED = r"^(Bash: )?(gh|python3?|jq|cat|rg|grep|tail|head)\b"
PROMPT_CHARS = 300


def _label(tool: Mapping[str, Any]) -> str:
    return f"{tool.get('name', '')}: {tool.get('digest', '')}".strip()


@lens("routing", version=1, kind="H")
def routing(
    session: dict[str, Any], turns: list[dict[str, Any]], **ctx: Any
) -> list[dict[str, Any]]:
    """For each owner question of a configured kind, the commands that answered it."""
    kinds = {
        k: re.compile(v, re.IGNORECASE)
        for k, v in (ctx.get("kinds") or DFLT_KINDS).items()
    }
    expected = {
        k: re.compile(v) for k, v in (ctx.get("expected") or DFLT_EXPECTED).items()
    }
    improvised = re.compile(ctx.get("improvised") or DFLT_IMPROVISED)
    markers = tuple(ctx.get("brief_markers") or BRIEF_MARKERS)
    human = [is_human_prompt(t.get("user_prompt") or "", markers=markers) for t in turns]
    out = []
    for i, turn in enumerate(turns):
        if not human[i]:
            continue
        prompt = turn.get("user_prompt") or ""
        matched = [k for k, rx in kinds.items() if rx.search(prompt)]
        if not matched:
            continue
        j = i + 1
        scope = [turn]
        while j < len(turns) and not human[j]:
            scope.append(turns[j])
            j += 1
        labels = [_label(t) for tt in scope for t in tt.get("tools") or []]
        nxt = turns[j].get("user_prompt", "")[:PROMPT_CHARS] if j < len(turns) else None
        for kind in matched:
            rx = expected.get(kind)
            used = [l for l in labels if rx and rx.search(l)]
            out.append(
                finding(
                    "routing", session, kind="routing", label=kind, turn=turn,
                    text=prompt[:PROMPT_CHARS],
                    evidence={
                        "tools": labels,
                        "expected_used": bool(used),
                        "expected": used,
                        "improvised": [l for l in labels if improvised.search(l) and l not in used],
                        "next_prompt": nxt,
                        "continuation_turns": len(scope) - 1,
                    },
                )
            )  # fmt: skip
    return out
