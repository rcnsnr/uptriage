"""Logging setup. Human-readable on TTY, plain lines for journald.

Privacy rule (plan 03 section 10): logs must never contain serial numbers,
UUIDs, MAC addresses or user names. Backends are responsible for not
passing such values in the first place.
"""

from __future__ import annotations

import logging
import sys

_state = {"initialized": False}


def setup(*, verbose: bool = False, quiet: bool = False) -> None:
    if _state["initialized"]:
        return
    level = logging.WARNING
    if verbose:
        level = logging.DEBUG
    elif quiet:
        level = logging.ERROR
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger("uptriage")
    root.addHandler(handler)
    root.setLevel(level)
    root.propagate = False
    _state["initialized"] = True


def get(name: str) -> logging.Logger:
    return logging.getLogger(f"uptriage.{name}")
