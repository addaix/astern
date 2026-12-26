# astern.refresh

Keep astern’s store and recall index fresh, and say so when they are not.

The first link of the improvement chain `sync → recurring → propose → effect`: every
later lens assumes a fresh corpus, and on one real installation nothing ran
`astern sync` for 23 days while `astern recall` kept answering from the old index.

Three verbs, all plain functions (`astern.tools` re-exports them):

- [`refresh()`](#astern.refresh.refresh) — `sync` over every home, then the incremental index build, then
  the spend-threshold check ([`astern.spend`](astern.spend.html.md#module-astern.spend), when thresholds are configured; the
  subagent transcripts of its window are synced for it), then
  the topic pages ([`astern.topics`](astern.topics.html.md#module-astern.topics), rewriting only the topics that changed), then
  [`status()`](#astern.refresh.status) as the verdict (it raises [`Stale`](#astern.refresh.Stale) when something is too old, so
  > the scheduler’s failure handling sees a non-zero exit).
- [`status()`](#astern.refresh.status) — newest sync, newest index build, and their ages; read-only.
- [`install_schedule()`](#astern.refresh.install_schedule) — register the shipped `astern-refresh` intent with
  `whenthen` and add the nightly job. Idempotent. The clock is whenthen’s: astern
  writes no launchd plist and no crontab line.

The two timestamps live in one small `refresh.json` beside the store (a heartbeat,
because a sync that finds nothing new rewrites no session record, so the per-session
`synced_at` cannot say “I ran last night”).

```pycon
>>> import tempfile, pathlib
>>> d = tempfile.mkdtemp()
>>> status(store=d)['ok']
False
>>> stamp('synced_at', store=d); stamp('indexed_at', store=d)
>>> status(store=d)['ok']
True
```

### Functions

| [`install_schedule`](#astern.refresh.install_schedule)(\*[, at, improve_at, delay, ...])   | Register the intents and add the nightly jobs to `whenthen`.                                                 |
|-------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------|
| [`refresh`](#astern.refresh.refresh)(\*[, index, spend, topics, settings, ...])   | `sync` every home, rebuild the recall index (incremental), check the spend thresholds; raise if stale after. |
| [`stamp`](#astern.refresh.stamp)(key, \*[, store])                              | Record that `key` (`synced_at` or `indexed_at`) happened just now.                                           |
| [`status`](#astern.refresh.status)(\*[, max_age_hours, strict, store])           | Newest sync and index build with their ages; `ok` when both are under the limit.                             |

### Exceptions

| [`Stale`](#astern.refresh.Stale)   | The store or the index is older than the threshold (or has never been built).   |
|----------------------------------------------------------|---------------------------------------------------------------------------------|

### *exception* astern.refresh.Stale

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

The store or the index is older than the threshold (or has never been built).

### astern.refresh.install_schedule(`*`, at='03:00', improve_at='03:30', delay='30s', source=None, quote=None, dry_run=False)

Register the intents and add the nightly jobs to `whenthen`. Idempotent.

Two jobs: `astern-refresh` at `at` (sync + index) and, unless `improve_at` is
`None`, `astern-improve` at `improve_at` (recurring → propose → effect), half
an hour later so the refresh has finished.

`source` and `quote` are whenthen’s audit pair: the session the owner spoke to
and their words. Pass them when the owner asked; whenthen stores them with the job.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.refresh.refresh(`*`, index=True, spend=True, topics=True, settings=None, max_age_hours=26.0, store=None)

`sync` every home, rebuild the recall index (incremental), check the spend
thresholds; raise if stale after.

`index=False` skips the index build (it needs the optional `astern[recall]`).
`spend` runs the spend-threshold check ([`astern.spend`](astern.spend.html.md#module-astern.spend)) when the settings
(`settings`, a JSON file; default `~/.config/astern/settings.json`) configure any
threshold; its crossings become events, see `astern spend-events`. A session’s spend
includes its subagents, so their transcripts written inside the spend window are
synced just before it, into a store of the check’s own that no other verb reads.
It runs after the sync and the index and cannot stop them: a bad settings file is raised only
after the status has been checked. `topics` regroups the sessions into topics and
rewrites the page of each topic whose sessions changed (zero tokens). When not one of the
transcripts written since the last sync could be read, that is raised last; one that
stays unreadable is named in `unreadable` each time, and raised only the first.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.refresh.stamp(key, `*`, store=None)

Record that `key` (`synced_at` or `indexed_at`) happened just now.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.refresh.status(`*`, max_age_hours=26.0, strict=False, store=None)

Newest sync and index build with their ages; `ok` when both are under the limit.

`strict=True` raises [`Stale`](#astern.refresh.Stale) instead of returning `ok: False`, which is
what turns staleness into a non-zero exit for the scheduler.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]
