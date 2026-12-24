"""Unit tests for astern.judge: command construction and loose vs strict parsing.

``claude_judge`` itself is never run here -- ``subprocess.run`` is monkeypatched so
the tests are fast, deterministic, and spend no tokens. What is under test is the
retry-avoiding contract: loose mode (the default) never builds ``--json-schema``
and never asks the CLI to retry; strict mode still does, exactly as before.
"""

from __future__ import annotations

import json
import os
import subprocess

from astern.judge import Judgment, _command, claude_judge

SCHEMA = {"type": "object", "properties": {"goal": {"type": "string"}}}


def _fake_run(payload: dict):
    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr="")

    return run


# --- _command(): the argv builder, testable without running claude -----------


def test_command_omits_json_schema_by_default():
    cmd = _command(
        claude_bin="claude",
        model="haiku",
        effort=None,
        system=None,
        schema=SCHEMA,
        strict_schema=False,
    )
    assert "--json-schema" not in cmd
    assert cmd[-2:] == ["--model", "haiku"]


def test_command_includes_json_schema_only_when_strict():
    cmd = _command(
        claude_bin="claude",
        model="haiku",
        effort=None,
        system=None,
        schema=SCHEMA,
        strict_schema=True,
    )
    assert "--json-schema" in cmd
    i = cmd.index("--json-schema")
    assert json.loads(cmd[i + 1]) == SCHEMA


def test_command_never_adds_json_schema_when_no_schema_given():
    cmd = _command(
        claude_bin="claude",
        model="haiku",
        effort=None,
        system=None,
        schema=None,
        strict_schema=True,
    )
    assert "--json-schema" not in cmd


# --- claude_judge(): loose mode is the default and never retries -------------


def test_loose_mode_never_passes_json_schema_to_the_cli(monkeypatch):
    captured = {}

    def run(cmd, **kw):
        captured["cmd"] = cmd
        payload = {
            "result": json.dumps({"goal": "g"}),
            "usage": {"input_tokens": 10, "output_tokens": 5},
            "num_turns": 1,
        }
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr="")

    monkeypatch.setattr("astern.judge.shutil.which", lambda _b: "/usr/bin/claude")
    monkeypatch.setattr("astern.judge.subprocess.run", run)
    j = claude_judge("hello", schema=SCHEMA, model="haiku")
    assert "--json-schema" not in captured["cmd"]
    assert j.data == {"goal": "g"}
    assert j.num_turns == 1


def test_loose_mode_embeds_the_schema_in_the_prompt(monkeypatch):
    captured = {}

    def run(cmd, *, input, **kw):
        captured["prompt"] = input
        payload = {
            "result": json.dumps({"goal": "g"}),
            "usage": {"input_tokens": 10, "output_tokens": 5},
            "num_turns": 1,
        }
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr="")

    monkeypatch.setattr("astern.judge.shutil.which", lambda _b: "/usr/bin/claude")
    monkeypatch.setattr("astern.judge.subprocess.run", run)
    claude_judge("hello", schema=SCHEMA, model="haiku")
    assert "hello" in captured["prompt"]
    assert json.dumps(SCHEMA, separators=(",", ":")) in captured["prompt"]


def test_loose_mode_parses_a_fenced_preambled_answer(monkeypatch):
    fenced = (
        "Sure, here you go:\n```json\n" + json.dumps({"goal": "g"}) + "\n```\nThanks!"
    )
    monkeypatch.setattr("astern.judge.shutil.which", lambda _b: "/usr/bin/claude")
    monkeypatch.setattr(
        "astern.judge.subprocess.run",
        _fake_run(
            {
                "result": fenced,
                "usage": {"input_tokens": 10, "output_tokens": 5},
                "num_turns": 1,
            }
        ),
    )
    j = claude_judge("hello", schema=SCHEMA, model="haiku")
    assert j.data == {"goal": "g"} and j.error is None


def test_loose_mode_unparseable_answer_is_an_error_but_usage_is_recorded(monkeypatch):
    monkeypatch.setattr("astern.judge.shutil.which", lambda _b: "/usr/bin/claude")
    monkeypatch.setattr(
        "astern.judge.subprocess.run",
        _fake_run(
            {
                "result": "sorry, I can't help with that",
                "usage": {"input_tokens": 42, "output_tokens": 7},
                "num_turns": 1,
            }
        ),
    )
    j = claude_judge("hello", schema=SCHEMA, model="haiku")
    assert j.error == "unparseable JSON"
    assert j.data is None
    assert j.usage["input_tokens"] == 42  # the call happened and cost tokens either way


def test_strict_mode_still_passes_json_schema_and_uses_structured_output(monkeypatch):
    captured = {}

    def run(cmd, **kw):
        captured["cmd"] = cmd
        payload = {
            "result": json.dumps({"goal": "g"}),
            "structured_output": {"goal": "g"},
            "usage": {"input_tokens": 10, "output_tokens": 5},
            "num_turns": 2,
        }
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr="")

    monkeypatch.setattr("astern.judge.shutil.which", lambda _b: "/usr/bin/claude")
    monkeypatch.setattr("astern.judge.subprocess.run", run)
    j = claude_judge("hello", schema=SCHEMA, model="haiku", strict_schema=True)
    assert "--json-schema" in captured["cmd"]
    assert j.data == {"goal": "g"}
    assert j.num_turns == 2  # the retry the strict CLI path can still take


