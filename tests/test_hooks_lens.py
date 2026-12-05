"""Tests for the ``hooks`` lens: turn records' hook observations, the lens, its report.

The record shapes are the ones Claude Code writes today (``stop_hook_summary`` system
lines, ``hook_*`` attachments), cut down to the fields the lens reads.
"""

from astern import report as R
from astern.lenses.hooks import hook_label, hooks
from astern.store import MemoryStore
from astern.turns import iter_turns, session_meta

STOP_CMD = '[ -f "$HOME/.claude/hooks/landed.py" ] && /usr/bin/python3 "$HOME/.claude/hooks/landed.py" || true'
POST_CMD = '[ -f "$HOME/.claude/hooks/fe_recall.py" ] && /usr/bin/python3 "$HOME/.claude/hooks/fe_recall.py" || true'


def _user(n, text="do it"):
    return {
        "type": "user",
        "uuid": f"u{n}",
        "sessionId": "s",
        "cwd": "/p/x",
        "timestamp": f"2026-12-0{n}T10:00:00Z",
        "message": {"role": "user", "content": text},
    }


def _asst(n, *tools, text_=None):
    blocks = [
        {"type": "tool_use", "id": f"t{n}{i}", "name": "Bash", "input": {"command": c}}
        for i, c in enumerate(tools)
    ]
    if text_:
        blocks.append({"type": "text", "text": text_})
    return {
        "type": "assistant",
        "uuid": f"a{n}{len(tools)}",
        "sessionId": "s",
        "message": {
            "id": f"m{n}{len(tools)}",
            "model": "x",
            "usage": {},
            "content": blocks,
        },
    }


def _stop_summary(n, *commands):
    return {
        "type": "system",
        "subtype": "stop_hook_summary",
        "timestamp": f"2026-12-0{n}T10:05:00Z",
        "hookInfos": [{"command": c, "durationMs": 5} for c in commands],
    }


def _attach(n, typ, **fields):
    return {
        "type": "attachment",
        "uuid": f"x{n}{typ}",
        "timestamp": f"2026-12-0{n}T10:03:00Z",
        "attachment": {"type": typ, **fields},
    }


def _blocked(n, text):
    return _attach(
        n,
        "hook_blocking_error",
        hookName="Stop",
        hookEvent="Stop",
        blockingError={"blockingError": text, "command": STOP_CMD},
    )


def _run(records):
    return session_meta(records), list(iter_turns(records))


def test_turn_records_carry_what_the_hooks_did():
    records = [
        _user(1),
        _asst(1, "ls"),
        _attach(
            1,
            "hook_success",
            hookName="PostToolUse:Write",
            hookEvent="PostToolUse",
            toolUseID="t10",
            command=POST_CMD,
            exitCode=0,
            durationMs=7,
        ),
        _attach(
            1,
            "hook_additional_context",
            hookName="PostToolUse:Write",
            hookEvent="PostToolUse",
            toolUseID="t10",
            content=["read the skill"],
        ),
        _blocked(1, "Before you stop: land it. Run `priv tidy --apply`"),
        _stop_summary(1, STOP_CMD, "crowsnest hook stop"),
    ]
    (turn,) = [t for t in iter_turns(records)]
    kinds = [(h["kind"], h["event"]) for h in turn["hooks"]]
    assert ("fired", "PostToolUse") in kinds and ("blocked", "Stop") in kinds
    assert kinds.count(("fired", "Stop")) == 2
    success = next(h for h in turn["hooks"] if h["event"] == "PostToolUse")
    assert success["context"] == "read the skill" and success["pos"] == 1
    # context merged into its success line, not counted twice
    assert not [h for h in turn["hooks"] if h["kind"] == "context"]


def test_a_transcript_without_hooks_has_none_and_no_finding():
    session, turns = _run([_user(1), _asst(1, "ls", text_="done")])
    assert turns[0]["hooks"] == [] and hooks(session, turns) == []


