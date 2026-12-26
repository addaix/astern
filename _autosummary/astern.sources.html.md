# astern.sources

Where the transcripts are: homes, session files, raw records.

A *home* is one `~/.claude`-shaped directory. The default is the one home this
process would use; a second account (`~/.claude-iq`) or a synced copy of another
machine’s home is just another entry in the list. Nothing here interprets a record;
that is [`astern.turns`](astern.turns.html.md#module-astern.turns) (turn pairs) and, for session-level meaning,
`openloops.transcripts`.

```pycon
>>> h = homes()
>>> [sf.session_id for sf in iter_session_files(h, max_sessions=2)]
```

### Module Attributes

| [`ALL_HOMES`](#astern.sources.ALL_HOMES)              | each local `~/.claude*` account home and each mirror of another machine's home (see [`discover_homes()`](#astern.sources.discover_homes)).        |
|-------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`DFLT_XA_CONFIG`](#astern.sources.DFLT_XA_CONFIG)         | `xa` rsyncs each configured SSH host's `~/.claude` into `<cache_dir>/<host>/`.                                                                                 |
| [`KINDS`](#astern.sources.KINDS)                  | How a nested transcript relates to its parent session.                                                                                                         |
| [`DFLT_PULL_MIN_INTERVAL`](#astern.sources.DFLT_PULL_MIN_INTERVAL) | After a failed or timed-out refresh, do not try again for this many seconds, so an unreachable host costs one `timeout` wait per interval, not one per search. |

### Functions

| [`discover_homes`](#astern.sources.discover_homes)(\*[, root, mirrors, imported])    | Every home this machine can see: local accounts first, then mirrors.                                                                                                                                                        |
|---------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`fast_loads`](#astern.sources.fast_loads)(line)                                 | Decode one JSON line: orjson where it provably agrees with `json.loads`.                                                                                                                                                    |
| [`homes`](#astern.sources.homes)([home])                                    | Resolve the `home=` seam to a list of [`Home`](#astern.sources.Home).                                                                                                                                |
| [`imported_homes_dir`](#astern.sources.imported_homes_dir)()                             | Where synthetic homes built from other sources live: `<data_dir>/homes/<name>/`.                                                                                                                                            |
| [`iter_session_files`](#astern.sources.iter_session_files)([home, since_days, ...])      | Yield transcript files across the given homes, newest first.                                                                                                                                                                |
| [`load_records`](#astern.sources.load_records)(path, \*[, loads, strict])          | Parse one JSONL transcript, tolerating blank and malformed lines.                                                                                                                                                           |
| [`local_homes`](#astern.sources.local_homes)()                                    | The accounts of this machine: a mirror or an import holds transcripts, not setup.                                                                                                                                           |
| [`mirrors_dir`](#astern.sources.mirrors_dir)()                                    | The directory holding mirrors of other machines' homes, one subdir per host.                                                                                                                                                |
| [`pull_mirrors`](#astern.sources.pull_mirrors)(\*[, force, timeout, min_interval]) | Refresh the mirrors of other machines' homes (`xa sync`), best effort.                                                                                                                                                      |
| [`spawned_by`](#astern.sources.spawned_by)(transcript)                           | What spawned the subagent of *transcript* (`agent-<id>.jsonl`), from the `agent-<id>.meta.json` Claude Code writes beside it: the `tool_use_id` of the call, the `agent_type` and, for a nested one, the `parent_agent_id`. |

### Classes

| [`Home`](#astern.sources.Home)(name, path)                         | One `~/.claude`-shaped directory, named so records can say where they came from.   |
|-------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------|
| [`SessionFile`](#astern.sources.SessionFile)(path, home, session_id, ...) | One transcript on disk, with the facts the ledger keys on (`size`, `mtime`).       |

### astern.sources.ALL_HOMES *= 'all'*

each local
`~/.claude*` account home and each mirror of another machine’s home (see
[`discover_homes()`](#astern.sources.discover_homes)). `$ASTERN_HOME`, when set, still pins the homes.

* **Type:**
  The `home=` value meaning “every home this machine can see”

### astern.sources.DFLT_PULL_MIN_INTERVAL *= 600.0*

After a failed or timed-out refresh, do not try again for this many seconds, so an
unreachable host costs one `timeout` wait per interval, not one per search.
A *successful* refresh needs no throttle of ours: `xa sync` itself skips a host
whose `.xa-synced-at` marker is fresh (xa 0.1.19 and later).

### astern.sources.DFLT_XA_CONFIG *= PosixPath('~/.config/xa/config.toml')*

`xa`
rsyncs each configured SSH host’s `~/.claude` into `<cache_dir>/<host>/`.

* **Type:**
  Where mirrors of other machines’ homes live when nothing says otherwise

### *class* astern.sources.Home(name, path)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One `~/.claude`-shaped directory, named so records can say where they came from.

### astern.sources.KINDS *= ('session', 'subagent', 'workflow')*

How a nested transcript relates to its parent session. `session` is a top-level
transcript; `subagent` lives under `<sid>/subagents/`; `workflow` under a
`<sid>/wf_*/` directory (the `Workflow` tool’s runs).

### *class* astern.sources.SessionFile(path, home, session_id, project_slug, kind, parent_id, size, mtime)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One transcript on disk, with the facts the ledger keys on (`size`, `mtime`).

### astern.sources.discover_homes(`*`, root=None, mirrors=None, imported=None)

Every home this machine can see: local accounts first, then mirrors.

Local: each `<root>/.claude*` directory with a `projects/` subdir (`root`
defaults to `~`), named as [`homes()`](#astern.sources.homes) names them (`claude`,
`claude-iq`). Mirrors: each `<mirrors>/<host>/` with a `projects/` subdir
(`mirrors` defaults to [`mirrors_dir()`](#astern.sources.mirrors_dir)), named after the host. Imported:
each `<imported>/<name>/` with a `projects/` subdir (see
[`imported_homes_dir()`](#astern.sources.imported_homes_dir), the default; none when `root` is given and
`imported` is not, so a test pointing `root` at a sandbox stays in it).

```pycon
>>> import tempfile
>>> with tempfile.TemporaryDirectory() as d:
...     for sub in ('.claude/projects', '.claude-iq/projects', 'm/host1/projects'):
...         Path(d, sub).mkdir(parents=True)
...     [h.name for h in discover_homes(root=d, mirrors=Path(d, 'm'))]
['claude', 'claude-iq', 'host1']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Home`](#astern.sources.Home)]

### astern.sources.fast_loads(line)

Decode one JSON line: orjson where it provably agrees with `json.loads`.

Falls back to `json.loads` when orjson is not installed, when the line has a run
of 19+ digits (orjson would silently turn a huge int into a float), and when orjson
rejects the line (`NaN`/`Infinity`/`-Infinity`, a lone surrogate escape or an
overflowing exponent are valid to `json.loads` only). A line neither decoder
accepts raises `ValueError`, as `json.loads` does.

```pycon
>>> fast_loads('{"a": [1, 2.5, null]}')
{'a': [1, 2.5, None]}
>>> fast_loads('{"n": 18446744073709551616}')["n"] == 2**64
True
>>> fast_loads('[NaN]')[0] != fast_loads('[NaN]')[0]
True
```

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### astern.sources.homes(home=None)

Resolve the `home=` seam to a list of [`Home`](#astern.sources.Home).

`None` → the one default home (`$ASTERN_HOME` or `~/.claude`).
`"all"` ([`ALL_HOMES`](#astern.sources.ALL_HOMES)) → `$ASTERN_HOME` if set, else every home
[`discover_homes()`](#astern.sources.discover_homes) finds (both accounts, plus mirrors of other machines).
A string or path → that one home. An iterable → several. A home’s name is its
directory name with the leading dot dropped (`claude`, `claude-iq`).

```pycon
>>> homes('/tmp/.claude-x')[0].name
'claude-x'
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Home`](#astern.sources.Home)]

### astern.sources.imported_homes_dir()

Where synthetic homes built from other sources live: `<data_dir>/homes/<name>/`.

The claude.ai data export ([`astern.claude_ai`](astern.claude_ai.html.md#module-astern.claude_ai)) was the first; the ChatGPT
export ([`astern.chatgpt`](astern.chatgpt.html.md#module-astern.chatgpt)) is the second.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.sources.iter_session_files(home=None, `*`, since_days=None, projects=None, max_sessions=None, kinds=('session',))

Yield transcript files across the given homes, newest first.

`since_days` keeps files modified within that window; `projects` keeps only
project dirs whose slug contains one of the substrings; `kinds` selects
top-level sessions and/or their nested `subagent` / `workflow` transcripts.
`max_sessions` caps the count after sorting, so it means “the N most recent”.
A transcript present in several homes is yielded once, from its newest copy.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`SessionFile`](#astern.sources.SessionFile)]

### astern.sources.load_records(path, `*`, loads=None, strict=False)

Parse one JSONL transcript, tolerating blank and malformed lines.

Unknown record types are kept as-is: the format drifts between Claude Code
versions and a parser that drops what it does not recognise loses data silently.

`loads` decodes one stripped, non-empty line (default: [`fast_loads()`](#astern.sources.fast_loads));
a line it rejects with `ValueError` is skipped, as is any non-object value.
A file that cannot be read has no records, unless `strict`: then the `OSError` is
raised, for a caller that would store “nothing” over what it holds.

```pycon
>>> import json, tempfile
>>> with tempfile.TemporaryDirectory() as d:
...     p = Path(d) / "t.jsonl"
...     _ = p.write_text('{"type": "x"}\n\noops\n[1]\n')
...     load_records(p, loads=json.loads)
[{'type': 'x'}]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.sources.local_homes()

The accounts of this machine: a mirror or an import holds transcripts, not setup.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Home`](#astern.sources.Home)]

### astern.sources.mirrors_dir()

The directory holding mirrors of other machines’ homes, one subdir per host.

`$ASTERN_MIRRORS` wins; else `xa`’s `[settings] cache_dir` (from
`$XA_CONFIG` or `~/.config/xa/config.toml`); else `~/.cache/xa/remotes`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.sources.pull_mirrors(`*`, force=False, timeout=120.0, min_interval=600.0)

Refresh the mirrors of other machines’ homes (`xa sync`), best effort.

A no-op returning `{"pulled": False, ...}` when `xa` is not installed, so
nothing here depends on it. Which hosts are stale is `xa`’s call (it keeps a
`.xa-synced-at` marker per host), so calling this often is cheap. What `xa`
cannot remember is a failure: after one (or a timeout) the next try waits
`min_interval` seconds (`force` overrides, and is passed on to `xa`). Never
prompts: stdin is closed, so an ssh asking for a password fails instead of
waiting, and `timeout` bounds an unreachable host.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.sources.spawned_by(transcript)

What spawned the subagent of *transcript* (`agent-<id>.jsonl`), from the
`agent-<id>.meta.json` Claude Code writes beside it: the `tool_use_id` of the call,
the `agent_type` and, for a nested one, the `parent_agent_id`. `{}` when there is
no such file (an older Claude Code) or it cannot be read; a value that is no plain name
(not text, too long, unprintable) is left out.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]
