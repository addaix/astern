"""Keep astern's store and recall index fresh, and say so when they are not.

The first link of the improvement chain ``sync → recurring → propose → effect``: every
later lens assumes a fresh corpus, and on one real installation nothing ran
``astern sync`` for 23 days while ``astern recall`` kept answering from the old index.

Three verbs, all plain functions (``astern.tools`` re-exports them):

- :func:`refresh` — ``sync`` over every home, then the incremental index build, then
  the spend-threshold check (:mod:`astern.spend`, when thresholds are configured; the
  subagent transcripts of its window are synced for it), then
  the topic pages (:mod:`astern.topics`, rewriting only the topics that changed), then
  :func:`status` as the verdict (it raises :class:`Stale` when something is too old, so
  the scheduler's failure handling sees a non-zero exit).
- :func:`status` — newest sync, newest index build, and their ages; read-only.
- :func:`install_schedule` — register the shipped ``astern-refresh`` intent with
  ``whenthen`` and add the nightly job. Idempotent. The clock is whenthen's: astern
  writes no launchd plist and no crontab line.

The two timestamps live in one small ``refresh.json`` beside the store (a heartbeat,
because a sync that finds nothing new rewrites no session record, so the per-session
``synced_at`` cannot say "I ran last night").

>>> import tempfile, pathlib
>>> d = tempfile.mkdtemp()
>>> status(store=d)['ok']
False
>>> stamp('synced_at', store=d); stamp('indexed_at', store=d)
>>> status(store=d)['ok']
True
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta, timezone
from importlib import resources
from pathlib import Path
from typing import Any

from astern.store import MemoryStore, Store, mk_store

HEARTBEAT = "refresh.json"
DFLT_MAX_AGE_HOURS = 26.0  # a nightly job plus two hours of slack
INTENT_KEY = "astern-refresh"
DFLT_TIME = "03:00"
DFLT_IMPROVE_TIME = "03:30"
IMPROVE_KEY = "astern-improve"
DFLT_DELAY = "30s"
DFLT_TIMEOUT = "1h"


class Stale(RuntimeError):
    """The store or the index is older than the threshold (or has never been built)."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _path(store: Store) -> Path | None:
    return None if isinstance(store, MemoryStore) else store.root / HEARTBEAT


def _read(store: Store) -> dict[str, Any]:
    p = _path(store)
    if p is None or not p.exists():
        return {}
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return {}


def stamp(key: str, *, store: str | Store | None = None) -> None:
    """Record that ``key`` (``synced_at`` or ``indexed_at``) happened just now."""
    store = mk_store(store)
    p = _path(store)
    if p is None:
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    state = _read(store)
    state[key] = _now().isoformat(timespec="seconds")
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1))
    tmp.replace(p)


def _age_hours(iso: str | None) -> float | None:
    if not iso:
        return None
    return round((_now() - datetime.fromisoformat(iso)).total_seconds() / 3600, 2)


def status(
    *,
    max_age_hours: float = DFLT_MAX_AGE_HOURS,
    strict: bool = False,
    store: str | Store | None = None,
) -> dict[str, Any]:
    """Newest sync and index build with their ages; ``ok`` when both are under the limit.

    ``strict=True`` raises :class:`Stale` instead of returning ``ok: False``, which is
    what turns staleness into a non-zero exit for the scheduler.
    """
    store = mk_store(store)
    state = _read(store)
    limit = float(max_age_hours)
    out: dict[str, Any] = {"max_age_hours": limit, "store": str(store.root)}
    problems = []
    for key in ("synced_at", "indexed_at"):
        age = _age_hours(state.get(key))
        out[key] = state.get(key)
        out[key.replace("_at", "_age_hours")] = age
        if age is None:
            problems.append(f"{key}: never recorded (run `astern refresh`)")
        elif age > limit:
            problems.append(f"{key}: {age} h old, limit {limit} h")
    out["problems"] = problems
    out["ok"] = not problems
    if strict and problems:
        raise Stale("; ".join(problems))
    return out


