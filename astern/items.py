"""What one item of work (an issue, a pull request) cost in agent work.

Two grains already exist: the time ledger (hours per project folder) and the ``stats``
lens (size of one session). This is the grain between them: **one record per item**, so
a plan that sizes an item can cite a measurement instead of "a guess", and a
distribution per *kind* of item ("a small PR in a Python package") can say n, median
and spread.

Deterministic, no model call. Three steps, each usable alone:

- :func:`join_item` finds the stored sessions that worked an item and says **which rule
  matched**, strongest first: ``trailer`` (the merged commit's ``Claude-Session:`` id,
  through the bridge id), ``branch`` (the item's branch is the session's ``git_branch``),
  ``issue`` (the item's issue number is a token of the session's ``git_branch``). The
  first rule that finds anything wins; weaker rules never widen a stronger match. With
  the item's ``repo``, ``branch`` and ``issue`` look only at sessions that ran in it.
- :func:`item_record` sums the matched sessions *and their subagents*: agent active
  seconds (consecutive turn starts, each gap capped at ``idle``, the time ledger's rule
  at turn grain), tokens by model, the owner's prompts and minutes (a prompt counts
  ``min(window, minutes since the previous one)``, dispatch briefs excluded), and the
  interval from the first turn to ``merged_at`` so waits show apart from work.
- :func:`distribution` groups records by a key and reports n, median and percentiles,
  **refusing to print a percentile below a minimum n**.

An *item* is a plain dict the caller supplies (from ``gh``, a fixture, anything):
``{"id", "repo", "branch", "text", "merged_at", "trailer_sessions", "kind": {...}}``.
Give ``repo`` (``owner/name``, its address or its folder) when the store holds more than one
repository: issue 12 and its branch exist in many. A session is in it when a folder of its
path has the repository's name (:func:`_sessions_of` says what that cannot tell apart). Nothing here talks to GitHub: the merge time and the trailer live
there, not in transcripts.

>>> join_rule_names()
('trailer', 'branch', 'issue')
>>> sorted(_issue_numbers("fix/issue-12-and-34"))
['12', '34']
>>> _percentile([1, 2, 3, 4], 50)
2.5
"""

from __future__ import annotations

import itertools
import os
import re
import statistics
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any

from astern import provenance as _prov
from astern.store import Store
from astern.timeledger import DISPATCH_MARKERS, IDLE_SECONDS

#: Below this many records a distribution prints counts only, never percentiles.
MIN_N = 5
PERCENTILES = (25, 50, 75, 90)
#: Token fields summed per model; ``api_calls`` is kept as a count of calls.
TOKEN_KEYS = (
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)
DFLT_OWNER_WINDOW_MIN = 5

_NUMBER_RE = re.compile(r"\d+")
#: The start of a local path.
_PATH_RE = re.compile(r"[/~]|\.\.?[/\\]|[a-z]:[/\\]")
#: The start of a repository's address, up to its path: of a URL, or of what ``git clone``
#: takes (``git@host:``). A number after the host is a port when an owner and a name follow.
_ADDRESS_RE = re.compile(
    r"(?:[\w+]+://(?:[^/@\s]*@)?(?P<url>[^/:]+)(?::\d+)?"
    r"|(?:[^/@\s]+@(?P<clone>[^/:]+)|(?P<bare>(?:[\w-]+\.)?github\.com))"
    r"(?::\d+(?=/[^/]+/[^/])|:|(?=/|$)))"
)
_GITHUB_HOST_RE = re.compile(r"(?:.*\.)?github\.com(?:-.*)?")  # github.com-work: an alias
#: What follows a repository's name in the address of a page of it, elsewhere than on GitHub.
_PAGES = {"-", "issues", "pull", "pulls", "tree", "blob", "commit", "src"}


