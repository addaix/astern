# astern.improve

`improve`: one pass of the improvement loop, after a refresh.

`recurring` (cluster what keeps happening) → `propose` (triage, file at most a few
issues) → `effect` (re-measure fixes that landed). Each step is guarded: a failure is
recorded and the next step still runs, then the pass raises so the scheduler’s failure
handling sees a non-zero exit. `effect` goes on past an issue `gh` fails for and lists it
in `errors`: that is a failure too. The steps are the plain functions of their own modules;
this one only sequences them.

### Functions

| [`improve`](#astern.improve.improve)(\*[, max_issues, window_days, store])   | Run `recurring`, `propose` and `effect` in order; raise [`StepFailed`](#astern.improve.StepFailed) at the end if any failed.   |
|--------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------|

### Exceptions

| [`StepFailed`](#astern.improve.StepFailed)   | One or more steps of the pass raised; `args[0]` lists them.   |
|---------------------------------------------------------------|---------------------------------------------------------------|

### *exception* astern.improve.StepFailed

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

One or more steps of the pass raised; `args[0]` lists them.

### astern.improve.improve(`*`, max_issues=5, window_days=30, store=None)

Run `recurring`, `propose` and `effect` in order; raise [`StepFailed`](#astern.improve.StepFailed) at the end if any failed.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]
