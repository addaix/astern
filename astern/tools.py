"""The SSOT of what astern does: plain functions, JSON-able in, JSON-able dict out.

Every surface — the ``astern`` CLI (``cw`` over ``_dispatch_funcs``), a future MCP
server (``py2mcp`` over string refs to these names), a skill's prose — wraps these
functions and nothing else. Nothing here prints or exits; nothing here knows what
called it.

The one-command test of v1: ``astern sync && astern report friction``.
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from astern import chatgpt as _chatgpt
from astern import claude_ai as _claude_ai
from astern import corrections as _corrections
from astern import editor_history as _editor
from astern import effect as _effect
from astern import entire as _entire
from astern import estimate as _estimate
from astern import importers as _importers
from astern import improve as _improve
from astern import instructions as _instr
from astern import items as _items
from astern import ledger as _ledger
from astern import propose as _propose
from astern import provenance as _prov
from astern import recurring as _recurring
from astern import refresh as _refresh
from astern import report as _report
from astern import spend as _spend
from astern import text_history as _texts
from astern import timeledger as _timeledger
from astern import views as _views
from astern.context import context_size
from astern.grep import DFLT_ROLES, grep_sessions
from astern.lenses import LENSES, load_builtin_lenses
from astern.recall import DFLT_EMBEDDER
from astern.sources import (
    ALL_HOMES,
    Home,
    SessionFile,
    discover_homes,
    homes,
    iter_session_files,
    load_records,
    local_homes,
    pull_mirrors,
    spawned_by,
)
from astern.store import Store, mk_store
from astern.turns import iter_turns, session_meta


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _session_record(sf: SessionFile, records: list[dict[str, Any]]) -> dict[str, Any]:
    meta = session_meta(records)
    # A nested transcript's records carry the *parent's* ``sessionId`` -- only the file
    # name and the ``agentId`` field identify the subagent. Trusting the record here
    # would file every subagent under its parent's id, and a provenance hit would then
    # name the wrong transcript. For anything nested, the file stem is the identity.
    meta["session_id"] = (
        sf.session_id if sf.kind != "session" else (meta["session_id"] or sf.session_id)
    )
    meta["home"] = sf.home
    meta["kind"] = sf.kind
    meta["parent_id"] = sf.parent_id
    if sf.kind != "session" and (spawn := spawned_by(sf.path)):
        meta["spawned_by"] = spawn
    meta["project_slug"] = sf.project_slug
    meta["source"] = {"path": str(sf.path), "size": sf.size, "mtime": sf.mtime}
    meta["synced_at"] = _now()
    return meta


def _stored_spawned_by(store: Store, session_id: str) -> dict[str, str]:
    """What the stored session says spawned it; ``{}`` when it says nothing, or when its
    record is damaged (it is about to be written again)."""
    try:
        spawn = (store.sessions.get(session_id) or {}).get("spawned_by")
    except (ValueError, AttributeError, RecursionError):
        return {}
    return spawn if isinstance(spawn, dict) else {}


def _run_lens(
    store: Store,
    lens_name: str,
    session: dict[str, Any],
    turns: list[dict[str, Any]],
    *,
    force: bool = False,
    **ctx: Any,
) -> dict[str, Any]:
    """Run one lens on one session under the ledger's rules; return what happened."""
    lens_ = LENSES[lens_name]
    sid = session["session_id"]
    entry = _ledger.get_entry(store.ledger, sid)
    p = _ledger.plan(
        entry,
        lens=lens_name,
        version=lens_.version,
        turns=turns,
        incremental=lens_.incremental,
        kind=lens_.kind,
    )
    if force and p.action == "skip" and (turns or lens_.kind != "L"):
        # forcing never sends a judge an empty view: a judged lens on no turns stays skipped
        p = _ledger.Plan("full", 0, "forced")
    if p.action == "skip":
        return {"lens": lens_name, "action": "skip", "reason": p.reason}
    key = f"{lens_name}/{sid}"
    prior = (
        _prior_findings(store, lens_name, sid, p.from_index)
        if p.action == "incremental"
        else []
    )
    scope = turns[p.from_index :] if p.action == "incremental" else turns
    out = lens_(session, scope, from_index=p.from_index, prior=prior, store=store, **ctx)
    usage = {}
    for f in out:
        for k, v in (f.get("usage") or {}).items():
            if isinstance(v, (int, float)):
                usage[k] = usage.get(k, 0) + v
    errors = [f["error"] for f in out if f.get("error")]
    if errors:
        # A judge that failed did not read these turns, so the ledger must not say it
        # did: marking them covered is how a batch silently skips what it could not
        # read. Previous findings are left exactly as they were.
        return {
            "lens": lens_name,
            "action": p.action,
            "reason": p.reason,
            "n_findings": 0,
            "usage": usage,
            "failed": True,
            "errors": errors[:3],
        }
    store.findings[key] = (prior + out) if p.action == "incremental" else out
    _ledger.mark(
        entry,
        lens=lens_name,
        version=lens_.version,
        through_index=len(turns),
        through_uuid=turns[-1]["uuid"] if turns else "",
        through_digest=_ledger.turns_digest(turns),
        through_ended_at=(turns[-1].get("ended_at") or "") if turns else "",
        first_uuid=turns[0]["uuid"] if turns else "",
        turns_version=(entry.get("source") or {}).get("turns_version", 1),
        usage=usage,
    )
    store.ledger[sid] = entry
    return {
        "lens": lens_name,
        "action": p.action,
        "reason": p.reason,
        "n_findings": len(out),
        "usage": usage,
    }


def sync(
    home: str | None = ALL_HOMES,
    *,
    since_days: float | None = None,
    projects: str | None = None,
    max_sessions: int | None = None,
    kinds: str = "session",
    lenses: str = "H",
    force: bool = False,
    offline: bool = False,
    store: str | Store | None = None,
) -> dict[str, Any]:
    """Read new or changed transcripts into the store and run the heuristic lenses.

    ``home`` defaults to ``all``: both local accounts (``~/.claude``, ``~/.claude-iq``)
    and the mirrors of other machines' homes. With ``home='all'`` the mirrors are
    refreshed first (``xa sync``, a no-op without ``xa``; ``offline`` skips it), so a
    session on another machine is in the store after one command.

    A transcript that cannot be read or parsed is skipped and named in ``unreadable``, with
    the reason; what the store holds of it stays, and the next sync tries it again.

    Idempotent: a transcript whose size and mtime the ledger already knows is not
    re-read; a lens that already covered every turn is not re-run (``force`` re-runs
    the lenses, never the LLM ones — those go through :func:`judge`). ``lenses`` is
    ``'H'`` (all heuristic lenses), ``'none'``, or a comma-separated list of names.

    ``kinds`` defaults to ``'session'`` — top-level transcripts only — on measurement,
    not on principle. :func:`why` genuinely needs ``'session,subagent'`` (a delegating
    session's own turns never contain the code its subagents wrote), but on this
    machine's corpus (290 top-level sessions, 4547 nested transcripts, 2.1 GB of
    JSONL) that is 50.7 s and a 330 MB store — 442 MB on disk, because 36,000 small
    JSON files round up hard — against 7.6 s and 87 MB for sessions alone. Too big to
    impose on every ``sync``, so :func:`why` says when it needs it instead.
    """
    store = mk_store(store)
    load_builtin_lenses()
    pulled = (
        pull_mirrors()
        if not offline and home == ALL_HOMES and not os.environ.get("ASTERN_HOME")
        else None
    )
    # CLI adapters hand Optional[int] through as str; coerce here, once, for every surface.
    max_sessions = int(max_sessions) if max_sessions is not None else None
    since_days = float(since_days) if since_days is not None else None
    names = _lens_names(lenses, kind="H")
    seen = read = skipped = 0
    per_lens: dict[str, dict[str, Any]] = {}
    session_ids: list[str] = []
    unreadable: list[dict[str, str]] = []
    for sf in iter_session_files(
        home,
        since_days=since_days,
        projects=projects,
        max_sessions=max_sessions,
        kinds=kinds.split(","),
    ):
        seen += 1
        entry = _ledger.get_entry(store.ledger, sf.session_id)
        if (
            not force
            and not _ledger.source_changed(entry, sf.fingerprint)
            and sf.session_id in store.turns
        ):
            skipped += 1
            session, turns = store.sessions[sf.session_id], store.turns[sf.session_id]
            # stored before this was read, or before the file was written
            if (
                sf.kind != "session"
                and "spawned_by" not in session
                and (spawn := spawned_by(sf.path))
            ):
                session = {**session, "spawned_by": spawn}
                store.sessions[sf.session_id] = session
        else:
            try:
                records = load_records(sf.path, strict=True)
                session = _session_record(sf, records)
                turns = list(iter_turns(records))
            except Exception as e:  # noqa: BLE001 - one bad file does not stop the others
                error = f"{type(e).__name__}: {e}"[:300]
                unreadable.append(
                    {"session_id": sf.session_id, "path": str(sf.path), "error": error}
                )
                continue
            if (  # another home's copy may have no meta file: what was read stays
                sf.kind != "session"
                and "spawned_by" not in session
                and (spawn := _stored_spawned_by(store, sf.session_id))
            ):
                session["spawned_by"] = spawn
            store.sessions[sf.session_id] = session
            store.turns[sf.session_id] = turns
            _ledger.touch_source(
                entry,
                path=str(sf.path),
                home=sf.home,
                fingerprint=sf.fingerprint,
                n_turns=len(turns),
                last_uuid=turns[-1]["uuid"] if turns else "",
            )
            store.ledger[sf.session_id] = entry
            read += 1
        session_ids.append(sf.session_id)
        for name in names:
            r = _run_lens(store, name, session, turns, force=force)
            agg = per_lens.setdefault(name, {"ran": 0, "skipped": 0, "findings": 0})
            if r["action"] == "skip":
                agg["skipped"] += 1
            else:
                agg["ran"] += 1
                agg["findings"] += r["n_findings"]
    in_scope = homes(home)
    dropped = _drop_gone_imports(store, in_scope, seen=set(session_ids))
    _refresh.stamp("synced_at", store=store)
    return {
        "homes": [h.name for h in in_scope],
        "pulled": pulled,
        "store": str(store.root),
        "seen": seen,
        "read": read,
        "unchanged": skipped,
        "unreadable": unreadable,
        "dropped": dropped,
        "lenses": per_lens,
        "session_ids": session_ids,
    }


