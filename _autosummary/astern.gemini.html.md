# astern.gemini

Gemini chats as a searchable home, from Google Takeout.

Google Takeout’s *My Activity → Gemini Apps* gives `MyActivity.json`: one flat list
of activity entries, newest first, each a **single turn**. The prompt is the entry’s
`title` after a prefix in the account’s language (“Prompted “, “Eingegebener
Prompt: “…), the answer is HTML in `safeHtmlItem[].html`. This module turns such
an export into a home `gemini` (`<data_dir>/homes/gemini/`), the same way
[`astern.chatgpt`](astern.chatgpt.html.md#module-astern.chatgpt) and [`astern.claude_ai`](astern.claude_ai.html.md#module-astern.claude_ai) do, so `grep`, `sync` and
`recall` work on it unchanged.

- The export has no conversation ids, so turns are grouped into sessions by time:
  a gap longer than `gap_minutes` (default [`DFLT_GAP_MINUTES`](#astern.gemini.DFLT_GAP_MINUTES)) starts a new
  one. A session’s id is its first turn’s time, so a re-import that adds turns to the
  last session rewrites that session in place.
- Kept: the prompt and the answer as text (tags stripped, paragraphs kept). Left out:
  every other activity (feedback, Gems, extensions used, settings), attached files,
  images, and anything not in the export.
- Prompt prefixes are a seam (`prompt_prefixes=`, default [`PROMPT_PREFIXES`](#astern.gemini.PROMPT_PREFIXES));
  an entry with an answer whose title has no known prefix is kept with its title whole.
- Idempotent like the other imports: a session is rewritten only when one of its
  turns changed. A re-import that groups turns differently (a turn joining two
  sessions, a first turn aged out, another `gap_minutes`) moves the sessions it
  replaced to `<home>/retired/`; only sessions inside the export’s time span are
  touched, and a session a newer export wrote is never downgraded by an older one.
- **One Google account per home.** Takeout says nothing of the account, so a second
  account’s export would read as replacing the first’s sessions: import it into its
  own home (`dest=`). Sessions that only an older export holds stay in the home
  (auto-deleted activity is not removed). A retired session leaves the store at the
  next `sync` and the recall index at the next `index`.
- **Newer and older exports.** A Takeout ZIP’s name says when it was exported
  (`takeout-<UTC stamp>-NNN.zip`, [`export_time()`](#astern.gemini.export_time)); the home keeps the newest
  such time and that export’s first activity (`.exports.json`). A ZIP exported later
  rewrites its sessions even where they end after its own last activity (a deleted last
  turn shortens its session), but never one whose last turn is later than both the
  moment it was exported and its own last activity (another import knew of more). One exported earlier changes nothing from
  the newest export’s first activity on: it adds or rewrites only sessions that end
  before it (activity the newer export aged out). A session that straddles it is added
  up to it, so its earlier turns are searchable, unless the home holds a session of that
  time already: then it is left out whole. Two exports older than the newest are not told
  apart: import them oldest first too. A folder, a loose `MyActivity.json` or a ZIP renamed since keeps the rule
  below, and resets the record, so the next named ZIP is compared to nothing and keeps
  the rule below too.
- **Known limits of re-importing** (for an export whose time is not known, these
  cannot be told apart from an older export’s import): a session whose last turn was
  deleted is kept as it was (`kept_newer`) when that turn was later than anything the
  newer export still holds, until a later export has activity after it; a session that straddles
  the export’s start (its first turn aged out) is retired whole (a newer named export
  does this too), so its aged-out turns
  move to `retired/` with it rather than staying searchable; and re-importing an
  older export after a newer one can put a turn in two sessions or bring back an
  answer as the older export had it, inside the older export’s span. Import exports
  oldest first.

Not this: scraping gemini.google.com, its cookies or internal endpoints.

```pycon
>>> entries = [
...   {"header": "Gemini Apps", "title": "Prompted Where to eat in Lyon?",
...    "time": "2026-11-01T10:00:00.000Z", "products": ["Gemini Apps"],
...    "safeHtmlItem": [{"html": "<p>Try a <b>bouchon</b>.</p>"}]},
...   {"header": "Gemini Apps", "title": "Gave feedback: Good response",
...    "time": "2026-11-01T10:01:00.000Z", "products": ["Gemini Apps"]}]
>>> (s,) = sessions(entries)
>>> [(m["sender"], m["text"]) for m in s["chat_messages"]]
[('human', 'Where to eat in Lyon?'), ('assistant', 'Try a bouchon.')]
```

### Module Attributes

| [`HOME_NAME`](#astern.gemini.HOME_NAME)        | The home's directory name under `<data_dir>/homes/`, and so the `home` of every hit.                            |
|-------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------|
| [`PROJECT_DIR`](#astern.gemini.PROJECT_DIR)      | The one project directory inside the home (Gemini chats have no cwd).                                           |
| [`HREF`](#astern.gemini.HREF)             | Takeout gives no link to a chat; this is where its activity is listed.                                          |
| [`META_TYPE`](#astern.gemini.META_TYPE)        | The record type that marks a session as imported from Gemini.                                                   |
| [`DFLT_FOLDER`](#astern.gemini.DFLT_FOLDER)      | Where exports land unless told otherwise.                                                                       |
| [`DFLT_GAP_MINUTES`](#astern.gemini.DFLT_GAP_MINUTES) | A pause longer than this between two turns starts a new session.                                                |
| [`PROMPT_PREFIXES`](#astern.gemini.PROMPT_PREFIXES)  | The title prefixes Takeout puts before a prompt, by account language (English and German seen in real exports). |
| [`SID_PREFIX`](#astern.gemini.SID_PREFIX)       | this prefix and its first turn's UTC time.                                                                      |
| [`TITLE_CHARS`](#astern.gemini.TITLE_CHARS)      | How much of the first prompt names its session.                                                                 |
| [`HTML_HINT`](#astern.gemini.HTML_HINT)        | What to tell someone whose Takeout holds HTML.                                                                  |

### Functions

| [`default_dest`](#astern.gemini.default_dest)()                                   | `<data_dir>/homes/gemini`: the synthetic home (follows `$ASTERN_DATA_DIR`).                                                                                                                                         |
|---------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`export_time`](#astern.gemini.export_time)(export)                              | When a Takeout ZIP was exported, from its name (`takeout-20261216T100000Z-001.zip`); `None` for any other name, a folder or a loose file.                                                                           |
| [`find_exports`](#astern.gemini.find_exports)([folder])                           | Takeout archives in `folder` holding Gemini activity, newest first (by the time in a Takeout name, else the file's own).                                                                                            |
| [`html_only`](#astern.gemini.html_only)(names)                                 | Whether a Takeout holds Gemini activity as HTML only (Takeout's default), which this importer cannot read: the export has to be redone choosing JSON.                                                               |
| [`html_text`](#astern.gemini.html_text)(html)                                  | The text of an answer's HTML: tags dropped, blocks on their own lines, code in `<pre>` as written, table cells separated, scripts and styles left out.                                                              |
| [`ingest`](#astern.gemini.ingest)([export, folder, dest, gap_minutes, ...]) | Render a Gemini Takeout export into the `gemini` home; rewrite only what changed.                                                                                                                                   |
| [`iter_entries`](#astern.gemini.iter_entries)(export)                             | Every Gemini activity entry of an export: a Takeout ZIP, a folder holding `MyActivity.json` (searched below it), or that file.                                                                                      |
| [`parse_time`](#astern.gemini.parse_time)(value)                                | An ISO 8601 time, with any number of decimals, in UTC (one without a zone is read as UTC); `None` when it is not one.                                                                                               |
| [`read_sessions`](#astern.gemini.read_sessions)(export, \*\*options)               | The [`sessions()`](#astern.gemini.sessions) of an export's entries ([`iter_entries()`](#astern.gemini.iter_entries)).                                                           |
| [`sessions`](#astern.gemini.sessions)(entries, \*[, gap_minutes, ...])        | Group single-turn entries into sessions (a pause over `gap_minutes` splits), oldest first, each in the shape [`astern.claude_ai`](astern.claude_ai.html.md#module-astern.claude_ai) writes from. |

### astern.gemini.DFLT_FOLDER *= '~/Downloads'*

Where exports land unless told otherwise.

### astern.gemini.DFLT_GAP_MINUTES *= 30.0*

A pause longer than this between two turns starts a new session.

### astern.gemini.HOME_NAME *= 'gemini'*

The home’s directory name under `<data_dir>/homes/`, and so the `home` of every hit.

### astern.gemini.HREF *= 'https://myactivity.google.com/product/gemini'*

Takeout gives no link to a chat; this is where its activity is listed.

### astern.gemini.HTML_HINT *= 'this Takeout holds Gemini activity as HTML; export again choosing JSON under My Activity → Multiple formats'*

What to tell someone whose Takeout holds HTML.

### astern.gemini.META_TYPE *= 'gemini-meta'*

The record type that marks a session as imported from Gemini.

### astern.gemini.PROJECT_DIR *= 'gemini'*

The one project directory inside the home (Gemini chats have no cwd).

### astern.gemini.PROMPT_PREFIXES *= ('Prompted ', 'Eingegebener Prompt: ')*

The title prefixes Takeout puts before a prompt, by account language (English and
German seen in real exports). Extend through `prompt_prefixes=` for another one;
without it, a turn that has an answer is still kept, its title whole.

### astern.gemini.SID_PREFIX *= 'gemini-'*

this prefix and its first turn’s UTC time.

* **Type:**
  A session’s id

### astern.gemini.TITLE_CHARS *= 80*

How much of the first prompt names its session.

### astern.gemini.default_dest()

`<data_dir>/homes/gemini`: the synthetic home (follows `$ASTERN_DATA_DIR`).

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.gemini.export_time(export)

When a Takeout ZIP was exported, from its name (`takeout-20261216T100000Z-001.zip`);
`None` for any other name, a folder or a loose file.

```pycon
>>> export_time("takeout-20261216T100000Z-001.zip").isoformat()
'2026-12-16T10:00:00+00:00'
>>> export_time("MyActivity.json") is None
True
```

* **Return type:**
  [`datetime`](https://docs.python.org/3/library/datetime.html#datetime.datetime) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.gemini.find_exports(folder='~/Downloads')

Takeout archives in `folder` holding Gemini activity, newest first (by the time
in a Takeout name, else the file’s own). Only the archive’s list of names is read.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)]

### astern.gemini.html_only(names)

Whether a Takeout holds Gemini activity as HTML only (Takeout’s default), which
this importer cannot read: the export has to be redone choosing JSON.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.gemini.html_text(html)

The text of an answer’s HTML: tags dropped, blocks on their own lines, code in
`<pre>` as written, table cells separated, scripts and styles left out.

```pycon
>>> html_text("<p>One &amp; two</p><ul><li>a</li><li>b</li></ul>")
'One & two\na\nb'
>>> html_text("<pre>def f():\n    return 1</pre><table><tr><td>x</td><td>y</td></tr></table>")
'def f():\n    return 1\nx | y'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.gemini.ingest(export=None, `*`, folder='~/Downloads', dest=None, gap_minutes=30.0, prompt_prefixes=('Prompted ', 'Eingegebener Prompt: '))

Render a Gemini Takeout export into the `gemini` home; rewrite only what changed.

`export`: a Takeout ZIP, a folder, or `MyActivity.json`; without one, the newest
Takeout ZIP holding Gemini activity in `folder`. Returns counts and the home’s path.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.gemini.iter_entries(export)

Every Gemini activity entry of an export: a Takeout ZIP, a folder holding
`MyActivity.json` (searched below it), or that file.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.gemini.parse_time(value)

An ISO 8601 time, with any number of decimals, in UTC (one without a zone is read as
UTC); `None` when it is not one.

```pycon
>>> parse_time("2026-11-01T11:00:00.5+01:00") == parse_time("2026-11-01T10:00:00.500Z")
True
```

* **Return type:**
  [`datetime`](https://docs.python.org/3/library/datetime.html#datetime.datetime) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.gemini.read_sessions(export, \*\*options)

The [`sessions()`](#astern.gemini.sessions) of an export’s entries ([`iter_entries()`](#astern.gemini.iter_entries)).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.gemini.sessions(entries, `*`, gap_minutes=30.0, prompt_prefixes=('Prompted ', 'Eingegebener Prompt: '), before=None)

Group single-turn entries into sessions (a pause over `gap_minutes` splits),
oldest first, each in the shape [`astern.claude_ai`](astern.claude_ai.html.md#module-astern.claude_ai) writes from. `before` leaves
out the turns from that time on.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]
