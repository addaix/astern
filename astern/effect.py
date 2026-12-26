"""``effect``: after a fix, re-run the candidate's detector and say whether the pattern fell.

Fixes land quickly, and then nobody looks again. This is the last link of the chain
``sync → recurring → propose → file → (a fix lands) → effect``. The check is a tool
re-running a detector, never the proposer judging its own fix.

Steps of one :func:`effect` run:

1. **Sync issue state** for every ``filed`` candidate (``gh issue view``): closed as
   completed → ``closed`` (with ``closed_at``); closed as not planned → ``noise``;
   reopened → back to ``filed``. One whose issue was closed a second time is ``closed``
   again as of that date, so the second fix is measured too (``past_effects`` keeps the
   first verdict); so is a ``recurred`` one marked ``closed`` by hand.
2. For each ``closed`` candidate with at least ``min_sessions_after`` sessions started
   since the close date (default 100), re-run its detector spec
   (:func:`astern.recurring.detect_many`) on the window after the close and the
   same-length window before it, and compute the rate per 100 sessions on both sides.
   When that window before has no hit, the baseline is the whole period since the pattern
   was mined, up to the close (``baseline`` says which of the two it was).
3. The verdict: ``verified`` when the rate fell by at least ``min_drop`` (default 50%),
   ``recurred`` when it did not, or when the pattern is there after the fix and in none of
   the sessions before it, ``inconclusive`` when it was on neither side, or no session was
   there to look at. One comment with the numbers on the issue;
   ``recurred`` reopens it (reversible). Candidates keep the verdict in ``effect``. What
   ``gh`` could not do for one issue is listed in ``errors`` and tried again by the next
   run, unless the candidate was marked otherwise since; the other candidates go on.

Pair every rate with its gaming counterpart: :func:`effect_report` also reports how many
issues were filed against how many closed, and how many candidates a human marked noise.

Seams: ``gh`` (a callable ``(args: list[str]) -> str``) and ``now``.

>>> verdict(before=4.0, after=1.0)
'verified'
>>> verdict(before=4.0, after=3.0)
'recurred'
>>> verdict(before=0.0, after=0.0)
'inconclusive'
>>> verdict(before=0.0, after=2.0), verdict(before=None, after=2.0)
('recurred', 'inconclusive')
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from astern.recurring import STATUSES, _iso, _now, detect_union, mined_since
from astern.store import Store, mk_store

DFLT_MIN_SESSIONS_AFTER = 100
DFLT_MIN_DROP = 0.5
VERDICTS = ("verified", "recurred", "inconclusive")

#: The status each verdict gives its candidate. One with another status was marked since.
_STATUS = {"verified": "verified", "recurred": "recurred", "inconclusive": "closed"}

#: What a ``gh`` call raises when it cannot do one issue: it failed, is not installed, or
#: answered something that is no JSON.
_GH_ERRORS = (RuntimeError, OSError, ValueError, subprocess.SubprocessError)


def verdict(
    *, before: float | None, after: float | None, min_drop: float = DFLT_MIN_DROP
) -> str:
    if after is None or before is None or not (before or after):
        return (
            "inconclusive"  # nothing was measured on one side, or nothing found on both
        )
    if not before:
        return "recurred"  # there after its fix, whatever it was before
    return "verified" if after <= before * (1 - min_drop) else "recurred"


def _default_gh(args: list[str]) -> str:
    r = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[:200])
    return r.stdout


def _parse_issue(url: str) -> tuple[str, str] | None:
    m = re.match(r"https://github.com/([^/]+/[^/]+)/issues/(\d+)", url or "")
    return (m.group(1), m.group(2)) if m else None


def _closed_again(c: dict[str, Any], closed_at: str | None) -> bool:
    """Was a judged candidate's issue closed after the close its verdict is about?"""
    new, old = _when(closed_at), _when(c.get("closed_at"))
    return new is not None and (old is None or new > old)


def _when(iso: str | None) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(iso or "").replace("Z", "+00:00"))
        return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(
            timezone.utc
        )
    except (ValueError, OverflowError):
        return None


