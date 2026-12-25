# astern.chatgpt

ChatGPT chats as a searchable home, from the official data export.

ChatGPT’s Settings → Data controls → Export data emails a ZIP holding
`conversations.json` (large accounts get numbered parts, `conversations-000.json`,
`conversations-001.json`…) beside `chat.html`. This module turns such an export
into a home `chatgpt` (`<data_dir>/homes/chatgpt/`), the same way
[`astern.claude_ai`](astern.claude_ai.html.md#module-astern.claude_ai) does for claude.ai: each conversation is reduced to the
branch the user ended on and written as Claude Code-shaped records, so `grep`,
`sync`, `recall` and [`astern.sources.discover_homes()`](astern.sources.html.md#astern.sources.discover_homes) work on it unchanged.

- A ChatGPT conversation is a tree (`mapping`): an edited or regenerated message
  leaves its other branches in it. Only the branch from `current_node` up to the
  root is kept, oldest first, so a message is never counted twice.
- Kept: what the user and the assistant said, as text: `text`, the string parts of
  `multimodal_text`, voice-mode transcriptions (`audio_transcription` parts), and
  `code`. Left out: system messages; tool calls and tool results (web search quotes,
  browsing, code execution output); reasoning summaries (`thoughts`,
  `reasoning_recap`); canvas documents; messages hidden from the conversation;
  images, audio and files, which the export holds apart. Citation markers that web
  search leaves in the assistant’s text are removed.
- Read one part at a time, so a large export (split into numbered parts) is never
  held in memory whole.
- Idempotent like the claude.ai import: a conversation is rewritten only when its
  `update_time` changed (with neither time, when its last message changed). Each
  session’s link is `https://chatgpt.com/c/<id>`.

Not this: scraping the web app, its cookies or internal endpoints.

```pycon
>>> import json, tempfile
>>> conv = {"id": "c1", "title": "Lyon", "create_time": 1764583200.0,
...         "update_time": 1764583500.0, "current_node": "a1", "mapping": {
...   "root": {"id": "root", "message": None, "parent": None, "children": ["u1"]},
...   "u1": {"id": "u1", "parent": "root", "children": ["a0", "a1"], "message": {
...       "author": {"role": "user"}, "create_time": 1764583200.0,
...       "content": {"content_type": "text", "parts": ["Where to eat in Lyon?"]}}},
...   "a0": {"id": "a0", "parent": "u1", "children": [], "message": {
...       "author": {"role": "assistant"}, "content": {"content_type": "text", "parts": ["(regenerated away)"]}}},
...   "a1": {"id": "a1", "parent": "u1", "children": [], "message": {
...       "author": {"role": "assistant"}, "create_time": 1764583260.0,
...       "content": {"content_type": "text", "parts": ["Try a bouchon."]}}}}}
>>> [(m["sender"], m["text"]) for m in to_claude_ai_shape(conv)["chat_messages"]]
[('human', 'Where to eat in Lyon?'), ('assistant', 'Try a bouchon.')]
```

### Module Attributes

| [`HOME_NAME`](#astern.chatgpt.HOME_NAME)   | The home's directory name under `<data_dir>/homes/`, and so the `home` of every hit.   |
|--------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`PROJECT_DIR`](#astern.chatgpt.PROJECT_DIR) | The one project directory inside the home (ChatGPT chats have no cwd).                 |
| [`HREF`](#astern.chatgpt.HREF)        | The page a conversation lives at.                                                      |
| [`META_TYPE`](#astern.chatgpt.META_TYPE)   | The record type that marks a session as imported from ChatGPT.                         |
| [`DFLT_FOLDER`](#astern.chatgpt.DFLT_FOLDER) | Where exports land unless told otherwise.                                              |

### Functions

| [`default_dest`](#astern.chatgpt.default_dest)()                           | `<data_dir>/homes/chatgpt`: the synthetic home (follows `$ASTERN_DATA_DIR`).                                                                                                                |
|-------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`find_exports`](#astern.chatgpt.find_exports)([folder])                   | ChatGPT export archives in `folder`, newest first: ZIPs that hold `chat.html` and `conversations.json` (or its numbered parts).                                                             |
| [`ingest`](#astern.chatgpt.ingest)([export, folder, dest, complete]) | Render a ChatGPT export into the `chatgpt` home; rewrite only what changed.                                                                                                                 |
| [`iter_conversations`](#astern.chatgpt.iter_conversations)(export, \*[, strict]) | Every conversation of an export, one part at a time: a ZIP, a folder, or a `conversations*.json` file.                                                                                      |
| [`read_conversations`](#astern.chatgpt.read_conversations)(export)               | Every conversation of an export, as a list ([`iter_conversations()`](#astern.chatgpt.iter_conversations)).                                                                         |
| [`read_threads`](#astern.chatgpt.read_threads)(export, \*[, strict])       | Every conversation of an export ([`iter_conversations()`](#astern.chatgpt.iter_conversations)), as [`to_claude_ai_shape()`](#astern.chatgpt.to_claude_ai_shape) gives it. |
| [`thread`](#astern.chatgpt.thread)(conv)                             | The messages of the branch the user ended on, oldest first.                                                                                                                                 |
| [`to_claude_ai_shape`](#astern.chatgpt.to_claude_ai_shape)(conv)                 | One ChatGPT conversation in the shape [`astern.claude_ai`](astern.claude_ai.html.md#module-astern.claude_ai) writes from.                                                |

### astern.chatgpt.DFLT_FOLDER *= '~/Downloads'*

Where exports land unless told otherwise.

### astern.chatgpt.HOME_NAME *= 'chatgpt'*

The home’s directory name under `<data_dir>/homes/`, and so the `home` of every hit.

### astern.chatgpt.HREF *= 'https://chatgpt.com/c/{uuid}'*

The page a conversation lives at.

### astern.chatgpt.META_TYPE *= 'chatgpt-meta'*

The record type that marks a session as imported from ChatGPT.

### astern.chatgpt.PROJECT_DIR *= 'chatgpt'*

The one project directory inside the home (ChatGPT chats have no cwd).

### astern.chatgpt.default_dest()

`<data_dir>/homes/chatgpt`: the synthetic home (follows `$ASTERN_DATA_DIR`).

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.chatgpt.find_exports(folder='~/Downloads')

ChatGPT export archives in `folder`, newest first: ZIPs that hold `chat.html`
and `conversations.json` (or its numbered parts). Only the archive’s list of
names is read.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)]

### astern.chatgpt.ingest(export=None, `*`, folder='~/Downloads', dest=None, complete=False)

Render a ChatGPT export into the `chatgpt` home; rewrite only what changed.

`export`: a ZIP, a folder, or a `conversations*.json` file; without one, the
newest ChatGPT export ZIP in `folder`. `complete=True` says that the export holds
every chat of the account, so that one it lacks was deleted and leaves the home
([`astern.claude_ai.ingest()`](astern.claude_ai.html.md#astern.claude_ai.ingest)); without it they are only counted (`absent`). It is
refused when the numbers of the export’s parts show that one is missing, or when a part
was not read as a list of conversations.
Returns counts and the home’s path.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.chatgpt.iter_conversations(export, `*`, strict=False)

Every conversation of an export, one part at a time: a ZIP, a folder, or a
`conversations*.json` file. Numbered parts are read in order. A part that holds no
list of conversations counts as empty; with `strict` it raises.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.chatgpt.read_conversations(export)

Every conversation of an export, as a list ([`iter_conversations()`](#astern.chatgpt.iter_conversations)).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.chatgpt.read_threads(export, `*`, strict=False)

Every conversation of an export ([`iter_conversations()`](#astern.chatgpt.iter_conversations)), as
[`to_claude_ai_shape()`](#astern.chatgpt.to_claude_ai_shape) gives it.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.chatgpt.thread(conv)

The messages of the branch the user ended on, oldest first.

From `current_node` up to the root; a conversation without a usable
`current_node` falls back to every message, ordered by time.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.chatgpt.to_claude_ai_shape(conv)

One ChatGPT conversation in the shape [`astern.claude_ai`](astern.claude_ai.html.md#module-astern.claude_ai) writes from.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]
