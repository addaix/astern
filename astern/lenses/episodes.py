"""``episodes``: a session cut into runs of consecutive turns on one topic. Zero tokens.

One finding per episode, kind ``episode``. It is the unit :mod:`astern.recall` indexes
as its ``episodes`` grain: coarser than a turn (the thinking around X usually spans
several prompts), finer than a session (a long session wanders across topics). Only a
top-level session (``kind == "session"``, or no kind) is cut; a subagent's transcript
is one delegated task.

A new episode starts before a turn when one of these says the topic changed:

- ``compact``: the previous turn held a *manual* ``compact_boundary`` (``/compact``,
  the person resetting the context). An automatic one only means the context was
  full, which says nothing about the topic, so it never splits;
- ``away``: the previous turn held an ``away_summary`` (the person left and came back);
- ``gap``: more than ``gap_hours`` passed between the end of the previous turn (the
  latest of its start plus its ``turn_duration`` and its last work record: an
  assistant line, a tool result, a ``turn_duration`` or ``stop_hook_summary``; what a
  resume or an away recap writes is not work) and this one. Also *inside* a turn: a
  message injected into it (another session's message, a task notification: the turn's
  ``injected`` records) more than ``gap_hours`` after the work before it, when work
  followed, starts a new episode there. That turn then ends one episode (``ended_at`` is
  the work before the message, and it has no closing answer of its own) and starts the
  next (``start_uuid`` is the message's, its first prompt the message). Turn-level
  facts (files, tools) count in both;
- ``files``: the turn reads or edits project files, the episode's last ``file_window``
  turns did too, and the two sets share none. Files under a ``.claude`` folder (skills,
  plans, memory, read because instructions say so) are not about the topic and are
  ignored.

Turns that touch no file never split on files: a question between two edits stays
in its episode. A caller of :func:`segment` can add one more signal with ``split_on``
(``topic``): :func:`vector_jump` makes one from vectors computed elsewhere, which also
sees a change of subject in turns that touch no file. The ``episodes`` lens does not use
it unless its caller hands one over (``ctx["split_on"]``): an ``H`` lens may not call
an embedder itself.

An episode's ``recap`` is the human-readable summary written at its end: an
``away_summary`` if the person left, else the compaction summary that continued it
(capped). A compaction summary is a *turn* of its own in the transcript (a user record
flagged ``isCompactSummary``); its text is never counted as a prompt, and an episode
made of nothing but one is dropped.

>>> turns = [
...     {"index": 0, "uuid": "u0", "timestamp": "2026-12-01T10:00:00Z",
...      "user_prompt": "fix the parser", "tools": [{"name": "Edit", "digest": "/p/parse.py"}]},
...     {"index": 1, "uuid": "u1", "timestamp": "2026-12-01T10:05:00Z",
...      "user_prompt": "and its test", "tools": [{"name": "Edit", "digest": "/p/parse.py"},
...                                             {"name": "Write", "digest": "/p/test_parse.py"}]},
...     {"index": 2, "uuid": "u2", "timestamp": "2026-12-01T10:10:00Z",
...      "user_prompt": "now the README", "tools": [{"name": "Edit", "digest": "/p/README.md"}]},
... ]
>>> [(e["start_index"], e["end_index"], e["starts_on"]) for e in segment(turns)]
[(0, 1, 'start'), (2, 2, 'files')]
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Mapping, Sequence
from datetime import datetime, timedelta
from math import sqrt
from typing import Any

from astern.lenses import finding, lens
from astern.turns import WORK_SYSTEM_SUBTYPES

#: Tool calls whose digest is a file path, and so say what a turn is about.
FILE_TOOLS = ("Read", "Edit", "Write", "MultiEdit", "NotebookEdit")
#: A path containing one of these is agent configuration, not the topic...
IGNORED_PATH_PARTS = ("/.claude/",)
#: ...unless it is in a worktree Claude Code keeps there, which holds the project (#57).
KEPT_PATH_PARTS = ("/.claude/worktrees/",)
#: Hours of idle time between two turns after which the second starts a new episode.
DFLT_GAP_HOURS = 4.0
#: How many of the episode's latest turns the file-overlap test compares against.
DFLT_FILE_WINDOW = 3
#: How a compaction summary's prompt opens, for stores synced before turns carried
#: ``is_compact_summary``.
COMPACT_SUMMARY_PREFIX = "This session is being continued from a previous conversation"
#: Caps on what an episode finding keeps (the turns hold the rest).
MAX_FILES = 20
MAX_PROMPTS = 12
PROMPT_CHARS = 300
SUMMARY_CHARS = 1500
RECAP_CHARS = 1500


def turn_files(turn: dict[str, Any]) -> set[str]:
    """The project files a turn read or edited (the digests of its file tool calls).

    >>> sorted(turn_files({"tools": [{"name": "Read", "digest": "/a.py"},
    ...                              {"name": "Read", "digest": "/h/.claude/skills/x/SKILL.md"},
    ...                              {"name": "Read", "digest": "/r/.claude/worktrees/w/b.py"},
    ...                              {"name": "Bash", "digest": "ls"}]}))
    ['/a.py', '/r/.claude/worktrees/w/b.py']
    """
    out = set()
    for t in turn.get("tools") or []:
        path = str(t.get("digest") or "").strip()
        ignored = any(part in _in_project(path) for part in IGNORED_PATH_PARTS)
        if t.get("name") in FILE_TOOLS and path and not ignored:
            out.add(path)
    return out


def _in_project(path: str) -> str:
    """*path* from its worktree's root when it is in a kept worktree, else *path* (#66).

    >>> _in_project("/r/.claude/worktrees/w/.claude/skills/x"), _in_project("/r/a.py")
    ('/.claude/skills/x', '/r/a.py')
    """
    for part in KEPT_PATH_PARTS:
        if part in path:
            rest = path.split(part, 1)[1]
            return "/" + rest.split("/", 1)[1] if "/" in rest else ""
    return path


def is_compact_summary(turn: dict[str, Any]) -> bool:
    """Whether a turn is the summary Claude Code writes after compacting the context.

    >>> is_compact_summary({"is_compact_summary": True})
    True
    >>> is_compact_summary({"user_prompt": COMPACT_SUMMARY_PREFIX + " ran out of context."})
    True
    >>> is_compact_summary({"user_prompt": "continue"})
    False
    """
    if turn.get("is_compact_summary"):
        return True
    return (turn.get("user_prompt") or "").lstrip().startswith(COMPACT_SUMMARY_PREFIX)


def _closing(turn: dict[str, Any]) -> tuple[str, str]:
    """Why the episode closes after ``turn`` (``""`` if it does not) and an away recap."""
    reason, recap = "", ""
    for rec in turn.get("system") or []:
        if not isinstance(rec, dict):
            continue
        subtype = rec.get("subtype", "")
        if subtype == "away_summary":
            reason, recap = "away", str(rec.get("content") or "").strip()
        elif subtype == "compact_boundary" and not reason:
            trigger = (rec.get("compactMetadata") or {}).get("trigger")
            if trigger == "manual":
                reason = "compact"
    return reason, recap


def _when(ts: str) -> datetime | None:
    try:
        when = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo is not None else None  # naive times are not compared


def _ended(turn: dict[str, Any]) -> datetime | None:
    """When a turn finished: the latest of its start plus its ``turn_duration``, its
    ``ended_at`` (its last work record) and the times of its kept ``turn_duration`` and
    ``stop_hook_summary`` records (which a turn stored before ``ended_at`` existed still
    has). Other system lines (an ``away_summary``, an idle compaction) can be written
    when the person comes back, so they never end a turn.

    >>> _ended({"timestamp": "2026-12-01T10:00:00Z",
    ...         "system": [{"subtype": "turn_duration", "durationMs": 5400000}]}).hour
    11
    >>> _ended({"timestamp": "2026-12-01T10:00:00Z", "ended_at": "2026-12-01T12:00:00Z"}).hour
    12
    >>> _ended({"timestamp": ""}) is None
    True
    """
    start = _when(turn.get("timestamp") or "")
    if start is None:
        return None
    ms, ends = 0, [_when(turn.get("ended_at") or "")]
    for rec in turn.get("system") or []:
        if not isinstance(rec, dict) or rec.get("subtype") not in WORK_SYSTEM_SUBTYPES:
            continue
        ends.append(_when(rec.get("timestamp") or ""))
        if rec.get("subtype") == "turn_duration":
            try:
                ms += int(rec.get("durationMs") or 0)
            except (TypeError, ValueError):
                continue
    return max([start + timedelta(milliseconds=ms), *(e for e in ends if e is not None)])


def _last_stamp(turn: dict[str, Any]) -> datetime | None:
    """The latest time a turn's own records carry (its start, its last work, its kept
    ``turn_duration`` / ``stop_hook_summary`` lines), never one computed from a duration.

    >>> _last_stamp({"timestamp": "2026-12-01T09:00:00Z",
    ...              "system": [{"subtype": "turn_duration", "durationMs": 36000000}]}).hour
    9
    """
    stamps = [_when(turn.get("timestamp") or ""), _when(turn.get("ended_at") or "")]
    stamps += [
        _when(rec.get("timestamp") or "")
        for rec in turn.get("system") or []
        if isinstance(rec, dict) and rec.get("subtype") in WORK_SYSTEM_SUBTYPES
    ]
    return max((s for s in stamps if s is not None), default=None)


def _idle_hours(prev: dict[str, Any], turn: dict[str, Any]) -> float | None:
    """Hours between the end of ``prev`` and the start of ``turn`` (``None``: unknown).

    >>> _idle_hours({"timestamp": "2026-12-01T10:00:00Z"}, {"timestamp": "2026-12-01T16:30:00Z"})
    6.5
    """
    end, start = _ended(prev), _when(turn.get("timestamp") or "")
    if end is None or start is None:
        return None
    return (start - end).total_seconds() / 3600


def turn_key(turn: dict[str, Any]) -> Hashable:
    """A turn's identity within its session, as :mod:`astern.recall` ids it: its uuid,
    else its index (a position, recounted each time a transcript is read).

    >>> turn_key({"uuid": "u7", "index": 3}), turn_key({"index": 3})
    ('u7', 3)
    """
    return turn.get("uuid") or turn.get("index")


def vector_jump(
    vectors: Mapping[Hashable, Sequence[float]],
    *,
    max_distance: float,
    key: Callable[[dict[str, Any]], Hashable] = turn_key,
) -> Callable[[dict[str, Any], dict[str, Any]], bool]:
    """A ``split_on`` for :func:`segment`: the cosine distance between the vectors of two
    adjacent turns is over ``max_distance``. ``vectors`` are by ``key(turn)``; a pair in
    which one has no vector, a zero vector, or a length unlike the other's never splits.

    >>> split = vector_jump({0: [1, 0], 1: [1, 0.1], 2: [0, 1]}, max_distance=0.5)
    >>> split({"index": 0}, {"index": 1}), split({"index": 1}, {"index": 2})
    (False, True)
    >>> split({"index": 2}, {"index": 3})
    False
    """

    def jumped(prev: dict[str, Any], turn: dict[str, Any]) -> bool:
        a, b = vectors.get(key(prev)), vectors.get(key(turn))
        if a is None or b is None or len(a) != len(b):
            return False
        norms = sqrt(sum(x * x for x in a)) * sqrt(sum(x * x for x in b))
        if not norms:
            return False
        dot = sum(x * y for x, y in zip(a, b))
        return 1 - dot / norms > max_distance

    return jumped


def _has_prose(turn: dict[str, Any]) -> bool:
    text = (turn.get("user_prompt") or "") + (turn.get("assistant_summary") or "")
    return bool(text.strip()) and not is_compact_summary(turn)


def segment(
    turns: list[dict[str, Any]],
    *,
    gap_hours: float = DFLT_GAP_HOURS,
    file_window: int = DFLT_FILE_WINDOW,
    split_on: Callable[[dict[str, Any], dict[str, Any]], bool] | None = None,
) -> list[dict[str, Any]]:
    """Cut ``turns`` into episodes; see the module docstring for the rules.

    Each episode is a dict: ``start_index``, ``end_index`` (turn indexes, inclusive),
    ``starts_on`` (``start``, ``compact``, ``away``, ``gap``, ``files`` or ``topic``),
    ``turns`` (the turn records), ``files`` (sorted), and ``recap`` (or ``""``); and
    ``start`` / ``end``, the injected record it starts at or ends before, when it starts
    or ends inside a turn.

    ``split_on(previous_turn, turn)`` is asked when no other rule cuts. The previous
    turn is the episode's last one with prose (a prompt or a summary of its answer);
    compaction summaries are never passed (their text is not what anyone was doing).
    """
    episodes: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    starts_on, pending = "start", ""
    away_recap, compact_recap = "", ""
    start: dict[str, Any] | None = None  # the injected record the episode started at

    def close(end: dict[str, Any] | None = None):
        nonlocal current, away_recap, compact_recap, start
        # at a cut, the last turn's answer came after it: it is not this episode's text
        answered = [
            ""
            if (end is not None and i == len(current) - 1)
            else t.get("assistant_summary")
            for i, t in enumerate(current)
        ]
        if current and not all(
            is_compact_summary(t) and not (a or "").strip()
            for t, a in zip(current, answered)
        ):
            episodes.append(
                _episode(
                    current,
                    starts_on,
                    recap=away_recap or compact_recap,
                    start=start,
                    end=end,
                )
            )
        elif current and episodes and not episodes[-1]["recap"]:
            episodes[-1]["recap"] = away_recap or compact_recap
        current, away_recap, compact_recap, start = [], "", "", None

    previous: dict[str, Any] | None = None  # the turn before, in the whole session
    for turn in turns:
        summary = is_compact_summary(turn)
        if current:
            reason = pending
            if not reason:
                hours = _idle_hours(current[-1], turn)
                if hours is not None and hours > gap_hours:
                    reason = "gap"
            if not reason and not summary:
                recent = set().union(*(turn_files(t) for t in current[-file_window:]))
                now = turn_files(turn)
                if recent and now and not (recent & now):
                    reason = "files"
            if not reason and not summary and split_on is not None:
                prev = next((t for t in reversed(current) if _has_prose(t)), None)
                if prev is not None and split_on(prev, turn):
                    reason = "topic"
            if reason:
                if summary and not away_recap:  # the summary recaps what just closed
                    compact_recap = _summary_text(turn)
                close()
                starts_on = reason
            elif summary and not compact_recap:
                compact_recap = _summary_text(turn)
        current.append(turn)
        cuts = late_injections(
            turn,
            gap_hours=gap_hours,
            since=_last_stamp(previous) if previous is not None else None,
        )
        cut_at = None
        for inj in cuts:
            at = _when(inj.get("timestamp") or "")
            # an away recap written in the idle time recaps the episode that closes here
            for when, text in _away_summaries(turn):
                if (
                    text
                    and when is not None
                    and when <= at
                    and (cut_at is None or when > cut_at)
                ):
                    away_recap = text[:RECAP_CHARS]
            close(end=inj)  # the turn ends this episode at the work before the message...
            current, starts_on, start = [turn], "gap", inj  # ...and starts the next
            cut_at = at
        if cut_at is None:
            pending, recap = _closing(turn)
        else:  # what was written before the last cut closed the episode before it
            later = [
                rec
                for rec in turn.get("system") or []
                if isinstance(rec, dict)
                and ((w := _when(rec.get("timestamp") or "")) is None or w > cut_at)
            ]
            pending, recap = _closing({**turn, "system": later})
        if recap:
            away_recap = recap[:RECAP_CHARS]
        previous = turn
    close()
    return episodes


def _not_before(ended: str, started: str) -> str:
    """``ended``, or ``started`` when a stale timestamp put the end first.

    >>> _not_before("2026-12-01T10:00:00Z", "2026-12-01T15:00:00Z")
    '2026-12-01T15:00:00Z'
    >>> _not_before("2026-12-01T16:00:00Z", "2026-12-01T15:00:00Z")
    '2026-12-01T16:00:00Z'
    """
    e, s = _when(ended), _when(started)
    return started if e is not None and s is not None and e < s else ended


def _summary_text(turn: dict[str, Any]) -> str:
    text = (turn.get("user_prompt") or "").strip()
    if text.startswith(COMPACT_SUMMARY_PREFIX):
        text = text.split(".", 1)[-1].strip() if "." in text else text
    return text[:RECAP_CHARS]


def _episode(
    turns: list[dict[str, Any]],
    starts_on: str,
    *,
    recap: str,
    start: dict[str, Any] | None = None,
    end: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """An episode of ``turns``; ``start``/``end``: the injected records it starts at or
    ends before, when it starts or ends inside a turn."""
    ep = {
        "start_index": turns[0].get("index"),
        "end_index": turns[-1].get("index"),
        "starts_on": starts_on,
        "turns": list(turns),
        "files": sorted(set().union(*(turn_files(t) for t in turns))),
        "recap": recap,
    }
    if start is not None:
        ep["start"] = start
    if end is not None:
        ep["end"] = end
    return ep


def late_injections(
    turn: dict[str, Any], *, gap_hours: float, since: datetime | None = None
) -> list[dict[str, Any]]:
    """The turn's injected records that arrived more than ``gap_hours`` after the work
    before them, and that work followed (one with nothing after it set nothing off).

    The idle time is measured from the latest of the work before the record and ``since``
    (the end of the turn before, from its own records): a prompt's stale timestamp never
    stands for work that came later. Of several records with no work between them, the
    first is the cut.

    >>> turn = {"ended_at": "2026-12-01T20:00:00Z", "injected": [
    ...     {"uuid": "m1", "after": "2026-12-01T10:00:00Z", "timestamp": "2026-12-01T10:30:00Z"},
    ...     {"uuid": "m2", "after": "2026-12-01T10:40:00Z", "timestamp": "2026-12-01T19:00:00Z"}]}
    >>> [i["uuid"] for i in late_injections(turn, gap_hours=4)]
    ['m2']
    >>> late_injections({**turn, "ended_at": "2026-12-01T19:00:00Z"}, gap_hours=4)
    []
    """
    ended = _when(turn.get("ended_at") or "")
    out: list[dict[str, Any]] = []
    for inj in turn.get("injected") or []:
        if not isinstance(inj, dict):
            continue
        after, at = _when(inj.get("after") or ""), _when(inj.get("timestamp") or "")
        after = after or since  # no time for the work before: the floor still measures
        if after is None or at is None or ended is None or ended <= at:
            continue
        if out and inj.get("after") == out[-1].get("after"):
            continue  # no work since the last cut: it set nothing off of its own
        if since is not None and since > after:
            after = since
        if (at - after).total_seconds() / 3600 > gap_hours:
            out.append(inj)
    return out


def _away_summaries(turn: dict[str, Any]) -> list[tuple[datetime | None, str]]:
    """The turn's away recaps, with their times."""
    return [
        (_when(rec.get("timestamp") or ""), str(rec.get("content") or "").strip())
        for rec in turn.get("system") or []
        if isinstance(rec, dict) and rec.get("subtype") == "away_summary"
    ]


