"""``improve``: one pass of the improvement loop, after a refresh.

``recurring`` (cluster what keeps happening) → ``propose`` (triage, file at most a few
issues) → ``effect`` (re-measure fixes that landed). Each step is guarded: a failure is
recorded and the next step still runs, then the pass raises so the scheduler's failure
handling sees a non-zero exit. ``effect`` goes on past an issue ``gh`` fails for and lists it
in ``errors``: that is a failure too. The steps are the plain functions of their own modules;
this one only sequences them.
"""

from __future__ import annotations

from typing import Any

from astern.store import Store


class StepFailed(RuntimeError):
    """One or more steps of the pass raised; ``args[0]`` lists them."""


def improve(
    *,
    max_issues: int = 5,
    window_days: float = 30,
    store: str | Store | None = None,
) -> dict[str, Any]:
    """Run ``recurring``, ``propose`` and ``effect`` in order; raise :class:`StepFailed` at the end if any failed."""
    from astern import effect as _effect
    from astern import propose as _propose
    from astern import recurring as _recurring

    steps = {
        "recurring": lambda: {
            k: v
            for k, v in _recurring.recurring(window_days=window_days, store=store).items()
            if k != "top"
        },
        "propose": lambda: _propose.propose(max_issues=int(max_issues), store=store),
        "effect": lambda: _effect.effect(store=store),
    }
    out, failed = {}, []
    for name, fn in steps.items():
        try:
            out[name] = fn()
            if name == "effect" and out[name].get("errors"):
                failed.append(name)
        except Exception as e:  # noqa: BLE001  record and carry on to the next step
            out[name] = {"error": f"{type(e).__name__}: {e}"[:300]}
            failed.append(name)
    if failed:
        raise StepFailed(f"steps failed: {failed}: {out}")
    return out