def _unsent(c: dict[str, Any]) -> bool:
    """Is something of the candidate's verdict left to send, and is it still its verdict:
    neither marked otherwise since, nor linked to another issue?"""
    eff = c.get("effect") or {}
    return bool(
        eff.get("to_send")
        and c.get("issue") == eff.get("issue")
        and c.get("status") == _STATUS[eff["verdict"]]
    )


def _to_past(c: dict[str, Any]) -> None:
    """Move a candidate's verdict, if any, to ``past_effects``: it is measured again."""
    if past := c.pop("effect", None):
        past.pop("to_send", None)
        c["past_effects"] = [*c.get("past_effects", []), past]


def sync_issue_states(
    store: Store, *, gh: Callable[..., Any] = _default_gh
) -> dict[str, Any]:
    """Move ``filed``, ``closed`` and ``recurred`` candidates, and any whose verdict is still
    to be sent, according to their GitHub issue's state. ``errors`` counts the issues ``gh``
    could not show, ``unseen`` names their candidates, and ``gh_error`` says why it could not
    run at all. ``not_planned`` marks a candidate closed by hand on an issue that was closed as
    not planned: its verdict is kept here and not sent there."""
    moved: dict[str, Any] = {"closed": 0, "noise": 0, "reopened": 0, "errors": 0}
    for cid in list(store.candidates):
        c = store.candidates[cid]
        followed = c.get("status") in ("filed", "closed", "recurred") or _unsent(c)
        if not followed or not (ref := _parse_issue(c.get("issue"))):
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
        except _GH_ERRORS as e:
            moved["errors"] += 1
            moved.setdefault("unseen", []).append(cid)
            if isinstance(e, OSError):
                moved["gh_error"] = f"{type(e).__name__}: {e}"[:300]
            continue
        state, reason = d.get("state"), (d.get("stateReason") or "").upper()
        # a closed one too: the issue may be closed anew while it waits for its sessions
        filed, judged = c["status"] == "filed", c.get("effect")
        again = not filed and _closed_again(c, d.get("closedAt"))
        # one marked filed by hand keeps the verdict of the close it was about
        about = {"closed_at": c.get("closed_at"), **(judged or {})}
        ruled_out = (
            reason == "NOT_PLANNED"
            # this very close, not a mark by hand since
            and _when(about["closed_at"]) == _when(d.get("closedAt"))
            and (_unsent(c) or (c["status"] == "closed" and not judged))
        )
        changed = c.pop("not_planned", None)  # as this read says, not an earlier one
        if state == "CLOSED" and (filed or again or ruled_out):
            if again or (filed and _closed_again(about, d.get("closedAt"))):
                if judged:
                    c["effect"] = about  # with its date, which older verdicts lack
                _to_past(c)
            if reason == "NOT_PLANNED":
                c["status"], c["note"] = "noise", "issue closed as not planned"
                moved["noise"] += 1
            else:
                c["status"], c["closed_at"] = "closed", d.get("closedAt") or _iso(_now())
                moved["closed"] += 1
            changed = True
        elif state == "CLOSED" and reason == "NOT_PLANNED":
            c["not_planned"] = changed = True
            (judged or {}).pop("to_send", None)
        elif state == "OPEN" and c["status"] == "closed" and not c.get("effect"):
            c["status"] = "filed"
            c.pop("closed_at", None)
            changed = True
            moved["reopened"] += 1
        if changed:
            store.candidates[cid] = c
    return moved


def _windows(closed_at: str, now: datetime) -> tuple[tuple[str, str], tuple[str, str]]:
    if (c := _when(closed_at)) is None:
        raise ValueError(f"no date: {closed_at!r}")
    span = now - c
    return (_iso(c - span), _iso(c)), (_iso(c), _iso(now))


def _found_since(c: dict[str, Any], *, store: Store) -> datetime | None:
    """Where the period a candidate was mined over starts, or the earliest one among the
    candidates merged into it."""
    group = [m for m in store.candidates.values() if m.get("merged_into") == c["id"]]
    starts = [_when(mined_since(m)) for m in (c, *group)]
    return min((s for s in starts if s), default=None)


