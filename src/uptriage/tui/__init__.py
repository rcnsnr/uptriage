"""Entry point for the default terminal interface."""

from __future__ import annotations

import argparse
import os
import sys

from uptriage.errors import ConfigError, EnvironmentUnsupported


def cmd_tui(args: argparse.Namespace) -> int:
    """Run the terminal interface when its optional dependency is installed."""
    try:
        from uptriage.tui.app import UpdateTriageApp
    except ModuleNotFoundError as exc:
        if exc.name not in {"textual", "rich"}:
            raise
        raise EnvironmentUnsupported(
            "the terminal UI needs Textual. In a virtual environment with system site "
            "packages, run: python -m pip install '.[tui]'. For a CLI scan, use uptriage --no-tui."
        ) from exc

    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ConfigError(
            "the terminal UI needs an interactive terminal; use uptriage --no-tui or an "
            "explicit command like plan in scripts"
        )

    from uptriage.commands import gather_snapshot

    can_apply = os.geteuid() == 0 and args.profile in (None, "auto")
    snapshot = gather_snapshot(args, trusted_builtin=can_apply)
    return UpdateTriageApp(args, snapshot).run() or 0