def turn_model(turn: Mapping[str, Any]) -> str:
    """The model a turn's tokens are filed under: its first model, else ``unknown``.

    >>> turn_model({'models': ['m1', 'm2']}), turn_model({})
    ('m1', 'unknown')
    """
    return (turn.get("models") or ["unknown"])[0] or "unknown"


def _iso(ts: str) -> datetime | None:
    try:
        return datetime.fromisoformat((ts or "").replace("Z", "+00:00"))
    except ValueError:
        return None


def _issue_numbers(text: str) -> set[str]:
    return set(_NUMBER_RE.findall(text or ""))


def _branch_tokens(branch: str) -> set[str]:
    return set(re.split(r"[^A-Za-z0-9]+", branch or "")) - {""}


# --- the join -------------------------------------------------------------------


def _by_trailer(store: Store, item: Mapping[str, Any]) -> list[str]:
    ids = list(item.get("trailer_sessions") or ())
    for message in item.get("commit_messages") or ():
        found = _prov.session_id_from_trailer(message)
        if found:
            ids.append(found)
    out: list[str] = []
    for bridge in dict.fromkeys(ids):
        out += _prov.sessions_for_bridge(store, bridge)
    return out


def _repo_name(repo: Any) -> str:
    """The name, in lower case, in ``owner/name``, a bare ``name``, the address of a
    repository or of a page in it (on GitHub or elsewhere), or the path of a local folder;
    ``''`` for none. What holds no name raises: it would join nothing without a word.

    >>> [_repo_name(r) for r in ("Acme/Shop.GIT", "https://github.com/acme/shop/issues/12",
    ...     "git@github.com:acme/shop.git", "/home/x/shop", None)]
    ['shop', 'shop', 'shop', 'shop', '']
    """
    if repo is None or repo == "":
        return ""
    if not isinstance(repo, (str, os.PathLike)):
        raise ValueError(f"{_REPO_FORMS}, not a {type(repo).__name__}")  # noqa: TRY004 - one error for all
    text = os.fspath(repo).strip().lower()
    if isinstance(repo, os.PathLike) or _PATH_RE.match(text):  # any folder name will do
        name = re.split(r"[/\\]", text.rstrip("/\\"))[-1]
    else:
        name = _name_in_address(text)
        name = name if re.fullmatch(r"[\w.-]+", name) else ""
    if not name:
        # an address may hold a password or a token
        shown = re.sub(r"(?<=://)[^/@\s]*@", "", str(repo)).partition("?")[0]
        raise ValueError(f"{_REPO_FORMS}, not {shown!r}")
    return name.removesuffix(".git") or name


_REPO_FORMS = "an item's repo is 'owner/name', its address or its folder"


def _name_in_address(text: str) -> str:
    """The part of a repository's address, or of ``owner/name``, that should be its name."""
    host = ""
    if address := _ADDRESS_RE.match(text):
        host = address["url"] or address["clone"] or address["bare"]
        text = re.split(r"[?#]", text[address.end() :])[0]
    parts = [p for p in text.split("/") if p]
    if _GITHUB_HOST_RE.fullmatch(host):
        parts = parts[1:] if parts[:1] == ["repos"] else parts  # the API's addresses
        return parts[1] if len(parts) > 1 and parts[0] not in ("orgs", "users") else ""
    end = next((n for n, p in enumerate(parts) if n > 1 and p in _PAGES), len(parts))
    return parts[end - 1] if parts else ""


def _sessions_of(store: Store, item: Mapping[str, Any]) -> list[str]:
    """The top-level sessions that ran in the item's ``repo`` (all of them without one): a
    folder of their ``cwd`` has the repository's name, as a checkout or a worktree under it
    has. The name is all there is to go by, so two things are not told apart:

    - A clone under another name, and a worktree beside its clone (``../shop-issue-12``), are
      not found: the item is reported unjoined, or with only the sessions that ran in
      ``shop``.
    - *Any* folder of the path counts: for ``acme/proj``, everything below a parent folder
      called ``proj``, whatever repository it is in."""
    try:
        name = _repo_name(item.get("repo"))
    except ValueError as error:
        raise ValueError(f"item {item.get('id')!r}: {error}") from None

    def inside(session: Mapping[str, Any]) -> bool:
        return name in re.split(r"[\\/]", (session.get("cwd") or "").lower())

    return [
        sid
        for sid in store.sessions
        if not (s := store.sessions[sid]).get("parent_id") and (not name or inside(s))
    ]


