"""What astern asks of other packages, checked against the installed ones.

Each test skips when its provider is not installed. A failure means the provider
changed something astern calls: ``whenthen``'s command line, ``xa sync``, or
``openloops.egress.scrub``.
"""

import subprocess
import sys

import pytest

from astern import refresh


def test_whenthen_takes_the_schedule_astern_installs(tmp_path, monkeypatch):
    pytest.importorskip("whenthen")
    monkeypatch.setenv("WHENTHEN_DATA_DIR", str(tmp_path / "whenthen"))
    monkeypatch.setattr(refresh.shutil, "which", lambda name: None)  # this interpreter's
    # a dry run: the intents are written to the scratch folder, no job and no clock
    done = refresh.install_schedule(source="a-session", quote="the words", dry_run=True)
    for key in (refresh.INTENT_KEY, refresh.IMPROVE_KEY):
        assert done[key]["echo"] and done[key]["next"]


def test_xa_has_the_sync_command_astern_runs():
    pytest.importorskip("xa")
    help_text = subprocess.run(
        [sys.executable, "-m", "xa", "sync", "--help"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "--force" in help_text


def test_scrub_rewrites_text_and_refuses_credentials():
    egress = pytest.importorskip("openloops.egress")
    assert egress.scrub("plain words", where="candidate-1") == "plain words"
    credential = "AKIA" + "ABCDEFGHIJKLMNOP"  # assembled, so no scanner reads one here
    with pytest.raises(egress.CredentialFound):
        egress.scrub(f"key {credential}", where="candidate-1")
