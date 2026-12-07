"""``effect``: after a fix, re-run the candidate's detector and say whether the pattern fell.

Fixes land quickly, and then nobody looks again. This is the last link of the chain
``sync → recurring → propose → file → (a fix lands) → effect``. The check is a tool
re-running a detector, never the proposer judging its own fix.

Steps of one :func:`effect` run:

1. **Sync issue state** for every ``filed`` candidate (``gh issue view``): closed as
   completed → ``closed`` (with ``closed_at``); closed as not planned → ``noise``;
   reopened → back to ``filed``.
2. For each ``closed`` candidate with at least ``min_sessions_after`` sessions started
   since the close date (default 100), re-run its detector spec
   (:func:`astern.recurring.detect_many`) on the window after the close and the
   same-length window before it, and compute the rate per 100 sessions on both sides.
3. The verdict: ``verified`` when the rate fell by at least ``min_drop`` (default 50%),
   ``recurred`` when it did not, ``inconclusive`` when the before-rate was zero (a
   pattern that was not there to fall). One comment with the numbers on the issue;
   ``recurred`` reopens it (reversible). Candidates keep the verdict in ``effect``.

Pair every rate with its gaming counterpart: :func:`effect_report` also reports how many
issues were filed against how many closed, and how many candidates a human marked noise.

Seams: ``gh`` (a callable ``(args: list[str]) -> str``) and ``now``.

>>> verdict(before=4.0, after=1.0)
'verified'
>>> verdict(before=4.0, after=3.0)
'recurred'
>>> verdict(before=0.0, after=0.0)
'inconclusive'
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from datetime import datetime
from typing import Any

from astern.recurring import STATUSES, _iso, _now, detect_union
from astern.store import Store, mk_store

DFLT_MIN_SESSIONS_AFTER = 100
DFLT_MIN_DROP = 0.5
VERDICTS = ("verified", "recurred", "inconclusive")


def verdict(
    *, before: float | None, after: float | None, min_drop: float = DFLT_MIN_DROP
) -> str:
    if not before or after is None:
        return "inconclusive"
    return "verified" if after <= before * (1 - min_drop) else "recurred"


def _default_gh(args: list[str]) -> str:
    r = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[:200])
    return r.stdout


def _parse_issue(url: str) -> tuple[str, str] | None:
    m = re.match(r"https://github.com/([^/]+/[^/]+)/issues/(\d+)", url or "")
    return (m.group(1), m.group(2)) if m else None


def sync_issue_states(
    store: Store, *, gh: Callable[..., Any] = _default_gh
) -> dict[str, Any]:
    """Move ``filed``/``closed`` candidates according to their GitHub issue's state."""
    moved = {"closed": 0, "noise": 0, "reopened": 0, "errors": 0}
    for cid in list(store.candidates):
        c = store.candidates[cid]
        if c.get("status") not in ("filed", "closed") or not (
            ref := _parse_issue(c.get("issue"))
        ):
            continue
        try:
            d = json.loads(
                gh(
                    [
                        "issue",
                        "view",
                        ref[1],
                        "-R",
                        ref[0],
                        "--json",
                        "state,stateReason,closedAt",
                    ]
                )
            )
        except (RuntimeError, ValueError):
            moved["errors"] += 1
            continue
        state, reason = d.get("state"), (d.get("stateReason") or "").upper()
        if state == "CLOSED" and c["status"] == "filed":
            if reason == "NOT_PLANNED":
                c["status"], c["note"] = "noise", "issue closed as not planned"
                moved["noise"] += 1
            else:
                c["status"], c["closed_at"] = "closed", d.get("closedAt") or _iso(_now())
                moved["closed"] += 1
            store.candidates[cid] = c
        elif state == "OPEN" and c["status"] == "closed" and not c.get("effect"):
            c["status"] = "filed"
            c.pop("closed_at", None)
            store.candidates[cid] = c
            moved["reopened"] += 1
    return moved


def _windows(closed_at: str, now: datetime) -> tuple[tuple[str, str], tuple[str, str]]:
    c = datetime.fromisoformat(closed_at.replace("Z", "+00:00"))
    span = now - c
    return (_iso(c - span), _iso(c)), (_iso(c), _iso(now))


