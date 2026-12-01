"""``astern corrections``: themes corrected in two or more sessions, with rule matching."""

import subprocess

from astern import tools
from astern.corrections import corrections, is_correction
from astern.store import MemoryStore


def _store(prompts):
    store = MemoryStore()
    for sid, day, text, kind in prompts:
        store.sessions[sid] = {"session_id": sid, "cwd": f"/p/{sid}", "kind": kind}
        store.turns[sid] = [
            {
                "index": 1,
                "uuid": f"u-{sid}",
                "timestamp": f"2026-11-{day}T10:00:00Z",
                "user_prompt": text,
            }
        ]
    return store


DEFER = "Always use deferred disclosure in the readme, never dump everything up front"
OTHER = "Never delete files, move them to the trash bin instead of removing them"


def test_a_theme_in_two_sessions_is_reported_and_a_one_off_is_not():
    store = _store(
        [
            ("s1", "01", DEFER, "session"),
            ("s2", "05", DEFER.replace("readme", "docs"), "session"),
            ("s3", "06", OTHER, "session"),
        ]
    )
    out = corrections(store=store)
    assert out["n_candidates"] == 3 and out["n_clusters"] == 1
    c = out["clusters"][0]
    assert c["n_sessions"] == 2 and c["session_ids"] == ["s1", "s2"]
    assert "disclosure" in c["theme"]
    assert c["quotes"][0]["turn_uuid"] == "u-s1"


def test_briefs_subagents_and_long_prompts_are_not_corrections():
    assert not is_correction("Reply in at most five lines. Always report to me.")
    assert not is_correction("always " + "x " * 500)
    store = _store([("s1", "01", DEFER, "session"), ("s2", "02", DEFER, "subagent")])
    assert corrections(store=store)["n_clusters"] == 0


def test_rules_are_matched_and_recurrence_after_the_rule_is_flagged(tmp_path):
    rules = tmp_path / "rules"
    rules.mkdir()
    f = rules / "CLAUDE.md"
    f.write_text(
        "# R\n- Use deferred disclosure in every readme, never dump everything\n"
    )
    env = {
        "GIT_AUTHOR_DATE": "2026-11-03T00:00:00Z",
        "GIT_COMMITTER_DATE": "2026-11-03T00:00:00Z",
    }
    for cmd in (
        ["init", "-q"],
        ["add", "."],
        ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "r"],
    ):
        subprocess.run(
            ["git", *cmd], cwd=rules, check=True, env={**__import__("os").environ, **env}
        )
    store = _store([("s1", "01", DEFER, "session"), ("s2", "05", DEFER, "session")])
    c = corrections(store=store, rules=[str(rules)])["clusters"][0]
    assert c["rule"]["line"] == 2 and c["rule"]["date"] == "2026-11-03"
    assert c["recurred_after_rule"] is True and c["sessions_after_rule"] == 1


def test_it_is_a_registered_tool_and_takes_comma_separated_rules(tmp_path):
    assert "corrections" in {f.__name__ for f in tools._dispatch_funcs}
    out = tools.corrections(store=_store([]), rules=f"{tmp_path}, {tmp_path}/x")
    assert out["n_clusters"] == 0