def refresh(
    *,
    index: bool = True,
    spend: bool = True,
    topics: bool = True,
    settings: str | None = None,
    max_age_hours: float = DFLT_MAX_AGE_HOURS,
    store: str | Store | None = None,
) -> dict[str, Any]:
    """``sync`` every home, rebuild the recall index (incremental), check the spend
    thresholds; raise if stale after.

    ``index=False`` skips the index build (it needs the optional ``astern[recall]``).
    ``spend`` runs the spend-threshold check (:mod:`astern.spend`) when the settings
    (``settings``, a JSON file; default ``~/.config/astern/settings.json``) configure any
    threshold; its crossings become events, see ``astern spend-events``. A session's spend
    includes its subagents, so their transcripts written inside the spend window are
    synced just before it, into a store of the check's own that no other verb reads.
    It runs after the sync and the index and cannot stop them: a bad settings file is raised only
    after the status has been checked. ``topics`` regroups the sessions into topics and
    rewrites the page of each topic whose sessions changed (zero tokens). When not one of the
    transcripts written since the last sync could be read, that is raised last; one that
    stays unreadable is named in ``unreadable`` each time, and raised only the first.
    """
    from astern import spend as _spend
    from astern import tools

    last_sync = _read(mk_store(store)).get("synced_at")
    out = {"sync": _summarize(tools.sync(store=store))}
    unread = out["sync"].get("unreadable") or []
    if index:
        out["index"] = tools.index(store=store)
    spend_error = nested_error = None
    if spend:
        try:
            if nested := _sync_nested(
                settings, store=store, unread=[u["session_id"] for u in unread]
            ):
                out["sync_nested"] = nested
        except Exception as e:  # noqa: BLE001 - reported, then raised after the status
            nested_error = e
            out["sync_nested"] = {"error": f"{type(e).__name__}: {e}"}
        try:
            checked = _spend.check(store=store, settings=settings)
        except (ValueError, OSError, OverflowError) as e:
            spend_error = e
            out["spend"] = {"error": f"{type(e).__name__}: {e}"}
        else:
            if checked["configured"] or checked.get("settings_missing"):
                out["spend"] = checked
    topics_error = None
    if topics:  # like the spend check: it cannot stop the status from being read
        from astern import topics as _topics

        try:
            t = _topics.refresh_topics(store=store)
        except Exception as e:  # noqa: BLE001 - reported, then raised after the status
            topics_error = e
            out["topics"] = {"error": f"{type(e).__name__}: {e}"}
        else:
            out["topics"] = {"n_topics": len(t["topics"]), "rewritten": t["rewritten"],
                             "dropped": t["dropped"], "skipped": t["skipped"]}  # fmt: skip
    out["status"] = status(max_age_hours=max_age_hours, strict=True, store=store)
    if spend_error is not None:
        raise spend_error  # (bad settings stop both: this one says it)
    if nested_error is not None:
        raise nested_error
    if topics_error is not None:
        raise topics_error
    new = [u for u in unread if _written_since(u["path"], last_sync)]
    if new and not out["sync"]["read"]:  # the format may have changed
        raise ValueError(
            f"none of the {len(new)} new or changed transcripts could be read; the first, "
            f"{new[0]['path']}: {new[0]['error']}"
        )
    return out


def _written_since(path: str, iso: str | None) -> bool:
    """Whether a file was written at or after a time; ``None`` is before any file."""
    try:
        written = Path(path).stat().st_mtime
    except OSError:  # gone meanwhile
        return False
    return iso is None or written >= datetime.fromisoformat(iso).timestamp()


