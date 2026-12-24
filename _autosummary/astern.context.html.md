# astern.context

How large a live session has become: the tokens its last request carried.

Every request of a session reads the whole conversation again, so its cost follows its size, and
nothing tells the session what that size is. [`context_size()`](#astern.context.context_size) reads it from the end of the
session’s own transcript (the usage record of the last answer), so it takes milliseconds however
long the transcript is, and needs no sync and no index.

Inside a session, Claude Code sets `$CLAUDE_CODE_SESSION_ID` for the commands it runs, so
`astern context-size` with no argument answers for the session that asks.

```pycon
>>> carried({"input_tokens": 2, "cache_creation_input_tokens": 500, "cache_read_input_tokens": 90_000})
90502
```

### Module Attributes

| [`SESSION_ID_VAR`](#astern.context.SESSION_ID_VAR)   | The environment variable that names the session a command runs in.   |
|-------------------------------------------------------------------|----------------------------------------------------------------------|
| [`CARRIED_KEYS`](#astern.context.CARRIED_KEYS)     | the parts of its input, whatever each of them costs.                 |

### Functions

| [`carried`](#astern.context.carried)(usage)                    | The tokens one request carried, from its `usage` record; output is not counted.      |
|------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------|
| [`context_size`](#astern.context.context_size)([session_id, home])  | How many tokens a session's last request carried, by default for the session asking. |
| [`last_request`](#astern.context.last_request)(path)                | The last answered request of a transcript: `{"tokens", "at", "model"}`, or `None`.   |
| [`lines_from_end`](#astern.context.lines_from_end)(path, \*[, block]) | The lines of a file, last first, reading no more of it than is asked for.            |

### astern.context.CARRIED_KEYS *= ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens')*

the parts of its input, whatever each of them costs.

* **Type:**
  What a request carried

### astern.context.SESSION_ID_VAR *= 'CLAUDE_CODE_SESSION_ID'*

The environment variable that names the session a command runs in.

### astern.context.carried(usage)

The tokens one request carried, from its `usage` record; output is not counted.

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### astern.context.context_size(session_id=None, `*`, home=None)

How many tokens a session’s last request carried, by default for the session asking.

`session_id` may be left out inside a Claude Code session. `home` is where to look: this
machine’s accounts, unless given (`$ASTERN_HOME` pins one, as everywhere).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.context.last_request(path)

The last answered request of a transcript: `{"tokens", "at", "model"}`, or `None`.

A subagent’s records and the messages Claude Code writes itself (no usage) are passed over.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.context.lines_from_end(path, `*`, block=65536)

The lines of a file, last first, reading no more of it than is asked for.

```pycon
>>> import tempfile
>>> with tempfile.TemporaryDirectory() as d:
...     p = Path(d) / "a"
...     _ = p.write_bytes(b"one\ntwo\nthree")
...     list(lines_from_end(p, block=4))
[b'three', b'two', b'one']
```

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`bytes`](https://docs.python.org/3/builtins/stdtypes.html#bytes)]
