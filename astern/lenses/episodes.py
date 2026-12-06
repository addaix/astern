"""``episodes``: a session cut into runs of consecutive turns on one topic. Zero tokens.

One finding per episode, kind ``episode``. It is the unit :mod:`astern.recall` indexes
as its ``episodes`` grain: coarser than a turn (the thinking around X usually spans
several prompts), finer than a session (a long session wanders across topics).

A new episode starts before a turn when one of these says the topic changed:

- ``compact``: the previous turn held a ``compact_boundary`` (the context was reset);
- ``away``: the previous turn held an ``away_summary`` (the person left and came back;
  the summary is kept as the closing episode's ``recap``);
- ``gap``: more than ``gap_hours`` passed between the two turns;
- ``files``: the turn reads or edits files, the episode's last ``file_window`` turns
  did too, and the two sets share none.

Turns that touch no file never split on files: a question between two edits stays
in its episode. Splitting on embedding distance between adjacent turns is a later
signal (it needs an embedder, which an ``H`` lens may not call).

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

from datetime import datetime

from astern.lenses import finding, lens

#: Tool calls whose digest is a file path, and so say what a turn is about.
FILE_TOOLS = ("Read", "Edit", "Write", "MultiEdit", "NotebookEdit")
#: Hours between two turns after which the second starts a new episode.
DFLT_GAP_HOURS = 4.0
#: How many of the episode's latest turns the file-overlap test compares against.
DFLT_FILE_WINDOW = 3
#: ``system`` subtypes on a turn that close the episode after it.
CLOSING_SUBTYPES = {"compact_boundary": "compact", "away_summary": "away"}
#: How many files and prompts an episode finding keeps (the turns hold the rest).
MAX_FILES = 20
MAX_PROMPTS = 12
PROMPT_CHARS = 300


def turn_files(turn: dict) -> set[str]:
    """The files a turn read or edited (the digests of its file tool calls).

    >>> sorted(turn_files({"tools": [{"name": "Read", "digest": "/a.py"},
    ...                              {"name": "Bash", "digest": "ls"}]}))
    ['/a.py']
    """
    return {
        str(t.get("digest") or "").strip()
        for t in turn.get("tools") or []
        if t.get("name") in FILE_TOOLS and str(t.get("digest") or "").strip()
    }


def _closing(turn: dict) -> tuple[str, str]:
    """Why the episode closes after ``turn`` (``""`` if it does not) and its recap."""
    reason, recap = "", ""
    for rec in turn.get("system") or []:
        if not isinstance(rec, dict):
            continue
        kind = CLOSING_SUBTYPES.get(rec.get("subtype", ""))
        if kind == "away":
            reason, recap = "away", str(rec.get("content") or "").strip()
        elif kind and not reason:
            reason = kind
    return reason, recap


def _hours_between(a: str, b: str) -> float | None:
    """Hours from ISO time ``a`` to ``b``, or ``None`` when either does not parse.

    >>> _hours_between("2026-12-01T10:00:00Z", "2026-12-01T16:30:00Z")
    6.5
    >>> _hours_between("", "2026-12-01T16:30:00Z") is None
    True
    """
    try:
        ta = datetime.fromisoformat(a.replace("Z", "+00:00"))
        tb = datetime.fromisoformat(b.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    try:
        return (tb - ta).total_seconds() / 3600
    except TypeError:  # one naive, one aware
        return None


def segment(
    turns: list[dict],
    *,
    gap_hours: float = DFLT_GAP_HOURS,
    file_window: int = DFLT_FILE_WINDOW,
) -> list[dict]:
    """Cut ``turns`` into episodes; see the module docstring for the rules.

    Each episode is a dict: ``start_index``, ``end_index`` (turn indexes, inclusive),
    ``starts_on`` (``start``, ``compact``, ``away``, ``gap`` or ``files``), ``turns``
    (the turn records), ``files`` (sorted), and ``recap`` (an away summary that closed
    it, or ``""``).
    """
    episodes: list[dict] = []
    current: list[dict] = []
    starts_on, pending = "start", ""
    for turn in turns:
        if current:
            reason = pending
            if not reason:
                hours = _hours_between(
                    current[-1].get("timestamp") or "", turn.get("timestamp") or ""
                )
                if hours is not None and hours > gap_hours:
                    reason = "gap"
            if not reason:
                recent = set().union(*(turn_files(t) for t in current[-file_window:]))
                now = turn_files(turn)
                if recent and now and not (recent & now):
                    reason = "files"
            if reason:
                episodes.append(_episode(current, starts_on))
                current, starts_on = [], reason
        current.append(turn)
        pending, recap = _closing(turn)
        if recap:
            current[-1] = {**turn, "_recap": recap}
    if current:
        episodes.append(_episode(current, starts_on))
    return episodes


def _episode(turns: list[dict], starts_on: str) -> dict:
    recaps = [t["_recap"] for t in turns if t.get("_recap")]
    clean = [{k: v for k, v in t.items() if k != "_recap"} for t in turns]
    return {
        "start_index": clean[0].get("index"),
        "end_index": clean[-1].get("index"),
        "starts_on": starts_on,
        "turns": clean,
        "files": sorted(set().union(*(turn_files(t) for t in clean))),
        "recap": recaps[-1] if recaps else "",
    }


@lens("episodes", version=1, kind="H")
def episodes(session: dict, turns: list[dict], **ctx) -> list[dict]:
    """A session cut into runs of consecutive turns on one topic (``episode`` findings)."""
    out = []
    for ep in segment(turns):
        first, last = ep["turns"][0], ep["turns"][-1]
        prompts = [
            (t.get("user_prompt") or "").strip()[:PROMPT_CHARS]
            for t in ep["turns"]
            if (t.get("user_prompt") or "").strip()
        ]
        ev = {
            "start_index": ep["start_index"],
            "end_index": ep["end_index"],
            "n_turns": len(ep["turns"]),
            "starts_on": ep["starts_on"],
            "started_at": first.get("timestamp") or "",
            "ended_at": last.get("timestamp") or "",
            "end_uuid": last.get("uuid"),
            "files": ep["files"][:MAX_FILES],
            "n_files": len(ep["files"]),
            "prompts": prompts[:MAX_PROMPTS],
            "closing_summary": (last.get("assistant_summary") or "").strip(),
            "recap": ep["recap"],
        }
        out.append(finding("episodes", session, kind="episode", evidence=ev, turn=first))
    return out
