"""The command line prints on a console whose encoding lacks a character."""

import io

from astern import __main__ as cli


def test_a_cp1252_console_does_not_crash_the_command_line(monkeypatch):
    raw = io.BytesIO()
    console = io.TextIOWrapper(raw, encoding="cp1252")
    monkeypatch.setattr(cli.sys, "stdout", console)
    monkeypatch.setattr(cli.sys, "stderr", io.TextIOWrapper(io.BytesIO(), encoding="cp1252"))
    monkeypatch.setattr(cli.cw, "dispatch", lambda *a, **k: print("a \u2192 b") or 0)
    try:
        cli.main()
    except SystemExit:
        pass
    console.flush()
    assert raw.getvalue().strip() == b"a \\u2192 b"
