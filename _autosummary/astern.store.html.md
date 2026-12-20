# astern.store

Where records, findings and the ledger live: one directory, several JSON stores.

The `store=` seam. The default is files under `~/.local/share/astern/` (or
`$ASTERN_DATA_DIR`) through `dol.JsonFiles`, which is a real store, not a stub:
it survives restarts, is greppable, and a session’s turns are one file you can open.
Any other `MutableMapping` of the same key shape serves the same code — a dict for
tests, an S3 store when the corpus outgrows a laptop.

Key shapes (all end in `.json` on disk; keys are relative paths):

- `sessions`   `<sid>`                   session meta (see [`astern.turns.session_meta()`](astern.turns.html.md#astern.turns.session_meta)) + source facts
- `turns`      `<sid>`                   the list of turn records of that session
- `findings`   `<lens>/<sid>`            the list of findings one lens produced for one session
- `ledger`     `<sid>`                   what has been analyzed, by which lens version, through which turn
- `judgments`  `<lens>/<sid>/<n>`        raw judge calls: prompt size, output, usage — the cost model’s data (the latest call from turn `n`; earlier ones from that turn are `<n>-<k>`)
- `candidates` `<candidate id>`          cross-session recurring patterns ([`astern.recurring`](astern.recurring.html.md#module-astern.recurring)): score, detector spec, status, issue link
- `events`     `<source>/<event id>`     records another tool delivers ([`astern.spend`](astern.spend.html.md#module-astern.spend) writes `spend/<time>-<scope>-<id>-<level>`)
- `levels`     `<source>/<scope>/<id>`   the level each watched thing is at, so an event is written once per crossing
- `topics`     `<topic id>`              a topic’s members, names and digest ([`astern.topics`](astern.topics.html.md#module-astern.topics))
- `pages`      `<topic id>`              a topic’s living page, markdown (`.md` on disk, a `str` value)

```pycon
>>> s = MemoryStore()
>>> s.sessions['abc'] = {'title': 'x'}; s.sessions['abc']['title']
'x'
```

### Functions

| [`data_dir`](#astern.store.data_dir)([root])   | `root` → `$ASTERN_DATA_DIR` → `~/.local/share/astern`.                                                            |
|---------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------|
| [`mk_store`](#astern.store.mk_store)([store])  | Resolve the `store=` seam: a [`Store`](#astern.store.Store), a directory, or the default. |

### Classes

| [`MemoryStore`](#astern.store.MemoryStore)()   | The same stores as dicts; what tests and dry runs use.         |
|------------------------------------------------------------------|----------------------------------------------------------------|
| [`Store`](#astern.store.Store)([root])   | The stores of `KINDS`, lazily opened under one data directory. |

### *class* astern.store.MemoryStore

Bases: [`Store`](#astern.store.Store)

The same stores as dicts; what tests and dry runs use.

### *class* astern.store.Store(root=data_dir())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The stores of `KINDS`, lazily opened under one data directory.

### astern.store.data_dir(root=None)

`root` → `$ASTERN_DATA_DIR` → `~/.local/share/astern`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### astern.store.mk_store(store=None)

Resolve the `store=` seam: a [`Store`](#astern.store.Store), a directory, or the default.

* **Return type:**
  [`Store`](#astern.store.Store)