def _last_fixed(c: dict[str, Any]) -> datetime | None:
    """The latest close that a verdict found to have worked: what the pattern did before it
    says nothing about a later fix."""
    past = c.get("past_effects", [])
    fixed = [_when(e.get("closed_at")) for e in past if e.get("verdict") == "verified"]
    return max((f for f in fixed if f), default=None)


def _before(
    c: dict[str, Any],
    specs: list[dict[str, Any]],
    window: tuple[str, str],
    *,
    store: Store,
) -> dict[str, Any]:
    """The pattern's rate before the fix, and which ``baseline`` that is: the ``window`` just
    before it or, when that has no hit, the period since the pattern was ``mined``. Neither
    reaches back before an earlier fix that worked."""
    start, until = window
    fixed = _last_fixed(c)

    def since(at: str) -> dict[str, Any]:
        at = max(at, _iso(fixed)) if fixed else at
        row = detect_union(specs, since=at, until=until, store=store)
        return {"before": row, "baseline_since": at}

    near = {**since(start), "baseline": "window"}
    found = _found_since(c, store=store)
    if near["before"]["rate_per_100"] or not found or _iso(found) >= start:
        return near
    longer = {**since(_iso(found)), "baseline": "mined"}
    return longer if longer["before"]["rate_per_100"] else near


def _comment(c: dict[str, Any], eff: dict[str, Any]) -> str:
    b, a = eff["before"], eff["after"]
    note = ""
    if eff.get("baseline") == "mined":
        note = (
            "\n\nNo session just before the fix had the pattern, so the baseline is the "
            f"longer period it was found in, from {eff['baseline_since'][:10]} on."
        )
    elif eff["verdict"] == "recurred" and not b["n_sessions_hit"]:
        note = (
            "\n\nNo baseline: no session compared from before the fix, since "
            f"{eff['baseline_since'][:10]}, had the pattern."
        )
    return (
        f"Effect check by `astern effect` (candidate `{c['id']}`, detector re-run on later sessions).\n\n"
        f"| window | sessions | sessions with the pattern | per 100 sessions |\n|---|---|---|---|\n"
        f"| before the fix | {b['n_sessions']} | {b['n_sessions_hit']} | {b['rate_per_100']} |\n"
        f"| after the fix | {a['n_sessions']} | {a['n_sessions_hit']} | {a['rate_per_100']} |\n\n"
        f"Verdict: **{eff['verdict']}** (needs a drop of at least {int(eff['min_drop'] * 100)}%)."
        + note
        + (
            f"\n\nThe pattern {'did not fall' if b['n_sessions_hit'] else 'is there'}, "
            "so this issue is reopened."
            if eff["verdict"] == "recurred"
            else ""
        )
    )


