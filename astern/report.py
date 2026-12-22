"""Cross-session reports: one aggregator + markdown renderer per lens.

Every heuristic lens produces findings *per session*; this module is where the
fleet-wide answer comes from — what recurs, what's expensive, what's newest. Each
lens has its own reporter function (``kind`` → shape → question, so the aggregate
worth showing differs per lens); a lens with no dedicated reporter falls back to
:func:`_generic_report`, a plain count of finding kinds, so a new lens is never
reportless.

:func:`aggregate` returns the JSON-able dict; :func:`render` formats it as markdown.
Both take the same ``findings_by_session`` shape astern.tools builds:
``{session_id: [finding, ...]}``.

>>> from astern.store import MemoryStore
>>> store = MemoryStore()
>>> store.sessions['s1'] = {'title': 'Fix CI', 'project': 'p'}
>>> findings = {'s1': [{'kind': 'session_stats', 'evidence': {'n_turns': 3,
...   'n_tool_calls': 5, 'n_errors': 1, 'duration_ms': 2000}}]}
>>> text = render('stats', findings, store=store)
>>> 'Fix CI' in text
True
>>> aggregate('stats', findings, store=store)['sessions'][0]['n_turns']
3
"""

from __future__ import annotations

import statistics
from functools import lru_cache
from collections import Counter
from collections.abc import Callable
from typing import Any

from astern.lenses.use import merge_result
from astern.store import Store
from astern.turns import DFLT_AGENT_TYPE


def _title(store: Store, sid: str) -> str:
    try:
        s = store.sessions[sid]
    except KeyError:
        return sid[:8]
    return s.get("title") or s.get("project") or sid[:8]


