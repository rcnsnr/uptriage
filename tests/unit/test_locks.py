"""Lock holder discovery from a synthetic /proc tree (T2.2)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from uptriage.apply.preflight import check_package_locks
from uptriage.backends.dashboard import DASHBOARD_EXECUTABLE, dashboard_update
from uptriage.backends.locks import LockHolder, lock_holders, process_chain
from uptriage.backends.system import FsRoot
from uptriage.errors import GateBlocked, LockBusy


def _write(fs: FsRoot, path: str, text: str) -> None:
    target = fs.path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _process(fs: FsRoot, pid: int, parent: int, cmdline: str, name: str = "proc") -> None:
    _write(fs, f"/proc/{pid}/cmdline", cmdline)
    _write(fs, f"/proc/{pid}/status", f"Name:\t{name}\nPPid:\t{parent}\n")


def _lock_line(fs: FsRoot, lock: str, pid: int) -> str:
    target = fs.path(lock)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.touch()
    info = target.stat()
    device = f"{os.major(info.st_dev):x}:{os.minor(info.st_dev):x}:{info.st_ino}"
    return f"1: POSIX ADVISORY WRITE {pid} {device} 0 EOF\n"


def test_no_locks_is_free(tmp_path: Path) -> None:
    fs = FsRoot(tmp_path)
    assert lock_holders(fs) is None
    _write(fs, "/proc/locks", "1: FLOCK ADVISORY WRITE 9 fd:01:1 0 EOF\n2: -> FLOCK x\n")
    assert lock_holders(fs) == []
    check_package_locks(fs)


def test_dashboard_update_chain_is_recognized(tmp_path: Path) -> None:
    fs = FsRoot(tmp_path)
    _process(fs, 300, 200, "/usr/bin/dpkg\0--configure\0")
    _process(fs, 200, 100, "/usr/bin/apt-get\0install\0")
    _process(fs, 100, 1, f"{DASHBOARD_EXECUTABLE}\0--serve\0")
    _process(fs, 1, 0, "", name="systemd")
    _write(fs, "/proc/locks", _lock_line(fs, "/var/lib/dpkg/lock-frontend", 300))
    holders = lock_holders(fs)
    assert holders == [
        LockHolder(
            "/var/lib/dpkg/lock-frontend",
            300,
            ("/usr/bin/dpkg", "/usr/bin/apt-get", DASHBOARD_EXECUTABLE, "[systemd]"),
        )
    ]
    assert dashboard_update(holders) == holders[0]
    with pytest.raises(LockBusy, match=r"held by PID 300 \(DGX Dashboard update in progress\)"):
        check_package_locks(fs)


def test_other_holders_and_loops(tmp_path: Path) -> None:
    fs = FsRoot(tmp_path)
    _process(fs, 50, 51, "/usr/bin/unattended-upgrade\0")
    _process(fs, 51, 50, "/usr/bin/python3\0")
    assert process_chain(fs, 50) == ("/usr/bin/unattended-upgrade", "/usr/bin/python3")
    assert process_chain(fs, 77) == ("?",)
    lines = _lock_line(fs, "/var/lib/apt/lists/lock", 50) + "1: POSIX ADVISORY WRITE x a:b:c\n"
    _write(fs, "/proc/locks", lines + "1: POSIX ADVISORY WRITE 5 zz:01:1 0 EOF\n")
    holders = lock_holders(fs)
    assert holders is not None and dashboard_update(holders) is None
    with pytest.raises(LockBusy, match=r"lists/lock is held by PID 50$"):
        check_package_locks(fs)


def test_unreadable_proc_locks_blocks_apply(tmp_path: Path) -> None:
    with pytest.raises(GateBlocked, match="cannot inspect"):
        check_package_locks(FsRoot(tmp_path))
