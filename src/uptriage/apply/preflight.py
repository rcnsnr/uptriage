"""Host checks required immediately before a package transaction."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from uptriage.backends.apt_sim import check_dependencies
from uptriage.backends.system import FsRoot
from uptriage.errors import GateBlocked, LockBusy
from uptriage.util.proc import Runner

_LOCK_FILES = (
    "/var/lib/dpkg/lock-frontend",
    "/var/lib/dpkg/lock",
    "/var/lib/apt/lists/lock",
    "/var/cache/apt/archives/lock",
)
_LOCK_FIELDS = 6
_DEVICE_FIELDS = 3


def check_package_locks(fs: FsRoot) -> None:
    inventory = fs.read_text("/proc/locks")
    if inventory is None:
        raise GateBlocked("G-LOCK: cannot inspect package-manager locks")
    files: dict[tuple[int, int, int], str] = {}
    for lock_file in _LOCK_FILES:
        try:
            info = fs.path(lock_file).stat()
        except FileNotFoundError:
            continue
        files[(os.major(info.st_dev), os.minor(info.st_dev), info.st_ino)] = lock_file
    for line in inventory.splitlines():
        fields = line.split()
        if len(fields) < _LOCK_FIELDS or fields[1] == "->":
            continue
        device = fields[5].split(":")
        if len(device) != _DEVICE_FIELDS:
            continue
        major, minor, inode = device
        key = (int(major, 16), int(minor, 16), int(inode))
        if key in files:
            raise LockBusy(f"G-LOCK: {files[key]} is held by PID {fields[4]}")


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
