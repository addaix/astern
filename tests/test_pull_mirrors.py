"""Tests for ``astern.sources.pull_mirrors``: xa decides staleness; astern only backs off after a failure."""

from __future__ import annotations

import subprocess
import time

import pytest

from astern import sources


@pytest.fixture
def xa(monkeypatch, tmp_path):
    """A fake ``xa`` on PATH recording its calls; ``.rc`` / ``.timeout`` steer the next one."""
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr("shutil.which", lambda name: "/fake/xa")

    class Fake:
        rc, timeout, calls = 0, False, []

    def run(argv, **kw):
        Fake.calls.append(argv)
        if Fake.timeout:
            raise subprocess.TimeoutExpired(argv, kw.get("timeout"))
        return subprocess.CompletedProcess(argv, Fake.rc, "ok", "")

    monkeypatch.setattr(subprocess, "run", run)
    Fake.calls = []
    Fake.rc, Fake.timeout = 0, False
    return Fake


def test_successful_pulls_are_never_throttled_here(xa):
    """xa's own marker decides which hosts are stale, so every call reaches xa."""
    assert sources.pull_mirrors()["pulled"] is True
    assert sources.pull_mirrors()["pulled"] is True
    assert len(xa.calls) == 2
    assert not sources._pull_failed_stamp().exists()


def test_a_failure_backs_off_then_a_later_call_retries(xa):
    xa.rc = 1
    assert sources.pull_mirrors()["pulled"] is False
    r = sources.pull_mirrors()
    assert r["pulled"] is False and "failed" in r["reason"] and len(xa.calls) == 1
    old = time.time() - sources.DFLT_PULL_MIN_INTERVAL - 1
    import os

    os.utime(sources._pull_failed_stamp(), (old, old))
    xa.rc = 0
    assert sources.pull_mirrors()["pulled"] is True and len(xa.calls) == 2
    assert not sources._pull_failed_stamp().exists()  # a success clears the backoff


def test_a_timeout_backs_off_too(xa):
    xa.timeout = True
    assert "timed out" in sources.pull_mirrors()["reason"]
    assert "failed" in sources.pull_mirrors()["reason"] and len(xa.calls) == 1


def test_force_ignores_the_backoff_and_reaches_xa_with_force(xa):
    xa.rc = 1
    sources.pull_mirrors()
    xa.rc = 0
    assert sources.pull_mirrors(force=True)["pulled"] is True
    assert xa.calls[-1][-1] == "--force"


def test_without_xa_nothing_happens(monkeypatch, tmp_path):
    monkeypatch.setenv("ASTERN_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert sources.pull_mirrors() == {"pulled": False, "reason": "xa not on PATH"}
