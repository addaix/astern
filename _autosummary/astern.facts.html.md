# astern.facts

A metadata-only index over every transcript: what was called, by which model, who wrote.

`sync` keeps what a session *said* (turns, with their text). Measuring the agent setup over
months needs the opposite: every transcript, subagents included, and no text at all. This
module reads each transcript once and keeps, per transcript, a few small tables that
*reducers* extract from its records:

- `messages`: one row per API message, `[time, id, model, effort, input, cache write,
  cache read, output, cache write kept an hour]` (one message spans several lines; it is counted
  once). The last is a part of `cache write`, with a price of its own: 0 where a record does not say,
  and missing from the row of a transcript deleted before version 4, which has eight columns;
- `calls`: one row per tool call, `[time, id, tool, target, lines, cwd]`. The target is the
  file path, the skill, the subagent type, or the *programs* of a Bash command
  ([`command_programs()`](#astern.facts.command_programs)), never the command; `lines` is how many lines an edit adds;
  `cwd` is given when it changes, else `None`;
- `imports`: one row per source file written whole and not read or edited before,
  `[time, id, path, lines, names]`: the top-level modules or packages it imports, never its
  text, so that reuse can be told from rewriting;
- `prompts`: one row per message that starts work, `[time, id, writer, characters]`, with
  who wrote it ([`writer()`](#astern.facts.writer)), never what;
- `landed`: one row per commit made (`["commit", time, call id, short hash, cwd]`) and per
  pull request linked or merged (`["pr"/"merge", time, call id, "owner/repo#n", cwd]`), read
  from the results of the calls, so a commit joins its session with no trailer (a commit made
  with `git commit -q` prints no hash and is missed);
- `listings`: one row per list of skills the session was shown, `[time, id, skills,
  characters, first list?, names]`: which skills were installed, and what listing them costs;
- `about`: the session’s cwd, branch, version, entry point and bridge id, its tool results
  and how many were errors.

The index is one SQLite file (`<data dir>/facts.sqlite`), keyed by transcript, and
incremental: a transcript whose size and time did not change is not read again. `reducers=`
is the seam: another tool adds its own table to the same pass instead of reading the
transcripts a second time.

A resumed or forked session repeats the records of the one it came from, so rows carry a short
hash of the record’s id and [`rows()`](#astern.facts.rows) drops repeats across transcripts.

```pycon
>>> command_programs("cd /x && git commit -m 'a note' | cat", programs={"cd", "git", "cat"})
'cd && git commit | cat'
>>> writer({"origin": {"kind": "human"}, "promptSource": "typed"}, "do it")
'person'
```

### Module Attributes

| [`FACTS_VERSION`](#astern.facts.FACTS_VERSION)   | every transcript still on disk is then read again.                                       |
|------------------------------------------------------------------|------------------------------------------------------------------------------------------|
| [`SUBCOMMANDS`](#astern.facts.SUBCOMMANDS)     | Programs whose first word (two for `gh`) is a subcommand worth keeping, not an argument. |
| [`WRITER_OPENINGS`](#astern.facts.WRITER_OPENINGS) | Text openings that say who wrote a message whose record does not (older Claude Code).    |

### Functions

| [`about`](#astern.facts.about)(records)                              | The transcript's own facts: first and last time, cwd, branch, version, entry point, bridge id, tool results.                                                                                                                                                                                                                                                                               |
|----------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`calls`](#astern.facts.calls)(records)                              | One row per tool call: the tool, its target (no text), the lines an edit adds, the cwd when it changed.                                                                                                                                                                                                                                                                                    |
| [`command_programs`](#astern.facts.command_programs)(command, \*[, programs])   | A Bash command reduced to its programs, each with its subcommand, and the separators between them; a segment that starts with no known program (prose in a heredoc, code) is `_`.                                                                                                                                                                                                          |
| [`facts_path`](#astern.facts.facts_path)([db])                            | `db`, else `facts.sqlite` in astern's data folder.                                                                                                                                                                                                                                                                                                                                         |
| [`imported_names`](#astern.facts.imported_names)(path, text)                  | The top-level modules (Python) or packages (JS/TS) a source file imports, sorted.                                                                                                                                                                                                                                                                                                          |
| [`imports`](#astern.facts.imports)(records)                            | One row per new source file: a Write of a file the transcript had not touched before.                                                                                                                                                                                                                                                                                                      |
| [`landed`](#astern.facts.landed)(records)                             | The commits made, and the pull requests linked and merged, each once.                                                                                                                                                                                                                                                                                                                      |
| [`light_records`](#astern.facts.light_records)(path)                         | The records of a transcript the reducers read.                                                                                                                                                                                                                                                                                                                                             |
| [`listings`](#astern.facts.listings)(records)                           | Each list of skills the session was shown: how many, how long, their names.                                                                                                                                                                                                                                                                                                                |
| [`messages`](#astern.facts.messages)(records)                           | One row per API message: its model, effort and tokens (the last line's figures).                                                                                                                                                                                                                                                                                                           |
| [`path_programs`](#astern.facts.path_programs)()                             | The names of the executables on `$PATH`, and the shell's own that matter here.                                                                                                                                                                                                                                                                                                             |
| [`prompts`](#astern.facts.prompts)(records)                            | One row per message that starts or feeds work: when, who wrote it, how long it is.                                                                                                                                                                                                                                                                                                         |
| [`rows`](#astern.facts.rows)(table, \*[, db, id_column])            | `(transcript, row)` for every row of one table, a repeated record given once: the earliest transcript that holds it keeps it.                                                                                                                                                                                                                                                              |
| [`scan`](#astern.facts.scan)([home, db, reducers, since_days, ...]) | Bring the index up to date: read each new or changed transcript once.                                                                                                                                                                                                                                                                                                                      |
| [`short_id`](#astern.facts.short_id)(text)                              | A short hash of a record's id: enough to drop repeats, nothing to read back.                                                                                                                                                                                                                                                                                                               |
| [`transcripts`](#astern.facts.transcripts)(\*[, db, tables, kinds])        | Each indexed transcript, oldest first: its facts (`session`, `parent`, `kind`, `home`, `project`, `mtime`) and the named tables (default: all, those of added reducers too).                                                                                                                                                                                                               |
| [`writer`](#astern.facts.writer)(record, text)                        | Who wrote a `user` record: `person`, `session` (another one), `connector` (a person, through an app that relays to the session), `task` (a background task's notice, or the report of a subagent of this session), `schedule`, `program` (a headless run), `harness` (the summary of a compacted context too), `unknown`, or `""` for a line that asks nothing (a local command's output). |

### astern.facts.FACTS_VERSION *= 4*

every transcript still on disk is then
read again. One deleted since keeps the rows it had.

* **Type:**
  Raise it when a reducer’s rows change shape or meaning

### astern.facts.SUBCOMMANDS *= {'annals': 1, 'astern': 1, 'aws': 1, 'brew': 1, 'bun': 1, 'cargo': 1, 'correspond': 1, 'crowsnest': 1, 'docker': 1, 'equerry': 1, 'gh': 2, 'git': 1, 'ir': 1, 'npm': 1, 'ol': 1, 'opsward': 1, 'pip': 1, 'pnpm': 1, 'priv': 1, 'projreg': 1, 'skill': 1, 'systemctl': 1, 'uv': 1, 'wads': 1, 'whenthen': 1, 'yarn': 1}*

Programs whose first word (two for `gh`) is a subcommand worth keeping, not an argument.

### astern.facts.WRITER_OPENINGS *= (('<task-notification', 'task'), ('<cross-session-message', 'session'), ('Another Claude session sent', 'session'), ('From "', 'session'), ('<local-command', ''), ('<command-', 'person'), ('<bash-', 'person'), ('<system-reminder', 'harness'))*

Text openings that say who wrote a message whose record does not (older Claude Code).

### astern.facts.about(records)

The transcript’s own facts: first and last time, cwd, branch, version, entry point, bridge id, tool results.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.facts.calls(records)

One row per tool call: the tool, its target (no text), the lines an edit adds, the cwd
when it changed.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]

### astern.facts.command_programs(command, `*`, programs=None)

A Bash command reduced to its programs, each with its subcommand, and the separators
between them; a segment that starts with no known program (prose in a heredoc, code) is `_`.
Arguments are dropped, but for the path of a `SKILL.md` a segment names.

```pycon
>>> p = {"rg", "gh", "cat"}
>>> command_programs("gh search issues 'private words'; rg secret", programs=p)
'gh search issues ; rg'
>>> command_programs("cat ~/.claude/skills/a/SKILL.md | head", programs=p | {"head"})
'cat ~/.claude/skills/a/SKILL.md | head'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.facts.facts_path(db=None)

`db`, else `facts.sqlite` in astern’s data folder.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.facts.imported_names(path, text)

The top-level modules (Python) or packages (JS/TS) a source file imports, sorted.

```pycon
>>> imported_names("a.py", "import os.path, json as j\nfrom dol.base import Store\nfrom . import x")
['dol', 'json', 'os']
>>> imported_names("a.ts", "import {z} from 'zod'; import x from './x'; import '@a/b/c'")
['@a/b', 'zod']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### astern.facts.imports(records)

One row per new source file: a Write of a file the transcript had not touched before.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]

### astern.facts.landed(records)

The commits made, and the pull requests linked and merged, each once.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]

### astern.facts.light_records(path)

The records of a transcript the reducers read. A line is decoded only when it is an
assistant line, a prompt, a `bridge-session`, a `pr-link` or a skill listing; a tool result (most of the
bytes) becomes `{"type": "tool_result", "error": bool}`, decoded only when it reports a
commit or a merge (then with `landed`, `timestamp`, `cwd` and `call`).

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.facts.listings(records)

Each list of skills the session was shown: how many, how long, their names.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]

### astern.facts.messages(records)

One row per API message: its model, effort and tokens (the last line’s figures).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]

### astern.facts.path_programs()

The names of the executables on `$PATH`, and the shell’s own that matter here.

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### astern.facts.prompts(records)

One row per message that starts or feeds work: when, who wrote it, how long it is.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]

### astern.facts.rows(table, `*`, db=None, id_column=1)

`(transcript, row)` for every row of one table, a repeated record given once: the
earliest transcript that holds it keeps it.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)], [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]]

### astern.facts.scan(home='all', `*`, db=None, reducers=None, since_days=None, kinds=('session', 'subagent', 'workflow'), workers=1, budget=None)

Bring the index up to date: read each new or changed transcript once.

`reducers` adds or replaces tables (name to a function of the records); a transcript that
lacks one of them is read again. `budget` stops after that many seconds (the rest is read
by the next call, newest first). Returns counts: read, unchanged, left, bytes, seconds.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.facts.short_id(text)

A short hash of a record’s id: enough to drop repeats, nothing to read back.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### astern.facts.transcripts(`*`, db=None, tables=None, kinds=('session', 'subagent', 'workflow'))

Each indexed transcript, oldest first: its facts (`session`, `parent`, `kind`,
`home`, `project`, `mtime`) and the named tables (default: all, those of added reducers too). `kinds` keeps only those transcripts.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.facts.writer(record, text)

Who wrote a `user` record: `person`, `session` (another one), `connector` (a person,
through an app that relays to the session), `task` (a background
task’s notice, or the report of a subagent of this session), `schedule`, `program` (a
headless run), `harness` (the summary of a compacted context too), `unknown`, or
`""` for a line that asks nothing (a local command’s output). A slash command is a person’s.

The record says so since mid 2026 (`origin.kind`, `turnOrigin`, `promptSource`); before,
only the opening of the text does ([`WRITER_OPENINGS`](#astern.facts.WRITER_OPENINGS)), else it is `unknown`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)
