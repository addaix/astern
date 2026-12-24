"""How large a live session has become: the tokens its last request carried.

Every request of a session reads the whole conversation again, so its cost follows its size, and
nothing tells the session what that size is. :func:`context_size` reads it from the end of the
session's own transcript (the usage record of the last answer), so it takes milliseconds however
long the transcript is, and needs no sync and no index.

Inside a session, Claude Code sets ``$CLAUDE_CODE_SESSION_ID`` for the commands it runs, so
``astern context-size`` with no argument answers for the session that asks.

>>> carried({"input_tokens": 2, "cache_creation_input_tokens": 500, "cache_read_input_tokens": 90_000})
90502
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

from astern.sources import Home, homes, local_homes

#: The environment variable that names the session a command runs in.
SESSION_ID_VAR = "CLAUDE_CODE_SESSION_ID"
#: What a request carried: the parts of its input, whatever each of them costs.
CARRIED_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
_BLOCK = 1 << 16


def carried(usage: Mapping[str, Any]) -> int:
    """The tokens one request carried, from its ``usage`` record; output is not counted."""
    return sum(int(usage.get(key) or 0) for key in CARRIED_KEYS)


def lines_from_end(
    path: str | os.PathLike[str], *, block: int = _BLOCK
) -> Iterator[bytes]:
    """The lines of a file, last first, reading no more of it than is asked for.

    >>> import tempfile
    >>> with tempfile.TemporaryDirectory() as d:
    ...     p = Path(d) / "a"
    ...     _ = p.write_bytes(b"one\\ntwo\\nthree")
    ...     list(lines_from_end(p, block=4))
    [b'three', b'two', b'one']
    """
    with open(path, "rb") as f:
        position = f.seek(0, os.SEEK_END)
        parts: list[bytes] = []  # of the line not yet whole, last part first
        while position:
            step = min(block, position)
            position -= step
            f.seek(position)
            head, *whole = f.read(step).split(b"\n")
            if whole:
                whole[-1] += b"".join(reversed(parts))
                yield from (line for line in reversed(whole) if line)
                parts = []
            parts.append(head)
        if line := b"".join(reversed(parts)):
            yield line


def last_request(path: str | os.PathLike[str]) -> dict[str, Any] | None:
    """The last answered request of a transcript: ``{"tokens", "at", "model"}``, or ``None``.

    A subagent's records and the messages Claude Code writes itself (no usage) are passed over.
    """
    for line in lines_from_end(path):
        if b'"usage"' not in line:
            continue
        try:
            record = json.loads(line)
        except ValueError:  # a line still being written
            continue
        message = record.get("message") if isinstance(record, dict) else None
        if not isinstance(message, dict) or record.get("type") != "assistant":
            continue
        usage = message.get("usage")
        if record.get("isSidechain") or not isinstance(usage, dict) or not carried(usage):
            continue
        return {
            "tokens": carried(usage),
            "at": record.get("timestamp") or "",
            "model": message.get("model") or "",
        }
    return None


def context_size(
    session_id: str | None = None, *, home: str | Path | Home | Iterable | None = None
) -> dict[str, Any]:
    """How many tokens a session's last request carried, by default for the session asking.

    ``session_id`` may be left out inside a Claude Code session. ``home`` is where to look: this
    machine's accounts, unless given (``$ASTERN_HOME`` pins one, as everywhere).
    """
    sid = session_id or os.environ.get(SESSION_ID_VAR)
    if not sid:
        raise ValueError(
            f"Which session? Give its id, or run this inside one (${SESSION_ID_VAR} is not set)."
        )
    if home is None and not os.environ.get("ASTERN_HOME"):
        places = local_homes()
    else:
        places = homes(home)
    # The same id can stand in two project folders (a session that moved): the live one is newest.
    # Compared by name, never globbed: an id is not a pattern.
    found = [
        (path.stat().st_mtime, place.name, path)
        for place in places
        if place.projects_dir.is_dir()
        for project in place.projects_dir.iterdir()
        if (path := project / f"{sid}.jsonl").is_file()
    ]
    if not found:
        raise ValueError(
            f"No transcript of session {sid!r} in {[p.name for p in places]}."
        )
    _, name, path = max(found)
    request = last_request(path)
    if request is None:
        raise ValueError(f"Session {sid!r} has no answered request yet.")
    return {"session_id": sid, "home": name, **request}
