"""Where records, findings and the ledger live: one directory, several JSON stores.

The ``store=`` seam. The default is files under ``~/.local/share/astern/`` (or
``$ASTERN_DATA_DIR``) through ``dol.JsonFiles``, which is a real store, not a stub:
it survives restarts, is greppable, and a session's turns are one file you can open.
Any other ``MutableMapping`` of the same key shape serves the same code — a dict for
tests, an S3 store when the corpus outgrows a laptop.

Key shapes (all end in ``.json`` on disk; keys are relative paths):

- ``sessions``   ``<sid>``                   session meta (see :func:`astern.turns.session_meta`) + source facts
- ``turns``      ``<sid>``                   the list of turn records of that session
- ``findings``   ``<lens>/<sid>``            the list of findings one lens produced for one session
- ``ledger``     ``<sid>``                   what has been analyzed, by which lens version, through which turn
- ``judgments``  ``<lens>/<sid>/<n>``        raw judge calls: prompt size, output, usage — the cost model's data (the latest call from turn ``n``; earlier ones from that turn are ``<n>-<k>``)
- ``candidates`` ``<candidate id>``          cross-session recurring patterns (:mod:`astern.recurring`): score, detector spec, status, issue link
- ``events``     ``<source>/<event id>``     records another tool delivers (:mod:`astern.spend` writes ``spend/<time>-<scope>-<id>-<level>``)
- ``levels``     ``<source>/<scope>/<id>``   the level each watched thing is at, so an event is written once per crossing
- ``topics``     ``<topic id>``              a topic's members, names and digest (:mod:`astern.topics`)
- ``pages``      ``<topic id>``              a topic's living page, markdown (``.md`` on disk, a ``str`` value)

>>> s = MemoryStore()
>>> s.sessions['abc'] = {'title': 'x'}; s.sessions['abc']['title']
'x'
"""

from __future__ import annotations

import os
from collections.abc import MutableMapping
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

KINDS = (
    "sessions",
    "turns",
    "findings",
    "ledger",
    "judgments",
    "candidates",
    "events",
    "levels",
    "topics",
    "pages",
)


def data_dir(root: str | Path | None = None) -> Path:
    """``root`` → ``$ASTERN_DATA_DIR`` → ``~/.local/share/astern``."""
    if root is not None:
        return Path(root).expanduser()
    env = os.environ.get("ASTERN_DATA_DIR")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".local" / "share" / "astern"


def _json_files(directory: Path) -> MutableMapping[str, Any]:
    from dol import JsonFiles, mk_dirs_if_missing

    directory.mkdir(parents=True, exist_ok=True)
    return mk_dirs_if_missing(JsonFiles(str(directory)))


def _text_files(directory: Path) -> MutableMapping[str, Any]:
    from dol import TextFiles, mk_dirs_if_missing

    directory.mkdir(parents=True, exist_ok=True)
    return mk_dirs_if_missing(TextFiles(str(directory)))


class _Suffixed(MutableMapping):
    """Add the ``.json`` suffix on the way in and hide it on the way out."""

    def __init__(self, inner: MutableMapping[str, Any], suffix: str = ".json"):
        self._inner, self._suffix = inner, suffix

    def _k(self, key: str) -> str:
        return key if key.endswith(self._suffix) else key + self._suffix

    def __getitem__(self, key):
        return self._inner[self._k(key)]

    def __setitem__(self, key, value):
        self._inner[self._k(key)] = value

    def __delitem__(self, key):
        del self._inner[self._k(key)]

    def __iter__(self):
        for k in self._inner:
            # dol yields OS-separated keys; the store's keys are always "a/b" (SSOT)
            yield k.removesuffix(self._suffix).replace(os.sep, "/")

    def __len__(self):
        return len(self._inner)

    def __contains__(self, key):
        return self._k(key) in self._inner


@dataclass
class Store:
    """The stores of :data:`KINDS`, lazily opened under one data directory."""

    root: Path = field(default_factory=data_dir)

    def __post_init__(self) -> None:
        self.root = data_dir(self.root)

    def _open(self, kind: str) -> MutableMapping[str, Any]:
        return _Suffixed(_json_files(self.root / kind))

    @cached_property
    def sessions(self) -> MutableMapping[str, Any]:
        return self._open("sessions")

    @cached_property
    def turns(self) -> MutableMapping[str, Any]:
        return self._open("turns")

    @cached_property
    def findings(self) -> MutableMapping[str, Any]:
        return self._open("findings")

    @cached_property
    def ledger(self) -> MutableMapping[str, Any]:
        return self._open("ledger")

    @cached_property
    def judgments(self) -> MutableMapping[str, Any]:
        return self._open("judgments")

    @cached_property
    def candidates(self) -> MutableMapping[str, Any]:
        return self._open("candidates")

    @cached_property
    def events(self) -> MutableMapping[str, Any]:
        return self._open("events")

    @cached_property
    def levels(self) -> MutableMapping[str, Any]:
        return self._open("levels")

    @cached_property
    def topics(self) -> MutableMapping[str, Any]:
        return self._open("topics")

    @cached_property
    def pages(self) -> MutableMapping[str, Any]:
        if type(self)._open is not Store._open:  # a store of dicts stays one
            return self._open("pages")
        return _Suffixed(_text_files(self.root / "pages"), suffix=".md")


class MemoryStore(Store):
    """The same stores as dicts; what tests and dry runs use."""

    def __init__(self) -> None:
        self.root = Path("<memory>")

    def _open(self, kind: str) -> MutableMapping[str, Any]:
        return {}


def mk_store(store: Store | str | Path | None = None) -> Store:
    """Resolve the ``store=`` seam: a :class:`Store`, a directory, or the default."""
    if isinstance(store, Store):
        return store
    return Store(root=data_dir(store))