def _drop_gone_imports(
    store: Store, scope: Iterable[Home], *, seen: set[str]
) -> list[str]:
    """Drop from the store each session of an imported home in ``scope`` that no imported
    home holds any more (a re-import retired it to ``<home>/retired/``, or it was
    removed): its record, turns, lens findings and ledger entry, so the next ``index``
    drops it from ``recall`` too. Its judge calls stay as the cost record they are, with
    the judge's words about the chat taken out. A local or mirrored home is never pruned:
    Claude Code deletes old transcripts while the store keeps their history on purpose.
    Returns the ids dropped.

    A session belongs to a home when the absolute path the ledger stored lies inside it, so
    a home of the same name elsewhere (a mirror, a local account) is never touched, and a
    stored path gone stale (a moved data dir) or relative keeps its session. It is gone
    when no home holds it: the imported homes in scope or found, and every home another
    stored path lies in (a second import elsewhere, a mirror). What the homes hold is
    listed from their folders now; an imported home whose listing fails, or a home in scope
    that lists no session at all, drops nothing.
    """
    roots = [h.path.resolve() for h in scope if _claude_ai.is_imported_home(h.path)]
    if not roots:
        return []
    owner: dict[str, Path] = {}
    elsewhere: set[Path] = (
        set()
    )  # every other home a stored path lies in: it may hold a copy
    for sid in [s for s in store.ledger if s not in seen]:
        path = (_ledger.get_entry(store.ledger, sid).get("source") or {}).get("path")
        try:  # a relative path would resolve against today's working directory: skip it
            stored = Path(path).resolve() if path and Path(path).is_absolute() else None
        except (
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
        ):  # a symlink loop, a bad value
            stored = None
        if stored is None:
            continue
        root = next((r for r in roots if stored.is_relative_to(r)), None)
        if root:
            owner[sid] = root
        else:
            elsewhere.update(p.parent for p in stored.parents if p.name == "projects")
    if not owner:
        return []
    others = [
        h.path.resolve() for h in discover_homes() if _claude_ai.is_imported_home(h.path)
    ]
    held = {root: _session_ids(root) for root in {*roots, *others}}
    if any(ids is None for ids in held.values()):
        return []  # an imported home that could not be listed is not an empty one
    # a home found only through a stored path may be long gone (an old data dir, a deleted
    # mirror): one that cannot be listed holds nothing, and never stops pruning for good
    every = set().union(
        *held.values(), *(_session_ids(h) or () for h in elsewhere - held.keys())
    )
    gone = [sid for sid, root in owner.items() if held[root] and sid not in every]
    if not gone:
        return []
    ids = set(gone)
    for key in [k for k in store.findings if k.rpartition("/")[2] in ids]:
        del store.findings[key]
    for key in [
        k for k in store.judgments if k.split("/")[1:2] and k.split("/")[1] in ids
    ]:
        record = dict(store.judgments[key])
        record.update(text="", data=None)
        if record.get("error"):  # an error keeps a slice of the model's answer
            record["error"] = "dropped"
        store.judgments[key] = record
    for sid in gone:
        for kind in (store.sessions, store.turns, store.ledger):
            try:
                del kind[sid]
            except KeyError:
                pass
    return gone


def _session_ids(home: Path) -> set[str] | None:
    """The ids of every transcript under ``home``'s projects, ``None`` if any folder of it
    cannot be listed (``Path.rglob`` would skip it silently)."""

    def fail(error: OSError) -> None:
        raise error

    ids: set[str] = set()
    try:
        for _, _, files in os.walk(home / "projects", onerror=fail):
            ids.update(f[: -len(".jsonl")] for f in files if f.endswith(".jsonl"))
    except OSError:
        return None
    return ids


def grep(
    pattern: str,
    *,
    home: str | None = ALL_HOMES,
    project: str | None = None,
    since_days: float | None = None,
    roles: str = DFLT_ROLES,
    kinds: str = "session",
    case_sensitive: bool = False,
    k: int = 20,
    context: int = 100,
    max_snippets: int = 3,
    sort: str = "recent",
    offline: bool = False,
) -> dict[str, Any]:
    """Regex search over the raw transcripts of every home -- no sync, no index.

    The fast route for exact things (a name, an identifier, an error, a URL, a
    phrase), and the one that sees a session that ended a minute ago. Matches the
    conversational text only (prompt, assistant prose, titles; ``roles=all`` adds
    tool inputs), never the raw JSON, so attachments and keys don't produce hits.
    Widen a term with alternation and stems: ``'acmecorp|acme[- ]?corp|\\bac\\b'``.

    ``home`` defaults to ``all`` (both local accounts and the mirrors of other
    machines, refreshed first unless ``offline``). ``project`` is a substring of the cwd;
    ``since_days`` keeps recently modified transcripts; ``kinds`` adds ``subagent``
    or ``workflow`` transcripts; ``sort`` is ``recent`` or ``hits``. Each session
    carries its home (which machine/account), cwd and path; read it with
    ``astern show <id>`` once synced, or open the path.
    """
    k = int(k)
    context, max_snippets = int(context), int(max_snippets)
    since_days = float(since_days) if since_days is not None else None
    pulled = (
        pull_mirrors()
        if not offline and home == ALL_HOMES and not os.environ.get("ASTERN_HOME")
        else None
    )
    out = grep_sessions(
        pattern,
        home=home,
        project=project,
        since_days=since_days,
        roles=roles,
        kinds=kinds,
        ignore_case=not case_sensitive,
        k=k,
        context=context,
        max_snippets=max_snippets,
        sort=sort,
    )
    out["pulled"] = pulled
    return out


def _lens_names(spec: str | Iterable[str], *, kind: str | None) -> list[str]:
    load_builtin_lenses()
    if isinstance(spec, str):
        if spec.lower() == "none":
            return []
        if spec.upper() in ("H", "L"):
            return [n for n, l in LENSES.items() if l.kind == spec.upper()]
        if spec.lower() == "all":
            return list(LENSES)
        spec = [s.strip() for s in spec.split(",") if s.strip()]
    unknown = [s for s in spec if s not in LENSES]
    if unknown:
        raise KeyError(f"unknown lens(es) {unknown}; known: {sorted(LENSES)}")
    return list(spec)


