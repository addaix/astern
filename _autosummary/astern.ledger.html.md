# astern.ledger

Idempotency: what has already been analyzed, so no token is spent twice.

One ledger entry per session. It records the source file’s fingerprint (size and
mtime) and, per lens, the lens version and the last turn index the lens has seen.
[`plan()`](#astern.ledger.plan) turns that into one of three actions:

- `skip`        — this lens version already covered every turn that exists; or, for
  : an `L` (judged) lens, the store holds an older copy of the session
    (fewer turns, same split, same first turn; a shorter copy is trusted
    to be a prefix without checking) or there are no turns: an `L` lens
    never pays a judge for nothing.
- `incremental` — the session grew (it was resumed); analyze only the new turns,
  : from `from_index`. Only lenses that declare `incremental=True`
    get this; the rest fall back to `full`.
- `full`        — never analyzed, analyzed by an older lens version, or the turns the
  : lens saw are no longer the first ones (a re-split, caught by a digest
    of their uuids).

A heuristic (`H`) lens costs nothing, so it re-runs (`full`) whenever its findings
could point past the stored turns: on any shrink, to no turns included, and on a version
change even with no turns, or when never run on the session. The ledger earns its keep on the LLM lenses, where a resumed
session must not pay again for the turns it already paid for.

```pycon
>>> e = {}
>>> plan(e, lens='problems', version=1, n_turns=10, incremental=True).action
'full'
>>> mark(e, lens='problems', version=1, through_index=10, through_uuid='u10')
>>> plan(e, lens='problems', version=1, n_turns=10, incremental=True).action
'skip'
>>> p = plan(e, lens='problems', version=1, n_turns=14, incremental=True); p.action, p.from_index
('incremental', 10)
>>> plan(e, lens='problems', version=2, n_turns=14, incremental=True).action
'full'
>>> plan(e, lens='problems', version=1, n_turns=14, incremental=False).action
'full'
>>> grown = [{'uuid': f'u{i + 1}'} for i in range(14)]  # u10 is still turn 10: just grew
>>> plan(e, lens='problems', version=1, n_turns=14, incremental=True, turns=grown).action
'incremental'
>>> shifted = [{'uuid': 'new'}] + grown[:-1]  # a turn was inserted before it
>>> plan(e, lens='problems', version=1, n_turns=14, incremental=True, turns=shifted).action
'full'
```

### Functions

| `get_entry`(ledger, session_id)                                                                |                                                                                                                                                                                                                                                                                               |
|------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`mark`](#astern.ledger.mark)(entry, \*, lens, version, through_index) | Record that `lens` (at `version`) has now seen turns `[0, through_index)`.                                                                                                                                                                                                                    |
| [`plan`](#astern.ledger.plan)(entry, \*, lens, version, n_turns, ...)  | Decide what a lens has to do for a session, given its ledger entry.                                                                                                                                                                                                                           |
| [`source_changed`](#astern.ledger.source_changed)(entry, fingerprint, \*[, ...]) | Has the transcript file changed since the ledger last saw it, or were its turns extracted in an older shape (`turns_version`, default the current [`astern.turns.TURNS_VERSION`](astern.turns.html.md#astern.turns.TURNS_VERSION); an entry without one is version 1)? |
| `touch_source`(entry, \*, path, home, ...)                                                     |                                                                                                                                                                                                                                                                                               |
| [`turns_digest`](#astern.ledger.turns_digest)(turns)                           | A short fingerprint of the turn uuids, in order: what a lens saw, cheaply comparable.                                                                                                                                                                                                         |

### Classes

| [`Plan`](#astern.ledger.Plan)(action, from_index, reason)   |    |
|-------------------------------------------------------------------------------------|----|

### *class* astern.ledger.Plan(action, from_index, reason)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

### astern.ledger.mark(entry, , lens, version, through_index, through_uuid='', through_digest='', first_uuid='', turns_version=None, usage=None)

Record that `lens` (at `version`) has now seen turns `[0, through_index)`.

`through_uuid` is the last of them, `first_uuid` the first and `through_digest`
([`turns_digest()`](#astern.ledger.turns_digest)) all of them; with `turns_version`, the split of the stored turns
the lens saw (the entry’s `source`), they let [`plan()`](#astern.ledger.plan) tell a re-split from growth
or from an older copy.

`usage` accumulates across incremental runs so the entry always says what the
session has cost this lens in total.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.ledger.plan(entry, , lens, version, n_turns, incremental, turns=None, kind='L')

Decide what a lens has to do for a session, given its ledger entry.

Pass `turns` (the session’s current turn list) to have what the lens saw checked
against it: when the turns up to `through_index` are not the ones recorded, the turn
list changed under the lens, so it starts over (`full`) instead of trusting shifted
indexes. Fewer turns than the lens saw, with the same turn split, is an older copy of
the transcript in the store (another home, a lagging mirror), not a change: `skip`
for a judged lens (`kind` `'L'`), so a lagging copy never pays a judge again. A
heuristic lens (`kind` `'H'`) costs nothing and must not keep findings that point
past the stored turns, so any shrink re-runs it: `full`.
No turns (`n_turns` 0, or an empty `turns`: a missing turns record) never replaces
a judged lens’s result and never pays a judge: `skip`. A heuristic lens never run on
the session, run at another `version`, or run on turns that are gone, costs nothing and
may report on the session itself: `full` (heuristic lenses run in `sync`, which
re-reads a session whose turns record is missing, so no turns there means none).

* **Return type:**
  [`Plan`](#astern.ledger.Plan)

### astern.ledger.source_changed(entry, fingerprint, , turns_version=None)

Has the transcript file changed since the ledger last saw it, or were its turns
extracted in an older shape (`turns_version`, default the current
[`astern.turns.TURNS_VERSION`](astern.turns.html.md#astern.turns.TURNS_VERSION); an entry without one is version 1)?

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### astern.ledger.turns_digest(turns)

A short fingerprint of the turn uuids, in order: what a lens saw, cheaply comparable.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)