def test_strict_mode_without_a_schema_never_adds_json_schema(monkeypatch):
    captured = {}

    def run(cmd, **kw):
        captured["cmd"] = cmd
        payload = {
            "result": "plain text",
            "usage": {"input_tokens": 5, "output_tokens": 2},
        }
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr="")

    monkeypatch.setattr("astern.judge.shutil.which", lambda _b: "/usr/bin/claude")
    monkeypatch.setattr("astern.judge.subprocess.run", run)
    j = claude_judge("hello", model="haiku", strict_schema=True)
    assert "--json-schema" not in captured["cmd"]
    assert j.data is None and j.error is None


def test_claude_not_found_is_reported_without_touching_subprocess(monkeypatch):
    monkeypatch.setattr("astern.judge.shutil.which", lambda _b: None)
    j = claude_judge("hello", schema=SCHEMA)
    assert isinstance(j, Judgment)
    assert "not found on PATH" in j.error


def _fake_claude(tmp_path):
    """A ``claude`` on PATH that answers with the folder it was run in."""
    import os
    import stat
    import sys

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "claude_fake.py"
    script.write_text(
        "import json, os, sys\n"
        "sys.stdin.read()\n"
        "print(json.dumps({'result': json.dumps({'cwd': os.getcwd()}), 'usage': {}}))\n"
    )
    if os.name == "nt":
        exe = bin_dir / "claude_fake.cmd"
        exe.write_text(f'@"{sys.executable}" "{script}" %*\n')
    else:
        exe = bin_dir / "claude_fake"
        exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return str(exe)


def test_the_judge_runs_in_its_own_folder_and_recreates_it(monkeypatch, tmp_path):
    import shutil as sh

    import astern.judge as J

    stable = tmp_path / "judge-cwd"
    monkeypatch.setattr(J, "DFLT_JUDGE_CWD", stable)
    exe = _fake_claude(tmp_path)
    j = J.claude_judge("hi", schema=SCHEMA, claude_bin=exe)
    assert j.error is None and j.data == {"cwd": str(stable.resolve())}
    sh.rmtree(stable)  # the folder vanishes between two calls of a batch
    j = J.claude_judge("hi", schema=SCHEMA, claude_bin=exe)
    assert j.error is None and stable.is_dir()


def test_a_folder_that_cannot_be_entered_is_a_failed_judgment(monkeypatch, tmp_path):
    import astern.judge as J

    exe = _fake_claude(tmp_path)

    def run(*a, **kw):
        raise FileNotFoundError(2, "No such file or directory", kw.get("cwd"))

    monkeypatch.setattr(J.subprocess, "run", run)
    j = J.claude_judge("hi", claude_bin=exe, cwd=str(tmp_path / "x"))
    assert j.data is None and "could not start" in j.error


def test_cwd_none_inherits_the_callers_folder(monkeypatch, tmp_path):
    import astern.judge as J

    seen = []

    def run(cmd, **kw):
        seen.append((cmd[0], kw.get("cwd")))
        return _fake_run({"result": "{}", "usage": {}})(cmd, **kw)

    monkeypatch.setattr(J.shutil, "which", lambda _b: "/abs/claude")
    monkeypatch.setattr(J.subprocess, "run", run)
    J.claude_judge("hello", cwd=None)
    assert seen == [("/abs/claude", None)]


# --- the environment the judge runs in ------------------------------------------


def _answering(captured):
    """A ``subprocess.run`` that records its keywords and answers a small judgment."""

    def run(cmd, **kw):
        captured.update(kw)
        payload = {"result": "ok", "usage": {"input_tokens": 1, "output_tokens": 1}}
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr="")

    return run


def test_the_judge_runs_on_the_plan_whatever_the_shell_exports(monkeypatch):
    dropped = [
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_CUSTOM_HEADERS",
        "ANTHROPIC_BEDROCK_MANTLE_BASE_URL",
        "ANTHROPIC_PROFILE",
        "AWS_BEARER_TOKEN_BEDROCK",
        "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_CODE_USE_SOME_LATER_CLOUD",
        "CLAUDE_CODE_API_BASE_URL",
        "CLAUDE_CODE_API_KEY_FILE_DESCRIPTOR",
    ]
    kept = [
        "CLAUDE_CODE_OAUTH_TOKEN",  # a plan token
        "CLAUDE_CODE_USE_POWERSHELL_TOOL",  # a feature, not a provider
        "ANTHROPIC_MODEL",
        "AWS_REGION",
        "SOME_OTHER_API_KEY",
    ]
    for name in dropped + kept:
        monkeypatch.setenv(name, "made-up")
    captured = {}
    monkeypatch.setattr("astern.judge.shutil.which", lambda _b: "/usr/bin/claude")
    monkeypatch.setattr("astern.judge.subprocess.run", _answering(captured))
    assert claude_judge("hello").error is None
    env = captured["env"]
    assert [n for n in dropped if n in env] == []
    assert [n for n in kept if n not in env] == []
    assert env["PATH"] == os.environ["PATH"]
    assert os.environ["ANTHROPIC_API_KEY"] == "made-up"  # the caller's own is untouched
