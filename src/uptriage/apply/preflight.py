"""Host checks required immediately before a package transaction."""

from __future__ import annotations

import shutil
from pathlib import Path

from uptriage.backends.apt_sim import check_dependencies
from uptriage.backends.dashboard import dashboard_update
from uptriage.backends.locks import lock_holders
from uptriage.backends.system import FsRoot
from uptriage.errors import GateBlocked, LockBusy
from uptriage.util.proc import Runner


def check_package_locks(fs: FsRoot) -> None:
    holders = lock_holders(fs)
    if holders is None:
        raise GateBlocked("G-LOCK: cannot inspect package-manager locks")
    if not holders:
        return
    dashboard = dashboard_update(holders)
    holder = dashboard or holders[0]
    owner = " (DGX Dashboard update in progress)" if dashboard else ""
    raise LockBusy(f"G-LOCK: {holder.path} is held by PID {holder.pid}{owner}")


def dpkg_is_clean(runner: Runner) -> bool:
    result = runner.run(["/usr/bin/dpkg", "--audit"], timeout=30)
    return result.returncode == 0 and not result.stdout.strip() and not result.stderr.strip()


def check_disk_space(fs: FsRoot, *, min_free_mb: int, download_size: int) -> None:
    minimum = max(min_free_mb * 1024 * 1024, download_size * 5 // 2)
    for path in (fs.root, fs.path("/var/cache/apt/archives")):
        if shutil.disk_usage(Path(path)).free < minimum:
            raise GateBlocked(f"G-DISK: insufficient space at {path}")


def check_host(fs: FsRoot, runner: Runner, *, min_free_mb: int, download_size: int) -> None:
    check_package_locks(fs)
    if not dpkg_is_clean(runner):
        raise GateBlocked("G-DPKG: dpkg reports unfinished package operations")
    if not check_dependencies(runner):
        raise GateBlocked("G-DPKG: APT reports inconsistent dependencies")
    check_disk_space(fs, min_free_mb=min_free_mb, download_size=download_size)
