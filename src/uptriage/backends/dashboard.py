"""Recognize a running DGX Dashboard update from package-manager lock holders."""

from __future__ import annotations

from uptriage.backends.locks import LockHolder

DASHBOARD_EXECUTABLE = "/opt/nvidia/dgx-dashboard/dashboard-admin"


def dashboard_update(
    holders: list[LockHolder], executable: str = DASHBOARD_EXECUTABLE
) -> LockHolder | None:
    """Return the lock holder started by the Dashboard admin service, if any."""
    return next((holder for holder in holders if executable in holder.chain), None)