def _comment(c: dict[str, Any], eff: dict[str, Any]) -> str:
    b, a = eff["before"], eff["after"]
    return (
        f"Effect check by `astern effect` (candidate `{c['id']}`, detector re-run on later sessions).\n\n"
        f"| window | sessions | sessions with the pattern | per 100 sessions |\n|---|---|---|---|\n"
        f"| before the fix | {b['n_sessions']} | {b['n_sessions_hit']} | {b['rate_per_100']} |\n"
        f"| after the fix | {a['n_sessions']} | {a['n_sessions_hit']} | {a['rate_per_100']} |\n\n"
        f"Verdict: **{eff['verdict']}** (needs a drop of at least {int(eff['min_drop'] * 100)}%)."
        + (
            "\n\nThe pattern did not fall, so this issue is reopened."
            if eff["verdict"] == "recurred"
            else ""
        )
    )


def effect(
    *,
    min_sessions_after: int = DFLT_MIN_SESSIONS_AFTER,
    min_drop: float = DFLT_MIN_DROP,
    dry_run: bool = False,
    sync_issues: bool = True,
    store: str | Store | None = None,
    gh: Callable[..., Any] = _default_gh,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Give every closed candidate with enough later sessions a verdict; comment; reopen on recurrence.

    ``dry_run`` measures and returns the numbers but changes nothing (no comment, no
    reopen, no verdict stored).
    """
    store = mk_store(store)
    now = now or _now()
    min_sessions_after, min_drop = int(min_sessions_after), float(min_drop)
    out: dict[str, Any] = {
        "synced": sync_issue_states(store, gh=gh) if sync_issues and not dry_run else None
    }
    results, waiting = [], []
    for cid in list(store.candidates):
        c = store.candidates[cid]
        if c.get("status") != "closed" or c.get("effect") or not c.get("closed_at"):
            continue
        (b0, b1), (a0, a1) = _windows(c["closed_at"], now)
        specs = c.get("detectors") or [c["detector"]]  # a merged group: all its members
        before, after = (
            detect_union(specs, since=b0, until=b1, store=store),
            detect_union(specs, since=a0, until=a1, store=store),
        )
        if after["n_sessions"] < min_sessions_after:
            waiting.append(
                {
                    "id": cid,
                    "sessions_after": after["n_sessions"],
                    "needs": min_sessions_after,
                }
            )
            continue
        v = verdict(
            before=before["rate_per_100"], after=after["rate_per_100"], min_drop=min_drop
        )
        eff = {
            "verdict": v,
            "before": before,
            "after": after,
            "min_drop": min_drop,
            "checked_at": _iso(now),
        }
        results.append({"id": cid, "issue": c.get("issue"), **eff})
        if dry_run:
            continue
        ref = _parse_issue(c.get("issue"))
        if ref:
            gh(["issue", "comment", ref[1], "-R", ref[0], "--body", _comment(c, eff)])
            if v == "recurred":
                gh(["issue", "reopen", ref[1], "-R", ref[0]])
        c["effect"] = eff
        c["status"] = {"verified": "verified", "recurred": "recurred"}.get(v, "closed")
        store.candidates[cid] = c
    out.update(dry_run=dry_run, verdicts=results, waiting=waiting)
    return out


def effect_report(*, store: str | Store | None = None) -> dict[str, Any]:
    """Shares of closed candidates with a verdict and with a reduction; the gaming counterparts."""
    store = mk_store(store)
    rows = [store.candidates[k] for k in store.candidates]
    by = {s: sum(1 for r in rows if r.get("status") == s) for s in STATUSES}
    judged = [
        r for r in rows if r.get("effect") and r["effect"]["verdict"] != "inconclusive"
    ]
    closed_all = by["closed"] + by["verified"] + by["recurred"]
    return {
        "by_status": by,
        "closed_with_verdict": len(judged),
        "closed_total": closed_all,
        "share_with_verdict": round(len(judged) / closed_all, 2) if closed_all else None,
        "share_reduced": round(by["verified"] / len(judged), 2) if judged else None,
        # gaming counterparts: filing volume against what humans accepted, noise a human declared
        "filed_total": by["filed"] + closed_all,
        "noise_after_filing": sum(
            1 for r in rows if r.get("status") == "noise" and r.get("issue")
        ),
    }
