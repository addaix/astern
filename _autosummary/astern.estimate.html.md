# astern.estimate

What will judging this batch cost? — features, a fitted model, a prediction.

The point of the whole package is to burn fewer tokens, so it must be able to say
what a run *will* burn before it burns it. Every judged session stores its
[`features()`](#astern.estimate.features) (all computable with no model at all) next to the usage the judge
actually reported, which makes the cost model a plain regression of a measured
quantity on free ones. [`fit()`](#astern.estimate.fit) reads those pairs, [`predict()`](#astern.estimate.predict) applies them,
and `astern judge --dry-run` prices a batch without calling anything.

Three decisions:

- \*\*The regressor is `view_chars`, not `bytes`.\*\* The judge never sees the
  transcript; it sees the view [`astern.views`](astern.views.html.md#module-astern.views) renders, and the view has a
  ceiling. Session bytes vary 100x, view chars vary ~3x, and the second is what is
  actually sent. `bytes` stays in the feature dict as the fallback proxy for
  sessions with no view yet.
- **Ordinary least squares, in stdlib.** `numpy` is not a dependency and three
  columns do not justify one; the normal equations solved by Gaussian elimination
  are twenty lines and exact enough for a token budget.
- **The intercept is real and must not be forced through zero.** A tool-less call
  with our own system prompt still costs ~1.1k input tokens before the view is
  added, so a proportional model under-prices short sessions by a factor of two.
- **Retries, not view size, are what the residual is made of.** Measured over ten
  real sessions on haiku, two views within 6% of each other cost 4.8k and 20.8k
  input tokens; the difference is the number of API round trips, because a
  structured answer the schema rejects is retried with the whole conversation
  resent. Restricted to the calls that took one round trip the same regression has
  R² = 0.995 — so `fit` reports `input_single_pass` and `retry_rate` beside
  the headline line. `astern.judge.claude_judge` now defaults to
  `strict_schema=False`, which is what makes a 0% retry rate the normal case
  rather than the exception: [`predict()`](#astern.estimate.predict) uses the `input_single_pass` line
  whenever the stored judgments’ `retry_rate` for the current settings is 0 (a
  batch that has not retried once) and that line could be fitted (see `_line()`), and falls back to the all-calls `input` line
  the moment even one retry is on record — a low overall R² then has an
  explanation instead of a shrug, and a prediction says in its own output
  (`input_model`) which line priced it.

```pycon
>>> pts = [{'features': {'view_chars': c, 'n_turns': 2}, 'usage':
...         {'input_tokens': 1000 + c // 4, 'output_tokens': 300}}
...        for c in (2000, 6000, 12000, 20000)]
>>> m = fit(pts)
>>> m['n'], round(m['input']['per_1k_chars']), round(m['input']['r2'], 3)
(4, 250, 1.0)
>>> p = predict(m, {'view_chars': 8000, 'n_turns': 3})
>>> p['input_tokens'], p['output_tokens']
(3000, 300)
```

### Module Attributes

| [`PRIOR_INPUT_INTERCEPT`](#astern.estimate.PRIOR_INPUT_INTERCEPT)    | What one tool-less `claude -p` call costs before the view is added, and roughly how many input tokens a char of view buys (measured 2026-09-07 on haiku).                                                                    |
|---------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`MIN_POINTS_FOR_OLS`](#astern.estimate.MIN_POINTS_FOR_OLS)       | Below this many observations a slope is noise; [`fit()`](#astern.estimate.fit) reports a ratio model instead and says so in `method`.                                                                 |
| [`MIN_SLOPE_T`](#astern.estimate.MIN_SLOPE_T)              | its t-statistic (slope over its standard error) must reach this, or the two-sided 95% point of Student's t at the fit's degrees of freedom when that is higher ([`T_CRIT_95`](#astern.estimate.T_CRIT_95)). |
| [`T_CRIT_95`](#astern.estimate.T_CRIT_95)                | Two-sided 95% points of Student's t for 1, 2, 3 degrees of freedom; from 4 on they are under [`MIN_SLOPE_T`](#astern.estimate.MIN_SLOPE_T).                                                                   |
| [`MIN_TOKENS_PER_VIEW_CHAR`](#astern.estimate.MIN_TOKENS_PER_VIEW_CHAR) |                                                                                                                                                                                                                              |
| [`MAX_LEVERAGE`](#astern.estimate.MAX_LEVERAGE)             |                                                                                                                                                                                                                              |
| [`EXACT_SLOPE_TOLERANCE`](#astern.estimate.EXACT_SLOPE_TOLERANCE)    | How far the whole slope may sit from the rest's when the rest fit exactly (no standard error to judge by), as a fraction of the rest's slope.                                                                                |
| [`WHOLE_TOKEN`](#astern.estimate.WHOLE_TOKEN)              | costs are whole tokens, and a fit leaves a rounding residue.                                                                                                                                                                 |
| [`SAME_SIZE_FRACTION`](#astern.estimate.SAME_SIZE_FRACTION)       | View sizes closer than this fraction of the whole range of sizes lever as one size ([`MAX_LEVERAGE`](#astern.estimate.MAX_LEVERAGE)): two far views a few chars apart are one far place, not two.              |
| [`FAR_CLUSTER_FRACTION`](#astern.estimate.FAR_CLUSTER_FRACTION)     |                                                                                                                                                                                                                              |
| [`APART_GAP`](#astern.estimate.APART_GAP)                | A wider cluster stands apart when the gap to the next size is more than this many times its span.                                                                                                                            |
| [`FIXED_CACHE_TOKENS`](#astern.estimate.FIXED_CACHE_TOKENS)       | A *non-zero* cache read does not mean a retry.                                                                                                                                                                               |

### Functions

| [`features`](#astern.estimate.features)(session, turns, view_text)   | Everything about a session that costs no tokens to know.                         |
|----------------------------------------------------------------------------------------|----------------------------------------------------------------------------------|
| [`fit`](#astern.estimate.fit)(judgments)                        | Fit input tokens on view size; summarise output tokens, totals and cost.         |
| [`predict`](#astern.estimate.predict)(model, features)              | Predicted tokens (and cost) of judging one session, with a ±1σ band.             |
| [`round_trips`](#astern.estimate.round_trips)(judgment)                 | How many API calls one judge call took — recorded, else inferred from the cache. |

### astern.estimate.APART_GAP *= 7.0*

A wider cluster stands apart when the gap to the next size is more than this many times
its span. It is never set aside (that would ask the few views left for a sure line of their
own): the line must only agree with their slope, as far as that slope is known, as with a
far end that holds more than half of the views.

### astern.estimate.EXACT_SLOPE_TOLERANCE *= 0.1*

How far the whole slope may sit from the rest’s when the rest fit exactly (no
standard error to judge by), as a fraction of the rest’s slope.

### astern.estimate.FAR_CLUSTER_FRACTION *= 0.03*

… and so do the sizes at one end of the range when they span less than this fraction
of the gap to the next size: a far cluster is one far place however its sizes fall into
groups. Evenly spread sizes never do (the gap there is no wider than the span).

### astern.estimate.FIXED_CACHE_TOKENS *= 2000*

A *non-zero* cache read does not mean a retry. Two consecutive judge calls that each
took exactly one round trip still read ~1.3k cached tokens: the system prompt and the
schema are identical between invocations and the CLI’s cache window outlives one call.
Only a read comfortably above that block means the *conversation* was re-sent.

### astern.estimate.MAX_LEVERAGE *= 0.5*

… and no one view size may decide the slope. The size whose views have the most
leverage together (`1/n + (x - mean)² / sxx` summed over its re-runs) is set aside
when that is above this, and the rest must fit a line of their own that the whole
line agrees with: eleven re-runs at one size plus one far view fit any line through
the far one exactly. A far end ([`FAR_CLUSTER_FRACTION`](#astern.estimate.FAR_CLUSTER_FRACTION)) with more than half of
the views, or one a little wider ([`APART_GAP`](#astern.estimate.APART_GAP)), is never set aside so, but the line
must agree with the slope of the other views (re-runs of one averaged), as far as that
slope is known: with three near sizes that is little, and a dear far end can pass.

### astern.estimate.MIN_POINTS_FOR_OLS *= 3*

Below this many observations a slope is noise; [`fit()`](#astern.estimate.fit) reports a ratio model
instead and says so in `method`.

### astern.estimate.MIN_SLOPE_T *= 3.0*

its t-statistic (slope over
its standard error) must reach this, or the two-sided 95% point of Student’s t at the
fit’s degrees of freedom when that is higher ([`T_CRIT_95`](#astern.estimate.T_CRIT_95)). Re-runs of one
session, or one whose last turn grew a little, sit at nearly one size, and a line
through them can point anywhere; a tight cluster is fine when the line through it is sure.

* **Type:**
  … and a slope is trusted only when the data pin it down

### astern.estimate.MIN_TOKENS_PER_VIEW_CHAR *= 0.16666666666666666*

… and no fewer view tokens per char than this. Every view char is sent to the judge
(cache reads included in the input count); prose and code run about 3.5 to 4 chars
per token, and no tokenizer averages six, so a weaker slope is not what a char costs
but a line levered by a few far views.

### astern.estimate.PRIOR_INPUT_INTERCEPT *= 1100.0*

What one tool-less `claude -p` call costs before the view is added, and roughly
how many input tokens a char of view buys (measured 2026-09-07 on haiku). Used
only when nothing has been judged yet — a prior, replaced by the first real fit.

### astern.estimate.SAME_SIZE_FRACTION *= 0.01*

View sizes closer than this fraction of the whole range of sizes lever as one size
([`MAX_LEVERAGE`](#astern.estimate.MAX_LEVERAGE)): two far views a few chars apart are one far place, not two.

### astern.estimate.T_CRIT_95 *= (12.71, 4.3, 3.18)*

Two-sided 95% points of Student’s t for 1, 2, 3 degrees of freedom; from 4 on they are
under [`MIN_SLOPE_T`](#astern.estimate.MIN_SLOPE_T).

### astern.estimate.WHOLE_TOKEN *= 0.5*

costs are
whole tokens, and a fit leaves a rounding residue. No fit is surer than that: two sizes
one char apart say nothing of the slope.

* **Type:**
  A line that misses its points by less than this many tokens fits them exactly

### astern.estimate.features(session, turns, view_text)

Everything about a session that costs no tokens to know.

`turns` is the scope actually rendered (the new turns, on an incremental run),
so the features describe the same thing the usage will.

```pycon
>>> f = features({'source': {'size': 4096}}, [{'user_prompt': 'hi', 'assistant_chars': 10,
...     'n_tool_calls': 2, 'n_errors': 1, 'tool_result_chars': 99, 'tools': []}], 'x' * 40)
>>> f['bytes'], f['n_turns'], f['prose_chars'], f['view_chars'], f['view_tokens_est']
(4096, 1, 12, 40, 10)
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.estimate.fit(judgments)

Fit input tokens on view size; summarise output tokens, totals and cost.

`judgments` are the records `astern.lenses.synopsis` stores (each with
`features` and `usage`). When no line can be trusted (`_line()`: too few
points, a slope the data do not pin down, implausibly weak or decided by one view, a
negative intercept) the line is `_ratio()`’s, anchored in the data, and
`method` says so.

```pycon
>>> fit([])['method']
'prior'
>>> fit([{'features': {'view_chars': 4000, 'n_turns': 2},
...       'usage': {'input_tokens': 2200, 'output_tokens': 800}}])['method']
'ratio'
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.estimate.predict(model, features)

Predicted tokens (and cost) of judging one session, with a ±1σ band.

`input_model` in the result says which regression priced it — `single_pass`
when the judged batch this model was fit on never retried, `all_calls`
otherwise (see `_input_model()`).

```pycon
>>> m = fit([])
>>> p = predict(m, {'view_chars': 10000})
>>> p['input_tokens'], p['total_tokens'] == p['input_tokens'] + p['output_tokens']
(3800, True)
>>> p['low'] <= p['total_tokens'] <= p['high']
True
>>> p['input_model']
'all_calls'
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.estimate.round_trips(judgment)

How many API calls one judge call took — recorded, else inferred from the cache.

`n_iterations` (recorded since the CLI’s `usage.iterations` was captured) is
authoritative. Older records have only the cache read to go on, and the threshold
it is compared against is [`FIXED_CACHE_TOKENS`](#astern.estimate.FIXED_CACHE_TOKENS), not zero — see there.

```pycon
>>> round_trips({'usage': {'n_iterations': 3}})
3
>>> round_trips({'usage': {'cache_read_input_tokens': 5197}})
2
>>> round_trips({'usage': {'cache_read_input_tokens': 1319}})
1
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)