def _kinds_of(findings: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [f for f in findings if f.get("kind") == kind]


def _friction_report(
    fbs: dict[str, Any], store: Store, top: int
) -> tuple[dict[str, Any], str]:
    kind_counts: Counter = Counter()
    tool_errors: Counter = Counter()
    retry_attempts: Counter = Counter()  # key -> attempts summed, for ranking
    retry_after_error: Counter = Counter()  # key -> n findings that followed an error
    retry_identical_input: Counter = Counter()  # key -> n findings that did not
    n_retry_after_error = 0
    n_retry_identical_input = 0
    rows = []
    for sid, findings in fbs.items():
        per_kind: Counter = Counter()
        for f in findings:
            kind = f.get("kind", "")
            kind_counts[kind] += 1
            per_kind[kind] += 1
            ev = f.get("evidence") or {}
            if kind == "tool_error":
                tool_errors[ev.get("tool", "")] += 1
            elif kind == "retry":
                key = f"{ev.get('tool', '')}: {ev.get('digest', '')}"
                retry_attempts[key] += ev.get("attempts", 1)
                if ev.get("after_error"):
                    retry_after_error[key] += 1
                    n_retry_after_error += 1
                else:
                    retry_identical_input[key] += 1
                    n_retry_identical_input += 1
        rows.append(
            {
                "session_id": sid,
                "title": _title(store, sid),
                "n_findings": len(findings),
                "kinds": dict(per_kind),
            }
        )
    rows.sort(key=lambda r: r["n_findings"], reverse=True)
    agg = {
        "kind_counts": dict(kind_counts),
        "top_error_tools": tool_errors.most_common(top),
        "top_retry_digests": [
            {
                "key": key,
                "attempts": n,
                "after_error": retry_after_error.get(key, 0),
                "identical_input": retry_identical_input.get(key, 0),
            }
            for key, n in retry_attempts.most_common(top)
        ],
        "retry_after_error_count": n_retry_after_error,
        "retry_identical_input_count": n_retry_identical_input,
        "sessions": rows[:top],
    }
    lines = [f"# Friction report ({len(fbs)} sessions)", "", "## Counts by kind"]
    lines += [f"- **{k}**: {v}" for k, v in kind_counts.most_common()]
    lines += ["", "## Top tools by error count"]
    lines += [f"- {tool}: {n}" for tool, n in tool_errors.most_common(top)] or ["- none"]
    lines += ["", "## Top retried digests"]
    lines += [
        f"- {key} — {n} attempts "
        f"({retry_after_error.get(key, 0)} after error, "
        f"{retry_identical_input.get(key, 0)} identical-input)"
        for key, n in retry_attempts.most_common(top)
    ] or ["- none"]
    lines += [
        (
            f"- retries after error: {n_retry_after_error} · "
            f"identical-input repeats: {n_retry_identical_input}"
        )
    ]
    lines += [
        "",
        "## Sessions ranked by friction",
        "",
        "| session | title | findings | top kind |",
        "|---|---|---|---|",
    ]
    for r in rows[:top]:
        top_kind = max(r["kinds"], key=r["kinds"].get) if r["kinds"] else ""
        lines.append(
            f"| `{r['session_id'][:8]}` | {r['title']} | {r['n_findings']} | {top_kind} |"
        )
    return agg, "\n".join(lines)


def _rewrites_report(
    fbs: dict[str, Any], store: Store, top: int
) -> tuple[dict[str, Any], str]:
    groups: dict[str, dict[str, Any]] = {}
    n_scripts = 0
    for sid, findings in fbs.items():
        for f in _kinds_of(findings, "inline_script"):
            n_scripts += 1
            ev = f.get("evidence") or {}
            fp = ev.get("fingerprint", "")
            g = groups.setdefault(
                fp,
                {
                    "first_line": ev.get("first_line", ""),
                    "language": ev.get("language", ""),
                    "sessions": set(),
                    "n": 0,
                },
            )
            g["sessions"].add(sid)
            g["n"] += 1
    dup = {fp: g for fp, g in groups.items() if len(g["sessions"]) >= 2}
    ranked = sorted(dup.items(), key=lambda kv: len(kv[1]["sessions"]), reverse=True)
    agg = {
        "n_scripts": n_scripts,
        "n_fingerprints": len(groups),
        "n_repeated_fingerprints": len(dup),
        "groups": [
            {
                "fingerprint": fp,
                "n_sessions": len(g["sessions"]),
                "n_occurrences": g["n"],
                "language": g["language"],
                "example_first_line": g["first_line"],
                "sessions": sorted(g["sessions"]),
            }
            for fp, g in ranked[:top]
        ],
    }
    lines = [
        (
            f"# Rewrites report ({len(fbs)} sessions, {n_scripts} scripts, "
            f"{len(dup)} rewritten ≥2x)"
        ),
        "",
        "| fingerprint | sessions | occurrences | language | example |",
        "|---|---|---|---|---|",
    ]
    for fp, g in ranked[:top]:
        lines.append(
            f"| `{fp}` | {len(g['sessions'])} | {g['n']} | {g['language']} | "
            f"`{g['first_line'][:60]}` |"
        )
    if not ranked:
        lines.append("| - | - | - | - | no fingerprint repeated across sessions yet |")
    return agg, "\n".join(lines)


def _timeline_report(
    fbs: dict[str, Any], store: Store, top: int
) -> tuple[dict[str, Any], str]:
    rows = []
    for sid, findings in fbs.items():
        for f in _kinds_of(findings, "session_timeline"):
            ev = f.get("evidence") or {}
            rows.append(
                {
                    "session_id": sid,
                    "date": ev.get("ended_at", ""),
                    "project": ev.get("project", ""),
                    "title": ev.get("title", ""),
                    "prs": ev.get("prs") or [],
                    "n_files": len(ev.get("files_touched") or []),
                }
            )
    rows.sort(key=lambda r: r["date"], reverse=True)
    agg = {"rows": rows[:top]}
    lines = [
        f"# Timeline ({len(rows)} sessions)",
        "",
        "| date | session | project | title | PRs | files |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows[:top]:
        prs = ", ".join(f"#{p.get('number')}" for p in r["prs"] if p.get("number")) or "-"
        lines.append(
            f"| {r['date']} | `{r['session_id'][:8]}` | {r['project']} | {r['title']} | "
            f"{prs} | {r['n_files']} |"
        )
    return agg, "\n".join(lines)


def _cost_report(
    fbs: dict[str, Any], store: Store, top: int
) -> tuple[dict[str, Any], str]:
    rows = []
    total_usd = 0.0
    total_tokens = 0
    for sid, findings in fbs.items():
        for f in _kinds_of(findings, "session_cost"):
            ev = f.get("evidence") or {}
            cs = ev.get("cost_state") or {}
            usd = cs.get("totalCostUSD")
            usage_by_model = ev.get("usage_by_model") or {}
            tokens = sum(
                v
                for u in usage_by_model.values()
                for k, v in u.items()
                if k != "api_calls"
            )
            rows.append(
                {
                    "session_id": sid,
                    "title": _title(store, sid),
                    "usd": usd,
                    "tokens": tokens,
                }
            )
            if isinstance(usd, (int, float)):
                total_usd += usd
            total_tokens += tokens
    rows.sort(key=lambda r: r["usd"] or 0, reverse=True)
    agg = {
        "total_usd": round(total_usd, 4),
        "total_tokens": total_tokens,
        "sessions": rows[:top],
    }
    lines = [
        f"# Cost report ({len(fbs)} sessions)",
        "",
        f"Total: ${total_usd:.4f}, {total_tokens:,} tokens",
        "",
        "| session | title | USD | tokens |",
        "|---|---|---|---|",
    ]
    for r in rows[:top]:
        usd = f"${r['usd']:.4f}" if isinstance(r["usd"], (int, float)) else "-"
        lines.append(
            f"| `{r['session_id'][:8]}` | {r['title']} | {usd} | {r['tokens']:,} |"
        )
    return agg, "\n".join(lines)


def _hygiene_report(
    fbs: dict[str, Any], store: Store, top: int
) -> tuple[dict[str, Any], str]:
    rows = []
    for sid, findings in fbs.items():
        for f in _kinds_of(findings, "hygiene"):
            rows.append(
                {
                    "session_id": sid,
                    "title": _title(store, sid),
                    **(f.get("evidence") or {}),
                }
            )

    def _median(key: str):
        vals = [r[key] for r in rows if isinstance(r.get(key), (int, float))]
        return statistics.median(vals) if vals else None

    medians = {
        k: _median(k)
        for k in (
            "read_edit_ratio",
            "write_share",
            "n_unread_edits",
            "tool_calls_per_turn",
        )
    }
    rows.sort(key=lambda r: r.get("n_unread_edits", 0), reverse=True)
    agg = {"medians": medians, "sessions": rows[:top]}
    med_line = (
        ", ".join(f"{k}={v:.2f}" for k, v in medians.items() if v is not None) or "n/a"
    )
    lines = [
        f"# Hygiene report ({len(fbs)} sessions)",
        "",
        f"Fleet medians: {med_line}",
        "",
        "| session | title | read:edit | write share | unread edits | calls/turn | version |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows[:top]:
        re_ratio = (
            f"{r['read_edit_ratio']:.2f}"
            if isinstance(r.get("read_edit_ratio"), (int, float))
            else "-"
        )
        ws = (
            f"{r['write_share']:.2f}"
            if isinstance(r.get("write_share"), (int, float))
            else "-"
        )
        cpt = r.get("tool_calls_per_turn", 0) or 0
        lines.append(
            f"| `{r['session_id'][:8]}` | {r['title']} | {re_ratio} | {ws} | "
            f"{r.get('n_unread_edits', 0)} | {cpt:.1f} | {r.get('version', '')} |"
        )
    return agg, "\n".join(lines)


def _tooling_report(
    fbs: dict[str, Any], store: Store, top: int
) -> tuple[dict[str, Any], str]:
    tools: Counter = Counter()
    mcp: Counter = Counter()
    skills: Counter = Counter()
    subagents: Counter = Counter()
    for findings in fbs.values():
        for f in _kinds_of(findings, "tooling"):
            ev = f.get("evidence") or {}
            tools.update(ev.get("tools") or {})
            mcp.update(ev.get("mcp_tools") or {})
            skills.update(ev.get("skills") or {})
            subagents.update(ev.get("subagents") or {})
    agg = {
        "top_tools": tools.most_common(top),
        "top_mcp_tools": mcp.most_common(top),
        "top_skills": skills.most_common(top),
        "top_subagents": subagents.most_common(top),
    }
    lines = [f"# Tooling report ({len(fbs)} sessions)"]
    for title, counter in (
        ("Top tools", tools),
        ("Top MCP tools", mcp),
        ("Top skills", skills),
        ("Top subagents", subagents),
    ):
        lines += ["", f"## {title}"]
        lines += [f"- {name}: {n}" for name, n in counter.most_common(top)] or ["- none"]
    return agg, "\n".join(lines)


#: The key of a subagent transcript in the store: its file stem.
SUBAGENT_KEY = "agent-{agent_id}"
#: Usage kinds that are read (input side) and written (output side) by a model call.
_IN_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
_OUT_KEYS = ("output_tokens",)


def _transcript_tokens(store: Store, agent_id: str) -> tuple[int, int] | None:
    """``(in, out)`` tokens a subagent spent, summed over its own transcript; ``None``
    when it was not synced or records no usage."""
    if not agent_id:
        return None
    for key in (SUBAGENT_KEY.format(agent_id=agent_id), agent_id):
        turns = store.turns.get(key)
        if turns is None:
            continue
        tin = tout = 0
        for t in turns:
            u = t.get("usage") or {}
            tin += sum(int(u.get(k) or 0) for k in _IN_KEYS)
            tout += sum(int(u.get(k) or 0) for k in _OUT_KEYS)
        return (tin, tout) if tin or tout else None
    return None


def _figures_key(r: dict[str, Any]) -> tuple:
    """What tells one notified run from another: the agent, the spawn and its figures."""
    return tuple(r.get(k) for k in ("agent_id", "tool_use_id", "status",
                                    "final_context_tokens", "tool_uses", "duration_ms"))  # fmt: skip


def _median(xs: list[float]) -> float | None:
    return statistics.median(xs) if xs else None


def _spawned(store: Store) -> dict[tuple[str, str], tuple[str, str, str]]:
    """``{(top-level session, tool-use id): (agent id, agent type, parent agent id)}``, from
    what each stored subagent's meta file says spawned it
    (:func:`astern.sources.spawned_by`); the parent is ``""`` where the file names none, as
    a direct subagent's does. It holds where
    the spawning transcript never names the agent; without the file, that is all there is.
    A call that several subagents claim is nobody's (a direct subagent goes before a
    workflow's), so the join never depends on the order of the store."""
    prefix = SUBAGENT_KEY.format(agent_id="")
    claims: dict[tuple[str, str], list[tuple[bool, str, str, str]]] = {}
    for sid in store.sessions:
        if not sid.startswith(prefix):  # a top-level session: not opened
            continue
        meta = store.sessions.get(sid) or {}
        by = meta.get("spawned_by")
        if not isinstance(by, dict):  # a damaged record says nothing
            continue
        if by.get("tool_use_id") and meta.get("parent_id"):
            key = (meta["parent_id"], by["tool_use_id"])
            claims.setdefault(key, []).append(
                (
                    meta.get("kind") == "subagent",
                    sid.removeprefix(prefix),
                    by.get("agent_type") or "",
                    by.get("parent_agent_id") or "",
                )
            )
    out = {}
    for key, found in claims.items():
        first = [c for c in found if c[0]] or found
        if len(first) == 1:
            out[key] = first[0][1:]
    return out


def _top_level(store: Store, sid: str) -> tuple[bool, str]:
    """Whether ``sid`` is a top-level session, and the top-level session it belongs to."""
    meta = store.sessions.get(sid) or {}
    parent = meta.get("parent_id")
    return (meta.get("kind", "session") == "session" and not parent), (parent or sid)


def _call_homes(
    uses: list[tuple[str, bool, str, dict[str, Any]]],
    spawned: dict[tuple[str, str], tuple[str, str, str]],
    store: Store,
) -> dict[tuple[str, str], str]:
    """``{(top-level session, tool-use id): session id}``: the one transcript of *uses* in
    which each call of *spawned* is joined to its agent, of those that hold the call and name
    no agent for it. That is the parent the meta file names; else the top-level session; else
    one with a note about the agent (a fork that repeats the call has none, so the run's
    figures would be lost there); else the first by id, never by the order of the store."""

    @lru_cache(maxsize=None)  # a record is read once, however many calls it holds
    def noted(sid: str) -> frozenset[str]:
        """The agents that notes of *sid* give figures for and name by their id alone."""
        results = (store.sessions.get(sid) or {}).get("agent_results") or []
        return frozenset(
            r["agent_id"]
            for r in results
            if r.get("source") == "notification"
            and r.get("agent_id")
            and not r.get("tool_use_id")
            and any(
                r.get(k) is not None
                for k in ("final_context_tokens", "tool_uses", "duration_ms")
            )
        )

    holders: dict[tuple[str, str], dict[str, bool]] = {}
    for sid, is_top, root, f in uses:
        for sp in (f.get("evidence") or {}).get("spawns") or []:
            key = (root, sp.get("tool_use_id"))
            if key in spawned and not sp.get("agent_id"):
                holders.setdefault(key, {})[sid] = is_top
    homes = {}
    for key, tops in holders.items():
        agent_id, _, parent = spawned[key]
        named = SUBAGENT_KEY.format(agent_id=parent)
        homes[key] = min(
            tops,
            key=lambda sid: (
                *(sid != named, not tops[sid], agent_id not in noted(sid)),
                sid,
            ),
        )
    return homes


def _use_report(
    fbs: dict[str, Any], store: Store, top: int
) -> tuple[dict[str, Any], str]:
    """Per skill (sessions, loads by tool and by command, listed but never loaded) and per
    sub-agent type (spawns, runs, final context, spent tokens and share of the session's
    whole family from the spawn's transcript, median duration)."""
    tool_loads: Counter = Counter()
    command_runs: Counter = Counter()
    sessions_of: dict[str, set[str]] = {}
    listed: set[str] = set()
    listing_sizes: list[int] = []
    tops: set[str] = set()
    types: dict[str, dict[str, Any]] = {}
    uses = [(sid, *_top_level(store, sid), f) for sid, findings in fbs.items()
            for f in _kinds_of(findings, "use")]  # fmt: skip
    # A spawn made inside a subagent is launched there, but its notification arrives in
    # the top-level transcript: join such runs by agent id across the family.
    notes: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for root in {root for _, _, root, _ in uses}:
        by_id = notes.setdefault(root, {})
        for r in (store.sessions.get(root) or {}).get("agent_results") or []:
            if r.get("source") == "notification" and r.get("agent_id"):
                by_id.setdefault(r["agent_id"], []).append(r)
    spawned = _spawned(store)
    # Per family, the agents already joined to a call. A fork's transcript may repeat the
    # calls of its parent's, so the top-level transcript goes first and an agent is counted
    # once, in the one transcript that _call_homes picks.
    taken: dict[str, set[str]] = {}
    for _, _, root, f in uses:
        for sp in (f.get("evidence") or {}).get("spawns") or []:
            if sp.get("agent_id"):
                taken.setdefault(root, set()).add(sp["agent_id"])
    homes = _call_homes(uses, spawned, store)
    uses.sort(key=lambda u: (not u[1], u[0]))  # never the order of the store
    spawns_of: dict[str, list[dict[str, Any]]] = {}
    own_of: dict[str, int] = {}
    for sid, is_top, root, f in uses:
        ev = f.get("evidence") or {}
        if is_top:  # a subagent's listing is not the session's
            tops.add(sid)
            own_of[root] = int(ev.get("own_tokens") or 0)
            listing = (store.sessions.get(sid) or {}).get("skill_listing") or {}
            listed.update(listing.get("names") or [])
            if ev.get("skills_listed") is not None:
                listing_sizes.append(int(ev["skills_listed"]))
        for name, n in (ev.get("skills") or {}).items():
            tool_loads[name] += int(n.get("tool") or 0)
            command_runs[name] += int(n.get("command") or 0)
            sessions_of.setdefault(name, set()).add(root)
        # the notes the spawning transcript already gave, so a run is never counted twice
        own_notes = [
            r
            for r in (store.sessions.get(sid) or {}).get("agent_results") or []
            if r.get("source") == "notification"
        ]
        here = {_figures_key(r) for r in own_notes}
        joined = taken.setdefault(root, set())
        for sp in ev.get("spawns") or []:
            sp = {**sp}
            call = sp.get("tool_use_id")
            meta_id, meta_type, _ = spawned.get((root, call), ("", "", ""))
            known = sp.get("agent_id")  # what the transcript says goes first
            if meta_id and (not known or known == meta_id):
                if meta_type and sp.get("type") == DFLT_AGENT_TYPE:
                    sp["type"] = meta_type  # a repeated call's too
                at_home = homes.get((root, call)) == sid
                if not known and meta_id not in joined and at_home:
                    sp["agent_id"] = meta_id
                    joined.add(meta_id)
                    # the notes that named only the agent: nothing joined them so far
                    for r in own_notes:
                        if r.get("agent_id") == meta_id and not r.get("tool_use_id"):
                            merge_result(sp, r)
            if sp.get("agent_id") and sid != root:
                # a run's note can reach only the top-level transcript (a nested spawn's,
                # or a continuation's): add those the subagent's own copy lacks
                for r in notes.get(root, {}).get(sp["agent_id"], []):
                    if _figures_key(r) not in here:
                        merge_result(sp, r)
            spawns_of.setdefault(root, []).append(sp)
    for root, spawns in spawns_of.items():
        spent = [_transcript_tokens(store, sp.get("agent_id") or "") for sp in spawns]
        # a share of the whole family's spend (the session and every subagent, nested
        # ones included), and only when every spawn's spend is known
        family = (
            own_of[root] + sum(sum(x) for x in spent)
            if root in own_of and all(spent)
            else 0
        )
        for sp, real in zip(spawns, spent):
            row = types.setdefault(
                sp.get("type") or "",
                {"spawns": 0, "finished": 0, "runs": 0, "final_context": [],
                 "with_transcript": 0, "tokens_in": 0, "tokens_out": 0,
                 "durations": [], "shares": []},
            )  # fmt: skip
            row["spawns"] += 1
            row["runs"] += int(sp.get("runs") or 0)
            if sp.get("final_context_tokens") is not None:
                row["finished"] += 1
                row["final_context"].append(int(sp["final_context_tokens"]))
            if real:
                row["with_transcript"] += 1
                row["tokens_in"] += real[0]
                row["tokens_out"] += real[1]
                if family:
                    row["shares"].append(sum(real) / family)
            if sp.get("duration_ms") is not None:
                row["durations"].append(sp["duration_ms"] / 1000)
    skill_names = listed | {n for n, k in tool_loads.items() if k}
    skills = []
    for name in sorted(sessions_of):
        if name not in skill_names:
            continue  # a slash command that is not a skill (/compact, /clear, ...)
        skills.append({
            "skill": name, "sessions": len(sessions_of[name]),
            "by_tool": tool_loads[name], "by_command": command_runs[name],
        })  # fmt: skip
    skills.sort(key=lambda r: (-(r["by_tool"] + r["by_command"]), r["skill"]))
    loaded = {r["skill"] for r in skills}
    agents = []
    for typ, row in types.items():
        agents.append({
            "type": typ, "spawns": row["spawns"], "finished": row["finished"],
            "runs": row["runs"],
            "median_final_context_tokens": _median(row["final_context"]),
            "with_transcript": row["with_transcript"],
            "tokens_in": row["tokens_in"], "tokens_out": row["tokens_out"],
            "median_duration_s": _median(row["durations"]),
            "median_share_of_session": _median(row["shares"]),
        })  # fmt: skip
    agents.sort(key=lambda r: (-r["spawns"], r["type"]))
    agg = {
        "n_sessions": len(tops),
        "skills": skills[:top],
        "listed_never_loaded": sorted(listed - loaded),
        "listing_size": {
            "n": len(listing_sizes),
            "median": _median(listing_sizes),
            "min": min(listing_sizes, default=None),
            "max": max(listing_sizes, default=None),
        },
        "agents": agents[:top],
    }
    lines = [f"# Skill and sub-agent use ({len(tops)} sessions)", "", "## Skills", ""]
    lines += ["| skill | sessions | loads by tool | by command |", "|---|---|---|---|"]
    lines += [
        f"| {r['skill']} | {r['sessions']} | {r['by_tool']} | {r['by_command']} |"
        for r in agg["skills"]
    ] or ["| none | | | |"]
    ls = agg["listing_size"]
    if ls["n"]:
        lines += [
            "",
            f"Skills listed at start: median {ls['median']}, {ls['min']}–{ls['max']} over {ls['n']} sessions.",
        ]
    never = agg["listed_never_loaded"]
    lines += ["", f"## Listed, never loaded ({len(never)})", ""]
    lines += [", ".join(f"`{n}`" for n in never) or "none"]
    lines += ["", "## Sub-agent types", ""]
    lines += [
        "| type | spawns | finished | median final context | spent in / out (transcripts) | median s | median share |",
        "|---|---|---|---|---|---|---|",
    ]

    def fmt(x: float | None, spec: str) -> str:
        return format(x, spec) if x is not None else "–"

    for r in agg["agents"]:
        io = (
            f"{r['tokens_in']:,} / {r['tokens_out']:,} ({r['with_transcript']})"
            if r["with_transcript"]
            else "–"
        )
        lines.append(
            f"| {r['type']} | {r['spawns']} | {r['finished']} "
            f"| {fmt(r['median_final_context_tokens'], ',.0f')} | {io} "
            f"| {fmt(r['median_duration_s'], '.0f')} | {fmt(r['median_share_of_session'], '.0%')} |"
        )
    if not agg["agents"]:
        lines.append("| none | | | | | | |")
    lines += [
        "",
        (
            "Final context is Claude Code's own figure for a run: the size of its last API "
            "call, not what it spent. Spent tokens and the share of the session come from the "
            "spawn's own transcript, read by `astern sync --kinds session,subagent`; a "
            "session's shares are shown only when every one of its spawns has one."
        ),
    ]
    return agg, "\n".join(lines)


def _registered_hooks(settings_paths: list[Any] | None = None) -> dict[str, str]:
    """``{label: event}`` of the hooks registered in Claude settings files (best effort).

    Reads the default home's ``settings.json`` (``$ASTERN_HOME`` or ``~/.claude``) unless
    ``settings_paths`` says otherwise; a missing or unreadable file contributes nothing.
    """
    import json
    import os
    from pathlib import Path

    from astern.lenses.hooks import hook_label

    if settings_paths is None:
        home = Path(os.environ.get("ASTERN_HOME") or Path.home() / ".claude")
        settings_paths = [home / "settings.json"]
    out: dict[str, str] = {}
    for path in settings_paths:
        try:
            cfg = json.loads(Path(path).read_text())
        except (OSError, ValueError):
            continue
        for event, groups in (cfg.get("hooks") or {}).items():
            for g in groups if isinstance(groups, list) else []:
                for h in (g.get("hooks") or []) if isinstance(g, dict) else []:
                    if isinstance(h, dict) and h.get("command"):
                        out.setdefault(hook_label(h["command"]), event)
    return out


def _hooks_report(
    fbs: dict[str, Any],
    store: Store,
    top: int,
    *,
    registered: dict[str, str] | None = None,
) -> tuple[dict[str, Any], str]:
    rows: dict[str, dict[str, Any]] = {}
    for sid, findings in fbs.items():
        for f in _kinds_of(findings, "hooks"):
            for label, h in ((f.get("evidence") or {}).get("hooks") or {}).items():
                r = rows.setdefault(
                    label,
                    {
                        "hook": label,
                        "event": h.get("event", ""),
                        "fired": 0,
                        "blocked": 0,
                        "context": 0,
                        "sessions": set(),
                        "acted": 0,
                        "not_acted": 0,
                        "first": h.get("first", ""),
                        "last": h.get("last", ""),
                    },
                )
                for k in ("fired", "blocked", "context"):
                    r[k] += int(h.get(k) or 0)
                r["sessions"].add(sid)
                r["first"] = min(
                    filter(None, [r["first"], h.get("first", "")]), default=""
                )
                r["last"] = max(r["last"], h.get("last", ""))
        for f in _kinds_of(findings, "hook_block"):
            r = rows.get(f.get("label") or "")
            if r is not None and (f.get("evidence") or {}).get("acted") is not None:
                r["acted" if f["evidence"]["acted"] else "not_acted"] += 1
    reg = _registered_hooks() if registered is None else registered
    table = sorted(rows.values(), key=lambda r: (-r["fired"], r["hook"]))
    for r in table:
        r["sessions"] = len(r["sessions"])
    never = sorted(label for label in reg if label not in rows)
    agg = {
        "hooks": table[:top],
        "registered_never_seen": [{"hook": h, "event": reg[h]} for h in never],
    }
    lines = [
        f"# Hooks report ({len(fbs)} sessions)",
        "",
        (
            "Counts are what the transcripts show: a hook that runs silently leaves no record "
            "(except `Stop`), so non-`Stop` counts are lower bounds. *Acted* is a hint: a command in the "
            "block's message reappeared in the tool calls that followed."
        ),
        "",
        "| hook | event | seen | blocked | acted / not | context | sessions | last |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in table[:top]:
        lines.append(
            f"| `{r['hook']}` | {r['event']} | {r['fired']} | {r['blocked']} | "
            f"{r['acted']} / {r['not_acted']} | {r['context']} | {r['sessions']} | {r['last'][:10]} |"
        )
    if not table:
        lines.append("| none | | | | | | | |")
    lines += ["", "## Registered but never seen"]
    lines += [f"- `{h}` ({reg[h]})" for h in never] or ["- none"]
    return agg, "\n".join(lines)


def _reach_report(
    fbs: dict[str, Any], store: Store, top: int
) -> tuple[dict[str, Any], str]:
    """Distinct sessions per package, by signal. A subagent's signals count for its parent session."""
    from astern.lenses.reach import SIGNALS

    rows: dict[str, dict[str, Any]] = {}
    for sid, findings in fbs.items():
        try:
            who = store.sessions[sid].get("parent_id") or sid
        except KeyError:
            who = sid
        for f in _kinds_of(findings, "reach"):
            ev = f.get("evidence") or {}
            r = rows.setdefault(
                f.get("label") or "?",
                {
                    "package": ev.get("package") or f.get("label"),
                    "root": f.get("label"),
                    "sessions": set(),
                    "tool_sessions": set(),
                    "by_signal": {s: set() for s in SIGNALS},
                    "last": "",
                },
            )
            r["sessions"].add(who)
            for sig in ev.get("signals") or {}:
                r["by_signal"].setdefault(sig, set()).add(who)
            if ev.get("used_as_tool"):
                r["tool_sessions"].add(who)
            r["last"] = max(r["last"], ev.get("started_at") or "")
    table = []
    for r in rows.values():
        table.append(
            {
                "package": r["package"],
                "root": r["root"],
                "sessions": len(r["sessions"]),
                "used_as_tool": len(r["tool_sessions"]),
                "by_signal": {s: len(v) for s, v in r["by_signal"].items() if v},
                "last": r["last"],
            }
        )
    table.sort(key=lambda r: (-r["used_as_tool"], -r["sessions"], r["root"]))
    cols = ("home", "edit", "read", "run", "skill", "skill_reads", "agent", "mcp")
    lines = [
        f"# Reach report ({len(fbs)} sessions)",
        "",
        (
            "Distinct sessions per package, by signal. *As tool* = run, skill, agent or MCP "
            "from a session working on another package. Sweeps (transcripts reading many "
            "packages) are left out of `read`."
        ),
        "",
        "| package | sessions | as tool | " + " | ".join(cols) + " | last |",
        "|---|---|---|" + "---|" * len(cols) + "---|",
    ]
    for r in table[:top]:
        lines.append(
            f"| `{r['root']}` | {r['sessions']} | {r['used_as_tool']} | "
            + " | ".join(str(r["by_signal"].get(c, 0)) for c in cols)
            + f" | {r['last'][:10]} |"
        )
    if not table:
        lines.append("| none |" + " |" * (len(cols) + 3))
    return {"packages": table[:top]}, "\n".join(lines)


def _stats_report(
    fbs: dict[str, Any], store: Store, top: int
) -> tuple[dict[str, Any], str]:
    rows = []
    for sid, findings in fbs.items():
        for f in _kinds_of(findings, "session_stats"):
            ev = f.get("evidence") or {}
            rows.append(
                {
                    "session_id": sid,
                    "title": _title(store, sid),
                    "n_turns": ev.get("n_turns", 0),
                    "n_tool_calls": ev.get("n_tool_calls", 0),
                    "n_errors": ev.get("n_errors", 0),
                    "duration_ms": ev.get("duration_ms", 0),
                }
            )
    rows.sort(key=lambda r: r["n_turns"], reverse=True)
    agg = {"sessions": rows[:top]}
    lines = [
        f"# Stats report ({len(fbs)} sessions)",
        "",
        "| session | title | turns | tool calls | errors | duration (s) |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows[:top]:
        lines.append(
            f"| `{r['session_id'][:8]}` | {r['title']} | {r['n_turns']} | {r['n_tool_calls']} | "
            f"{r['n_errors']} | {r['duration_ms'] / 1000:.0f} |"
        )
    return agg, "\n".join(lines)


def _generic_report(
    fbs: dict[str, Any], store: Store, top: int
) -> tuple[dict[str, Any], str]:
    kind_counts: Counter = Counter()
    for findings in fbs.values():
        for f in findings:
            kind_counts[f.get("kind", "")] += 1
    agg = {"kind_counts": dict(kind_counts), "n_sessions": len(fbs)}
    lines = [f"# {len(fbs)} sessions", ""]
    lines += [f"- **{k}**: {v}" for k, v in kind_counts.most_common()] or [
        "- no findings"
    ]
    return agg, "\n".join(lines)


#: One reporter per lens; a lens without an entry gets :func:`_generic_report`.
_REPORTERS: dict[
    str, Callable[[dict[str, Any], Store, int], tuple[dict[str, Any], str]]
] = {
    "friction": _friction_report,
    "rewrites": _rewrites_report,
    "timeline": _timeline_report,
    "cost": _cost_report,
    "hygiene": _hygiene_report,
    "tooling": _tooling_report,
    "stats": _stats_report,
    "hooks": _hooks_report,
    "reach": _reach_report,
    "use": _use_report,
}


def _build(
    lens_name: str, findings_by_session: dict[str, Any], *, store: Store, top: int
) -> tuple[dict[str, Any], str]:
    reporter = _REPORTERS.get(lens_name, _generic_report)
    return reporter(findings_by_session, store, top)


def aggregate(
    lens_name: str, findings_by_session: dict[str, Any], *, store: Store, top: int = 20
) -> dict[str, Any]:
    """The JSON-able cross-session aggregate for one lens."""
    agg, _ = _build(lens_name, findings_by_session, store=store, top=top)
    return agg


def render(
    lens_name: str, findings_by_session: dict[str, Any], *, store: Store, top: int = 20
) -> str:
    """The markdown report for one lens, built from :func:`aggregate`'s data."""
    _, text = _build(lens_name, findings_by_session, store=store, top=top)
    return text
