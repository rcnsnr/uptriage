"""Validation for package names and versions.

Everything passed to apt-get as ``pkg=ver`` must pass both checks.
The patterns intentionally exclude whitespace, shell metacharacters and
leading dashes, so a malicious or corrupted value can never become an
extra apt option or a second command.
"""

from __future__ import annotations

import re

# Debian binary package name, optionally with an architecture qualifier.
# Used with fullmatch(): no anchors; a trailing newline can never sneak past.
PACKAGE_NAME_RE = re.compile(r"[a-z0-9][a-z0-9+.\-]+(:[a-z0-9\-]+)?")

# Debian version characters (epoch and revision included). Must start with an
# alphanumeric so a value can never be mistaken for an apt option.
VERSION_RE = re.compile(r"[0-9A-Za-z][0-9A-Za-z.+~:\-]*")

_MAX_NAME = 128
_MAX_VERSION = 256


def package_name(value: str) -> str:
    """Return the validated package name or raise ValueError."""
    if not value or len(value) > _MAX_NAME or not PACKAGE_NAME_RE.fullmatch(value):
        raise ValueError(f"invalid package name: {value!r}")
    return value


def version(value: str) -> str:
    """Return the validated version string or raise ValueError."""
    if not value or len(value) > _MAX_VERSION or not VERSION_RE.fullmatch(value):
        raise ValueError(f"invalid version string: {value!r}")
    return value


def package_version_pair(name: str, ver: str) -> str:
    """Validate both and return the ``name=version`` apt argument."""
    return f"{package_name(name)}={version(ver)}"


def is_valid_package_name(value: str) -> bool:
    try:
        package_name(value)
    except ValueError:
        return False
    return True


def is_valid_version(value: str) -> bool:
    try:
        version(value)
    except ValueError:
        return False
    return True
