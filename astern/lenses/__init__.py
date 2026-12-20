"""Lenses: one question asked of a session, answered as a list of findings.

A lens is a plain function ``(session: dict, turns: list[dict], **ctx) -> list[dict]``
registered with :func:`lens`. ``kind`` is ``'H'`` (heuristic, zero tokens) or ``'L'``
(LLM-judged; receives ``judge=`` in ``ctx`` and must return findings *and* record the
judge's usage on them). ``incremental=True`` means the lens can be given only the
turns from ``ctx['from_index']`` onward plus its own previous findings (``ctx['prior']``)
and extend rather than redo — the ledger only offers that to lenses that say so.

A finding is a JSON-able dict made by :func:`finding`. It always carries evidence
that points back into the transcript (session, turn index and uuid, tool-use id),
because a claim about a pattern is worth nothing without the turns it came from.

>>> @lens('demo', version=1)
... def demo(session, turns, **ctx):
...     return [finding('demo', session, kind='hello', evidence={'n': len(turns)})]
>>> LENSES['demo'].kind, demo({'session_id': 's'}, [])[0]['evidence']
('H', {'n': 0})
>>> _ = LENSES.pop('demo')
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from importlib import import_module
from typing import Any

FINDING_VERSION = 1


#: A lens's kind: ``H`` (heuristic, free) or ``L`` (judged by a model, paid).
KINDS = ("H", "L")


@dataclass(frozen=True)
class Lens:
    name: str
    version: int
    kind: str  # 'H' | 'L'
    fn: Callable[..., list[dict[str, Any]]]
    incremental: bool
    doc: str

    def __post_init__(self) -> None:
        if self.kind not in KINDS:  # a paid lens must never pass for a free one
            raise ValueError(
                f"lens {self.name!r}: kind is one of {KINDS}, not {self.kind!r}"
            )

    def __call__(
        self, session: dict[str, Any], turns: list[dict[str, Any]], **ctx: Any
    ) -> list[dict[str, Any]]:
        return self.fn(session, turns, **ctx)


LENSES: dict[str, Lens] = {}


def lens(
    name: str, *, version: int = 1, kind: str = "H", incremental: bool = False
) -> Callable[[Callable[..., list[dict[str, Any]]]], Callable[..., list[dict[str, Any]]]]:
    """Register a lens function under ``name``. Bump ``version`` when its output changes.

    ``kind`` is ``"H"`` (heuristic: free, re-run whenever in doubt) or ``"L"`` (judged: it
    pays a model, so the ledger never re-runs it for nothing); anything else is refused, so a
    paid lens can never be treated as a free one by a misspelt kind.
    """
    if kind not in KINDS:
        raise ValueError(f"lens {name!r}: kind is one of {KINDS}, not {kind!r}")

    def deco(fn):
        LENSES[name] = Lens(
            name=name,
            version=version,
            kind=kind,
            fn=fn,
            incremental=incremental,
            doc=(fn.__doc__ or "").strip().splitlines()[0] if fn.__doc__ else "",
        )
        return fn

    return deco


def finding(
    lens_name: str,
    session: dict[str, Any],
    *,
    kind: str,
    evidence: dict[str, Any],
    turn: dict[str, Any] | None = None,
    label: str | None = None,
    text: str = "",
    **extra: Any,
) -> dict[str, Any]:
    """Make one finding. ``turn`` (a turn record) fills the evidence pointer."""
    ev = dict(evidence)
    if turn is not None:
        ev.setdefault("turn_index", turn.get("index"))
        ev.setdefault("turn_uuid", turn.get("uuid"))
        ev.setdefault("at", turn.get("timestamp"))
    out = {
        "lens": lens_name,
        "lens_version": LENSES[lens_name].version if lens_name in LENSES else None,
        "finding_version": FINDING_VERSION,
        "session_id": session.get("session_id", ""),
        "project": session.get("project", ""),
        "home": session.get("home", ""),
        "kind": kind,
        "label": label,
        "text": text,
        "evidence": ev,
        "found_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    out.update(extra)
    return out


#: Built-in lens modules, imported on demand so that registering is one import away
#: and a broken optional lens cannot take the registry down with it.
BUILTIN_MODULES = (
    "stats",
    "friction",
    "commands",
    "timeline",
    "cost",
    "hygiene",
    "tooling",
    "synopsis",
    "routing",
    "hooks",
    "reach",
    "episodes",
    "use",
)


def load_builtin_lenses(modules: Iterable[str] = BUILTIN_MODULES) -> dict[str, Lens]:
    for m in modules:
        import_module(f"{__name__}.{m}")
    return LENSES


def lenses_of_kind(kind: str | None = None) -> list[Lens]:
    load_builtin_lenses()
    return [lens_ for lens_ in LENSES.values() if kind is None or lens_.kind == kind]
