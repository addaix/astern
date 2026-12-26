# astern.effect

`effect`: after a fix, re-run the candidate’s detector and say whether the pattern fell.

Fixes land quickly, and then nobody looks again. This is the last link of the chain
`sync → recurring → propose → file → (a fix lands) → effect`. The check is a tool
re-running a detector, never the proposer judging its own fix.

Steps of one [`effect()`](#astern.effect.effect) run:

1. **Sync issue state** for every `filed` candidate (`gh issue view`): closed as
   completed → `closed` (with `closed_at`); closed as not planned → `noise`;
   reopened → back to `filed`. One whose issue was closed a second time is `closed`
   again as of that date, so the second fix is measured too (`past_effects` keeps the
   first verdict); so is a `recurred` one marked `closed` by hand.
2. For each `closed` candidate with at least `min_sessions_after` sessions started
   since the close date (default 100), re-run its detector spec
   ([`astern.recurring.detect_many()`](astern.recurring.html.md#astern.recurring.detect_many)) on the window after the close and the
   same-length window before it, and compute the rate per 100 sessions on both sides.
   When that window before has no hit, the baseline is the whole period since the pattern
   was mined, up to the close (`baseline` says which of the two it was).
3. The verdict: `verified` when the rate fell by at least `min_drop` (default 50%),
   `recurred` when it did not, or when the pattern is there after the fix and in none of
   the sessions before it, `inconclusive` when it was on neither side, or no session was
   there to look at. One comment with the numbers on the issue;
   `recurred` reopens it (reversible). Candidates keep the verdict in `effect`. What
   `gh` could not do for one issue is listed in `errors` and tried again by the next
   run, unless the candidate was marked otherwise since; the other candidates go on.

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
>>> verdict(before=0.0, after=2.0), verdict(before=None, after=2.0)
('recurred', 'inconclusive')
```

### Module Attributes

| [`SHARES_NOTE`](#astern.effect.SHARES_NOTE)   | a change in how they are counted is no progress.   |
|----------------------------------------------------------------|----------------------------------------------------|

### Functions

| [`effect`](#astern.effect.effect)(\*[, min_sessions_after, min_drop, ...])   | Give every closed candidate with enough later sessions a verdict; comment; reopen on recurrence.                                      |
|----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------|
| [`effect_report`](#astern.effect.effect_report)(\*[, store])                        | Shares of closed candidates with a verdict and with a reduction; the gaming counterparts.                                             |
| [`sync_issue_states`](#astern.effect.sync_issue_states)(store, \*[, gh])                | Move `filed`, `closed` and `recurred` candidates, and any whose verdict is still to be sent, according to their GitHub issue's state. |
| `verdict`(\*, before, after[, min_drop])                                                           |                                                                                                                                       |

### astern.effect.SHARES_NOTE *= 'share_with_verdict and share_reduced are not comparable with those of astern 0.0.98 or earlier: since then a fix is also judged by the longer period its pattern was found in, so more fixes get a verdict'*

a change in how they are counted is no progress.

* **Type:**
  Beside the shares of [`effect_report()`](#astern.effect.effect_report)

### astern.effect.effect(\*, min_sessions_after=100, min_drop=0.5, dry_run=False, sync_issues=True, store=None, gh=<function \_default_gh>, now=None)

Give every closed candidate with enough later sessions a verdict; comment; reopen on recurrence.

`dry_run` measures and returns the numbers but changes nothing (no comment, no
reopen, no verdict stored). `errors` lists the issues `gh` could not comment on or
reopen: their verdict is stored, and the next run tries what is left again. A `gh` that
cannot run at all is one error of its own, and so is a candidate whose `closed_at` is
no date.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.effect.effect_report(`*`, store=None)

Shares of closed candidates with a verdict and with a reduction; the gaming counterparts.

`note` says since when the two shares are counted this way: do not compare them with
those of an earlier version.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### astern.effect.sync_issue_states(store, \*, gh=<function \_default_gh>)

Move `filed`, `closed` and `recurred` candidates, and any whose verdict is still
to be sent, according to their GitHub issue’s state. `errors` counts the issues `gh`
could not show, `unseen` names their candidates, and `gh_error` says why it could not
run at all. `not_planned` marks a candidate closed by hand on an issue that was closed as
not planned: its verdict is kept here and not sent there.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]
