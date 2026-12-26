# astern.recurring

`recurring`: what keeps happening across sessions, as scored, stable candidates.

Per-session lenses say “this session rewrote a script” or “this command failed”;
nothing said “this fragment was rewritten in 62 sessions”. This module reads the
findings the heuristic lenses already stored (plus `corrections`), groups them across
sessions, and keeps one **candidate** per pattern in `store.candidates`. No transcript
is re-parsed and no token is spent.

Four signals (the first three come from stored findings, the last from the turn store):

- `rewrite`    a `rewrites` fingerprint: the same inline script written again.
- `error`      a `friction` `tool_error` with the same tool + normalized command.
- `retry`      a `friction` `retry` with the same tool + normalized command.
- `correction` a `corrections` theme: the owner corrected the same thing again.

A candidate has:

- a **stable id** (`signal` + a hash of the signature; corrections reuse the id of a
  stored candidate whose theme terms overlap ≥ [`THEME_OVERLAP`](#astern.recurring.THEME_OVERLAP), since themes drift);
- a **detector spec**, a small JSON dict that [`detect()`](#astern.recurring.detect) re-runs on *any* window
  (this is what the `effect` lens needs: the same question asked before and after a fix);
- a **score** = sessions × mean tokens of the affected turns (the cost, not just the count);
- evidence pointers (session, turn index, turn uuid), and a `status`:
  `new | filed | noise | closed | verified | recurred` with an `issue` link.

The unit of “session” is the top-level session: a subagent’s hits count for its parent.

Detector specs:

```default
{"signal": "rewrite", "key": "<fingerprint>"}
{"signal": "error", "key": "<tool>:<hash>"}      # likewise "retry"
{"signal": "correction", "terms": ["worktree", "merge", ...]}
```

```pycon
>>> candidate_id("rewrite", "abc") == candidate_id("rewrite", "abc")
True
```

### Module Attributes

| [`THEME_OVERLAP`](#astern.recurring.THEME_OVERLAP)   | Jaccard overlap of theme terms above which a correction theme is "the same" candidate.   |
|------------------------------------------------------------------|------------------------------------------------------------------------------------------|
| [`MAX_EVIDENCE`](#astern.recurring.MAX_EVIDENCE)    | Evidence pointers kept per candidate (the rest are counted, not stored).                 |

### Functions

| `candidate_id`(signal, signature)                                                                   |                                                                                                  |
|-----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------|
| [`candidate_mark`](#astern.recurring.candidate_mark)(id, status, \*[, issue, note, ...]) | Set a candidate's `status` (and optionally its `issue` link and `note`).                         |
| [`candidates`](#astern.recurring.candidates)(\*[, status, top, signal, store])       | Stored candidates, highest score first; `status` and `signal` filter.                            |
| [`detect`](#astern.recurring.detect)(spec, \*\*kw)                               | [`detect_many()`](#astern.recurring.detect_many) for one spec.                     |
| [`detect_many`](#astern.recurring.detect_many)(specs, \*[, since, until, store, ...]) | Re-run detector specs on a window `[since, until)`: hits, sessions hit, sessions seen.           |
| [`detect_union`](#astern.recurring.detect_union)(specs, \*\*kw)                        | One row for a pattern that several specs describe: their sessions, counted once.                 |
| [`mined_since`](#astern.recurring.mined_since)(c)                                     | Where the period a candidate was found in starts: `mined_since`, noted when it was first stored. |
| [`recurring`](#astern.recurring.recurring)(\*[, window_days, min_sessions, ...])    | Cluster findings across sessions into scored candidates; store them; return the top.             |
| [`scan`](#astern.recurring.scan)(store, \*[, signals, since, until])           | Every hit of the finding-based signals whose timestamp is in `[since, until)`.                   |

### astern.recurring.MAX_EVIDENCE *= 5*

Evidence pointers kept per candidate (the rest are counted, not stored).

### astern.recurring.THEME_OVERLAP *= 0.5*

Jaccard overlap of theme terms above which a correction theme is “the same” candidate.

### astern.recurring.candidate_mark(id, status, `*`, issue=None, note=None, store=None)

Set a candidate’s `status` (and optionally its `issue` link and `note`).

`noise` is sticky: later `recurring` runs refresh numbers but never reset it.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.recurring.candidates(`*`, status=None, top=20, signal=None, store=None)

Stored candidates, highest score first; `status` and `signal` filter.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.recurring.detect(spec, \*\*kw)

[`detect_many()`](#astern.recurring.detect_many) for one spec.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.recurring.detect_many(specs, `*`, since=None, until=None, store=None, union=False)

Re-run detector specs on a window `[since, until)`: hits, sessions hit, sessions seen.

With `union=True` the result is one row for the specs together: a session hit by
several of them counts once (a merged pattern, see [`detect_union()`](#astern.recurring.detect_union)).

`rate_per_100` is sessions hit per 100 sessions that *started* in the window, the
unit `effect` compares before and after a fix.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.recurring.detect_union(specs, \*\*kw)

One row for a pattern that several specs describe: their sessions, counted once.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.recurring.mined_since(c)

Where the period a candidate was found in starts: `mined_since`, noted when it was
first stored. A record from before that was noted gives its `first_seen` less the
window of its last run, the nearest there is.

```pycon
>>> mined_since({"first_seen": "2026-11-10T00:00:00+00:00", "window_days": 9})
'2026-11-01T00:00:00+00:00'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### astern.recurring.recurring(`*`, window_days=30, min_sessions=3, signals='rewrite,error,retry,correction', top=20, store=None)

Cluster findings across sessions into scored candidates; store them; return the top.

Idempotent: a second run keeps every id, status, issue link and note; only counts,
scores and evidence are refreshed. Candidates seen earlier and not in this window
stay as they were (a pattern that fell silent is information, not garbage).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.recurring.scan(store, `*`, signals=('rewrite', 'error', 'retry', 'correction'), since=None, until=None)

Every hit of the finding-based signals whose timestamp is in `[since, until)`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]
