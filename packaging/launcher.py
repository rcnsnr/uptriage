#!/usr/bin/python3 -IB
"""Load the packaged application and TUI from private, root-owned paths."""

import os
import sys


def main() -> int:
    # Textual and python-apt have environment-controlled extensions and configuration.
    for name in tuple(os.environ):
        if name in {"APT_CONFIG", "TEXTUAL"} or name.startswith("TEXTUAL_"):
            del os.environ[name]
    sys.path[:0] = ["/usr/lib/uptriage/app", "/usr/lib/uptriage/vendor"]

    from uptriage.cli import main as cli

    return cli()


if __name__ == "__main__":
    raise SystemExit(main())
