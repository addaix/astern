"""From raw transcript records to one record per user→assistant turn, plus session meta.

The turn record is the unit every lens works on. Its shape is the one ``priv``'s
``claude_transcripts`` established and ``ir`` indexes, extended with what the mining
lenses need and the indexer did not: the tool calls of the turn (name, a short
digest of the input, whether the result was an error), the ``system`` records that
fell inside the turn (``turn_duration``, ``compact_boundary``), the injected (``isMeta``)
user records that did (``injected``: another session's message, a task notification, each
with the time of the work before it), and API usage
de-duplicated by ``message.id`` (one API turn spans several ``assistant`` lines that
repeat the same ``usage``; summing per line overcounts by an order of magnitude).

>>> recs = [
...   {"type": "user", "uuid": "u1", "sessionId": "s", "cwd": "/p/x", "timestamp": "t0",
...    "message": {"role": "user", "content": "fix the bug"}},
...   {"type": "assistant", "uuid": "a1", "sessionId": "s", "message": {"id": "m1",
...    "model": "claude-x", "usage": {"input_tokens": 10, "output_tokens": 5},
...    "content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "pytest"}}]}},
...   {"type": "user", "uuid": "u2", "sessionId": "s", "message": {"role": "user",
...    "content": [{"type": "tool_result", "tool_use_id": "t1", "is_error": True, "content": "boom"}]}},
...   {"type": "assistant", "uuid": "a2", "sessionId": "s", "message": {"id": "m2",
...    "model": "claude-x", "usage": {"input_tokens": 20, "output_tokens": 7},
...    "content": [{"type": "text", "text": "Fixed."}]}},
... ]
>>> t = list(iter_turns(recs))[0]
>>> t["index"], t["user_prompt"], t["assistant_summary"], t["n_errors"]
(0, 'fix the bug', 'Fixed.', 1)
>>> t["tools"][0]["name"], t["tools"][0]["is_error"], t["usage"]["input_tokens"]
('Bash', True, 30)
>>> t["tools"][0]["input_text"], t["tools"][0]["input_chars"]
('pytest', 6)
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

#: XML-ish wrapper tags the CLI logs around non-prose user lines — slash-command
#: echoes, local-command stdout, injected reminders. Stripped from the *user prompt*
#: so it carries the human's words, not tooling noise.
WRAPPER_TAGS = (
    "command-name",
    "command-message",
    "command-args",
    "local-command-stdout",
    "local-command-stderr",
    "local-command-caveat",
    "bash-input",
    "bash-stdout",
    "bash-stderr",
    "system-reminder",
    "user-prompt-submit-hook",
    "task-notification",
)
_WRAPPER_PAIR_RE = re.compile(
    r"<(" + "|".join(WRAPPER_TAGS) + r")\b[^>]*>.*?</\1>", re.DOTALL
)
_WRAPPER_TAG_RE = re.compile(r"</?(?:" + "|".join(WRAPPER_TAGS) + r")\b[^>]*>")

#: Which ``system`` subtypes are kept on the turn record (others are counted only).
KEPT_SYSTEM_SUBTYPES = (
    "turn_duration",
    "compact_boundary",
    "away_summary",
    "stop_hook_summary",
)

#: Session-level records that are worth keeping as metadata, keyed by their type.
META_TYPES = (
    "ai-title",
    "custom-title",
    "agent-name",
    "pr-link",
    "cost-state",
    "permission-mode",
    "worktree-state",
    "frame-link",
    "bridge-session",
)

DIGEST_CHARS = 200

#: The tools that spawn a subagent, and the type Claude Code runs when a spawn names none.
AGENT_TOOLS = ("Agent", "Task")
DFLT_AGENT_TYPE = "general-purpose"

#: How much of a tool's full input text (a Bash command, a Write's content) to keep
#: verbatim on the turn record. Big enough for real scripts, capped so one pasted
#: blob can't blow up the store.
MAX_INPUT_TEXT_CHARS = 20000


def clean_prompt(text: str) -> str:
    """Strip CLI wrapper tags (and their content) from a user line → prose only.

    >>> clean_prompt('<system-reminder>x</system-reminder> hello  world')
    'hello world'
    """
    text = _WRAPPER_PAIR_RE.sub(" ", text)
    text = _WRAPPER_TAG_RE.sub(" ", text)
    return " ".join(text.split()).strip()


def _content(msg: Mapping[str, Any]) -> Any:
    return (msg.get("message") or {}).get("content")


def _text_blocks(content: Any) -> list[str]:
    if isinstance(content, str):
        return [content] if content.strip() else []
    if isinstance(content, list):
        return [
            b["text"]
            for b in content
            if isinstance(b, dict) and b.get("type") == "text" and b.get("text")
        ]
    return []


def _blocks(msg: Mapping[str, Any], kind: str) -> list[dict[str, Any]]:
    c = _content(msg)
    if not isinstance(c, list):
        return []
    return [b for b in c if isinstance(b, dict) and b.get("type") == kind]


#: Openings and phrases that mark a "user" prompt as written by an agent or the harness, not by a
#: person: a dispatch brief's reply contract, a relayed cross-session message, a background
#: task's result. Pass your own with ``markers=``; matching is by substring on the cleaned prompt.
BRIEF_MARKERS = (
    "Reply in at most five lines",
    "<task-notification",
    "<cross-session-message",
    "[Message from",
    "status request from",
)


def is_human_prompt(prompt: str, *, markers: tuple[str, ...] = BRIEF_MARKERS) -> bool:
    """Did a person write this prompt, as opposed to a dispatch brief or a relayed message?

    Spawned sessions' first prompts and relayed messages are ``user`` records too; counting
    them as questions inflates every question-shaped measurement (in one trial 706 regex hits
    were 185 human candidates).

    >>> is_human_prompt("what is blocked right now?")
    True
    >>> is_human_prompt("Do X. Reply in at most five lines to boss.")
    False
    >>> is_human_prompt("   ")
    False
    """
    text = (prompt or "").strip()
    return bool(text) and not any(m in text for m in markers)


def is_tool_result(msg: Mapping[str, Any]) -> bool:
    return bool(_blocks(msg, "tool_result"))


def is_user_prompt(msg: Mapping[str, Any]) -> bool:
    """A real human prompt: a ``user`` line that is neither meta nor a tool result."""
    if msg.get("type") != "user" or msg.get("isMeta"):
        return False
    if is_tool_result(msg):
        return False
    return bool(_text_blocks(_content(msg)))


def _is_hook_attachment(msg: Mapping[str, Any]) -> bool:
    return msg.get("type") == "attachment" and str(
        (msg.get("attachment") or {}).get("type", "")
    ).startswith("hook_")


def iter_turn_pairs(
    records: list[dict[str, Any]],
) -> Iterator[tuple[dict[str, Any], list[dict[str, Any]]]]:
    """Yield ``(user_prompt_record, [records of the turn])`` up to the next real prompt.

    The turn's records include assistant lines, the ``tool_result`` user lines that
    continue the same turn, and ``system`` lines that fell inside it.
    """
    i, n = 0, len(records)
    while i < n:
        msg = records[i]
        if not is_user_prompt(msg):
            i += 1
            continue
        turn: list[dict[str, Any]] = []
        j = i + 1
        while j < n:
            mj = records[j]
            t = mj.get("type")
            is_prompt = t == "user" and not is_tool_result(mj) and not mj.get("isMeta")
            if is_prompt and _text_blocks(_content(mj)):
                break
            if t in ("assistant", "user", "system") or _is_hook_attachment(mj):
                turn.append(mj)
            j += 1
        yield msg, turn
        i = j


def tool_digest(name: str, inp: Any) -> str:
    """A short, comparable summary of a tool input: the command, the path, or the query.

    >>> tool_digest('Bash', {'command': 'ls -la'})
    'ls -la'
    >>> tool_digest('Edit', {'file_path': '/a/b.py', 'old_string': 'x'})
    '/a/b.py'
    >>> tool_digest('SendMessage', {'to': 'a', 'message': 'hi'})
    '{"message": "hi", "to": "a"}'
    """
    if not isinstance(inp, dict):
        return str(inp)[:DIGEST_CHARS]
    for key in (
        "command",
        "file_path",
        "path",
        "query",
        "pattern",
        "prompt",
        "description",
        "skill",
    ):
        if inp.get(key):
            return str(inp[key])[:DIGEST_CHARS]
    # No known key: digest the *values*, never just the key names — a key-only digest
    # made every distinct SendMessage call in a session collapse onto one string, which
    # the friction lens then read as a 200-fold retry.
    return json.dumps(inp, sort_keys=True, default=str)[:DIGEST_CHARS]


def tool_input_text(name: str, inp: Any) -> str:
    """The full text of a tool input worth keeping verbatim: a command, a file body.

    Unlike :func:`tool_digest` (a short label for display) this is uncapped source
    text — a rewrites lens needs the whole script, not its first 200 chars.

    >>> tool_input_text('Bash', {'command': 'ls -la'})
    'ls -la'
    >>> tool_input_text('Write', {'file_path': '/tmp/x.py', 'content': 'print(1)'})
    'print(1)'
    """
    if not isinstance(inp, dict):
        return str(inp)
    for key in (
        "command",
        "content",
        "new_string",
        "query",
        "pattern",
        "prompt",
        "description",
    ):
        if inp.get(key):
            return str(inp[key])
    return tool_digest(name, inp)


def _tools(turn: list[dict[str, Any]]) -> list[dict[str, Any]]:
    uses: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for m in turn:
        if m.get("type") == "assistant":
            for b in _blocks(m, "tool_use"):
                tid = b.get("id") or f"anon{len(order)}"
                name, inp = b.get("name", ""), b.get("input")
                full_text = tool_input_text(name, inp)
                uses[tid] = {
                    "id": tid,
                    "name": name,
                    "digest": tool_digest(name, inp),
                    "is_error": False,
                    "result_chars": 0,
                    "input_text": full_text[:MAX_INPUT_TEXT_CHARS],
                    "input_chars": len(full_text),
                }
                if name in AGENT_TOOLS and isinstance(inp, dict):
                    uses[tid]["subagent_type"] = str(inp.get("subagent_type") or "")
                order.append(tid)
        elif m.get("type") == "user":
            for b in _blocks(m, "tool_result"):
                tid = b.get("tool_use_id")
                if tid in uses:
                    uses[tid]["is_error"] = bool(b.get("is_error"))
                    uses[tid]["result_chars"] = len(str(b.get("content", "")))
    return [uses[t] for t in order]


def _usage(turn: list[dict[str, Any]]) -> dict[str, Any]:
    """API usage for the turn, de-duplicated by ``message.id``."""
    seen: dict[str, dict[str, Any]] = {}
    for m in turn:
        if m.get("type") != "assistant":
            continue
        msg = m.get("message") or {}
        u = msg.get("usage")
        if isinstance(u, dict):
            seen[msg.get("id") or m.get("uuid") or str(len(seen))] = u
    tot: dict[str, int] = {}
    for u in seen.values():
        for k, v in u.items():
            if isinstance(v, (int, float)):
                tot[k] = tot.get(k, 0) + int(v)
    tot["api_calls"] = len(seen)
    return tot


#: ``system`` subtypes written as the turn's work ends. Others (an ``away_summary``, a
#: ``bridge_status`` or ``informational`` line, an idle compaction) can be written when
#: the person comes back, hours later, so they never say when the turn ended.
WORK_SYSTEM_SUBTYPES = ("turn_duration", "stop_hook_summary")


def is_work_record(msg: Mapping[str, Any]) -> bool:
    """Whether a record of a turn is its work: the assistant's lines, tool results, and
    the ``system`` lines written as the turn ends. Hook attachments, queued or injected
    (``isMeta``) prompts and other system lines are not: a resumed session files its
    SessionStart hooks in the previous turn.

    >>> is_work_record({"type": "assistant"}), is_work_record({"type": "attachment"})
    (True, False)
    >>> is_work_record({"type": "system", "subtype": "bridge_status"})
    False
    """
    t = msg.get("type")
    if t == "assistant":
        return True
    if t == "user":
        return is_tool_result(msg)
    return t == "system" and msg.get("subtype") in WORK_SYSTEM_SUBTYPES


def _ended_at(user_msg: dict[str, Any], turn: list[dict[str, Any]]) -> str:
    """The latest timestamp of the prompt and the turn's work records (:func:`is_work_record`).

    >>> _ended_at({"timestamp": "2026-12-01T10:00:00Z"},
    ...           [{"type": "assistant", "timestamp": "2026-12-01T10:07:00Z"},
    ...            {"type": "system", "subtype": "away_summary", "timestamp": "2026-12-01T11:00:00Z"}])
    '2026-12-01T10:07:00Z'
    """
    return max(
        (
            str(m.get("timestamp"))
            for m in (user_msg, *(m for m in turn if is_work_record(m)))
            if m.get("timestamp")
        ),
        default="",
    )


#: How much of an injected message's text a turn keeps (:func:`_injected`).
INJECTED_TEXT_CHARS = 300
INJECTED_BEFORE_CHARS = 1200
#: The shape of the turns :func:`iter_turns` extracts. Raise it when a field is added that
#: lenses read (2: ``injected``): ``astern sync`` then re-reads every transcript once, even
#: unchanged ones, so stored turns gain the field. Re-reading itself costs no tokens (``sync``
#: runs only H lenses). A transcript last read by an older turn split may come back with
#: more turns, shifting indexes that an L lens's ``through_index`` points at.
TURNS_VERSION = 4  # 4: subagent notes only (no shell notes), nested results read right


def _injected(
    user_msg: dict[str, Any], turn: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """The injected (``isMeta``) user records that fell inside the turn, each with the time
    of the work just before it (``after``: the prompt's, when no work came first) and the
    assistant's last words before it (``before_text``).

    A message from another session or a background task's notification continues the
    turn it arrives in, even hours after its work ended, and the work it sets off is new:
    ``after`` lets :func:`astern.lenses.episodes.segment` see that idle time and cut there.

    >>> [i["after"] for i in _injected({"timestamp": "t0"}, [
    ...     {"type": "assistant", "timestamp": "t1"},
    ...     {"type": "user", "isMeta": True, "uuid": "m", "timestamp": "t9",
    ...      "message": {"content": "<task-notification>done</task-notification> go on"}}])]
    ['t1']
    """
    out, after, said = [], str(user_msg.get("timestamp") or ""), ""
    for m in turn:
        if m.get("type") == "assistant":
            said = next(
                (t.strip() for t in reversed(_text_blocks(_content(m))) if t.strip()),
                said,
            )
        if is_work_record(m) and m.get("timestamp"):
            after = str(m["timestamp"])
        elif m.get("type") == "user" and m.get("isMeta") and m.get("timestamp"):
            text = clean_prompt(" ".join(_text_blocks(_content(m))))
            out.append(
                {
                    "uuid": m.get("uuid") or "",
                    "timestamp": str(m["timestamp"]),
                    "after": after,
                    "text": text[:INJECTED_TEXT_CHARS],
                    # the assistant's last words before it: the closing answer of an
                    # episode that ends at this record
                    "before_text": said[:INJECTED_BEFORE_CHARS],
                }
            )
    return out


def _system(turn: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for m in turn:
        if m.get("type") == "system" and m.get("subtype") in KEPT_SYSTEM_SUBTYPES:
            keep = {
                k: v
                for k, v in m.items()
                if k
                in ("subtype", "durationMs", "content", "compactMetadata", "timestamp")
            }
            out.append(keep)
    return out


#: Characters of a hook's output kept on its turn record (the message the agent saw).
MAX_HOOK_TEXT_CHARS = 600


def _hooks(turn: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What the hooks of this turn did, from the transcript alone (no hook log needed).

    One entry per observation: ``kind`` is ``fired`` (a hook ran: a ``Stop`` summary line
    per hook, or a ``hook_success`` attachment), ``blocked`` (``hook_blocking_error``:
    the agent was told to stop or to act) or ``context`` (``hook_additional_context``
    without a matching success line). ``pos`` is how many tool calls of the turn came
    before it, so a lens can tell which calls *followed* a block. Hooks that run and say
    nothing leave no record outside a ``Stop`` summary: a count of entries is a lower bound.
    """
    out: list[dict[str, Any]] = []
    n_tools = 0
    by_key: dict[tuple[Any, ...], dict[str, Any]] = {}
    for m in turn:
        kind_t, at = m.get("type"), m.get("timestamp") or ""
        if kind_t == "assistant":
            n_tools += len(_blocks(m, "tool_use"))
        elif kind_t == "system" and m.get("subtype") == "stop_hook_summary":
            for info in m.get("hookInfos") or []:
                out.append(
                    {
                        "kind": "fired",
                        "event": "Stop",
                        "name": "Stop",
                        "command": str(info.get("command", "")),
                        "duration_ms": info.get("durationMs"),
                        "at": at,
                        "pos": n_tools,
                    }
                )
        elif _is_hook_attachment(m):
            a = m["attachment"]
            typ, name = a["type"], str(a.get("hookName", ""))
            base = {
                "event": str(a.get("hookEvent", "")) or name.split(":")[0],
                "name": name,
                "at": at,
                "pos": n_tools,
            }
            if typ == "hook_success":
                e = {
                    **base,
                    "kind": "fired",
                    "command": str(a.get("command", "")),
                    "exit_code": a.get("exitCode"),
                    "duration_ms": a.get("durationMs"),
                }
                by_key[(a.get("toolUseID"), name)] = e
                out.append(e)
            elif typ == "hook_blocking_error":
                be = a.get("blockingError") or {}
                out.append(
                    {
                        **base,
                        "kind": "blocked",
                        "command": str(be.get("command", "")),
                        "text": str(be.get("blockingError", ""))[:MAX_HOOK_TEXT_CHARS],
                    }
                )
            elif typ == "hook_additional_context":
                text = "\n".join(str(c) for c in a.get("content") or [])[
                    :MAX_HOOK_TEXT_CHARS
                ]
                prior = by_key.get((a.get("toolUseID"), name))
                if prior is not None:
                    prior["context"] = text
                else:
                    out.append({**base, "kind": "context", "command": "", "text": text})
            else:  # another hook_* attachment type: keep that it happened
                out.append({**base, "kind": typ.removeprefix("hook_"), "command": ""})
    return out


def _models(turn: list[dict[str, Any]]) -> list[str]:
    seen: list[str] = []
    for m in turn:
        if m.get("type") == "assistant":
            model = (m.get("message") or {}).get("model")
            if model and model not in seen:
                seen.append(model)
    return seen


_COMMAND_NAME_RE = re.compile(r"<command-name>\s*/?([^<\s]+)\s*</command-name>")


def _commands(user_msg: Mapping[str, Any]) -> list[str]:
    """The slash commands the prompt ran (``<command-name>/x</command-name>`` → ``x``).

    >>> _commands({"message": {"content": "<command-name>/review</command-name> go"}})
    ['review']
    """
    return _COMMAND_NAME_RE.findall(" ".join(_text_blocks(_content(user_msg))))


def _tag(text: str, *tags: str) -> str:
    for tag in tags:
        m = re.search(rf"<{tag}>\s*([^<]*?)\s*</{tag}>", text)
        if m:
            return m.group(1)
    return ""


def _int(x: Any) -> int | None:
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def _notification_text(m: Mapping[str, Any]) -> str:
    """The text of a record that may carry a ``<task-notification>``: a user line, the
    ``queued_command`` attachment a notification becomes when it arrives mid-turn, or a
    queue ``enqueue`` operation (raw API copies are not read)."""
    t = m.get("type")
    if t == "user":
        return " ".join(_text_blocks(_content(m)))
    if t == "attachment":
        att = m.get("attachment") or {}
        return str(att.get("prompt") or "") if isinstance(att, dict) else ""
    if t == "queue-operation" and m.get("operation") == "enqueue":
        c = m.get("content")
        return c if isinstance(c, str) else ""
    return ""


_NOTE_TOKEN_RE = re.compile(r"</?(?:task-notification|result)>")
#: A subagent's id, as its ``<task-id>`` carries it ("a" and 16 hex digits); a background
#: shell's or monitor's task id is 9 characters.
_AGENT_ID_RE = re.compile(r"a[0-9a-f]{16}")
#: Where a cut-off note ends when another follows it: its figures, its closing tag, and the
#: next note's opening tag (a quoted pair without the figures is not taken for one).
_NEXT_NOTE_RE = re.compile(r"</usage>\s*</task-notification>\s*(?=<task-notification>)")


def _notifications(text: str) -> list[tuple[str, str]]:
    """``(outside, figures)`` of each ``<task-notification>`` in *text*: the note's own
    text with its ``<result>`` taken out (a result may quote notes, results, and fake
    ``<usage>`` or closing tags, nested), and its last ``<usage>`` block. Tags are read
    only outside a result. A note whose result is cut off (never closed) ends at the
    record's last ``</task-notification>``, its figures the last ``<usage>`` before it;
    or, when another note follows it (its ``</usage>``, its closing tag, then an opening
    one), at that closing tag, and the notes after it are read on their own.

    >>> fake = ("<task-notification><task-id>a1</task-id><result>quote <result>x</result>"
    ...   " <usage><tool_uses>99</tool_uses></usage></task-notification></result>"
    ...   "<usage><tool_uses>3</tool_uses></usage></task-notification>")
    >>> [(o.count("a1"), f) for o, f in _notifications(fake)]
    [(1, '<usage><tool_uses>3</tool_uses></usage>')]
    >>> cut = "<task-notification><task-id>a2</task-id><result>half <usage><tool_uses>5</tool_uses></usage></task-notification>"
    >>> [(o.count("a2"), f) for o, f in _notifications(cut)]
    [(1, '<usage><tool_uses>5</tool_uses></usage>')]
    >>> two = (cut + " <task-notification><task-id>a3</task-id><result>ok</result>"
    ...   "<usage><tool_uses>7</tool_uses></usage></task-notification>")
    >>> [(o.count("a2"), o.count("a3"), f) for o, f in _notifications(two)]
    [(1, 0, '<usage><tool_uses>5</tool_uses></usage>'), (0, 1, '<usage><tool_uses>7</tool_uses></usage>')]
    """
    notes: list[tuple[str, str]] = []
    begin = 0
    while True:  # one scan per cut-off note that another note follows; never recursive
        start = _scan_notes(text, begin, notes)
        if start is None:
            return notes
        nxt = _NEXT_NOTE_RE.search(text, start)
        if nxt is None:
            break
        notes.append(_cut_note(text[start : nxt.end()]))
        begin = nxt.end()
    last = text.rfind("</task-notification>")  # else up to the record's last closing tag
    if last > start:
        notes.append(_cut_note(text[start:last]))
    return notes


def _cut_note(body: str) -> tuple[str, str]:
    """``(outside, figures)`` of a note whose result is cut off: the text before its
    result, and the last ``<usage>`` of *body*."""
    usage = re.findall(r"<usage>.*?</usage>", body, re.DOTALL)
    return body.split("<result>", 1)[0], usage[-1] if usage else ""


def _scan_notes(text: str, begin: int, notes: list[tuple[str, str]]) -> int | None:
    """Append to *notes* each whole note of *text* from *begin*; the start of a note whose
    result is never closed, else ``None``."""
    depth, start, outside, pos = 0, None, [], begin
    for m in _NOTE_TOKEN_RE.finditer(text, begin):
        tok = m.group(0)
        if start is not None and depth == 0:
            outside.append(text[pos : m.start()])
        pos = m.end()
        if tok == "<result>" and start is not None:
            depth += 1
        elif tok == "</result>" and depth:
            depth -= 1
        elif tok == "<task-notification>" and depth == 0 and start is None:
            start, outside = m.start(), []
        elif tok == "</task-notification>" and depth == 0 and start is not None:
            own = "".join(outside)
            usage = re.findall(r"<usage>.*?</usage>", own, re.DOTALL)
            notes.append((own, usage[-1] if usage else ""))
            start = None
    return start


def agent_results(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What a transcript says about finished or launched subagents: metadata only.

    Two sources, keyed by the spawning ``tool_use_id``: an Agent tool result's
    ``toolUseResult`` (a foreground run's totals, or a background launch's agent id),
    and a ``<task-notification>`` (a background run's totals, arriving later, as a user
    line or, mid-turn, as a queued-command attachment; the copies are merged; a run
    continued by ``SendMessage`` notifies again under the same ``task-id``, which is the
    agent id). A note is a subagent's when it carries a ``<usage>`` block, or when its
    tool-use id is an Agent call of this transcript or its task id an agent this
    transcript launched (a killed continuation has neither usage nor tool-use id, and its
    status is still recorded), or when its task id has an agent's shape (a nested spawn's
    failed note, which only the top level saw); a background shell's or monitor's note is
    none of these, and is dropped. Tags are read only outside a note's ``<result>``
    (:func:`_notifications`). The token figure is Claude Code's own (``totalTokens`` /
    ``subagent_tokens``): the size of the run's *last* API call, its final context, not
    what the run spent, which only the subagent's own transcript can say.

    >>> note = ("<task-notification><task-id>a1</task-id><tool-use-id>t9</tool-use-id>"
    ...   "<status>completed</status><usage><subagent_tokens>120</subagent_tokens>"
    ...   "<tool_uses>3</tool_uses><duration_ms>4000</duration_ms></usage></task-notification>")
    >>> shell = ("<task-notification><task-id>b7</task-id><tool-use-id>t5</tool-use-id>"
    ...   "<status>completed</status></task-notification>")
    >>> recs = [{"type": "queue-operation", "operation": "enqueue", "content": note},
    ...         {"type": "attachment", "attachment": {"type": "queued_command", "prompt": note}},
    ...         {"type": "user", "message": {"content": shell}}]
    >>> [(r["tool_use_id"], r["final_context_tokens"]) for r in agent_results(recs)]
    [('t9', 120)]
    """
    agent_calls = {
        b.get("id")
        for m in records
        if m.get("type") == "assistant"
        for b in _blocks(m, "tool_use")
        if b.get("name") in AGENT_TOOLS and b.get("id")
    }
    launched: set[str] = set()
    out: list[dict[str, Any]] = []
    seen: set[tuple] = set()
    for m in records:
        res = m.get("toolUseResult") if m.get("type") == "user" else None
        if isinstance(res, dict) and res.get("agentId"):
            ids = [b.get("tool_use_id") for b in _blocks(m, "tool_result")]
            launched.add(str(res.get("agentId")))
            out.append(
                {
                    "tool_use_id": next((i for i in ids if i), ""),
                    "agent_id": str(res.get("agentId") or ""),
                    "agent_type": str(res.get("agentType") or ""),
                    "status": str(res.get("status") or ""),
                    "final_context_tokens": _int(res.get("totalTokens")),
                    "tool_uses": _int(res.get("totalToolUseCount")),
                    "duration_ms": _int(res.get("totalDurationMs")),
                    "model": str(res.get("resolvedModel") or ""),
                    "source": "result",
                }
            )
            continue
        text = _notification_text(m)
        if "<task-notification>" not in text:
            continue
        for own, figures in _notifications(text):
            tool_use_id = _tag(own, "tool-use-id")
            task_id = _tag(own, "task-id")
            if not (
                figures
                or tool_use_id in agent_calls
                or task_id in launched
                or _AGENT_ID_RE.fullmatch(task_id)
            ):
                continue  # a background shell or monitor, not a subagent run
            r = {
                "tool_use_id": tool_use_id,
                "agent_id": task_id,
                "agent_type": "",
                "status": _tag(own, "status"),
                "final_context_tokens": _int(
                    _tag(figures, "subagent_tokens", "total_tokens")
                ),
                "tool_uses": _int(_tag(figures, "tool_uses")),
                "duration_ms": _int(_tag(figures, "duration_ms")),
                "model": "",
                "source": "notification",
            }
            key = tuple(r.values())
            if (r["tool_use_id"] or r["agent_id"]) and key not in seen:
                seen.add(key)
                out.append(r)
    return out


def iter_turns(records: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    """Yield one JSON-able record per turn. See the module docstring for the shape."""
    for index, (user_msg, turn) in enumerate(iter_turn_pairs(records)):
        asst_texts = [
            t.strip()
            for m in turn
            if m.get("type") == "assistant"
            for t in _text_blocks(_content(m))
            if t.strip()
        ]
        tools = _tools(turn)
        yield {
            "index": index,
            "uuid": user_msg.get("uuid") or "",
            "timestamp": user_msg.get("timestamp") or "",
            "ended_at": _ended_at(user_msg, turn),
            "user_prompt": clean_prompt(" ".join(_text_blocks(_content(user_msg)))),
            "user_prompt_chars_raw": sum(
                len(t) for t in _text_blocks(_content(user_msg))
            ),
            "assistant_summary": asst_texts[-1] if asst_texts else "",
            "assistant_full": "\n\n".join(asst_texts),
            "assistant_chars": sum(len(t) for t in asst_texts),
            "tools": tools,
            "n_tool_calls": len(tools),
            "n_errors": sum(1 for t in tools if t["is_error"]),
            "tool_result_chars": sum(t["result_chars"] for t in tools),
            "system": _system(turn),
            "injected": _injected(user_msg, turn),
            "hooks": _hooks(turn),
            "models": _models(turn),
            "usage": _usage(turn),
            "is_sidechain": bool(user_msg.get("isSidechain")),
            "is_compact_summary": bool(user_msg.get("isCompactSummary")),
            "git_branch": user_msg.get("gitBranch") or "",
            "commands": _commands(user_msg),
        }


def session_meta(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Session-level facts from the non-conversational records (last occurrence wins).

    >>> session_meta([{"type": "ai-title", "aiTitle": "Fix CI"}, {"type": "pr-link",
    ...   "prNumber": 3, "prUrl": "u", "prRepository": "o/r"}, {"type": "user", "sessionId": "s",
    ...   "cwd": "/p/x", "timestamp": "t", "version": "2.1", "message": {"content": "hi"}}])["title"]
    'Fix CI'
    """
    meta: dict[str, Any] = {
        "session_id": "",
        "cwd": "",
        "project": "",
        "git_branch": "",
        "started_at": "",
        "ended_at": "",
        "version": "",
        "title": "",
        "ai_title": "",
        "custom_title": "",
        "agent_name": "",
        # The claude.ai session id this transcript was bridged to, as it appears in
        # the ``Claude-Session:`` commit trailer. Kept because it is the *only*
        # durable join between a commit and a local transcript: the live registry
        # under ``~/.claude/sessions/<pid>.json`` carries the same pair but dies
        # with the process.
        "bridge_session_id": "",
        "prs": [],
        "cost_state": None,
        "permission_mode": "",
        "n_records": len(records),
        "record_types": {},
        # the skills listed to the model: how many at start (the first ``skill_listing``
        # attachment), and every name any listing gave -- metadata, never their text
        "skill_listing": None,
        # what Claude Code reported for each subagent spawned (see :func:`agent_results`)
        "agent_results": agent_results(records),
    }
    for m in records:
        t = m.get("type")
        meta["record_types"][t] = meta["record_types"].get(t, 0) + 1
        if m.get("sessionId") and m.get("cwd") and not meta["session_id"]:
            meta["session_id"] = m["sessionId"]
            meta["cwd"] = m["cwd"]
            meta["project"] = Path(m["cwd"]).name
            meta["git_branch"] = m.get("gitBranch") or ""
            meta["started_at"] = m.get("timestamp") or ""
            meta["version"] = m.get("version") or ""
        if m.get("timestamp"):
            meta["ended_at"] = m["timestamp"]
        if t == "ai-title" and m.get("aiTitle"):
            meta["ai_title"] = str(m["aiTitle"])
        elif t == "custom-title" and m.get("customTitle"):
            meta["custom_title"] = str(m["customTitle"])
        elif t == "agent-name" and m.get("agentName"):
            meta["agent_name"] = str(m["agentName"])
        elif t == "pr-link":
            pr = {
                "number": m.get("prNumber"),
                "url": m.get("prUrl"),
                "repo": m.get("prRepository"),
            }
            if pr not in meta["prs"]:
                meta["prs"].append(pr)
        elif t == "cost-state":
            meta["cost_state"] = {
                k: v for k, v in m.items() if k not in ("type", "uuid", "sessionId")
            }
        elif t == "permission-mode" and m.get("permissionMode"):
            meta["permission_mode"] = m["permissionMode"]
        elif t == "bridge-session" and m.get("bridgeSessionId"):
            meta["bridge_session_id"] = str(m["bridgeSessionId"])
        elif t == "attachment":
            att = m.get("attachment") or {}
            if isinstance(att, dict) and att.get("type") == "skill_listing":
                names = [str(n) for n in att.get("names") or [] if n]
                if meta["skill_listing"] is None:  # the count is the start-up listing's
                    count = _int(att.get("skillCount"))
                    meta["skill_listing"] = {
                        "count": count if count is not None else len(names),
                        "names": names,
                    }
                else:  # a later listing (skills added mid-session) adds its names
                    have = set(meta["skill_listing"]["names"])
                    meta["skill_listing"]["names"] += [n for n in names if n not in have]
    meta["title"] = (meta["custom_title"] or meta["ai_title"]).strip()
    return meta