def test_lens_tallies_per_hook_and_dates_it():
    records = [
        _user(1), _asst(1, "ls"), _blocked(1, "x"), _stop_summary(1, STOP_CMD),
        _user(2), _asst(2, "pwd"), _stop_summary(2, STOP_CMD),
    ]  # fmt: skip
    session, turns = _run(records)
    (f, *_) = hooks(session, turns)
    row = f["evidence"]["hooks"]["landed.py"]
    assert (row["fired"], row["blocked"], row["event"]) == (2, 1, "Stop")
    assert row["first"] < row["last"]


def test_a_non_stop_block_counts_as_seen_too():
    block = _attach(1, "hook_blocking_error", hookName="PreToolUse:Bash", hookEvent="PreToolUse",
                    blockingError={"blockingError": "no", "command": "guard.py"})  # fmt: skip
    session, turns = _run([_user(1), _asst(1, "rm x"), block])
    row = hooks(session, turns)[0]["evidence"]["hooks"]["guard.py"]
    assert (row["fired"], row["blocked"]) == (1, 1)


def test_acted_when_the_named_command_reappears_after_the_block():
    msg = "Land it: run `priv branches tidy --repo x --apply` first."
    followed = [
        _user(1),
        _asst(1, "ls"),
        _blocked(1, msg),
        _asst(1, "priv branches tidy --repo x --apply"),
    ]
    session, turns = _run(followed)
    block = [f for f in hooks(session, turns) if f["kind"] == "hook_block"][0]
    assert block["evidence"]["acted"] is True and block["label"] == "landed.py"


def test_not_acted_when_only_an_earlier_call_matches_or_nothing_does():
    msg = "Run `priv branches tidy --apply`."
    earlier = [_user(1), _asst(1, "priv branches tidy --apply"), _blocked(1, msg)]
    session, turns = _run(earlier)
    assert [f for f in hooks(session, turns) if f["kind"] == "hook_block"][0]["evidence"][
        "acted"
    ] is False
    ignored = [
        _user(1),
        _asst(1, "ls"),
        _blocked(1, msg),
        _asst(1, "echo hi"),
        _user(2),
        _asst(2, "pwd"),
    ]
    session, turns = _run(ignored)
    assert [f for f in hooks(session, turns) if f["kind"] == "hook_block"][0]["evidence"][
        "acted"
    ] is False


def test_acted_is_unknown_when_the_message_names_nothing():
    session, turns = _run([_user(1), _asst(1, "ls"), _blocked(1, "stop and think")])
    assert [f for f in hooks(session, turns) if f["kind"] == "hook_block"][0]["evidence"][
        "acted"
    ] is None


def test_hook_label_prefers_the_script_name():
    assert hook_label(STOP_CMD) == "landed.py"
    assert hook_label("crowsnest hook stop") == "crowsnest hook stop"
    assert hook_label("", "PostToolUse:Write") == "PostToolUse:Write"


def test_report_counts_sessions_and_lists_registered_but_unseen_hooks():
    store = MemoryStore()
    fbs = {}
    for sid, blocks in (("s1", 2), ("s2", 0)):
        records = [_user(1), _asst(1, "ls")]
        records += [_blocked(1, "Run `priv tidy --apply`") for _ in range(blocks)]
        records += [_stop_summary(1, STOP_CMD)]
        session, turns = _run(records)
        session = {**session, "session_id": sid}
        fbs[sid] = hooks(session, turns)
        store.sessions[sid] = {"title": sid}
    agg = R.aggregate("hooks", fbs, store=store)
    (row,) = agg["hooks"]
    assert (row["hook"], row["fired"], row["blocked"], row["sessions"]) == (
        "landed.py",
        2,
        2,
        2,
    )
    assert row["not_acted"] == 2 and row["acted"] == 0
    reg = {"landed.py": "Stop", "never_runs.py": "PreToolUse"}
    agg2, text = R._hooks_report(fbs, store, 20, registered=reg)
    assert agg2["registered_never_seen"] == [
        {"hook": "never_runs.py", "event": "PreToolUse"}
    ]
    assert "`landed.py`" in text and "never_runs.py" in text


def test_registered_hooks_are_read_from_a_settings_file(tmp_path):
    import json

    f = tmp_path / "settings.json"
    f.write_text(
        json.dumps(
            {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": STOP_CMD}]}]}}
        )
    )
    assert R._registered_hooks([f, tmp_path / "missing.json"]) == {"landed.py": "Stop"}
