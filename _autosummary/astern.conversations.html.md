# astern.conversations

The chats of an assistant’s data export as plain records, without the Claude Code shape.

The importers ([`astern.importers`](astern.importers.html.md#module-astern.importers)) turn an export into a searchable home. This is the
same reading for a tool that only wants the chats: [`iter_conversations()`](#astern.conversations.iter_conversations) yields one
[`Conversation`](#astern.conversations.Conversation) per chat, with its source, id, time, title and what the user wrote.
Nothing is stored.

- claude.ai and ChatGPT: one record per conversation, on the branch the user ended on
  ([`astern.claude_ai`](astern.claude_ai.html.md#module-astern.claude_ai), [`astern.chatgpt`](astern.chatgpt.html.md#module-astern.chatgpt)).
- Gemini: Google Takeout has no conversations, so turns are grouped into sessions by time
  ([`astern.gemini`](astern.gemini.html.md#module-astern.gemini)); `gap_minutes=0` gives one record per prompt (two sent at the
  very same time stay together), and `prompt_prefixes` names the title prefixes of the account’s language.
- A conversation that comes twice (the same id in two parts) is given once, as it first
  comes. A record that says nothing at all is left out.
- ChatGPT’s numbered parts are read one at a time; the other two exports are one file each,
  read whole.

A copy of this parsing that must live elsewhere (a stdlib-only script vendored into a
skill, say) can be checked against it on the exports and the expected records in
`tests/data/exports/`.

```pycon
>>> import json, tempfile
>>> chat = {"uuid": "c1", "name": "Trip plan", "created_at": "2026-11-01T10:00:00Z",
...         "chat_messages": [{"sender": "human", "text": "Where to eat in Lyon?"},
...                           {"sender": "assistant", "text": "Try a bouchon."}]}
>>> with tempfile.TemporaryDirectory() as d:
...     _ = Path(d, "conversations.json").write_text(json.dumps([chat]))
...     (c,) = iter_conversations(d)
>>> c.source, c.id, c.title, c.user_texts, c.created.year
('claude-ai', 'c1', 'Trip plan', ('Where to eat in Lyon?',), 2026)
```

### Functions

| [`iter_conversations`](#astern.conversations.iter_conversations)(export, \*[, source, ...])   | Every conversation of `export` (a ZIP, a folder or the JSON file), each once.   |
|--------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------|

### Classes

| [`Conversation`](#astern.conversations.Conversation)(source, id, created, title, ...)   | One chat, reduced to what the user asked.   |
|--------------------------------------------------------------------------------------------------|---------------------------------------------|

### *class* astern.conversations.Conversation(source, id, created, title, user_texts)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One chat, reduced to what the user asked.

#### created *: [datetime](https://docs.python.org/3/library/datetime.html#datetime.datetime) | [None](https://docs.python.org/3/builtins/constants.html#None)*

when it started, in UTC; `None` when the export does not say

#### id *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

the conversation’s id in its export; `""` when it has none

#### source *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

`claude-ai`, `chatgpt` or `gemini`

* **Type:**
  the importer’s name

#### user_texts *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]*

what the user wrote, one text per message, oldest first

### astern.conversations.iter_conversations(export, \*, source=None, importers=(Importer(name='claude-ai', home='claude-ai', is_export=<function \_is_claude_ai>, find_exports=<function find_exports>, ingest=<function ingest>, doc='claude.ai: Settings → Privacy → Export data', can_be_complete=True, read=<function read_conversations>), Importer(name='chatgpt', home='chatgpt', is_export=<function \_is_chatgpt>, find_exports=<function find_exports>, ingest=<function ingest>, doc='ChatGPT: Settings → Data controls → Export data', can_be_complete=True, read=<function read_threads>), Importer(name='gemini', home='gemini', is_export=<function \_is_gemini>, find_exports=<function find_exports>, ingest=<function ingest>, doc='Gemini: Google Takeout → My Activity → Gemini Apps', can_be_complete=False, read=<function read_sessions>)), \*\*options)

Every conversation of `export` (a ZIP, a folder or the JSON file), each once.

`source` names the importer; without it, the one that recognises the export.
`options` go to that importer’s reader ([`astern.importers.Importer.read`](astern.importers.html.md#astern.importers.Importer.read)):
`gap_minutes` and `prompt_prefixes` for Gemini. An unknown `source` or a path no
importer recognises raises here, not at the first conversation.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Conversation`](#astern.conversations.Conversation)]
