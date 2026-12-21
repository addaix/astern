"""``reach``: which packages each session used, and how.

One ``reach`` finding per (session, package) pair, with the *signals* that tie them:

``home``         the session's cwd is inside the package (it works *on* it)
``edit``         Write / Edit / NotebookEdit of a file in the package
``read``         Read / Glob / Grep of a path in it, or such a path inside a Bash command
``run``          a Bash command that runs one of its console scripts, ``python -m pkg``, or a
                 code-shaped import (``from pkg import``, ``import pkg`` at a statement start)
``skill``        the Skill tool on a skill the package serves
``skill_reads``  a ``skills/<name>/SKILL.md`` opened by Read or ``cat`` (a CLAUDE.md saying "read
                 the X skill" loads it this way about as often as the Skill tool does)
``agent``        the Agent tool on a subagent the package serves
``mcp``          an MCP tool served by the package

"Used as a tool" is ``run | skill | agent | mcp`` from a session whose ``home`` is another
package. A transcript that reads more than :data:`SWEEP_PACKAGES` packages is an indexer or
an audit: flagged ``sweep`` and left out of ``read`` counts.

The package universe is a seam: ``packages=`` in the lens context (a
:class:`astern.packages.Universe` or a callable returning one); the default is
:func:`astern.packages.default_universe`. Short package names (``an``, ``ef``) would match
prose, so commands are read with heredoc bodies and quoted strings blanked first, and the
original text is scanned only for paths and statement-start imports.

>>> _command_words('git commit -m "run an" && an sync <<EOF\\nef run\\nEOF')
['git', 'an']
>>> _imports('python3 - <<EOF\\nfrom astern import x\\nimport os\\nEOF')
['astern', 'os']
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from typing import Any

from astern.lenses import finding, lens
from astern.packages import PP_TOKEN, Universe, default_universe, normalize
from astern.turns import AGENT_TOOLS

SWEEP_PACKAGES = 25
EDIT_TOOLS = ("Write", "Edit", "NotebookEdit", "MultiEdit")
READ_TOOLS = ("Read", "Glob", "Grep")
SIGNALS = ("home", "edit", "read", "run", "skill", "skill_reads", "agent", "mcp")
TOOL_SIGNALS = ("run", "skill", "agent", "mcp")
#: Words that front a command without being the command.
_WRAPPERS = {
    "sudo",
    "env",
    "nice",
    "time",
    "exec",
    "command",
    "caffeinate",
    "nohup",
    "xargs",
}
_WITH_ARG = {"timeout", "gtimeout"}
_RUNNERS = {"uv", "uvx", "npx", "pipx", "poetry"}

_HEREDOC = re.compile(
    r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?\n\s*\2[ \t]*(?=\n|$)", re.DOTALL
)
_QUOTED = re.compile(r"\"(?:[^\"\\]|\\.)*\"|'[^']*'")
_SEGMENT = re.compile(r"[;&|\n()]+")
_PATH = re.compile(re.escape(PP_TOKEN) + r"/[\w./@+~-]+")
_SKILL_FILE = re.compile(r"skills/([\w.:-]+)/SKILL\.md")
_IMPORT = re.compile(
    r"(?m)(?:^|[;&|(]|\bpython3?\s+-c\s+[\"'])\s*(?:from|import)\s+([A-Za-z_]\w*)"
)
_ASSIGN = re.compile(r"^\w+=")


def _blank(text: str) -> str:
    """Drop heredoc bodies and quoted strings: what is left is only shell syntax and words."""
    return _QUOTED.sub('""', _HEREDOC.sub(lambda m: "<<" + m.group(2), text))


def _command_words(text: str) -> list[str]:
    """The command word of each simple command of a shell line (wrappers and env assignments skipped)."""
    words = []
    for seg in _SEGMENT.split(_blank(text)):
        toks = seg.split()
        while toks and (_ASSIGN.match(toks[0]) or toks[0] in _WRAPPERS):
            toks = toks[1:]
            while toks and (toks[0].startswith("-") or toks[0].isdigit()):
                toks = toks[1:]  # the wrapper's own options: nice -n 5, caffeinate -i
        if toks and toks[0] in _WITH_ARG:
            toks = toks[2:]
        while toks and toks[0].split("/")[-1] in _RUNNERS:
            toks = (
                [t for t in toks[1:] if not t.startswith("-")]
                if toks[0] == "uvx"
                else toks[1:]
            )
            if toks and toks[0] == "run":
                toks = toks[1:]
        if toks:
            words.append(toks[0].split("/")[-1])
    return words


def _python_modules(text: str) -> list[str]:
    """Modules run with ``python -m <module>``."""
    return re.findall(
        r"\bpython[\d.]*\s+(?:-\w+\s+)*-m\s+([A-Za-z_][\w.]*)", _blank(text)
    )


def _imports(text: str) -> list[str]:
    """Top-level names imported at a statement start of ``text`` (heredoc bodies included)."""
    return list(dict.fromkeys(_IMPORT.findall(text)))


def _signals(
    session: dict[str, Any], turns: list[dict[str, Any]], universe: Universe
) -> dict[str, Counter]:
    scripts, modules = universe.unique_map("scripts"), universe.unique_map("modules")
    by_root: dict[str, Counter] = {}

    def hit(root: str | None, signal: str) -> None:
        if root:
            by_root.setdefault(root, Counter())[signal] += 1

    hit(universe.package_of(normalize(session.get("cwd") or "")), "home")
    for t in turns:
        for tc in t.get("tools") or []:
            name = tc.get("name", "")
            text = normalize(tc.get("input_text") or tc.get("digest") or "")
            if name in EDIT_TOOLS:
                hit(universe.package_of(normalize(tc.get("digest", ""))), "edit")
            elif name in READ_TOOLS:
                hit(universe.package_of(normalize(tc.get("digest", ""))), "read")
                _skill_read(tc.get("digest", ""), universe, hit)
            elif name == "Skill":
                digest = tc.get("digest", "")
                hit(
                    universe.skills.get(digest)
                    or universe.skills.get(digest.split(":")[-1]),
                    "skill",
                )
            elif name in AGENT_TOOLS:
                hit(universe.agents.get(tc.get("subagent_type") or ""), "agent")
            elif name.startswith("mcp__"):
                server = name.split("__")[1] if name.count("__") >= 2 else ""
                hit(
                    universe.mcp.get(server)
                    or universe.mcp.get(server.replace("_", "-")),
                    "mcp",
                )
            elif name == "Bash":
                for path in _PATH.findall(text):
                    hit(universe.package_of(path), "read")
                _skill_read(text, universe, hit, only_cat=True)
                for word in _command_words(text):
                    hit(scripts.get(word), "run")
                for mod in _python_modules(text):
                    hit(modules.get(mod.split(".")[0]), "run")
                if "python" in text or " -c " in text:
                    for mod in _imports(text):
                        hit(modules.get(mod), "run")
    return by_root


def _skill_read(
    text: str, universe: Universe, hit: Callable[..., Any], *, only_cat: bool = False
) -> None:
    if only_cat and "cat " not in text and "less " not in text and "head " not in text:
        return
    for name in _SKILL_FILE.findall(text):
        hit(universe.skills.get(name), "skill_reads")


@lens("reach", version=1, kind="H")
def reach(
    session: dict[str, Any], turns: list[dict[str, Any]], **ctx: Any
) -> list[dict[str, Any]]:
    """Which packages the session used, and how (home, edit, read, run, skill, agent, mcp)."""
    packages = ctx.get("packages")
    universe = packages() if callable(packages) else packages or default_universe()
    by_root = _signals(session, turns, universe)
    if not by_root:
        return []
    home = universe.package_of(normalize(session.get("cwd") or ""))
    reads = [r for r, c in by_root.items() if c["read"]]
    sweep = len(reads) > SWEEP_PACKAGES
    out = []
    for root, c in sorted(by_root.items()):
        sig = {s: c[s] for s in SIGNALS if c[s]}
        if sweep:
            sig.pop("read", None)
        if not sig:
            continue
        out.append(
            finding(
                "reach",
                session,
                kind="reach",
                label=root,
                evidence={
                    "package": universe.packages[root].name
                    if root in universe.packages
                    else root,
                    "signals": sig,
                    "home_root": home,
                    "used_as_tool": bool(
                        root != home and any(s in sig for s in TOOL_SIGNALS)
                    ),
                    "sweep": sweep,
                    "started_at": session.get("started_at", ""),
                },
            )
        )
    return out
