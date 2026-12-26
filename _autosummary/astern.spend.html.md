# astern.spend

Spend thresholds: a warning level and a hard level per session or per project.

`astern` already reads token use per session, but a runaway session used to be
noticed only in a later report. [`check()`](#astern.spend.check) compares the running totals of live and
recent sessions, and of each project over a window, to thresholds from the settings,
and writes **one event per crossing**. An event is not repeated until the level clears:
`none → warn` emits `warn`, `warn → hard` emits `hard`, `none → hard` emits
`hard` once; falling back below a level clears it silently, so a later crossing emits
again.

Delivery is another tool’s job. Events are JSON files under `<store>/events/spend/`
that any notifier can read, and [`check()`](#astern.spend.check) takes a `notify=` callback called once
per new event. `astern refresh` runs the check after sync and index when thresholds
are configured.

Settings (the `spend` section of `$ASTERN_SETTINGS`, else
`$XDG_CONFIG_HOME/astern/settings.json`, else `~/.config/astern/settings.json`; or
pass the mapping as `settings=`):

```default
{"spend": {
  "window_hours": 24,                 # recent sessions, and the project window
  "session": {"warn": {"tokens": 2e7}, "hard": {"tokens": 6e7}},
  "project": {"warn": {"cost_usd": 50}},
  "projects": {"astern": {"session": {"hard": {"tokens": 1e8}}},   # merged per level;
               "scratch": {"session": {"warn": null}, "project": null}},  # null = off
  "prices": {"claude-opus-*": {"input_tokens": 15, "output_tokens": 75,
                               "cache_creation_input_tokens": 18.75,
                               "cache_read_input_tokens": 1.5}},   # USD per million
  "token_keys": ["input_tokens", "output_tokens",
                 "cache_creation_input_tokens", "cache_read_input_tokens"]
}}
```

A level is crossed when any of its metrics (`tokens`, `cost_usd`) reaches its
limit. A session’s total is the whole session, its subagents and workflows included;
a project’s is every turn of the project whose timestamp falls in the window. Cost is
an estimate from `prices` (USD per million tokens of each usage kind it names, matched
to the model by `fnmatch`); a model with no price adds nothing and is named in the
event’s `unpriced_models`. A session’s figures also carry Claude Code’s own
`reported_cost_usd` when its transcript has one. A project with no turn left in the
window clears its level.

```pycon
>>> from astern.store import MemoryStore
>>> s = MemoryStore()
>>> s.sessions['a'] = {'project': 'p', 'ended_at': '2026-09-01T10:00:00Z'}
>>> s.turns['a'] = [{'timestamp': '2026-09-01T10:00:00Z', 'models': ['m'],
...                  'usage': {'input_tokens': 900, 'output_tokens': 200}}]
>>> cfg = {'session': {'warn': {'tokens': 1000}}}
>>> out = check(store=s, settings=cfg, now='2026-09-01T12:00:00Z')
>>> [(e['scope'], e['id'], e['level'], e['figures']['tokens']) for e in out['events']]
[('session', 'a', 'warn', 1100)]
>>> check(store=s, settings=cfg, now='2026-09-01T12:00:00Z')['events']  # not repeated
[]
```

### Module Attributes

| [`NESTED_KEEP_DAYS`](#astern.spend.NESTED_KEEP_DAYS)   | How long `refresh` keeps the subagent transcripts of a session gone quiet (or the window, if longer): a session resumed later still counts what its earlier subagents spent.   |
|---------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`MAX_TOKEN_COUNT`](#astern.spend.MAX_TOKEN_COUNT)    | A stored token count above this is damage, not use, and counts as 0 (a far larger one would not even convert to a float for the cost).                                         |
| [`EVENT_WRITE_TRIES`](#astern.spend.EVENT_WRITE_TRIES)  | How many keys an event tries when its own is blocked (a directory in its place), before it is named unreadable instead.                                                        |
| [`EVENT_MAX_SUFFIX`](#astern.spend.EVENT_MAX_SUFFIX)   | The most suffixes an event looks through for a free key (crossings in one second).                                                                                             |

### Functions

| [`check`](#astern.spend.check)(\*[, store, settings, notify, now, dry_run])   | Compare recent running totals to the thresholds; write one event per crossing.   |
|-------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------|
| [`configured`](#astern.spend.configured)(section)                                  | Whether any threshold is set (prices alone do not make a check worth running).   |
| [`events`](#astern.spend.events)(\*[, store, since, limit])                    | Spend events written so far, newest first (`since`: an ISO time to keep after).  |
| [`level_of`](#astern.spend.level_of)(figures, levels)                            | The highest level whose limits `figures` reach, and the metric that reached it.  |
| [`load_settings`](#astern.spend.load_settings)([settings])                            | The validated `spend` section; `{}` when nothing is configured.                  |
| [`settings_path`](#astern.spend.settings_path)()                                      | `$ASTERN_SETTINGS` → `$XDG_CONFIG_HOME/astern/settings.json` → `~/.config/...`.  |
| [`totals`](#astern.spend.totals)(store, \*, since[, until, token_keys, ...])   | Running figures of recent sessions and of each project's window.                 |

### astern.spend.EVENT_MAX_SUFFIX *= 1000*

The most suffixes an event looks through for a free key (crossings in one second).

### astern.spend.EVENT_WRITE_TRIES *= 3*

How many keys an event tries when its own is blocked (a directory in its place),
before it is named unreadable instead.

### astern.spend.MAX_TOKEN_COUNT *= 1000000000000000*

A stored token count above this is damage, not use, and counts as 0 (a far larger one
would not even convert to a float for the cost).

### astern.spend.NESTED_KEEP_DAYS *= 30.0*

How long `refresh` keeps the subagent transcripts of a session gone quiet (or the window,
if longer): a session resumed later still counts what its earlier subagents spent.

### astern.spend.check(`*`, store=None, settings=None, notify=None, now=None, dry_run=False)

Compare recent running totals to the thresholds; write one event per crossing.

Returns `configured` (`False` when no threshold is set: stored levels are then
cleared only when the settings hold a `spend` section, so a run that cannot see
the settings, such as a scheduled one without `$ASTERN_SETTINGS`, leaves them), the
`window`, every session and project currently at a level (`at_level`), and the
`events` written by this call. `notify(event)` is called once per new event,
as soon as it and its level are written; its failure is reported in `notify_errors` and does not undo
the event. `unreadable` lists stored entries that are not objects: a session’s
is left out, a level entry is read as no level and rewritten; an event no key can be
written under (a directory in its place) is named `events/<key>`, still returned and
notified. `dry_run` computes everything and writes nothing (so it cannot tell an event
that would be blocked).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.spend.configured(section)

Whether any threshold is set (prices alone do not make a check worth running).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.spend.events(`*`, store=None, since=None, limit=50)

Spend events written so far, newest first (`since`: an ISO time to keep after).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.spend.level_of(figures, levels)

The highest level whose limits `figures` reach, and the metric that reached it.

```pycon
>>> level_of({'tokens': 50, 'cost_usd': 2.0}, {'warn': {'tokens': 40}, 'hard': {'cost_usd': 3}})
('warn', {'metric': 'tokens', 'value': 50, 'limit': 40})
>>> level_of({'tokens': 5}, {'warn': {'tokens': 40}})
(None, {})
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### astern.spend.load_settings(settings=None)

The validated `spend` section; `{}` when nothing is configured.

`settings` is the section itself, a whole settings mapping holding a `spend`
key, a path to a JSON file, or `None` for [`settings_path()`](#astern.spend.settings_path) (absent → `{}`).
A file holds the whole app’s settings, so one without a `spend` key reads as
`{}`; a mapping without one is read as the section itself, so a key it does not
know is an error (a typo must not pass for “no thresholds”).

```pycon
>>> load_settings({'spend': {'session': {'warn': {'tokens': 5}}}})['session']
{'warn': {'tokens': 5}}
>>> load_settings({'session': {'warn': {'tokn': 5}}})
Traceback (most recent call last):
...
ValueError: spend.session.warn: unknown metric 'tokn' (known: tokens, cost_usd)
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### astern.spend.settings_path()

`$ASTERN_SETTINGS` → `$XDG_CONFIG_HOME/astern/settings.json` → `~/.config/...`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.spend.totals(store, `*`, since, until=None, token_keys=('input_tokens', 'output_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'), prices=None, unreadable=None)

Running figures of recent sessions and of each project’s window.

`session`: each top-level session that it or any of its subagents was active in
since `since`, with its *whole* total (subagents included, as far back as the store
holds them: `refresh` keeps those of a session quiet for [`NESTED_KEEP_DAYS`](#astern.spend.NESTED_KEEP_DAYS) no
longer). A turn several
transcripts of it hold, as a fork repeats its parent’s, counts once, with
the work each adds to it (`_uncounted()`). `project`: per
project, every turn timestamped at or after `since` and, given `until` (a
back-dated check), not after it. A session whose stored meta is not a readable
mapping is left out, a parent id that is not a string is read as none, and a damaged
turn list or turn is left out: each noted in `unreadable`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]]
