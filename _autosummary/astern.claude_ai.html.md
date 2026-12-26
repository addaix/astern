# astern.claude_ai

claude.ai chats as a searchable home, from the official data export.

A personal claude.ai account has no API for its chat history; the fair route is
Settings → Privacy → Export data, which emails a ZIP holding `conversations.json`.
This module turns such an export into a *home*: a synthetic `~/.claude`-shaped
directory (`<data_dir>/homes/claude-ai/projects/claude-ai/<uuid>.jsonl`) whose
transcripts use Claude Code’s record shapes. Everything astern already does over
homes (`grep`, `sync`, `recall` through the store) then works on it unchanged;
[`astern.sources.discover_homes()`](astern.sources.html.md#astern.sources.discover_homes) lists it as home `claude-ai`.

- Ingesting is idempotent: a conversation is rewritten only when its
  `(uuid, updated_at)` changed (a manifest in the home).
- An export need not hold every chat (it can be asked for a time range, and newer chats
  may come in a separate ZIP), so a chat missing from one is counted (`absent`), never
  taken for deleted, unless you say the export is `complete`.
- Each session gets `cwd=''`, `title=name` and `href=https://claude.ai/chat/<uuid>`
  (a `claude-ai-meta` record), and its file mtime is the conversation’s `updated_at`.
- Tolerant: a message’s text is `text`, else the text blocks of `content[]`;
  `messages` is accepted for `chat_messages`.

Not this: scraping cookies or internal endpoints, or mining the desktop app’s cache.

```pycon
>>> import json, tempfile
>>> conv = [{"uuid": "c1", "name": "Trip plan", "created_at": "2026-11-01T10:00:00Z",
...          "updated_at": "2026-11-01T10:05:00Z", "chat_messages": [
...   {"uuid": "m1", "sender": "human", "text": "Where to eat in Lyon?",
...    "created_at": "2026-11-01T10:00:00Z"},
...   {"uuid": "m2", "sender": "assistant", "text": "",
...    "content": [{"type": "text", "text": "Try a bouchon."}],
...    "created_at": "2026-11-01T10:01:00Z"}]}]
>>> with tempfile.TemporaryDirectory() as d:
...     Path(d, "conversations.json").write_text(json.dumps(conv)) and None
...     r = ingest(Path(d, "conversations.json"), dest=Path(d, "home"))
...     again = ingest(Path(d, "conversations.json"), dest=Path(d, "home"))
...     (r["written"], again["written"], again["unchanged"])
(1, 0, 1)
```

### Module Attributes

| [`HOME_NAME`](#astern.claude_ai.HOME_NAME)   | The home's directory name under `<data_dir>/homes/`, and so the `home` of every hit.   |
|--------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`PROJECT_DIR`](#astern.claude_ai.PROJECT_DIR) | The one project directory inside the home (claude.ai chats have no cwd).               |
| [`HREF`](#astern.claude_ai.HREF)        | The page a conversation lives at.                                                      |
| [`DFLT_FOLDER`](#astern.claude_ai.DFLT_FOLDER) | Where exports land unless told otherwise, and what their archive is called.            |

### Functions

| [`conversation_records`](#astern.claude_ai.conversation_records)(conv, \*[, href, meta_type])   | One conversation as Claude Code-shaped transcript records.                                                                                                                                                                                                                                    |
|------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`default_dest`](#astern.claude_ai.default_dest)()                                      | `<data_dir>/homes/claude-ai`: the synthetic home (follows `$ASTERN_DATA_DIR`).                                                                                                                                                                                                                |
| [`find_exports`](#astern.claude_ai.find_exports)([folder])                              | Export archives (`data-*.zip`) in `folder`, newest first.                                                                                                                                                                                                                                     |
| [`home`](#astern.claude_ai.home)([dest])                                        | The `claude-ai` [`Home`](astern.sources.html.md#astern.sources.Home) if an export was ingested.                                                                                                                                                                          |
| [`ingest`](#astern.claude_ai.ingest)([export, folder, dest, ...])                 | Render an export into the `claude-ai` home; rewrite only what changed.                                                                                                                                                                                                                        |
| [`is_imported_home`](#astern.claude_ai.is_imported_home)(home)                              | `home` was written by an importer ([`ingest()`](#astern.claude_ai.ingest) keeps its manifest there), so its files are the only copy of the chats it holds: a session no imported home holds any more is gone from the source (retired by a re-import, or removed by hand). |
| [`iter_messages`](#astern.claude_ai.iter_messages)(conv)                                 | `(who, text, message)` of each message of *conv* that says something, in order; `who` is `user` or `assistant`.                                                                                                                                                                               |
| [`read_conversations`](#astern.claude_ai.read_conversations)(export, \*[, strict])            | The conversation list of an export: a ZIP, a folder, or `conversations.json` itself.                                                                                                                                                                                                          |
| [`read_manifest`](#astern.claude_ai.read_manifest)(home)                                 | `{conversation id: stamp}` of what was last written into `home` (empty if none).                                                                                                                                                                                                              |
| [`refuse_incomplete`](#astern.claude_ai.refuse_incomplete)(export, \*, reads)                | Raise if *export* holds a conversations file that an importer does not read; else the names of those it does.                                                                                                                                                                                 |
| [`refuse_unread_conversations`](#astern.claude_ai.refuse_unread_conversations)(names, read, \*)        | Raise if an export holds a conversations file (`conversations*.json`, any case, also one still downloading) beyond those *read*: the chats in it would pass for deleted ones in a complete import.                                                                                            |

### astern.claude_ai.DFLT_FOLDER *= '~/Downloads'*

Where exports land unless told otherwise, and what their archive is called.

### astern.claude_ai.HOME_NAME *= 'claude-ai'*

The home’s directory name under `<data_dir>/homes/`, and so the `home` of every hit.

### astern.claude_ai.HREF *= 'https://claude.ai/chat/{uuid}'*

The page a conversation lives at.

### astern.claude_ai.PROJECT_DIR *= 'claude-ai'*

The one project directory inside the home (claude.ai chats have no cwd).

### astern.claude_ai.conversation_records(conv, `*`, href='https://claude.ai/chat/{uuid}', meta_type='claude-ai-meta')

One conversation as Claude Code-shaped transcript records.

`href` (a format string with `{uuid}`) and `meta_type` name where the
conversation lives and which export it came from; another assistant’s importer
([`astern.chatgpt`](astern.chatgpt.html.md#module-astern.chatgpt)) passes its own and reuses everything else.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.claude_ai.default_dest()

`<data_dir>/homes/claude-ai`: the synthetic home (follows `$ASTERN_DATA_DIR`).

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.claude_ai.find_exports(folder='~/Downloads')

Export archives (`data-*.zip`) in `folder`, newest first.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)]

### astern.claude_ai.home(dest=None)

The `claude-ai` [`Home`](astern.sources.html.md#astern.sources.Home) if an export was ingested.

* **Return type:**
  [`Home`](astern.sources.html.md#astern.sources.Home) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.claude_ai.ingest(export=None, `*`, folder='~/Downloads', dest=None, conversations=None, href='https://claude.ai/chat/{uuid}', meta_type='claude-ai-meta', project_dir='claude-ai', stamp=None, retire=None, complete=False)

Render an export into the `claude-ai` home; rewrite only what changed.

`export`: a ZIP, a folder, or `conversations.json`; without one, the newest
`data-*.zip` in `folder`. `conversations` bypasses reading (already-parsed
list, in this module’s shape). `href` and `meta_type` are passed to
[`conversation_records()`](#astern.claude_ai.conversation_records); `project_dir` names the home’s one project
directory. `stamp(conv)` is what says a conversation changed (default its
`updated_at`). `retire(uuid, old_stamp)` is asked about each conversation of an
earlier import that this one did not produce; a `True` moves its file out of the
home’s projects, to `<home>/retired/` (an importer whose session ids can change
between imports passes one). Without one, `absent` counts the conversations of
earlier imports that this export would hold if it were complete; `complete=True` says
that it is (one ZIP, of all time, of the only account imported here), and retires
them: they were deleted from the account. An export with a conversation that has no id
retires nothing: that one may be any of them. Returns counts and the home’s path.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.claude_ai.is_imported_home(home)

`home` was written by an importer ([`ingest()`](#astern.claude_ai.ingest) keeps its manifest there), so its
files are the only copy of the chats it holds: a session no imported home holds any
more is gone from the source (retired by a re-import, or removed by hand).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.claude_ai.iter_messages(conv)

`(who, text, message)` of each message of *conv* that says something, in order;
`who` is `user` or `assistant`.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]]

### astern.claude_ai.read_conversations(export, `*`, strict=False)

The conversation list of an export: a ZIP, a folder, or `conversations.json` itself.
An entry that is no conversation comes back as `{}`: one without an id, which
[`ingest()`](#astern.claude_ai.ingest) counts as skipped. An object that names no conversations counts as an
empty list; with `strict` it raises.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.claude_ai.read_manifest(home)

`{conversation id: stamp}` of what was last written into `home` (empty if none).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### astern.claude_ai.refuse_incomplete(export, `*`, reads)

Raise if *export* holds a conversations file that an importer does not read; else the
names of those it does. `reads` picks them from the names of a ZIP or a folder. A
loose file is judged by the files beside it and by its number; when it is a link, where
the link is, where the file is, and at each link in between. So is a link in a folder.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### astern.claude_ai.refuse_unread_conversations(names, read, `*`, hidden=())

Raise if an export holds a conversations file (`conversations*.json`, any case, also
one still downloading) beyond those *read*: the chats in it would pass for deleted ones
in a complete import. A name listed in *names* more often than in *read* counts as
unread; so does everything in *hidden*, whatever its name.

```pycon
>>> refuse_unread_conversations(["a/conversations.json"], ["a/conversations.json"])
>>> refuse_unread_conversations(["Conversations-001.JSON"], [])
Traceback (most recent call last):
...
ValueError: complete=True needs every chat to be read, and these were not: Conversations-001.JSON (remove duplicates, give the folder that holds them all, or import without complete=True)
```

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)