@lens("episodes", version=3, kind="H")
def episodes(
    session: dict[str, Any], turns: list[dict[str, Any]], **ctx: Any
) -> list[dict[str, Any]]:
    """A session cut into runs of consecutive turns on one topic (``episode`` findings)."""
    if (session.get("kind") or "session") != "session":
        return []
    out = []
    for position, ep in enumerate(segment(turns, split_on=ctx.get("split_on"))):
        first, last = ep["turns"][0], ep["turns"][-1]
        start, end = ep.get("start"), ep.get("end")
        prompts = [
            (t.get("user_prompt") or "").strip()[:PROMPT_CHARS]
            for t in ep["turns"]
            if (t.get("user_prompt") or "").strip() and not is_compact_summary(t)
        ]
        if (
            start is not None
        ):  # started inside its first turn: that turn's prompt is not its
            prompts = [
                p for p in [str(start.get("text") or "").strip()[:PROMPT_CHARS]] if p
            ] + (
                prompts[1:]
                if (first.get("user_prompt") or "").strip()
                and not is_compact_summary(first)
                else prompts
            )
        ev = {
            "position": position,
            "start_index": ep["start_index"],
            "end_index": ep["end_index"],
            "n_turns": len(ep["turns"]),
            "starts_on": ep["starts_on"],
            "started_at": (start or {}).get("timestamp") or first.get("timestamp") or "",
            "ended_at": _not_before(
                ((end.get("after") or end.get("timestamp")) if end is not None else "")
                or last.get("ended_at")
                or last.get("timestamp")
                or "",
                (start or {}).get("timestamp") or first.get("timestamp") or "",
            ),
            "end_uuid": last.get("uuid"),
            "files": ep["files"][:MAX_FILES],
            "n_files": len(ep["files"]),
            "prompts": prompts[:MAX_PROMPTS],
            # ended inside its last turn: that turn's last answer came after the cut
            "closing_summary": (
                str(end.get("before_text") or "")
                if end is not None
                else (last.get("assistant_summary") or "")
            ).strip()[:SUMMARY_CHARS],
            "recap": ep["recap"],
        }
        if start is not None:
            ev["start_uuid"] = start.get("uuid") or ""
        out.append(finding("episodes", session, kind="episode", evidence=ev, turn=first))
    return out