def _sync_nested(
    settings: Mapping[str, Any] | str | Path | None,
    *,
    store: str | Store | None,
    unread: Iterable[str] = (),
) -> dict[str, Any] | None:
    """Sync the subagent and workflow transcripts written inside the spend window, which
    the spend check counts; ``None`` when no threshold is set.

    Only those: every nested transcript of a machine is many times its sessions. They go
    into the spend check's own store (:func:`astern.spend._nested_store`), so no other verb
    starts to list, index or judge them. The mirrors were pulled by the sync before this one.
    Those of a session quiet for :data:`astern.spend.NESTED_KEEP_DAYS` leave that store
    (``dropped``), but not of one the sync before could not read (``unread``); a transcript
    that could not be read is named in ``unreadable``.
    """
    from astern import spend, tools

    section = spend.load_settings(settings)
    if not spend.configured(section):
        return None
    hours = float(section.get("window_hours", spend.DFLT_WINDOW_HOURS))
    nested = spend._nested_store(mk_store(store))
    spend._drop_unreadable(nested)  # only copies: the sync reads them again
    synced = tools.sync(
        kinds="subagent,workflow",
        since_days=hours / 24,
        lenses="none",
        offline=True,
        store=nested,
    )
    keep = max(timedelta(days=spend.NESTED_KEEP_DAYS), timedelta(hours=hours))
    out = {k: synced.get(k) for k in ("seen", "read", "unchanged")}
    if failed := synced.get("unreadable"):
        out["unreadable"] = failed
        unread = [*unread, *(u["session_id"] for u in failed)]
    dropped = spend._drop_quiet(mk_store(store), before=_now() - keep, unread=unread)
    return {**out, "dropped": len(dropped)} if dropped else out


def _summarize(sync_result: dict[str, Any]) -> dict[str, Any]:
    """Drop the per-session id list; a nightly log does not need 2,500 ids."""
    return {k: v for k, v in sync_result.items() if k != "session_ids"}


def _intent_text(key: str = INTENT_KEY) -> str:
    return (resources.files("astern") / "data" / "intents" / f"{key}.json").read_text()


def _whenthen(*args: str) -> dict[str, Any]:
    exe = shutil.which("whenthen")
    cmd = [exe] if exe else [sys.executable, "-m", "whenthen"]
    r = subprocess.run([*cmd, *args], capture_output=True, text=True, check=False)
    if r.returncode != 0:
        raise RuntimeError(
            f"whenthen {' '.join(args[:2])} failed: {r.stderr.strip() or r.stdout.strip()}"
        )
    return (
        json.loads(r.stdout)
        if r.stdout.strip().startswith(("{", "["))
        else {"raw": r.stdout}
    )


def _install_one(
    key: str, *, at: str, delay: str, source, quote, dry_run: bool
) -> dict[str, Any]:
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        entry = Path(d) / f"{key}.json"
        entry.write_text(_intent_text(key))
        _whenthen("intent-add", "--from", str(entry), "--replace")
    args = ["add", key, "--intent", key, "--times", at, "--delay", delay]
    args += ["--timeout", DFLT_TIMEOUT, "--replace"]
    if source:
        args += ["--source", source]
    if quote:
        args += ["--quote", quote]
    if dry_run:
        args.append("--dry-run")
    out = _whenthen(*args)
    # the job record holds the machine's PATH and the owner's quote: report the echo only
    return {"echo": out.get("echo"), "next": out.get("next")}


def install_schedule(
    *,
    at: str = DFLT_TIME,
    improve_at: str | None = DFLT_IMPROVE_TIME,
    delay: str = DFLT_DELAY,
    source: str | None = None,
    quote: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Register the intents and add the nightly jobs to ``whenthen``. Idempotent.

    Two jobs: ``astern-refresh`` at ``at`` (sync + index) and, unless ``improve_at`` is
    ``None``, ``astern-improve`` at ``improve_at`` (recurring → propose → effect), half
    an hour later so the refresh has finished.

    ``source`` and ``quote`` are whenthen's audit pair: the session the owner spoke to
    and their words. Pass them when the owner asked; whenthen stores them with the job.
    """
    kw = {"delay": delay, "source": source, "quote": quote, "dry_run": dry_run}
    out = {INTENT_KEY: _install_one(INTENT_KEY, at=at, **kw), "dry_run": dry_run}
    if improve_at:
        out[IMPROVE_KEY] = _install_one(IMPROVE_KEY, at=improve_at, **kw)
    return out
