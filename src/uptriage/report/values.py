"""Shared rendering of values that could not be read (plan 10 A4).

An unreadable value is never shown bare: it is an em dash followed by the reason.
"""

from __future__ import annotations

UNAVAILABLE = "—"


def unavailable(reason: str) -> str:
    return f"{UNAVAILABLE} ({reason})"