def sessions(
    *, store: str | Store | None = None, project: str | None = None, limit: int = 50
) -> dict[str, Any]:
    """List synced sessions, newest first, with title, project, turns, and lens coverage."""
    store = mk_store(store)
    rows = []
    for sid in store.sessions:
        s = store.sessions[sid]
        if (
            project
            and project not in (s.get("project") or "")
            and project not in (s.get("project_slug") or "")
        ):
            continue
        entry = _ledger.get_entry(store.ledger, sid)
        rows.append(
            {
                "session_id": sid,
                "title": s.get("title", ""),
                "project": s.get("project", ""),
                "home": s.get("home", ""),
                "kind": s.get("kind", ""),
                "n_turns": entry.get("n_turns", 0),
                "ended_at": s.get("ended_at", ""),
                "lenses": {
                    k: v.get("through_index")
                    for k, v in (entry.get("lenses") or {}).items()
                },
            }
        )
    rows.sort(key=lambda r: r["ended_at"], reverse=True)
    return {"n": len(rows), "sessions": rows[:limit]}


def show(
    session_id: str,
    *,
    store: str | Store | None = None,
    turns: int = 5,
    from_turn: int | None = None,
) -> dict[str, Any]:
    """One session: its meta, ledger entry, and ``turns`` turns (prompt + summary).

    The last ``turns`` turns, or, given ``from_turn``, the ``turns`` turns starting at
    that turn index (what a recall hit's pointer names).
    """
    store = mk_store(store)
    sid = _resolve(store, session_id)
    all_turns = list(store.turns[sid])
    turns = int(turns)
    if from_turn is not None:
        start = max(0, int(from_turn))
        picked = all_turns[start : start + turns]
    else:
        picked = all_turns[-turns:] if turns > 0 else []
    return {
        "session": store.sessions[sid],
        "ledger": _ledger.get_entry(store.ledger, sid),
        "turns": [
            {
                k: t[k]
                for k in (
                    "index",
                    "timestamp",
                    "user_prompt",
                    "assistant_summary",
                    "n_tool_calls",
                    "n_errors",
                )
            }
            for t in picked
        ],
        "findings": {
            k.split("/", 1)[0]: len(store.findings[k])
            for k in store.findings
            if k.endswith("/" + sid)
        },
    }


def _resolve(store: Store, prefix: str) -> str:
    if prefix in store.sessions:
        return prefix
    matches = [s for s in store.sessions if s.startswith(prefix)]
    if len(matches) == 1:
        return matches[0]
    raise KeyError(f"{prefix!r} matches {len(matches)} synced sessions")


def lenses() -> dict[str, Any]:
    """The registered lenses: name, kind (H = heuristic, L = LLM-judged), version, one line."""
    load_builtin_lenses()
    return {
        "lenses": [
            {
                "name": l.name,
                "kind": l.kind,
                "version": l.version,
                "incremental": l.incremental,
                "doc": l.doc,
            }
            for l in LENSES.values()
        ]
    }


def _parse_ts(iso: Any) -> float | None:
    if not iso or not isinstance(iso, str):
        return None
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _iso(ts: str) -> datetime | None:
    try:
        return datetime.fromisoformat((ts or "").replace("Z", "+00:00"))
    except ValueError:
        return None


#: A subagent that ends at most this long after its session keeps its family in a
#: ``--since`` cut (it was still at work when the session's last turn was written).
LATE_SUBAGENT_SECONDS = 3600


def _family_ends(store: Store) -> dict[str, float]:
    """``{session id: when its family ended}``, for a cut that keeps or drops a session and
    its subagents together: the session's own end, or that of a subagent up to
    :data:`LATE_SUBAGENT_SECONDS` later. A transcript whose session is not in the store, or
    has no end, goes by its own."""
    own, parent = {}, {}
    for sid in store.sessions:
        s = store.sessions[sid]
        ts = _parse_ts(s.get("ended_at"))
        if ts is not None:
            own[sid] = ts
        parent[sid] = s.get("parent_id") or ""
    family = dict(own)
    for sid, root in parent.items():
        late = own[sid] - own[root] if sid in own and root in own else 0
        if 0 < late <= LATE_SUBAGENT_SECONDS:
            family[root] = max(family[root], own[sid])
    return {
        sid: family[root if root in own else sid]
        for sid, root in parent.items()
        if root in own or sid in own
    }


def _findings_by_session(
    store: Store, lens_name: str, *, project: str | None, since_days: float | None
) -> dict[str, Any]:
    cutoff = (
        datetime.now(timezone.utc).timestamp() - since_days * 86400
        if since_days is not None
        else None
    )
    ends = _family_ends(store) if cutoff is not None else {}
    out: dict[str, list[dict[str, Any]]] = {}
    for sid in store.sessions:
        s = store.sessions[sid]
        if (
            project
            and project not in (s.get("project") or "")
            and project not in (s.get("project_slug") or "")
        ):
            continue
        if cutoff is not None and ends.get(sid, cutoff) < cutoff:
            continue
        key = f"{lens_name}/{sid}"
        if key in store.findings:
            out[sid] = list(store.findings[key])
    return out


def report(
    lens: str,
    *,
    store: str | Store | None = None,
    project: str | None = None,
    since_days: float | None = None,
    top: int = 20,
    fmt: str = "md",
) -> dict[str, Any]:
    """Cross-session report for one lens, over what has already been synced.

    ``fmt='md'`` (default) puts a markdown report in ``text``; ``fmt='json'`` puts
    the same underlying aggregate dict there instead.
    """
    store = mk_store(store)
    load_builtin_lenses()
    top = int(top)
    since_days = float(since_days) if since_days is not None else None
    if lens not in LENSES:
        raise KeyError(f"unknown lens {lens!r}; known: {sorted(LENSES)}")
    fbs = _findings_by_session(store, lens, project=project, since_days=since_days)
    if fmt == "json":
        text = _report.aggregate(lens, fbs, store=store, top=top)
    else:
        text = _report.render(lens, fbs, store=store, top=top)
    return {"lens": lens, "n_sessions": len(fbs), "text": text}


