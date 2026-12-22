# astern.importers

The chat importers: one registry, so a new assistant’s export is one entry.

Each importer turns an assistant’s official data export into a searchable home
([`astern.claude_ai`](astern.claude_ai.html.md#module-astern.claude_ai), [`astern.chatgpt`](astern.chatgpt.html.md#module-astern.chatgpt), [`astern.gemini`](astern.gemini.html.md#module-astern.gemini)). An
[`Importer`](#astern.importers.Importer) names its home, says whether a path is one of its exports, finds its
exports in a folder, and ingests one. [`chat_import()`](#astern.importers.chat_import) loops over `IMPORTERS`:
it takes the importer asked for, else the one that recognises the path, else the
newest export any of them finds.

```pycon
>>> [i.name for i in IMPORTERS]
['claude-ai', 'chatgpt', 'gemini']
>>> importer_for('gemini').home
'gemini'
```

### Module Attributes

| [`HEAD_BYTES`](#astern.importers.HEAD_BYTES)   | How much of a loose `conversations.json` is read to tell its maker.   |
|---------------------------------------------------------------|-----------------------------------------------------------------------|

### Functions

| [`chat_import`](#astern.importers.chat_import)([export, source, folder, ...])   | Make an assistant's chat export searchable as its home.   |
|-----------------------------------------------------------------------------------------------|-----------------------------------------------------------|
| [`detect`](#astern.importers.detect)(export, \*[, importers])              | The importer whose export `export` is.                    |
| [`importer_for`](#astern.importers.importer_for)(source, \*[, importers])        | The importer named `source` (its name or its home).       |

### Classes

| [`Importer`](#astern.importers.Importer)(name, home, is_export, ...[, doc, ...])   | One assistant's export: its home, how to recognise and find it, how to read it.   |
|-----------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|

### astern.importers.HEAD_BYTES *= 65536*

How much of a loose `conversations.json` is read to tell its maker.

### *class* astern.importers.Importer(name, home, is_export, find_exports, ingest, doc='', can_be_complete=False, read=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One assistant’s export: its home, how to recognise and find it, how to read it.

#### can_be_complete *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

an export can hold every chat there is (a Google Takeout
holds a span of time, and [`astern.gemini`](astern.gemini.html.md#module-astern.gemini) retires what it replaces by itself)

* **Type:**
  `ingest` takes `complete`

#### read *: [Callable](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[..., [Iterable](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable)[[dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]]] | [None](https://docs.python.org/3/builtins/constants.html#None)* *= None*

The conversations of one export, in the shape [`astern.claude_ai`](astern.claude_ai.html.md#module-astern.claude_ai) writes from
([`astern.conversations.iter_conversations()`](astern.conversations.html.md#astern.conversations.iter_conversations) makes plain records of them)

### astern.importers.chat_import(export=None, \*, source=None, folder='~/Downloads', complete=False, importers=(Importer(name='claude-ai', home='claude-ai', is_export=<function \_is_claude_ai>, find_exports=<function find_exports>, ingest=<function ingest>, doc='claude.ai: Settings → Privacy → Export data', can_be_complete=True, read=<function read_conversations>), Importer(name='chatgpt', home='chatgpt', is_export=<function \_is_chatgpt>, find_exports=<function find_exports>, ingest=<function ingest>, doc='ChatGPT: Settings → Data controls → Export data', can_be_complete=True, read=<function read_threads>), Importer(name='gemini', home='gemini', is_export=<function \_is_gemini>, find_exports=<function find_exports>, ingest=<function ingest>, doc='Gemini: Google Takeout → My Activity → Gemini Apps', can_be_complete=False, read=<function read_sessions>)))

Make an assistant’s chat export searchable as its home.

`source` names the importer (`claude-ai`, `chatgpt`, `gemini`); without it,
the importer that recognises `export`; without `export` either, the newest
export any importer finds in `folder`. `complete=True`: the export holds every chat
of the account, so a stored one it lacks was deleted there and is retired.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.importers.detect(export, \*, importers=(Importer(name='claude-ai', home='claude-ai', is_export=<function \_is_claude_ai>, find_exports=<function find_exports>, ingest=<function ingest>, doc='claude.ai: Settings → Privacy → Export data', can_be_complete=True, read=<function read_conversations>), Importer(name='chatgpt', home='chatgpt', is_export=<function \_is_chatgpt>, find_exports=<function find_exports>, ingest=<function ingest>, doc='ChatGPT: Settings → Data controls → Export data', can_be_complete=True, read=<function read_threads>), Importer(name='gemini', home='gemini', is_export=<function \_is_gemini>, find_exports=<function find_exports>, ingest=<function ingest>, doc='Gemini: Google Takeout → My Activity → Gemini Apps', can_be_complete=False, read=<function read_sessions>)))

The importer whose export `export` is.

* **Return type:**
  [`Importer`](#astern.importers.Importer)

### astern.importers.importer_for(source, \*, importers=(Importer(name='claude-ai', home='claude-ai', is_export=<function \_is_claude_ai>, find_exports=<function find_exports>, ingest=<function ingest>, doc='claude.ai: Settings → Privacy → Export data', can_be_complete=True, read=<function read_conversations>), Importer(name='chatgpt', home='chatgpt', is_export=<function \_is_chatgpt>, find_exports=<function find_exports>, ingest=<function ingest>, doc='ChatGPT: Settings → Data controls → Export data', can_be_complete=True, read=<function read_threads>), Importer(name='gemini', home='gemini', is_export=<function \_is_gemini>, find_exports=<function find_exports>, ingest=<function ingest>, doc='Gemini: Google Takeout → My Activity → Gemini Apps', can_be_complete=False, read=<function read_sessions>)))

The importer named `source` (its name or its home).

* **Return type:**
  [`Importer`](#astern.importers.Importer)
