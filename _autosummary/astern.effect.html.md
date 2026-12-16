# astern.effect

`effect`: after a fix, re-run the candidate’s detector and say whether the pattern fell.

Fixes land quickly, and then nobody looks again. This is the last link of the chain
`sync → recurring → propose → file → (a fix lands) → effect`. The check is a tool
re-running a detector, never the proposer judging its own fix.

Steps of one [`effect()`](#astern.effect.effect) run:

1. **Sync issue state** for every `filed` candidate (`gh issue view`): closed as
   completed → `closed` (with `closed_at`); closed as not planned → `noise`;
   reopened → back to `filed`.
2. For each `closed` candidate with at least `min_sessions_after` sessions started
   since the close date (default 100), re-run its detector spec
   ([`astern.recurring.detect_many()`](astern.recurring.html.md#astern.recurring.detect_many)) on the window after the close and the
   same-length window before it, and compute the rate per 100 sessions on both sides.
3. The verdict: `verified` when the rate fell by at least `min_drop` (default 50%),
   `recurred` when it did not, `inconclusive` when the before-rate was zero (a
   pattern that was not there to fall). One comment with the numbers on the issue;
   `recurred` reopens it (reversible). Candidates keep the verdict in `effect`.

Pair every rate with its gaming counterpart: [`effect_report()`](#astern.effect.effect_report) also reports how many
issues were filed against how many closed, and how many candidates a human marked noise.

Seams: `gh` (a callable `(args: list[str]) -> str`) and `now`.

```pycon
>>> verdict(before=4.0, after=1.0)
'verified'
>>> verdict(before=4.0, after=3.0)
'recurred'
>>> verdict(before=0.0, after=0.0)
'inconclusive'
```

### Functions

| [`effect`](#astern.effect.effect)(\*[, min_sessions_after, min_drop, ...])   | Give every closed candidate with enough later sessions a verdict; comment; reopen on recurrence.   |
|----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------|
| [`effect_report`](#astern.effect.effect_report)(\*[, store])                        | Shares of closed candidates with a verdict and with a reduction; the gaming counterparts.          |
| [`sync_issue_states`](#astern.effect.sync_issue_states)(store, \*[, gh])                | Move `filed`/`closed` candidates according to their GitHub issue's state.                          |
| `verdict`(\*, before, after[, min_drop])                                                           |                                                                                                    |

### astern.effect.effect(\*, min_sessions_after=100, min_drop=0.5, dry_run=False, sync_issues=True, store=None, gh=<function \_default_gh>, now=None)

Give every closed candidate with enough later sessions a verdict; comment; reopen on recurrence.

`dry_run` measures and returns the numbers but changes nothing (no comment, no
reopen, no verdict stored).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.effect.effect_report(`*`, store=None)

Shares of closed candidates with a verdict and with a reduction; the gaming counterparts.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.effect.sync_issue_states(store, \*, gh=<function \_default_gh>)

Move `filed`/`closed` candidates according to their GitHub issue’s state.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]