def _synced(
    store: Store,
    *,
    session_id: str | None,
    since_days: float | None,
    projects: str | None,
    max_sessions: int | None,
    homes: str | None = None,
    kinds: str | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    """The synced sessions a judging run should consider, newest first.

    ``homes`` and ``kinds`` are comma-separated allow-lists matched exactly against a
    session record's ``home`` (``claude``, ``claude-iq``, a mirror's name) and ``kind``
    (``session``, ``subagent``, ...); ``None`` keeps every one.
    """
    if session_id:
        sid = _resolve(store, session_id)
        return [(sid, store.sessions[sid])]
    keep = [p.strip() for p in (projects or "").split(",") if p.strip()]
    only_homes = _csv_set(homes)
    only_kinds = _csv_set(kinds)
    cutoff = (
        (datetime.now(timezone.utc).timestamp() - since_days * 86400)
        if since_days
        else None
    )
    rows = []
    for sid in store.sessions:
        s = store.sessions[sid]
        if only_homes and s.get("home") not in only_homes:
            continue
        if only_kinds and s.get("kind") not in only_kinds:
            continue
        if keep and not any(
            k in (s.get("project") or "") or k in (s.get("project_slug") or "")
            for k in keep
        ):
            continue
        when = _iso(s.get("ended_at", ""))
        if cutoff is not None and (when is None or when.timestamp() < cutoff):
            continue
        rows.append((sid, s))
    rows.sort(key=lambda r: r[1].get("ended_at") or "", reverse=True)
    return rows[:max_sessions] if max_sessions else rows


def _csv_set(value: str | None) -> set[str]:
    """The non-empty items of a comma-separated string, as a set.

    >>> sorted(_csv_set("claude, tw,,"))
    ['claude', 'tw']
    >>> _csv_set(None)
    set()
    """
    return {v.strip() for v in (value or "").split(",") if v.strip()}


def _judgments(store: Store, lens_name: str) -> list[dict[str, Any]]:
    """Every stored judge call for one lens — the cost model's observations."""
    out = []
    for k in store.judgments:
        if k.startswith(lens_name + "/"):
            try:
                out.append(store.judgments[k])
            except (KeyError, ValueError):
                continue
    return out


def judge(
    lens: str = "synopsis",
    session_id: str | None = None,
    *,
    max_sessions: int | None = None,
    since_days: float | None = None,
    projects: str | None = None,
    homes: str | None = None,
    kinds: str | None = None,
    model: str = "haiku",
    effort: str | None = None,
    max_chars: int | None = None,
    strict_schema: bool = False,
    workers: int = 1,
    store: str | Store | None = None,
    dry_run: bool = False,
    judge_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Run an LLM lens over the synced sessions, newest first, under the ledger.

    ``workers`` runs that many judge calls at once (each is its own ``claude``
    process; a call takes 30–150 s, so a 280-session batch is hours serial and
    well under one hour at 8). Every session writes only its own store keys, and
    the ledger is per session, so concurrent runs never contend.

    Idempotent by construction: a session this lens version already covered is
    ``skip`` and costs nothing; a session that was resumed is ``incremental`` and
    pays for its new turns only. ``dry_run`` builds every view and prices the batch
    from the fitted cost model without calling the judge once — run it before a
    batch, not after.

    ``strict_schema`` (default ``False``, see :mod:`astern.judge`) passes the
    schema to the CLI as ``--json-schema``; a rejected answer then costs a CLI-side
    retry (the whole conversation resent). The default embeds the schema in the
    prompt instead and parses loosely, trading strict validation for a predictable,
    single-pass bill.

    ``homes`` and ``kinds`` narrow the batch to some homes (``claude`` for this
    machine's main account) and record kinds (``session`` for top-level transcripts,
    leaving subagents out); comma-separated, default every one.
    """
    store = mk_store(store)
    load_builtin_lenses()
    max_sessions = int(max_sessions) if max_sessions is not None else None
    since_days = float(since_days) if since_days is not None else None
    max_chars = int(max_chars) if max_chars is not None else None
    lens_ = LENSES[lens]
    if lens_.kind != "L":
        raise ValueError(
            f"{lens!r} is a {lens_.kind} lens; judge() runs L lenses "
            f"(use sync for heuristics)"
        )
    if judge_fn is None and not dry_run:
        judge_fn = _mk_claude_judge(
            model=model, effort=effort, strict_schema=strict_schema
        )
    cost_model = _estimate.fit(_judgments(store, lens)) if dry_run else None
    workers = max(1, int(workers))
    rows: list[dict[str, Any]] = []
    pending: list[tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], int]] = []
    for sid, session in _synced(
        store,
        session_id=session_id,
        since_days=since_days,
        projects=projects,
        max_sessions=max_sessions,
        homes=homes,
        kinds=kinds,
    ):
        turns = list(store.turns[sid]) if sid in store.turns else []
        entry = _ledger.get_entry(store.ledger, sid)
        p = _ledger.plan(
            entry,
            lens=lens,
            version=lens_.version,
            turns=turns,
            incremental=lens_.incremental,
            kind=lens_.kind,
        )
        row = {
            "session_id": sid,
            "title": session.get("title", ""),
            "project": session.get("project", ""),
            "n_turns": len(turns),
            "action": p.action,
            "reason": p.reason,
        }
        if p.action == "skip":
            rows.append(row)
            continue
        scope = turns[p.from_index :] if p.action == "incremental" else turns
        if dry_run:
            prior = (
                _prior_of(store, lens, sid, p.from_index)
                if p.action == "incremental"
                else None
            )
            view = _views.session_view(
                session,
                scope,
                prior=prior,
                **({"max_chars": max_chars} if max_chars else {}),
            )
            feats = _estimate.features(session, scope, view)
            row.update(
                {
                    "view_chars": len(view),
                    "features": feats,
                    "predicted": _estimate.predict(cost_model, feats),
                }
            )
            rows.append(row)
            continue
        rows.append(row)
        pending.append((row, session, turns, p.from_index))
    _judge_pending(
        store, lens, pending, judge_fn=judge_fn, max_chars=max_chars, workers=workers
    )
    return {
        "store": str(store.root),
        "lens": lens,
        "model": model,
        "dry_run": dry_run,
        "strict_schema": strict_schema,
        **_totals(rows, dry_run=dry_run),
        "sessions": rows,
    }


def _judge_one(
    store: Store,
    lens: str,
    row: dict[str, Any],
    session: dict[str, Any],
    turns: list[dict[str, Any]],
    from_index: int,
    *,
    judge_fn,
    max_chars,
) -> dict[str, Any]:
    t0 = time.time()
    res = _run_lens(store, lens, session, turns, judge=judge_fn, max_chars=max_chars)
    rec = _last_judgment(store, lens, session["session_id"], from_index)
    row.update(
        {
            "seconds": round(time.time() - t0, 1),
            "usage": res.get("usage") or {},
            "input_tokens": rec.get("input_tokens"),
            "output_tokens": rec.get("output_tokens"),
            "num_turns": rec.get("num_turns"),
            "n_findings": res.get("n_findings", 0),
            "failed": bool(res.get("failed")),
            "errors": res.get("errors"),
            "view_chars": (rec.get("features") or {}).get("view_chars"),
            "cost_usd": rec.get("cost_usd"),
            "model": rec.get("model"),
            "outcome": _outcome(store, lens, session["session_id"]),
        }
    )
    return row


def _judge_pending(
    store: Store, lens: str, pending: list[Any], *, judge_fn, max_chars, workers: int
) -> None:
    """Run the judge over ``pending`` (row, session, turns, from_index) items, in place."""
    if not pending:
        return
    if workers <= 1:
        for row, session, turns, from_index in pending:
            _judge_one(
                store,
                lens,
                row,
                session,
                turns,
                from_index,
                judge_fn=judge_fn,
                max_chars=max_chars,
            )
        return
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(
                _judge_one,
                store,
                lens,
                row,
                session,
                turns,
                from_index,
                judge_fn=judge_fn,
                max_chars=max_chars,
            )
            for row, session, turns, from_index in pending
        ]
        for f in futures:
            f.result()


def _mk_claude_judge(*, model: str, effort: str | None, strict_schema: bool = False):
    from astern.judge import claude_judge

    def judge_fn(prompt: str, **kw: Any):
        return claude_judge(
            prompt, model=model, effort=effort, strict_schema=strict_schema, **kw
        )

    return judge_fn


def _prior_findings(
    store: Store, lens_name: str, sid: str, from_index: int
) -> list[dict[str, Any]]:
    """A lens's findings an incremental run from ``from_index`` builds on: those anchored at
    a turn it analyzes again (a last turn that grew since it was read) are found again, so
    they are left out. A finding over several turns anchored earlier (a synopsis) stays,
    with its earlier, partial reading of that turn."""
    key = f"{lens_name}/{sid}"
    if key not in store.findings:
        return []
    return [
        f
        for f in store.findings[key]
        if not isinstance((f.get("evidence") or {}).get("turn_index"), int)
        or f["evidence"]["turn_index"] < from_index
    ]


def _prior_of(
    store: Store, lens_name: str, sid: str, from_index: int
) -> dict[str, Any] | None:
    """The prior synopsis an incremental judge call from ``from_index`` is given: the same
    one :func:`_run_lens` passes, so a dry run prices the real view."""
    from astern.lenses.synopsis import _prior_synopsis

    return _prior_synopsis(_prior_findings(store, lens_name, sid, from_index))


def _last_judgment(
    store: Store, lens_name: str, sid: str, from_index: int
) -> dict[str, Any]:
    key = f"{lens_name}/{sid}/{from_index}"
    try:
        return dict(store.judgments[key])
    except (KeyError, ValueError):
        return {}


def _outcome(store: Store, lens_name: str, sid: str) -> str:
    key = f"{lens_name}/{sid}"
    if key not in store.findings:
        return ""
    for f in reversed(list(store.findings[key])):
        if f.get("kind") == "synopsis":
            return str((f.get("evidence") or {}).get("outcome") or "")
    return ""


def _totals(rows: list[dict[str, Any]], *, dry_run: bool) -> dict[str, Any]:
    acted = [r for r in rows if r["action"] != "skip"]
    tot = {
        "n_sessions": len(rows),
        "n_skipped": len(rows) - len(acted),
        "n_run": len(acted),
        "view_chars": sum(int(r.get("view_chars") or 0) for r in acted),
    }
    if dry_run:
        pred = [r.get("predicted") or {} for r in acted]
        tot["predicted"] = {
            "input_tokens": sum(int(p.get("input_tokens") or 0) for p in pred),
            "output_tokens": sum(int(p.get("output_tokens") or 0) for p in pred),
            "total_tokens": sum(int(p.get("total_tokens") or 0) for p in pred),
            "low": sum(int(p.get("low") or 0) for p in pred),
            "high": sum(int(p.get("high") or 0) for p in pred),
            "cost_usd": round(sum(float(p.get("cost_usd") or 0.0) for p in pred), 4),
        }
        return tot
    usage: dict[str, Any] = {}
    for r in acted:
        for k, v in (r.get("usage") or {}).items():
            if isinstance(v, (int, float)):
                usage[k] = usage.get(k, 0) + v
    tot["usage"] = usage
    tot["cost_usd"] = round(sum(float(r.get("cost_usd") or 0.0) for r in acted), 4)
    tot["seconds"] = round(sum(float(r.get("seconds") or 0.0) for r in acted), 1)
    tot["n_failed"] = sum(1 for r in acted if r.get("failed"))
    return tot


def estimate(
    *,
    store: str | Store | None = None,
    lens: str = "synopsis",
    model: str = "haiku",
    home: str | None = None,
) -> dict[str, Any]:
    """Fit the cost model on what has been judged, then price what has not.

    Two prices, each saying which proxy it used: the *pending* one is exact about
    its input (the views are built from the store), the *corpus* one multiplies file
    bytes by the measured view-chars-per-byte ratio, because a session that was
    never synced has no view to measure.
    """
    store = mk_store(store)
    load_builtin_lenses()
    records = _judgments(store, lens)
    cost_model = _estimate.fit(records)
    lens_ = LENSES[lens]
    pending, synced_ids = [], set()
    for sid, session in _synced(
        store, session_id=None, since_days=None, projects=None, max_sessions=None
    ):
        synced_ids.add(sid)
        turns = list(store.turns[sid]) if sid in store.turns else []
        p = _ledger.plan(
            _ledger.get_entry(store.ledger, sid),
            lens=lens,
            version=lens_.version,
            turns=turns,
            incremental=lens_.incremental,
            kind=lens_.kind,
        )
        if p.action == "skip":
            continue
        scope = turns[p.from_index :] if p.action == "incremental" else turns
        view = _views.session_view(
            session,
            scope,
            prior=_prior_of(store, lens, sid, p.from_index)
            if p.action == "incremental"
            else None,
        )
        pending.append(
            _estimate.predict(cost_model, _estimate.features(session, scope, view))
        )
    unsynced_bytes, n_unsynced, n_corpus = 0, 0, 0
    for sf in iter_session_files(home):
        n_corpus += 1
        if sf.session_id not in synced_ids:
            n_unsynced += 1
            unsynced_bytes += sf.size
    per_byte = cost_model.get("view_chars_per_byte") or 0.0
    corpus = _estimate.predict(
        cost_model, {"view_chars": 0, "bytes": unsynced_bytes / max(1, n_unsynced)}
    )
    return {
        "store": str(store.root),
        "lens": lens,
        "model": model,
        "judged": {
            "n": cost_model["n"],
            "method": cost_model["method"],
            "models": cost_model.get("models", []),
        },
        "cost_model": cost_model,
        "pending": {
            "n": len(pending),
            "proxy": "view (built from the store)",
            **_sum_predictions(pending),
        },
        "corpus": {
            "n_sessions": n_corpus,
            "n_unsynced": n_unsynced,
            "bytes": unsynced_bytes,
            "proxy": f"bytes × {per_byte:.4f} view chars/byte"
            if per_byte
            else "bytes (no ratio measured yet)",
            **_sum_predictions([corpus] * n_unsynced),
        },
    }


def _sum_predictions(preds: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "input_tokens": sum(int(p.get("input_tokens") or 0) for p in preds),
        "output_tokens": sum(int(p.get("output_tokens") or 0) for p in preds),
        "total_tokens": sum(int(p.get("total_tokens") or 0) for p in preds),
        "low": sum(int(p.get("low") or 0) for p in preds),
        "high": sum(int(p.get("high") or 0) for p in preds),
        "cost_usd": round(sum(float(p.get("cost_usd") or 0.0) for p in preds), 4),
    }


def index(
    grain: str = "all",
    *,
    store: str | Store | None = None,
    embedder: str = DFLT_EMBEDDER,
    refresh: bool = False,
) -> dict[str, Any]:
    """Index the synced store into ``ir`` corpora, so ``recall`` can search it.

    One corpus per grain (``grain='all'``: all four): ``session_synopses`` (one
    record per session, from the ``synopsis`` findings), ``session_turns`` (one per
    turn of a top-level session), ``subagent_turns`` (one per turn of a delegated
    transcript) and ``episodes`` (one per run of turns on one topic, about a quarter
    as many records as turns; the first build embeds them all once).
    Idempotent — ``ir`` embeds only what changed since the last run, so this is
    the natural thing to run after every ``astern sync``.

    ``embedder`` is ``ir``'s spec: the default is its local ``all-MiniLM-L6-v2``
    (offline, no API key, no per-query cost); ``light`` is ir's numpy-only
    hashing embedder (no model download, much weaker semantics). Changing it
    re-embeds the corpus.

    Needs the optional extra: ``pip install "astern[recall]"``.
    """
    from astern.recall import index as _index

    out = _index(grain, store=store, embedder=embedder, refresh=bool(refresh))
    _refresh.stamp("indexed_at", store=store)
    return out


def recall(
    query: str,
    *,
    grains: str = "all",
    project: str | None = None,
    since_days: float | None = None,
    k: int = 8,
    mode: str | None = None,
    store: str | Store | None = None,
    all_hits: bool = False,
) -> dict[str, Any]:
    """What past sessions already thought, tried and decided about ``query``.

    Runs ``ir``'s ``discover`` across the astern corpora and returns a
    few high-precision hits, each with the ``pointer`` — an ``astern show``
    command — that fetches the full record. Reading those is the caller's job:
    a hit is an address, not an answer. One hit per session (the others it matched
    are on it as ``also``) unless ``all_hits``.

    Needs ``astern index`` to have run at least once.
    """
    from astern.recall import recall as _recall

    return _recall(
        query,
        grains=grains,
        project=project,
        since_days=float(since_days) if since_days is not None else None,
        k=int(k),
        mode=mode,
        store=store,
        dedup=not all_hits,
    )


def install_skills(
    *,
    target: str | None = None,
    only: str | None = None,
    force: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Link the skills astern ships into an agent host (default ``~/.claude``)."""
    from astern.skills import install_skills as _install

    return _install(target=target, only=only, force=bool(force), dry_run=bool(dry_run))


def entire_enable(
    repo: str = ".",
    *,
    push_sessions: bool = False,
    telemetry: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Enable the Entire CLI's Claude Code hooks in ``repo``, safe by default.

    Runs ``entire agent add claude-code``, then turns off Entire's own (opt-in)
    defaults unless told otherwise: ``push_sessions=False`` (the default here) stops
    the ``pre-push`` hook from pushing ``refs/entire/checkpoints/*`` — verbatim
    transcripts, absolute paths unscrubbed — to origin on every ``git push``;
    ``telemetry=False`` stops PostHog reporting. See :func:`astern.entire.entire_enable`.
    """
    return _entire.entire_enable(
        repo,
        push_sessions=bool(push_sessions),
        telemetry=bool(telemetry),
        dry_run=bool(dry_run),
    )


def entire_status(repo: str = ".") -> dict[str, Any]:
    """Is Entire installed and enabled in ``repo``, and is it safe? Read-only.

    See :func:`astern.entire.entire_status` for the full field list, including
    ``risk`` — set when checkpoints will be pushed on the next ``git push``.
    """
    return _entire.entire_status(repo)


def _split_target(target: str, line: int | None) -> tuple[str, int | None]:
    """``'a/b.py:42'`` → ``('a/b.py', 42)``; an explicit ``line`` always wins.

    >>> _split_target('a/b.py:42', None)
    ('a/b.py', 42)
    >>> _split_target('a/b.py', '7')
    ('a/b.py', 7)
    """
    if line is not None:
        return target, int(line)
    head, sep, tail = target.rpartition(":")
    return (head, int(tail)) if sep and tail.isdigit() else (target, None)


def _rel_to_repo(root: str, path: str) -> str:
    """``path`` as the repo-relative path git wants, whether or not it was absolute."""
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = (Path.cwd() / p).resolve() if (Path.cwd() / p).exists() else p
    if p.is_absolute():
        try:
            return str(p.resolve().relative_to(Path(root).resolve()))
        except ValueError:
            return str(p)
    return str(p)


def _candidates(
    store: Store,
    *,
    bridge_id: str | None,
    root: str,
    when,
    window_days: float,
    notes: list[str],
) -> tuple[list[str], bool]:
    """The session ids to search, whether they are only those that ran near the commit (no
    trailer led to them), and the notes explaining how they were chosen."""
    base: list[str] = []
    if bridge_id:
        base = _prov.sessions_for_bridge(store, bridge_id)
        if not base:
            notes.append(
                f"the trailer names claude.ai session {bridge_id!r}, but no synced "
                "transcript carries that bridge id (another machine or account, or "
                "not synced yet) — falling back to a repo-wide scan"
            )
    if not base:
        base = _prov.sessions_in_repo(store, root, around=when, window_days=window_days)
        notes.append(
            f"scanned {len(base)} session(s) whose cwd is inside the repo"
            + (
                f", open at some time from {window_days:g} days before the commit to a "
                "day after it"
                if when
                else ""
            )
        )
        return base, True
    with_subs = _prov.with_subagents(store, base)
    if len(with_subs) == len(base):
        notes.append(
            "no subagent transcripts for this session are in the store; a session "
            "that delegated wrote the line from a subagent transcript, so re-run "
            "`astern sync --kinds session,subagent`"
        )
    return with_subs, False


def _text_scope(target: str, repo: str | None) -> tuple[str, str]:
    """The repository and the path in it that ``why --text-file`` looks under.

    The path may be gone from the tree, and its folder with it, so the repository is
    looked for from the nearest folder that still exists.
    """
    path = Path(_split_target(target, None)[0]).expanduser()
    base = Path(repo).expanduser() if repo and not path.is_absolute() else Path.cwd()
    path = Path(os.path.abspath(base / path))
    there = next(p for p in (path, *path.parents) if p.exists())
    root = _prov.repo_root(repo or there)
    if root is None:
        raise ValueError(f"{target!r} is not inside a git repository")
    real = there.resolve() / path.relative_to(there)
    try:
        return root, real.relative_to(root).as_posix()
    except ValueError:
        raise ValueError(f"{target!r} is not inside {root}") from None


def _trace_text(root: str, rel: str, needles: list, skipped: int, notes: list[str]):
    """The commits of a text: ``(introduced, removed, history)``, and notes on limits."""
    history = _texts.text_history(root, needles, path=rel)
    if skipped:
        notes.append(f"{skipped} line(s) of the text were too short or too many to trace")
    if history["shallow"]:
        notes.append(
            "this clone is shallow: its oldest commit is credited with all that came "
            "before it; run `git fetch --unshallow` and ask again"
        )
    if history["also"]:
        names = ", ".join(history["also"][:5])
        notes.append(f"renamed files were followed: {names}")
    if history["binary"]:
        notes.append(
            f"{history['binary']} change(s) to files git treats as binary were not searched"
        )
    adding = [t for t in history["touched"] if t["added"]]
    if not adding:
        notes.append(
            "no commit on the current branch adds any line of the text (other branches, "
            "uncommitted changes and binary files are not searched)"
        )
    elif len(adding) > 1:
        notes.append(
            f"{len(adding)} commits added lines of the text; `introduced` is the one that "
            "added most, common lines weighing less: read `touched` before you name one"
        )
    introduced, removed = (
        _prov.commit_record(root, history[key]) if history[key] else None
        for key in ("introduced", "removed")
    )
    return introduced, removed, history


def why(
    target: str,
    *,
    line: int | None = None,
    commit: bool = False,
    store: str | Store | None = None,
    repo: str | None = None,
    window_days: float = 14.0,
    max_hits: int = 10,
    entire: bool = True,
    text_file: str | None = None,
    no_editor: bool = False,
    redacted: bool = False,
) -> dict[str, Any]:
    """Why does this line exist? — the commit, the session, and the turn that wrote it.

    ``target`` is ``<file>:<line>`` (a file plus ``--line`` works too) or, with
    ``--commit``, a commit-ish. A target that names no readable file and *does*
    resolve as a revision is read as a commit without the flag, so
    ``astern why 589f17a`` and ``astern why HEAD --commit`` are the same question:
    the commit's trailer names the session, and the hits are that session's tool
    calls against the files the commit touched.

    (``target`` is positional and therefore required, which is why ``--commit`` is a
    flag over it rather than an option carrying the sha: argh's grammar — the one
    ``cw`` reproduces — makes any parameter with a default an *option*, and
    ``astern why -t astern/judge.py:115`` is the wrong headline.)

    Two commits are reported, never one: ``blame`` is the last hand to touch the line
    (a CI ``ruff format`` pass owns a lot of them) and ``introduced`` is the commit
    whose diff first contained the text. When they differ, ``introduced`` is the one
    whose ``Claude-Session:`` trailer is worth following.

    ``--text-file`` asks about a *text* instead of a line (``-`` reads it from stdin),
    and ``target`` is then the file or folder to look under. The text need not be in the
    tree any more: ``commits.introduced`` is the commit that added most of it (common lines
    weigh less), ``commits.removed`` the last that took out a line that is still gone,
    ``commits.touched`` lists them all with counts, and ``in_tree_now`` says how
    many lines are still there. The text is matched in this process and is never an
    argument of another. ``--redacted`` answers with lengths in place of the text, the
    commit subjects, the prompts and the prose; ids, dates and paths stay.

    Without a trailer, ``committed_by`` lists the shell calls that carry the commit's
    subject, in any session open at that moment. When no agent wrote it, ``editor`` says
    when the text first appeared in VS Code's local history (``--no-editor`` skips it). When the commit is older
    than every transcript, ``notes`` says so: finding no session then proves nothing.

    When the Entire CLI is installed and this repo is enabled, its generation-time
    answer is included verbatim under ``entire``; astern's own retroactive chain runs
    either way, because Entire only speaks for work done after it was enabled.
    """
    store = mk_store(store)
    max_hits = int(max_hits)
    window_days = float(window_days)
    notes: list[str] = []
    raw, line_no = _split_target(target, line)
    if text_file is not None:
        root, rel = _text_scope(target, repo)
    else:
        root = repo or _prov.repo_root(raw) or str(Path.cwd())
        rel = _rel_to_repo(root, raw)
    as_commit = bool(commit) or (line_no is None and not (Path(root) / rel).is_file())
    text, blame, introduced, sha = "", None, None, None
    removed, history, touched, needles = None, {}, [], []
    if text_file is not None:
        text = (
            sys.stdin.read()
            if text_file == "-"
            else Path(text_file).expanduser().read_text(encoding="utf-8")
        )
        needles, skipped = _texts.needles_of(text)
        introduced, removed, history = _trace_text(root, rel, needles, skipped, notes)
        touched, line_no = history["touched"], None
    elif as_commit:
        sha, rel = raw, None
        introduced = _prov.commit_record(root, sha)
        if introduced is None:
            raise ValueError(
                f"{target!r} is neither a readable file in {root} nor a commit there"
            )
    else:
        if line_no is None:
            raise ValueError(f"{target!r} needs a line: <file>:<line>, or --line N")
        text = _prov.line_text(root, rel, line_no)
        if not text.strip():
            text = ""
            notes.append(
                f"{rel}:{line_no} is blank or not there in the working tree, so there is no "
                "text to look for in the transcripts"
            )
        blame = _prov.commit_record(root, _prov.blame_commit(root, rel, line_no))
        introduced = _prov.commit_record(root, _prov.introducing_commit(root, rel, text))
        if blame and introduced and blame["sha"] != introduced["sha"]:
            notes.append(
                f"blame says {blame['short_sha']} (see its subject) but the "
                f"text was introduced by {introduced['short_sha']}"
            )
    carrier = introduced or blame
    bridge_id = (carrier or {}).get("session_id")
    if not bridge_id:
        notes.append("no Claude-Session trailer on the commit")
    when = _iso((carrier or {}).get("date") or "")
    sids, scanned = [], False
    if text or needles or sha:
        sids, scanned = _candidates(
            store,
            bridge_id=bridge_id,
            root=root,
            when=when,
            window_days=window_days,
            notes=notes,
        )
    entire_result = None
    if entire and rel and line_no:
        entire_result = _prov.entire_why(root, rel, line_no)
        risk = _entire.entire_status(root).get("risk")
        if risk:
            notes.append(f"entire: {risk}")
    hits: list[dict[str, Any]] = []
    if needles:
        for line_ in needles:
            hits.extend(_prov.iter_hits(store, sids, line_[0]))
    elif text:
        hits.extend(_prov.iter_hits(store, sids, text))
    elif sha:
        # A commit was asked about, not a line: match its files against each call's digest.
        for path in _prov.changed_files(root, sha):
            hits.extend(
                _prov.iter_hits(
                    store,
                    sids,
                    path,
                    fields=("digest",),
                    min_chars=_prov.MIN_PATH_CHARS,
                )
            )
    late = 0
    if scanned:
        found, hits = hits, _prov.written_by_then(hits, when)
        late = _prov.n_calls(found) - _prov.n_calls(hits)
    if late:
        notes.append(
            f"left out at least {late} matching tool call(s) made more than a day after the "
            "commit's author date: a commit amended or rebased later keeps its first date, so one of "
            "them may still have written it"
        )
    if not hits and text and not late:
        notes.append(
            "no tool call in those transcripts contains the line — it may predate "
            "the corpus, or have been written on another machine"
        )
    committed_by: list[dict[str, Any]] = []
    if carrier and when and not bridge_id:
        open_then = _prov.sessions_open_at(store, when)
        committed_by = _prov.committed_by(store, carrier, open_then)
    oldest, newest = _prov.store_span(store)
    if when and not (hits or committed_by):
        start, end = _prov._iso(oldest or ""), _prov._iso(newest or "")
        if start is None:
            notes.append("the store is empty: run `astern sync` first")
        elif when < start:
            notes.append(
                f"the commit is older than every transcript in the store ({oldest}), so "
                "finding no session is not evidence that no session made it"
            )
        elif end and when > end:
            notes.append(
                f"the commit is newer than the last synced transcript ({newest}): run "
                "`astern sync --kinds session,subagent` and ask again"
            )
    lines = needles or (_texts.needles_of(text)[0] if text else [])
    seen: list[dict[str, Any]] = []
    if lines and not (no_editor or hits):
        paths = [p for t in touched for p in t["paths"]] or ([rel] if line_no else [])
        names = {os.path.basename(p) for p in paths}
        seen = _editor.first_seen(lines, filenames=names) if names else []
    result = {
        "repo": root,
        "file": rel,
        "line": line_no,
        "text": text,
        "commits": {
            "blame": blame,
            "introduced": introduced,
            "removed": removed,
            "touched": touched,
        },
        "in_tree_now": [history["present"], len(needles)] if history else None,
        "session_id": bridge_id,
        "searched": len(sids),
        "hits": _prov.rank_hits(hits)[:max_hits],
        "committed_by": committed_by[:max_hits],
        "editor": seen,
        "entire": entire_result,
        "store_span": [oldest, newest],
        "notes": notes,
    }
    if not redacted:
        return result
    return _prov.redact(result, forms=[form for line_ in lines for form in line_])


def instructions(
    when: str,
    *,
    repo: str | None = None,
    homes: str | None = None,
    every: bool = False,
) -> dict[str, Any]:
    """Which agent instructions existed at a date: the repo's, and each Claude home's.

    ``when`` is an ISO date or datetime, or a commit of the repo (the date it was committed). The
    answer gives, for the repo, the commit to read and its instruction files; for each
    home, a count by state and the single files (``CLAUDE.md``, settings) in full;
    ``--every`` lists each skill, agent and hook too. Read a file as it was with
    ``git -C <repo> show <commit>:<path>``. ``homes`` is a comma-separated list of
    folders (default: the local Claude homes). See :mod:`astern.instructions`.
    """
    root = _prov.repo_root(repo or Path.cwd())
    try:
        at, revision = _instr.parse_when(when), None
    except ValueError:
        revision = when
        commit = _instr.commit_dated(root, when) if root else None
        if commit is None:
            raise ValueError(
                f"{when!r} is neither an ISO date nor a commit in {root}"
            ) from None
        at = _instr.parse_when(commit["date"])
    given = [h.strip() for h in (homes or "").split(",") if h.strip()]
    folders = given or [str(h.path) for h in local_homes()]
    out = []
    for folder in folders:
        rows = _instr.home_instructions(folder, at)
        shown = rows if every else [r for r in rows if r["kind"] == "file"]
        out.append({"home": folder, "counts": _instr.count_states(rows), "items": shown})
    return {
        "when": at.isoformat(),
        "repo": _instr.repo_instructions(root, at, revision=revision) if root else None,
        "homes": out,
        "notes": [
            _instr.TODAYS_LINKS_NOTE,
            _instr.BACKUP_DATES_NOTE,
            _instr.PRESENT_IS_NOT_READ_NOTE,
        ],
    }


#: Per-parameter ``add_argument`` overrides for the CLI (``cw``'s ``config=`` seam).
def _git_identity() -> str:
    """A regex for the local git identity (``user.name`` and ``user.email``), or ``""``."""
    import re
    import subprocess

    parts = []
    for key in ("user.name", "user.email"):
        try:
            got = subprocess.run(
                ["git", "config", "--get", key],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            ).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            got = ""
        if got:
            parts.append(re.escape(got))
    return "|".join(parts)


def time_ledger(
    since: str,
    *,
    until: str | None = None,
    home: str | None = None,
    root: str | None = None,
    buckets: str | None = None,
    owner: str | None = None,
    idle: float = _timeledger.IDLE_SECONDS,
    windows: str = "2,5,10",
    with_commits: bool = True,
) -> dict[str, Any]:
    """Where the owner's time and the agents' time went, per bucket, since ``since`` (ISO date).

    ``home``: the transcripts' home(s) (``all`` for every account and mirrored machine).
    ``root``: the projects folder; repositories under it give the commits, and ``buckets``
    prefixes are relative to it. ``buckets``: a JSON file ``{"rules": [[prefix, bucket], ...]}``
    (first match wins); without one, each project folder is its own bucket. ``owner``: a regex
    for the owner's commit identity (default: this machine's git ``user.name`` and
    ``user.email``). ``windows``: owner-time caps in minutes (see :mod:`astern.timeledger`).
    """
    import json

    found = _timeledger.activity(home, since=since, until=until, idle=idle)
    if buckets:
        if not root:
            raise ValueError(
                "buckets= needs root=: its prefixes are relative to the projects folder"
            )
        rules = json.loads(Path(buckets).expanduser().read_text())["rules"]
        bucket = _timeledger.prefix_bucket(rules, root=os.path.expanduser(root))
    else:
        bucket = _timeledger.project_bucket
    found_commits: list[dict[str, Any]] = []
    if with_commits and root:
        who = owner or _git_identity()
        if not who:
            raise ValueError(
                "no owner identity for commits: pass owner= or set git's user.name"
            )
        found_commits = _timeledger.commits(root, since=since, until=until, owner=who)
    caps = tuple(
        float(w) if "." in w else int(w) for w in str(windows).split(",") if w.strip()
    )
    return _timeledger.rollup(found, found_commits, bucket=bucket, windows=caps)


def items(
    items_file: str,
    *,
    store: str | None = None,
    idle: float = _timeledger.IDLE_SECONDS,
    owner_window: float = _items.DFLT_OWNER_WINDOW_MIN,
) -> dict[str, Any]:
    """What each item of work cost in agent work: one record per item, each with its join rule.

    ``items_file`` is a JSON list of ``{"id", "repo", "branch", "text", "merged_at",
    "trailer_sessions", "commit_messages", "kind": {...}}`` (from ``gh`` or anywhere; nothing
    here calls GitHub). Sessions are joined by the commit trailer, then the branch, then an
    issue number in the branch, the last two only among sessions that ran in ``repo``
    (``owner/name``, its address or its folder) when it is given; a ``repo`` that is none of
    these is an error when the join needs it. An item no rule matches has ``join_rule: null``.
    Run ``sync`` first: this reads the store, never the transcripts.
    """
    with open(items_file, encoding="utf-8") as f:
        found = json.load(f)
    records = _items.item_records(
        mk_store(store), found, idle=idle, owner_window=owner_window
    )
    return {"n": len(records), "records": records}


def item_stats(
    records_file: str,
    *,
    by: str | None = None,
    metric: str = "agent_seconds",
    min_n: int = _items.MIN_N,
) -> dict[str, Any]:
    """n, median and percentiles of ``metric`` per kind, from ``items`` output.

    A group with fewer than ``min_n`` joined records prints its count and no percentile.
    ``metric``: ``agent_seconds``, ``owner_minutes``, ``elapsed_seconds`` or ``tokens``.
    """
    with open(records_file, encoding="utf-8") as f:
        data = json.load(f)
    rows = data["records"] if isinstance(data, dict) else data
    return _items.distribution(rows, by=by, metric=metric, min_n=min_n)


def corrections(
    *,
    store: str | Store | None = None,
    project: str | None = None,
    since_days: float | None = None,
    min_sessions: int = 2,
    rules: str | Iterable[str] | None = None,
    threshold: float = _corrections.DFLT_THRESHOLD,
) -> dict[str, Any]:
    """Themes the user corrected in two or more sessions: rules that did not stick.

    Zero tokens, over the synced turn store (``astern sync`` first). ``rules``: markdown
    files or folders (comma-separated on the CLI); each theme is then matched to the rule
    covering it, the rule is dated from git, and ``recurred_after_rule`` says the
    correction came back after it. ``threshold``: cosine similarity that makes two
    corrections one theme (lower merges more).
    """
    if isinstance(rules, str):
        rules = [r.strip() for r in rules.split(",") if r.strip()]
    return _corrections.corrections(
        store=store,
        project=project,
        since_days=since_days,
        min_sessions=int(min_sessions),
        rules=list(rules) if rules else None,
        threshold=float(threshold),
    )


def claude_ai_import(
    export: str | None = None, *, folder: str = _claude_ai.DFLT_FOLDER
) -> dict[str, Any]:
    """Make a claude.ai data export searchable as home ``claude-ai``.

    ``export``: the ZIP from Settings → Privacy → Export data, a folder holding it, or
    ``conversations.json``; without one, the newest ``data-*.zip`` in ``folder``
    (``~/Downloads``). Idempotent: only conversations whose ``updated_at`` changed are
    rewritten. Then ``astern grep ... --home all`` and ``astern sync`` see the chats
    (``sync`` is what lets ``recall`` index them).
    """
    return _claude_ai.ingest(export, folder=folder)


def chatgpt_import(
    export: str | None = None, *, folder: str = _chatgpt.DFLT_FOLDER
) -> dict[str, Any]:
    """Make a ChatGPT data export searchable as home ``chatgpt``.

    ``export``: the ZIP from ChatGPT's Settings → Data controls → Export data, a folder
    holding its ``conversations.json`` (or numbered parts), or that file; without one,
    the newest ChatGPT export ZIP in ``folder`` (``~/Downloads``). Only the branch each
    conversation ended on is kept, and only what the user and the assistant wrote.
    Idempotent: only conversations whose ``update_time`` changed are rewritten. Then
    ``astern grep ... --home all`` and ``astern sync`` see the chats.
    """
    return _chatgpt.ingest(export, folder=folder)


def spend(
    *,
    store: str | Store | None = None,
    settings: str | None = None,
    now: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Check recent sessions and projects against the spend thresholds (warn and hard).

    Thresholds come from the ``spend`` section of the settings (``settings``: a JSON
    file; default ``$ASTERN_SETTINGS``, else ``~/.config/astern/settings.json``; see
    :mod:`astern.spend`). Each crossing writes one event under ``<store>/events/spend/``
    for a notifier to deliver, and is not repeated until its level clears.
    """
    return _spend.check(store=store, settings=settings, now=now, dry_run=dry_run)


def spend_events(
    *, store: str | Store | None = None, since: str | None = None, limit: int = 50
) -> dict[str, Any]:
    """The spend events written so far, newest first (``since``: an ISO time)."""
    out = _spend.events(store=store, since=since, limit=limit)
    return {"n": len(out), "events": out}


def chat_import(
    export: str | None = None,
    *,
    source: str | None = None,
    folder: str = _claude_ai.DFLT_FOLDER,
    complete: bool = False,
) -> dict[str, Any]:
    """Make an assistant's chat export searchable as its home (``claude-ai``,
    ``chatgpt`` or ``gemini``): ``astern chat-import -e <export>``.

    ``source`` names the assistant; without it, the export says which (claude.ai's
    ZIP, ChatGPT's with ``chat.html``, Google Takeout's with Gemini's
    ``MyActivity.json``); without ``export`` either, the newest export any of them
    finds in ``folder`` (``~/Downloads``). Idempotent: only what changed is rewritten.
    Then ``astern grep ... --home all`` and ``astern sync`` see the chats. Gemini's
    export has no conversations, so its turns are grouped into sessions by time.

    A chat you deleted from claude.ai or ChatGPT stays here until you say an export is
    ``complete`` (one ZIP, of all time, and of the only account you import here: another
    account's chats would look deleted): an export can also cover a time range or come in
    several ZIPs, so a chat missing from it is only counted (``absent``). With ``complete``,
    those chats move to ``<home>/retired/`` and the next ``astern sync`` forgets them.
    """
    return _importers.chat_import(export, source=source, folder=folder, complete=complete)


def topics(
    *,
    refresh: bool = True,
    since: str | None = None,
    threshold: float | None = None,
    store: str | None = None,
) -> dict[str, Any]:
    """The topics past sessions (imported chats included) fall into, each with a living
    page: decisions, what may be open, sources. Zero tokens: it reads the ``synopsis``
    lens's judgments where there are some, titles and first prompts elsewhere.

    ``refresh`` regroups first and rewrites the page of every topic that changed (the
    nightly ``astern refresh`` does this too); ``refresh=False`` lists what is stored.
    ``since`` (an ISO date) or ``threshold`` (mean tf-idf cosine, default 0.2) make it a
    preview: the grouping they give is returned and nothing is stored, so the stored
    topics keep following the nightly run. Pages are ``<data_dir>/pages/<topic id>.md``;
    ``astern topic-page <id>`` prints one.
    """
    from astern import topics as _topics

    st = mk_store(store)
    preview = since is not None or threshold is not None
    found = None
    if refresh or preview:
        found = _topics.refresh_topics(
            store=st,
            since=since,
            threshold=_topics.DFLT_THRESHOLD if threshold is None else threshold,
            dry_run=preview,
        )
    listed = found["topics"] if preview else list(_topics.stored_topics(st).values())
    rows = [
        {k: t.get(k) for k in ("id", "name", "auto_name", "terms", "updated_at")}
        | {"n_sessions": len(t.get("members") or [])}
        for t in listed
        if t.get("active", True)
    ]
    rows.sort(key=lambda r: (-r["n_sessions"], r["id"]))
    return {"n_topics": len(rows), "topics": rows, "preview": preview}


def topic_page(topic_id: str, *, store: str | None = None) -> dict[str, Any]:
    """One topic's living page (markdown), by its id or a prefix of it."""
    from astern import topics as _topics

    st = mk_store(store)
    known = _topics.stored_topics(st)
    ids = [k for k in known if k.startswith(topic_id)]
    if len(ids) != 1:
        raise KeyError(f"{len(ids)} topics match {topic_id!r}")
    t = known[ids[0]]
    return {"id": ids[0], "name": t.get("name") or t.get("auto_name"),
            "markdown": st.pages.get(ids[0], "")}  # fmt: skip


def topic_rename(topic_id: str, name: str, *, store: str | None = None) -> dict[str, Any]:
    """Name a topic; the name stays with the topic while a group still holds at least half of its sessions and no closer match claims them; a dropped topic keeps it, and gets it back when it returns ('' returns to the automatic one). The page follows at the next ``astern topics`` or ``astern refresh``."""
    from astern import topics as _topics

    return _topics.rename(topic_id, name, store=mk_store(store))


_dispatch_config: dict[str, Any] = {}

_dispatch_funcs = [
    sync,
    topics,
    topic_page,
    topic_rename,
    _refresh.refresh,
    _refresh.status,
    _refresh.install_schedule,
    _recurring.recurring,
    _recurring.candidates,
    _recurring.candidate_mark,
    _propose.propose,
    _effect.effect,
    _effect.effect_report,
    _improve.improve,
    grep,
    context_size,
    sessions,
    show,
    lenses,
    report,
    time_ledger,
    items,
    item_stats,
    corrections,
    chat_import,
    claude_ai_import,
    chatgpt_import,
    judge,
    estimate,
    index,
    recall,
    install_skills,
    why,
    instructions,
    entire_enable,
    entire_status,
    spend,
    spend_events,
]
