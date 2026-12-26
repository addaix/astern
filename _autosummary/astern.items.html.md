# astern.items

What one item of work (an issue, a pull request) cost in agent work.

Two grains already exist: the time ledger (hours per project folder) and the `stats`
lens (size of one session). This is the grain between them: **one record per item**, so
a plan that sizes an item can cite a measurement instead of “a guess”, and a
distribution per *kind* of item (“a small PR in a Python package”) can say n, median
and spread.

Deterministic, no model call. Three steps, each usable alone:

- [`join_item()`](#astern.items.join_item) finds the stored sessions that worked an item and says **which rule
  matched**, strongest first: `trailer` (the merged commit’s `Claude-Session:` id,
  through the bridge id), `branch` (the item’s branch is the session’s `git_branch`),
  `issue` (the item’s issue number is a token of the session’s `git_branch`). The
  first rule that finds anything wins; weaker rules never widen a stronger match. With
  the item’s `repo`, `branch` and `issue` look only at sessions that ran in it.
- [`item_record()`](#astern.items.item_record) sums the matched sessions *and their subagents*: agent active
  seconds (consecutive turn starts, each gap capped at `idle`, the time ledger’s rule
  at turn grain), tokens by model, the owner’s prompts and minutes (a prompt counts
  `min(window, minutes since the previous one)`, dispatch briefs excluded), and the
  interval from the first turn to `merged_at` so waits show apart from work.
- [`distribution()`](#astern.items.distribution) groups records by a key and reports n, median and percentiles,
  **refusing to print a percentile below a minimum n**.

An *item* is a plain dict the caller supplies (from `gh`, a fixture, anything):
`{"id", "repo", "branch", "text", "merged_at", "trailer_sessions", "kind": {...}}`.
Give `repo` (`owner/name`, its address or its folder) when the store holds more than one
repository: issue 12 and its branch exist in many. A session is in it when a folder of its
path has the repository’s name (`_sessions_of()` says what that cannot tell apart).
Nothing here talks to GitHub: the merge time and the trailer live there, not in transcripts.

```pycon
>>> join_rule_names()
('trailer', 'branch', 'issue')
>>> sorted(_issue_numbers("fix/issue-12-and-34"))
['12', '34']
>>> _percentile([1, 2, 3, 4], 50)
2.5
```

### Module Attributes

| [`MIN_N`](#astern.items.MIN_N)      | Below this many records a distribution prints counts only, never percentiles.   |
|-------------------------------------------------------------|---------------------------------------------------------------------------------|
| [`TOKEN_KEYS`](#astern.items.TOKEN_KEYS) | Token fields summed per model; `api_calls` is kept as a count of calls.         |
| [`JOIN_RULES`](#astern.items.JOIN_RULES) | pass your own `rules=` of `(name, fn(store, item))`.                            |

### Functions

| [`distribution`](#astern.items.distribution)(records, \*[, by, metric, ...])   | n, median and percentiles of `metric` per value of `kind[by]` (all if `by` is None).    |
|-------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------|
| [`item_record`](#astern.items.item_record)(store, item, \*[, idle, ...])      | The measured cost of one item: see the module docstring for each field's rule.          |
| [`item_records`](#astern.items.item_records)(store, items, \*\*kw)             | [`item_record()`](#astern.items.item_record) for each item, in order. |
| [`join_item`](#astern.items.join_item)(store, item, \*[, rules])            | `(rule, session_ids)` of the first rule that matches; subagents included.               |
| `join_rule_names`()                                                                             |                                                                                         |
| [`turn_model`](#astern.items.turn_model)(turn)                               | The model a turn's tokens are filed under: its first model, else `unknown`.             |

### astern.items.JOIN_RULES *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Callable](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[Store](astern.store.html.md#astern.store.Store), [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]], [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]]], ...]* *= (('trailer', <function \_by_trailer>), ('branch', <function \_by_branch>), ('issue', <function \_by_issue>))*

pass your own `rules=` of `(name, fn(store, item))`.

* **Type:**
  Strongest first. The seam

### astern.items.MIN_N *= 5*

Below this many records a distribution prints counts only, never percentiles.

### astern.items.TOKEN_KEYS *= ('input_tokens', 'output_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens')*

Token fields summed per model; `api_calls` is kept as a count of calls.

### astern.items.distribution(records, `*`, by=None, metric='agent_seconds', min_n=5, percentiles=(25, 50, 75, 90))

n, median and percentiles of `metric` per value of `kind[by]` (all if `by` is None).

Unjoined records (no sessions) are counted separately and never enter a sample: a zero
for “we could not find the work” would drag every median down. A group with fewer than
`min_n` joined records reports `n` and `"refused": "n < min_n"` and **no
percentile**, because a percentile of three numbers is a story, not a measurement.

```pycon
>>> rs = [{"id": i, "kind": {"size": "s"}, "sessions": ["x"], "agent_seconds": 10 * i} for i in (1, 2, 3)]
>>> distribution(rs, by="size", min_n=5)["groups"]["s"]
{'n': 3, 'refused': 'n < 5'}
>>> distribution(rs, by="size", min_n=3)["groups"]["s"]["median"]
20.0
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.items.item_record(store, item, \*, idle=300, owner_window=5, dispatch_markers=('Reply in at most five lines', ), rules=(('trailer', <function \_by_trailer>), ('branch', <function \_by_branch>), ('issue', <function \_by_issue>)))

The measured cost of one item: see the module docstring for each field’s rule.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.items.item_records(store, items, \*\*kw)

[`item_record()`](#astern.items.item_record) for each item, in order. One whose `repo` is needed for its join
and cannot be read raises `ValueError` with its id, and no record is returned.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### astern.items.join_item(store, item, \*, rules=(('trailer', <function \_by_trailer>), ('branch', <function \_by_branch>), ('issue', <function \_by_issue>)))

`(rule, session_ids)` of the first rule that matches; subagents included.

`(None, [])` when no rule matches: the item is reported as unjoined, never guessed.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### astern.items.turn_model(turn)

The model a turn’s tokens are filed under: its first model, else `unknown`.

```pycon
>>> turn_model({'models': ['m1', 'm2']}), turn_model({})
('m1', 'unknown')
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)