def _send(c: dict[str, Any], *, store: Store, gh: Callable[..., Any]) -> str | None:
    """Do what is left of a stored verdict on its issue (``effect["to_send"]``: ``comment``,
    then ``reopen``), and store each step as it is done, so none is done twice. Nothing is
    sent for a candidate marked otherwise since its verdict, or linked to another issue.
    Returns the error that stopped it, if any."""
    eff, ref = c["effect"], _parse_issue(c.get("issue"))
    if eff.get("to_send") and not _unsent(c):
        del eff["to_send"]
        store.candidates[c["id"]] = c
    while eff.get("to_send"):
        step = eff["to_send"][0]
        body = ["--body", _comment(c, eff)] if step == "comment" else []
        try:
            gh(["issue", step, ref[1], "-R", ref[0], *body])
        except _GH_ERRORS as e:
            return f"{step}: {type(e).__name__}: {e}"[:300]
        eff["to_send"] = eff["to_send"][1:]
        if not eff["to_send"]:
            del eff["to_send"]
        store.candidates[c["id"]] = c
    return None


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
    reopen, no verdict stored). ``errors`` lists the issues ``gh`` could not comment on or
    reopen: their verdict is stored, and the next run tries what is left again. A ``gh`` that
    cannot run at all is one error of its own, and so is a candidate whose ``closed_at`` is
    no date.
    """
    store = mk_store(store)
    now = now or _now()
    min_sessions_after, min_drop = int(min_sessions_after), float(min_drop)
    out: dict[str, Any] = {
        "synced": sync_issue_states(store, gh=gh) if sync_issues and not dry_run else None
    }
    results, waiting, errors = [], [], []
    # nobody knows whether these are still planned: what there is to send waits for a next run
    unseen = (out["synced"] or {}).get("unseen", [])
    if gh_error := (out["synced"] or {}).get("gh_error"):
        errors.append({"error": gh_error})
    for cid in list(store.candidates):
        c = store.candidates[cid]
        judged = c.get("effect") or {}
        left = (
            judged.get("to_send") and not dry_run and cid not in unseen
        )  # by an earlier run
        if left and (error := _send(c, store=store, gh=gh)):
            errors.append({"id": cid, "issue": c.get("issue"), "error": error})
        # a recurred one was marked closed by hand since: that close is measured too
        measured = judged and not (
            judged["verdict"] == "recurred" and _closed_again(judged, c.get("closed_at"))
        )
        if c.get("status") != "closed" or measured or not c.get("closed_at"):
            continue
        try:
            window, (a0, a1) = _windows(c["closed_at"], now)
        except (ValueError, OverflowError):
            error = f"closed_at is no usable date: {c['closed_at']!r}"[:300]
            errors.append({"id": cid, "issue": c.get("issue"), "error": error})
            continue
        specs = c.get("detectors") or [c["detector"]]  # a merged group: all its members
        after = detect_union(specs, since=a0, until=a1, store=store)
        if after["n_sessions"] < min_sessions_after:
            waiting.append(
                {
                    "id": cid,
                    "sessions_after": after["n_sessions"],
                    "needs": min_sessions_after,
                }
            )
            continue
        past = _before(c, specs, window, store=store)
        v = verdict(
            before=past["before"]["rate_per_100"],
            after=after["rate_per_100"],
            min_drop=min_drop,
        )
        eff = {
            "verdict": v,
            **past,
            "after": after,
            "min_drop": min_drop,
            "closed_at": c["closed_at"],
            "checked_at": _iso(now),
        }
        results.append({"id": cid, "issue": c.get("issue"), **eff})
        if dry_run:
            continue
        _to_past(c)
        c["effect"] = eff
        if _parse_issue(c.get("issue")) and not c.get("not_planned"):
            eff["issue"] = c["issue"]
            eff["to_send"] = ["comment", *(["reopen"] if v == "recurred" else [])]
        c["status"] = _STATUS[v]
        store.candidates[cid] = c
        if cid not in unseen and (error := _send(c, store=store, gh=gh)):
            errors.append({"id": cid, "issue": c.get("issue"), "error": error})
    for cid in unseen if not gh_error else ():
        if _unsent(c := store.candidates[cid]):
            error = "not sent: its issue could not be read"
            errors.append({"id": cid, "issue": c.get("issue"), "error": error})
    out.update(dry_run=dry_run, verdicts=results, waiting=waiting, errors=errors)
    return out


#: Beside the shares of :func:`effect_report`: a change in how they are counted is no progress.
SHARES_NOTE = (
    "share_with_verdict and share_reduced are not comparable with those of astern 0.0.98 or "
    "earlier: since then a fix is also judged by the longer period its pattern was found in, "
    "so more fixes get a verdict"
)


def effect_report(*, store: str | Store | None = None) -> dict[str, Any]:
    """Shares of closed candidates with a verdict and with a reduction; the gaming counterparts.

    ``note`` says since when the two shares are counted this way: do not compare them with
    those of an earlier version.
    """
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
        "note": SHARES_NOTE,
        # gaming counterparts: filing volume against what humans accepted, noise a human declared
        "filed_total": by["filed"] + closed_all,
        "noise_after_filing": sum(
            1 for r in rows if r.get("status") == "noise" and r.get("issue")
        ),
    }
