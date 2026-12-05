"""Tests for the ``reach`` lens, the package universe it reads, and its report."""

import json

from astern import packages as P
from astern import report as R
from astern.lenses import reach as L
from astern.lenses.reach import _command_words, _imports, reach
from astern.packages import Package, Universe, normalize
from astern.store import MemoryStore
from astern.turns import iter_turns, session_meta


def _universe():
    pk = {
        "t/astern": Package(
            "astern", "t/astern", frozenset({"astern"}), frozenset({"astern"})
        ),
        "t/xa": Package("xa", "t/xa", frozenset({"xa"}), frozenset({"xa"})),
        "i/o/ir": Package("ir", "i/o/ir", frozenset({"ir"}), frozenset({"ir"})),
        "t/an": Package("an", "t/an", frozenset({"an"}), frozenset({"an"})),
    }
    return Universe(
        packages=pk,
        skills={"astern-recall": "t/astern", "twp-deploy": "t/xa"},
        agents={"prior-art": "t/xa"},
        mcp={"xa": "t/xa"},
    )


def _rec(uuid, content, kind="user"):
    return {
        "type": kind,
        "uuid": uuid,
        "sessionId": "s",
        "cwd": "/root/py/proj/t/xa",
        "timestamp": "2026-12-01T10:00:00Z",
        "message": {
            "id": uuid,
            "role": kind,
            "usage": {},
            "model": "x",
            "content": content,
        },
    }


def _session(*calls, cwd="/root/py/proj/t/xa"):
    """One turn whose assistant makes ``calls`` = (tool name, input dict)."""
    uses = [
        {"type": "tool_use", "id": f"t{i}", "name": n, "input": inp}
        for i, (n, inp) in enumerate(calls)
    ]
    records = [_rec("u1", "go"), _rec("a1", uses, "assistant")]
    for r in records:
        r["cwd"] = cwd
    return session_meta(records), list(iter_turns(records))


def _signals(*calls, **kw):
    session, turns = _session(*calls, **kw)
    out = {
        f["label"]: f["evidence"]["signals"]
        for f in reach(session, turns, packages=_universe())
    }
    return out


def test_normalize_unifies_every_machines_project_root():
    for root in ("/Users/me/Dropbox/py/proj", "/root/py/proj", "~/py/proj"):
        assert normalize(f"cat {root}/t/xa/README.md") == "cat $PP/t/xa/README.md"


def test_path_signals_edit_read_and_home():
    s = _signals(
        (
            "Edit",
            {
                "file_path": "/Users/me/Dropbox/py/proj/t/astern/astern/x.py",
                "old_string": "a",
                "new_string": "b",
            },
        ),
        ("Read", {"file_path": "/root/py/proj/i/o/ir/ir/a.py"}),
        ("Bash", {"command": "ls /root/py/proj/t/astern/tests"}),
    )
    assert s["t/xa"] == {"home": 1}
    assert s["t/astern"] == {"edit": 1, "read": 1}
    assert s["i/o/ir"] == {"read": 1}


def test_a_worktree_counts_for_its_repository():
    s = _signals(("Read", {"file_path": "/root/worktrees/t/astern-33/astern/x.py"}))
    assert s["t/astern"] == {"read": 1}


def test_run_by_console_script_module_and_import():
    s = _signals(
        ("Bash", {"command": "cd /tmp && astern sync && uv run ir search x"}),
        ("Bash", {"command": "python -m astern report hooks"}),
        (
            "Bash",
            {"command": "python3 - <<'EOF'\nfrom xa import sessions\nimport os\nEOF"},
        ),
    )
    assert s["t/astern"]["run"] == 2 and s["i/o/ir"]["run"] == 1 and s["t/xa"]["run"] == 1


def test_short_names_in_prose_are_not_runs():
    s = _signals(
        (
            "Bash",
            {
                "command": 'git commit -m "an update: run an sync" && cat > f.md <<EOF\nan sync is nice\nfrom an import x\nEOF'
            },
        ),
        ("Bash", {"command": "echo 'import an' && grep 'an sync' file"}),
    )
    assert "t/an" not in s


def test_skill_tool_skill_reads_and_agent_and_mcp():
    s = _signals(
        ("Skill", {"skill": "astern-recall"}),
        ("Read", {"file_path": "/root/.claude/skills/twp-deploy/SKILL.md"}),
        ("Bash", {"command": "cat /root/.claude/skills/astern-recall/SKILL.md"}),
        ("Agent", {"subagent_type": "prior-art", "prompt": "look"}),
        ("mcp__xa__list", {}),
    )
    assert s["t/astern"] == {"skill": 1, "skill_reads": 1}
    assert (
        s["t/xa"]["skill_reads"] == 1
        and s["t/xa"]["agent"] == 1
        and s["t/xa"]["mcp"] == 1
    )


