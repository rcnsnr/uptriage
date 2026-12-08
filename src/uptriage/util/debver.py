"""Debian version comparison.

Uses the same comparison as APT through the required python3-apt dependency.
"""

from __future__ import annotations

try:
    import apt_pkg

    _HAS_APT_PKG = True
except ImportError:  # pragma: no cover - non-Debian dev machines
    _HAS_APT_PKG = False


def compare(a: str, b: str) -> int:
    """Return negative if a < b, zero if equal, positive if a > b."""
    if not _HAS_APT_PKG:
        raise RuntimeError("apt_pkg (python3-apt) is required for version comparison")
    try:
        return int(apt_pkg.version_compare(a, b))
    except ValueError as exc:
        if str(exc) != "_system not initialized":
            raise
        apt_pkg.init()
        return int(apt_pkg.version_compare(a, b))