def _by_branch(store: Store, item: Mapping[str, Any]) -> list[str]:
    want = (item.get("branch") or "").strip()
    if not want:
        return []
    return [
        sid
        for sid in _sessions_of(store, item)
        if store.sessions[sid].get("git_branch") == want
    ]


def _by_issue(store: Store, item: Mapping[str, Any]) -> list[str]:
    numbers = _issue_numbers(f"{item.get('branch') or ''} {item.get('text') or ''}")
    if not numbers:
        return []
    return [
        sid
        for sid in _sessions_of(store, item)
        if numbers & _branch_tokens(store.sessions[sid].get("git_branch") or "")
    ]


#: Strongest first. The seam: pass your own ``rules=`` of ``(name, fn(store, item))``.
JOIN_RULES: tuple[tuple[str, Callable[[Store, Mapping[str, Any]], list[str]]], ...] = (
    ("trailer", _by_trailer),
    ("branch", _by_branch),
    ("issue", _by_issue),
)


def join_rule_names() -> tuple[str, ...]:
    return tuple(name for name, _ in JOIN_RULES)


def join_item(
    store: Store,
    item: Mapping[str, Any],
    *,
    rules: Sequence[tuple[str, Callable[..., Any]]] = JOIN_RULES,
) -> tuple[str | None, list[str]]:
    """``(rule, session_ids)`` of the first rule that matches; subagents included.

    ``(None, [])`` when no rule matches: the item is reported as unjoined, never guessed.
    """
    for name, fn in rules:
        found = list(dict.fromkeys(fn(store, item)))
        if found:
            return name, _prov.with_subagents(store, found)
    return None, []


# --- one record -----------------------------------------------------------------


def _active_seconds(stamps: Sequence[datetime], *, idle: float) -> float:
    ordered = sorted(stamps)
    return sum(
        min(max((b - a).total_seconds(), 0.0), idle)
        for a, b in itertools.pairwise(ordered)
    )


def _owner_minutes(stamps: Sequence[datetime], *, window: float) -> float:
    ordered = sorted(stamps)
    total, prev = 0.0, None
    for t in ordered:
        total += window if prev is None else min(window, (t - prev).total_seconds() / 60)
        prev = t
    return total


def item_record(
    store: Store,
    item: Mapping[str, Any],
    *,
    idle: float = IDLE_SECONDS,
    owner_window: float = DFLT_OWNER_WINDOW_MIN,
    dispatch_markers: Sequence[str] = DISPATCH_MARKERS,
    rules: Sequence[tuple[str, Callable[..., Any]]] = JOIN_RULES,
) -> dict[str, Any]:
    """The measured cost of one item: see the module docstring for each field's rule."""
    rule, session_ids = join_item(store, item, rules=rules)
    tokens: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    firsts: list[datetime] = []
    owner_stamps: list[datetime] = []
    seconds = 0.0
    for sid in session_ids:
        is_sub = bool(store.sessions[sid].get("parent_id"))
        stamps: list[datetime] = []
        for turn in store.turns.get(sid, ()):
            when = _iso(turn.get("timestamp") or "")
            if when is None:
                continue
            stamps.append(when)
            usage = turn.get("usage") or {}
            model = turn_model(turn)
            for k in TOKEN_KEYS:
                tokens[model][k] += int(usage.get(k) or 0)
            tokens[model]["api_calls"] += int(usage.get("api_calls") or 0)
            prompt = turn.get("user_prompt") or ""
            if (
                not is_sub
                and prompt.strip()
                and not any(m in prompt for m in dispatch_markers)
            ):
                owner_stamps.append(when)
        # gaps count within one session: two sessions' time apart is not work
        seconds += _active_seconds(stamps, idle=idle)
        firsts += stamps[:1] and [min(stamps)]
    merged = _iso(item.get("merged_at") or "")
    first = min(firsts) if firsts else None
    return {
        "id": item.get("id"),
        "kind": dict(item.get("kind") or {}),
        "join_rule": rule,
        "sessions": session_ids,
        "agent_seconds": round(seconds),
        "tokens_by_model": {m: dict(v) for m, v in sorted(tokens.items())},
        "owner_prompts": len(owner_stamps),
        "owner_minutes": round(_owner_minutes(owner_stamps, window=owner_window), 1),
        "elapsed_seconds": (
            int((merged - first).total_seconds()) if merged and first else None
        ),
    }