def test_used_as_tool_needs_another_home():
    session, turns = _session(("Bash", {"command": "astern sync && xa list"}))
    ev = {f["label"]: f["evidence"] for f in reach(session, turns, packages=_universe())}
    assert ev["t/astern"]["used_as_tool"] is True and ev["t/xa"]["used_as_tool"] is False


def test_a_sweep_keeps_its_runs_but_drops_its_reads(monkeypatch):
    monkeypatch.setattr(L, "SWEEP_PACKAGES", 1)
    session, turns = _session(
        ("Read", {"file_path": "$PP/t/astern/a"}),
        ("Read", {"file_path": "$PP/i/o/ir/b"}),
        ("Bash", {"command": "astern x"}),
    )
    ev = {f["label"]: f["evidence"] for f in reach(session, turns, packages=_universe())}
    assert ev["t/astern"]["signals"] == {"run": 1} and ev["t/astern"]["sweep"] is True
    assert "i/o/ir" not in ev  # only a read: nothing left


def test_a_session_that_touches_no_package_has_no_finding():
    session, turns = _session(("Bash", {"command": "ls /tmp"}), cwd="/tmp/x")
    assert reach(session, turns, packages=_universe()) == []


def test_command_words_skip_wrappers_and_env():
    assert _command_words("FOO=1 sudo nice -n 5 astern sync | xa list; env X=2 ir q") == [
        "astern",
        "xa",
        "ir",
    ]
    assert _command_words("timeout 900 uv run astern report") == ["astern"]
    assert _imports("x = 1\nfrom a.b import c\n  import d, e") == ["a", "d"]


def test_the_agent_type_is_kept_on_the_turn_record():
    _, turns = _session(("Agent", {"subagent_type": "prior-art", "prompt": "p"}))
    assert turns[0]["tools"][0]["subagent_type"] == "prior-art"


def test_report_counts_distinct_sessions_and_folds_subagents_into_their_parent():
    store = MemoryStore()
    store.sessions["p"] = {"title": "parent"}
    store.sessions["sub"] = {"title": "sub", "parent_id": "p"}
    store.sessions["q"] = {"title": "q"}
    fbs = {}
    for sid, cmd in (
        ("p", "astern sync"),
        ("sub", "astern report"),
        ("q", "astern sync"),
    ):
        session, turns = _session(("Bash", {"command": cmd}))
        fbs[sid] = reach({**session, "session_id": sid}, turns, packages=_universe())
    agg = R.aggregate("reach", fbs, store=store)
    row = next(r for r in agg["packages"] if r["root"] == "t/astern")
    assert (
        row["sessions"] == 2 and row["by_signal"]["run"] == 2
    )  # p and its subagent are one session


def test_discover_universe_reads_repos_scripts_skills_and_agents(tmp_path):
    pp = tmp_path / "proj"
    (pp / "t" / "demo" / "demo").mkdir(parents=True)
    (pp / "t" / "demo" / ".git").mkdir()
    (pp / "t" / "demo" / "demo" / "__init__.py").write_text("")
    (pp / "t" / "demo" / "pyproject.toml").write_text(
        '[project]\nname = "demo-pkg"\n[project.scripts]\ndm = "demo:main"\n'
    )
    (pp / "t" / "demo" / "skills" / "do-it").mkdir(parents=True)
    (pp / "t" / "demo" / "skills" / "do-it" / "SKILL.md").write_text("x")
    (pp / "tt" / "web").mkdir(parents=True)
    (pp / "tt" / "web" / ".git").mkdir()
    (pp / "tt" / "web" / "package.json").write_text(
        json.dumps({"name": "web", "bin": {"webby": "cli.js"}})
    )
    home = tmp_path / "home"
    (home / "skills").mkdir(parents=True)
    (home / "skills" / "linked").symlink_to(pp / "t" / "demo" / "skills" / "do-it")
    (pp / "_agent_work" / "x" / ".git").mkdir(parents=True)  # never searched
    u = P.discover_universe(pp, claude_home=home)
    assert set(u.packages) == {"t/demo", "tt/web"}
    assert u.packages["t/demo"].scripts == {"dm"} and u.packages["tt/web"].scripts == {
        "webby"
    }
    assert "demo" in u.packages["t/demo"].modules
    assert u.skills["do-it"] == "t/demo" and u.skills["linked"] == "t/demo"
    assert u.unique_map("scripts") == {"dm": "t/demo", "webby": "tt/web"}
