"""Package-manager lock holders, discovered without root (plan 03 section 5.4).

Each lock file's device and inode are matched against /proc/locks, which any
user can read. The holder's parent chain comes from /proc/<pid>/status.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from uptriage.backends.system import FsRoot

LOCK_FILES = (
    "/var/lib/dpkg/lock-frontend",
    "/var/lib/dpkg/lock",
    "/var/lib/apt/lists/lock",
    "/var/cache/apt/archives/lock",
)
_LOCK_FIELDS = 6
_DEVICE_FIELDS = 3
_MAX_CHAIN = 16


@dataclass(frozen=True, slots=True)
class LockHolder:
    path: str
    pid: int
    chain: tuple[str, ...]  # executable of the holder, then of each parent process


def _lock_inodes(fs: FsRoot) -> dict[tuple[int, int, int], str]:
    files: dict[tuple[int, int, int], str] = {}
    for lock_file in LOCK_FILES:
        try:
            info = fs.path(lock_file).stat()
        except OSError:
            continue
        files[(os.major(info.st_dev), os.minor(info.st_dev), info.st_ino)] = lock_file
    return files


def _executable(fs: FsRoot, pid: int) -> str:
    raw = fs.read_text(f"/proc/{pid}/cmdline") or ""
    name = raw.split("\0", 1)[0].strip()
    if name:
        return name
    for line in (fs.read_text(f"/proc/{pid}/status") or "").splitlines():
        if line.startswith("Name:"):
            return f"[{line.partition(':')[2].strip()}]"
    return "?"


def _parent(fs: FsRoot, pid: int) -> int | None:
    for line in (fs.read_text(f"/proc/{pid}/status") or "").splitlines():
        if line.startswith("PPid:"):
            value = line.partition(":")[2].strip()
            return int(value) if value.isdecimal() else None
    return None


def process_chain(fs: FsRoot, pid: int) -> tuple[str, ...]:
    """Return executables from ``pid`` up to init, bounded and loop-safe."""
    chain: list[str] = []
    seen: set[int] = set()
    current: int | None = pid
    while current and current not in seen and len(chain) < _MAX_CHAIN:
        seen.add(current)
        chain.append(_executable(fs, current))
        current = _parent(fs, current)
    return tuple(chain)


def lock_holders(fs: FsRoot) -> list[LockHolder] | None:
    """Return the processes holding package-manager locks, or None if unknown."""
    inventory = fs.read_text("/proc/locks")
    if inventory is None:
        return None
    files = _lock_inodes(fs)
    holders: list[LockHolder] = []
    for line in inventory.splitlines():
        fields = line.split()
        if len(fields) < _LOCK_FIELDS or fields[1] == "->":
            continue
        device = fields[5].split(":")
        if len(device) != _DEVICE_FIELDS or not fields[4].isdecimal():
            continue
        try:
            key = (int(device[0], 16), int(device[1], 16), int(device[2]))
        except ValueError:
            continue
        if key in files:
            pid = int(fields[4])
            holders.append(LockHolder(files[key], pid, process_chain(fs, pid)))
    return holders