def item_records(
    store: Store, items: Iterable[Mapping[str, Any]], **kw: Any
) -> list[dict[str, Any]]:
    """:func:`item_record` for each item, in order."""
    return [item_record(store, it, **kw) for it in items]


# --- distributions --------------------------------------------------------------


def _percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile (``q`` in 0..100) of a non-empty sample."""
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    pos = (len(ordered) - 1) * q / 100
    lo = int(pos)
    hi = min(lo + 1, len(ordered) - 1)
    return float(ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo))


def _total_tokens(record: Mapping[str, Any]) -> int:
    return sum(
        v for per in (record.get("tokens_by_model") or {}).values()
        for k, v in per.items() if k in TOKEN_KEYS
    )  # fmt: skip


METRICS: dict[str, Callable[[Mapping[str, Any]], float | None]] = {
    "agent_seconds": lambda r: r.get("agent_seconds"),
    "owner_minutes": lambda r: r.get("owner_minutes"),
    "elapsed_seconds": lambda r: r.get("elapsed_seconds"),
    "tokens": _total_tokens,
}


def distribution(
    records: Iterable[Mapping[str, Any]],
    *,
    by: str | None = None,
    metric: str = "agent_seconds",
    min_n: int = MIN_N,
    percentiles: Sequence[float] = PERCENTILES,
) -> dict[str, Any]:
    """n, median and percentiles of ``metric`` per value of ``kind[by]`` (all if ``by`` is None).

    Unjoined records (no sessions) are counted separately and never enter a sample: a zero
    for "we could not find the work" would drag every median down. A group with fewer than
    ``min_n`` joined records reports ``n`` and ``"refused": "n < min_n"`` and **no
    percentile**, because a percentile of three numbers is a story, not a measurement.

    >>> rs = [{"id": i, "kind": {"size": "s"}, "sessions": ["x"], "agent_seconds": 10 * i} for i in (1, 2, 3)]
    >>> distribution(rs, by="size", min_n=5)["groups"]["s"]
    {'n': 3, 'refused': 'n < 5'}
    >>> distribution(rs, by="size", min_n=3)["groups"]["s"]["median"]
    20.0
    """
    get = METRICS[metric]
    groups: dict[str, list[float]] = defaultdict(list)
    unjoined = 0
    for r in records:
        if not r.get("sessions"):
            unjoined += 1
            continue
        value = get(r)
        if value is None:
            continue
        key = str((r.get("kind") or {}).get(by, "unknown")) if by else "all"
        groups[key].append(float(value))
    out: dict[str, dict[str, Any]] = {}
    for key, values in sorted(groups.items()):
        if len(values) < min_n:
            out[key] = {"n": len(values), "refused": f"n < {min_n}"}
            continue
        out[key] = {
            "n": len(values),
            "median": float(statistics.median(values)),
            **{f"p{int(q)}": _percentile(values, q) for q in percentiles},
        }
    return {
        "metric": metric,
        "by": by,
        "min_n": min_n,
        "unjoined": unjoined,
        "groups": out,
    }
