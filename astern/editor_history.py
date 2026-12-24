"""When did a text first appear in a file, according to the editor's own history?

Some code never passed through an agent: it was typed, or pasted, in an editor. Then no
transcript holds it, and git only knows the day it was committed. VS Code (and its forks)
keep a *local history*: a copy of the file at each save, with a label naming what made
the save. An AI edit is labelled (``Chat Edit: '<prompt>'``); an ordinary save is not.

That makes it a second witness for :func:`astern.tools.why`, in both directions: it can
date a text to before its first commit (even in another folder, outside any repository),
and it can say whether an AI edit wrote it. The editor prunes this history (by default,
50 entries a file), so finding nothing here proves nothing.

>>> label_kind(None), label_kind("Chat Edit: 'add a test'"), label_kind('undoRedo.source')
('save', 'Chat Edit', 'undoRedo.source')
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Iterable, Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

#: The application folders whose ``User/History`` is read, in this order.
EDITORS = ("Code", "Code - Insiders", "VSCodium", "Cursor", "Windsurf")

#: A snapshot larger than this is skipped: it is a dataset, not source.
MAX_SNAPSHOT_BYTES = 20_000_000


def default_history_dirs() -> list[Path]:
    """The local-history folder of each installed editor, on this platform."""
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    dirs = (base / name / "User" / "History" for name in EDITORS)
    return [d for d in dirs if d.is_dir()]


def label_kind(source: str | None) -> str:
    """What made a save, without the prompt an AI edit's label carries."""
    if not source:
        return "save"
    if source.startswith("Chat Edit"):
        return "Chat Edit"
    # Anything that is not one of the editor's own ids could be a sentence: hide it.
    return source if re.fullmatch(r"[A-Za-z]+(\.source)?", source) else "other"


def _entries(history_dirs: Iterable[Path]) -> Iterator[tuple[Path, str, list[dict]]]:
    for root in history_dirs:
        for index in sorted(Path(root).glob("*/entries.json")):
            try:
                data = json.loads(index.read_text(encoding="utf-8"))
                path = unquote(urlparse(data["resource"]).path)
                saves = sorted(data["entries"], key=lambda e: e["timestamp"])
            except (OSError, ValueError, KeyError, TypeError):
                continue
            yield index.parent, path, saves


def first_seen(
    needles: Iterable[str],
    *,
    filenames: Iterable[str],
    history_dirs: Iterable[str | Path] | None = None,
) -> list[dict[str, Any]]:
    """Every file with one of these names whose saved copies hold a needle, oldest first.

    ``needles`` is a list of texts, or of tuples of equivalent forms of one text. Each
    row says when the first of them appeared (``first``), when the most were present
    (``fullest``), how many that was, and what made the saves in which the count grew
    (``grew_by``): ``{'save': 9}`` is typing, ``{'Chat Edit': 1}`` is an AI edit.
    ``in_oldest`` means the oldest copy kept already held some, so the text is older
    than this history and ``first`` is only an upper bound.
    """
    forms = [(n,) if isinstance(n, str) else tuple(n) for n in needles]
    dirs = default_history_dirs() if history_dirs is None else map(Path, history_dirs)
    names = set(filenames)
    out = []
    for folder, path, saves in _entries(dirs):
        if os.path.basename(path) not in names:
            continue
        first = fullest = None
        most, grew, in_oldest, read = 0, {}, False, 0
        for save in saves:
            snapshot = folder / str(save.get("id") or "")
            try:
                if snapshot.stat().st_size > MAX_SNAPSHOT_BYTES:
                    continue
                body = snapshot.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            read += 1
            n = sum(any(f in body for f in fs) for fs in forms)
            if n <= most:
                continue
            when = datetime.fromtimestamp(save["timestamp"] / 1000, timezone.utc)
            fullest = when.isoformat(timespec="seconds")
            if first is None:
                first, in_oldest = fullest, read == 1
            most = n
            kind = label_kind(save.get("source"))
            grew[kind] = grew.get(kind, 0) + 1
        if first:
            out.append(
                {
                    "path": path,
                    "first": first,
                    "fullest": fullest,
                    "needles_found": most,
                    "needles": len(forms),
                    "grew_by": grew,
                    "in_oldest": in_oldest,
                }
            )
    return sorted(out, key=lambda r: r["first"])
