# astern.turns

From raw transcript records to one record per user→assistant turn, plus session meta.

The turn record is the unit every lens works on. Its shape is the one `priv`’s
`claude_transcripts` established and `ir` indexes, extended with what the mining
lenses need and the indexer did not: the tool calls of the turn (name, a short
digest of the input, whether the result was an error), the `system` records that
fell inside the turn (`turn_duration`, `compact_boundary`), the injected (`isMeta`)
user records that did (`injected`: another session’s message, a task notification, each
with the time of the work before it), and API usage
de-duplicated by `message.id` (one API turn spans several `assistant` lines that
repeat the same `usage`; summing per line overcounts by an order of magnitude).

```pycon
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
```

### Module Attributes

| [`WRAPPER_TAGS`](#astern.turns.WRAPPER_TAGS)         | XML-ish wrapper tags the CLI logs around non-prose user lines — slash-command echoes, local-command stdout, injected reminders.                                                                        |
|-----------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`KEPT_SYSTEM_SUBTYPES`](#astern.turns.KEPT_SYSTEM_SUBTYPES) | Which `system` subtypes are kept on the turn record (others are counted only).                                                                                                                         |
| [`META_TYPES`](#astern.turns.META_TYPES)           | Session-level records that are worth keeping as metadata, keyed by their type.                                                                                                                         |
| [`AGENT_TOOLS`](#astern.turns.AGENT_TOOLS)          | The tools that spawn a subagent, and the type Claude Code runs when a spawn names none.                                                                                                                |
| [`MAX_INPUT_TEXT_CHARS`](#astern.turns.MAX_INPUT_TEXT_CHARS) | How much of a tool's full input text (a Bash command, a Write's content) to keep verbatim on the turn record.                                                                                          |
| [`BRIEF_MARKERS`](#astern.turns.BRIEF_MARKERS)        | Openings and phrases that mark a "user" prompt as written by an agent or the harness, not by a person: a dispatch brief's reply contract, a relayed cross-session message, a background task's result. |
| [`WORK_SYSTEM_SUBTYPES`](#astern.turns.WORK_SYSTEM_SUBTYPES) | `system` subtypes written as the turn's work ends.                                                                                                                                                     |
| [`INJECTED_TEXT_CHARS`](#astern.turns.INJECTED_TEXT_CHARS)  | How much of an injected message's text a turn keeps (`_injected()`).                                                                                                                                   |
| [`TURNS_VERSION`](#astern.turns.TURNS_VERSION)        | The shape of the turns [`iter_turns()`](#astern.turns.iter_turns) extracts.                                                                                                         |
| [`MAX_HOOK_TEXT_CHARS`](#astern.turns.MAX_HOOK_TEXT_CHARS)  | Characters of a hook's output kept on its turn record (the message the agent saw).                                                                                                                     |

### Functions

| [`agent_results`](#astern.turns.agent_results)(records)                 | What a transcript says about finished or launched subagents: metadata only.                                                   |
|-----------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------|
| [`clean_prompt`](#astern.turns.clean_prompt)(text)                     | Strip CLI wrapper tags (and their content) from a user line → prose only.                                                     |
| [`is_human_prompt`](#astern.turns.is_human_prompt)(prompt, \*[, markers]) | Did a person write this prompt, as opposed to a dispatch brief or a relayed message?                                          |
| `is_tool_result`(msg)                                                                   |                                                                                                                               |
| [`is_user_prompt`](#astern.turns.is_user_prompt)(msg)                    | A real human prompt: a `user` line that is neither meta nor a tool result.                                                    |
| [`is_work_record`](#astern.turns.is_work_record)(msg)                    | Whether a record of a turn is its work: the assistant's lines, tool results, and the `system` lines written as the turn ends. |
| [`iter_turn_pairs`](#astern.turns.iter_turn_pairs)(records)               | Yield `(user_prompt_record, [records of the turn])` up to the next real prompt.                                               |
| [`iter_turns`](#astern.turns.iter_turns)(records)                    | Yield one JSON-able record per turn.                                                                                          |
| [`session_meta`](#astern.turns.session_meta)(records)                  | Session-level facts from the non-conversational records (last occurrence wins).                                               |
| [`tool_digest`](#astern.turns.tool_digest)(name, inp)                 | A short, comparable summary of a tool input: the command, the path, or the query.                                             |
| [`tool_input_text`](#astern.turns.tool_input_text)(name, inp)             | The full text of a tool input worth keeping verbatim: a command, a file body.                                                 |

### astern.turns.AGENT_TOOLS *= ('Agent', 'Task')*

The tools that spawn a subagent, and the type Claude Code runs when a spawn names none.

### astern.turns.BRIEF_MARKERS *= ('Reply in at most five lines', '<task-notification', '<cross-session-message', '[Message from', 'status request from')*

Openings and phrases that mark a “user” prompt as written by an agent or the harness, not by a
person: a dispatch brief’s reply contract, a relayed cross-session message, a background
task’s result. Pass your own with `markers=`; matching is by substring on the cleaned prompt.

### astern.turns.INJECTED_TEXT_CHARS *= 300*

How much of an injected message’s text a turn keeps (`_injected()`).

### astern.turns.KEPT_SYSTEM_SUBTYPES *= ('turn_duration', 'compact_boundary', 'away_summary', 'stop_hook_summary')*

Which `system` subtypes are kept on the turn record (others are counted only).

### astern.turns.MAX_HOOK_TEXT_CHARS *= 600*

Characters of a hook’s output kept on its turn record (the message the agent saw).

### astern.turns.MAX_INPUT_TEXT_CHARS *= 20000*

How much of a tool’s full input text (a Bash command, a Write’s content) to keep
verbatim on the turn record. Big enough for real scripts, capped so one pasted
blob can’t blow up the store.

### astern.turns.META_TYPES *= ('ai-title', 'custom-title', 'agent-name', 'pr-link', 'cost-state', 'permission-mode', 'worktree-state', 'frame-link', 'bridge-session')*

Session-level records that are worth keeping as metadata, keyed by their type.

### astern.turns.TURNS_VERSION *= 4*

The shape of the turns [`iter_turns()`](#astern.turns.iter_turns) extracts. Raise it when a field is added that
lenses read (2: `injected`): `astern sync` then re-reads every transcript once, even
unchanged ones, so stored turns gain the field. Re-reading itself costs no tokens (`sync`
runs only H lenses). A transcript last read by an older turn split may come back with
more turns, shifting indexes that an L lens’s `through_index` points at.

### astern.turns.WORK_SYSTEM_SUBTYPES *= ('turn_duration', 'stop_hook_summary')*

`system` subtypes written as the turn’s work ends. Others (an `away_summary`, a
`bridge_status` or `informational` line, an idle compaction) can be written when
the person comes back, hours later, so they never say when the turn ended.

### astern.turns.WRAPPER_TAGS *= ('command-name', 'command-message', 'command-args', 'local-command-stdout', 'local-command-stderr', 'local-command-caveat', 'bash-input', 'bash-stdout', 'bash-stderr', 'system-reminder', 'user-prompt-submit-hook', 'task-notification')*

XML-ish wrapper tags the CLI logs around non-prose user lines — slash-command
echoes, local-command stdout, injected reminders. Stripped from the *user prompt*
so it carries the human’s words, not tooling noise.

### astern.turns.agent_results(records)

What a transcript says about finished or launched subagents: metadata only.

Two sources, keyed by the spawning `tool_use_id`: an Agent tool result’s
`toolUseResult` (a foreground run’s totals, or a background launch’s agent id),
and a `<task-notification>` (a background run’s totals, arriving later, as a user
line or, mid-turn, as a queued-command attachment; the copies are merged; a run
continued by `SendMessage` notifies again under the same `task-id`, which is the
agent id). A note is a subagent’s when it carries a `<usage>` block, or when its
tool-use id is an Agent call of this transcript or its task id an agent this
transcript launched (a killed continuation has neither usage nor tool-use id, and its
status is still recorded), or when its task id has an agent’s shape (a nested spawn’s
failed note, which only the top level saw); a background shell’s or monitor’s note is
none of these, and is dropped. Tags are read only outside a note’s `<result>`
(`_notifications()`). The token figure is Claude Code’s own (`totalTokens` /
`subagent_tokens`): the size of the run’s *last* API call, its final context, not
what the run spent, which only the subagent’s own transcript can say.

```pycon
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
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.turns.clean_prompt(text)

Strip CLI wrapper tags (and their content) from a user line → prose only.

```pycon
>>> clean_prompt('<system-reminder>x</system-reminder> hello  world')
'hello world'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.turns.is_human_prompt(prompt, `*`, markers=('Reply in at most five lines', '<task-notification', '<cross-session-message', '[Message from', 'status request from'))

Did a person write this prompt, as opposed to a dispatch brief or a relayed message?

Spawned sessions’ first prompts and relayed messages are `user` records too; counting
them as questions inflates every question-shaped measurement (in one trial 706 regex hits
were 185 human candidates).

```pycon
>>> is_human_prompt("what is blocked right now?")
True
>>> is_human_prompt("Do X. Reply in at most five lines to boss.")
False
>>> is_human_prompt("   ")
False
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.turns.is_user_prompt(msg)

A real human prompt: a `user` line that is neither meta nor a tool result.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.turns.is_work_record(msg)

Whether a record of a turn is its work: the assistant’s lines, tool results, and
the `system` lines written as the turn ends. Hook attachments, queued or injected
(`isMeta`) prompts and other system lines are not: a resumed session files its
SessionStart hooks in the previous turn.

```pycon
>>> is_work_record({"type": "assistant"}), is_work_record({"type": "attachment"})
(True, False)
>>> is_work_record({"type": "system", "subtype": "bridge_status"})
False
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.turns.iter_turn_pairs(records)

Yield `(user_prompt_record, [records of the turn])` up to the next real prompt.

The turn’s records include assistant lines, the `tool_result` user lines that
continue the same turn, and `system` lines that fell inside it.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)], [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]]]

### astern.turns.iter_turns(records)

Yield one JSON-able record per turn. See the module docstring for the shape.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.turns.session_meta(records)

Session-level facts from the non-conversational records (last occurrence wins).

```pycon
>>> session_meta([{"type": "ai-title", "aiTitle": "Fix CI"}, {"type": "pr-link",
...   "prNumber": 3, "prUrl": "u", "prRepository": "o/r"}, {"type": "user", "sessionId": "s",
...   "cwd": "/p/x", "timestamp": "t", "version": "2.1", "message": {"content": "hi"}}])["title"]
'Fix CI'
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.turns.tool_digest(name, inp)

A short, comparable summary of a tool input: the command, the path, or the query.

```pycon
>>> tool_digest('Bash', {'command': 'ls -la'})
'ls -la'
>>> tool_digest('Edit', {'file_path': '/a/b.py', 'old_string': 'x'})
'/a/b.py'
>>> tool_digest('SendMessage', {'to': 'a', 'message': 'hi'})
'{"message": "hi", "to": "a"}'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.turns.tool_input_text(name, inp)

The full text of a tool input worth keeping verbatim: a command, a file body.

Unlike [`tool_digest()`](#astern.turns.tool_digest) (a short label for display) this is uncapped source
text — a rewrites lens needs the whole script, not its first 200 chars.

```pycon
>>> tool_input_text('Bash', {'command': 'ls -la'})
'ls -la'
>>> tool_input_text('Write', {'file_path': '/tmp/x.py', 'content': 'print(1)'})
'print(1)'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)
