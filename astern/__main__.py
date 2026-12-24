"""``astern`` command line: ``cw`` over the functions :mod:`astern.tools` exposes."""

import sys

import cw

from astern.tools import _dispatch_config, _dispatch_funcs


def _print_any_character():
    """Escape what the console's encoding lacks (cp1252 has no arrow) instead of crashing."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure and stream.errors == "strict":  # a handler the user chose stays
            reconfigure(errors="backslashreplace")


def main():
    _print_any_character()
    raise SystemExit(cw.dispatch(_dispatch_funcs, config=_dispatch_config))


if __name__ == "__main__":
    main()
