"""uptriage error hierarchy. Each error carries its CLI exit code (plan 03 section 6.3)."""

from __future__ import annotations


class UptriageError(Exception):
    """Base class for all uptriage errors."""

    exit_code = 1


class EnvironmentUnsupported(UptriageError):
    """apt missing, python3-apt missing, or Python < 3.12."""

    exit_code = 3


class PermissionRequired(UptriageError):
    """A root-requiring operation was invoked without root."""

    exit_code = 4


class LockBusy(UptriageError):
    """dpkg/apt lock held, Dashboard updating, or another uptriage running."""

    exit_code = 23


class GateBlocked(UptriageError):
    """A critical gate blocked the operation."""

    exit_code = 20


class PostBootBlocked(GateBlocked):
    """The target kernel cannot be verified after a completed platform batch."""


class BackendError(UptriageError):
    """A discovery backend failed."""

    exit_code = 1


class ConfigError(UptriageError):
    """Configuration file invalid or unsafe."""

    exit_code = 1


class RemovalRequired(BackendError):
    """apt simulation reports that packages would need to be removed."""
