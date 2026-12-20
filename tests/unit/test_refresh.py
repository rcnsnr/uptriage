"""`scan --refresh`: lock-aware APT list updates (T4.3). apt-get update never runs in tests."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import Mock

import pytest

from uptriage import commands
from uptriage.backends.apt_sim import parse_simulation
from uptriage.backends.gpu import GpuInfo
from uptriage.backends.system import DashboardInfo, FsRoot, OsRelease, SystemInfo
from uptriage.cli import main
from uptriage.context import Config, RunContext
from uptriage.util import proc
from uptriage.util.proc import ProcResult


def _write(fs: FsRoot, path: str, text: str) -> None:
    target = fs.path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _lock_line(fs: FsRoot, lock: str, pid: int) -> str:
    target = fs.path(lock)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.touch()
    info = target.stat()
    device = f"{os.major(info.st_dev):x}:{os.minor(info.st_dev):x}:{info.st_ino}"
    return f"1: POSIX ADVISORY WRITE {pid} {device} 0 EOF\n"


def _context(tmp_path: Path, **config_overrides) -> RunContext:
    config = Config(**config_overrides)
    return RunContext(False, config, tmp_path)


def _unlocked_fs(tmp_path: Path) -> None:
    fs = FsRoot(tmp_path)
    _write(fs, "/proc/locks", "1: FLOCK ADVISORY WRITE 9 fd:01:1 0 EOF\n")


def test_refresh_runs_apt_update_when_unlocked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _unlocked_fs(tmp_path)
    calls = []
    monkeypatch.setattr(
        proc, "refresh_apt_lists", lambda: calls.append(1) or ProcResult((), 0, "", "")
    )
    outcome = commands._refresh_lists(_context(tmp_path))
    assert outcome.status == "ok"
    assert calls == [1]


def test_refresh_skipped_when_lock_held(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fs = FsRoot(tmp_path)
    _write(fs, "/proc/300/cmdline", "/usr/bin/apt-get\0install\0")
    _write(fs, "/proc/300/status", "Name:\tapt-get\nPPid:\t1\n")
    _write(fs, "/proc/1/cmdline", "")
    _write(fs, "/proc/1/status", "Name:\tsystemd\nPPid:\t0\n")
    _write(fs, "/proc/locks", _lock_line(fs, "/var/lib/apt/lists/lock", 300))

    def _forbidden():
        raise AssertionError("apt-get update must not run while the lock is held")

    monkeypatch.setattr(proc, "refresh_apt_lists", _forbidden)
    outcome = commands._refresh_lists(_context(tmp_path))
    assert outcome.status == "skipped-lock"
    assert "held by PID 300" in outcome.detail


def test_refresh_skipped_when_locks_uninspectable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(proc, "refresh_apt_lists", lambda: ProcResult((), 0, "", ""))
    outcome = commands._refresh_lists(_context(tmp_path))  # no /proc/locks at all
    assert outcome.status == "skipped-lock"
    assert "cannot inspect" in outcome.detail


def test_refresh_skipped_by_timer_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _unlocked_fs(tmp_path)
    monkeypatch.setenv("INVOCATION_ID", "test-invocation")
    monkeypatch.setattr(
        proc, "refresh_apt_lists", lambda: (_ for _ in ()).throw(AssertionError("must not run"))
    )
    outcome = commands._refresh_lists(_context(tmp_path, refresh_in_timer=False))
    assert outcome.status == "skipped-config"


def test_refresh_runs_interactively_despite_timer_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _unlocked_fs(tmp_path)
    monkeypatch.delenv("INVOCATION_ID", raising=False)
    monkeypatch.setattr(proc, "refresh_apt_lists", lambda: ProcResult((), 0, "", ""))
    outcome = commands._refresh_lists(_context(tmp_path, refresh_in_timer=False))
    assert outcome.status == "ok"  # an explicit interactive --refresh always refreshes


def test_refresh_failure_is_reported_not_raised(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _unlocked_fs(tmp_path)
    monkeypatch.setattr(
        proc, "refresh_apt_lists", lambda: ProcResult((), 100, "", "E: mirror unreachable")
    )
    outcome = commands._refresh_lists(_context(tmp_path))
    assert outcome.status == "failed"
    assert "mirror unreachable" in outcome.detail


def test_scan_refresh_requires_root(capsys: pytest.CaptureFixture[str]) -> None:
    if os.geteuid() == 0:
        pytest.skip("host user is root")
    assert main(["scan", "--refresh"]) == 4
    assert "require root" in capsys.readouterr().err


def _patch_scan_backends(monkeypatch: pytest.MonkeyPatch, context: RunContext) -> None:
    os_data = OsRelease("ubuntu", "24.04", "noble")
    host = SystemInfo({}, os_data, {}, "7.0.0-1000", (), None, None, None, "x86_64")
    metadata = Mock()
    metadata.upgradable.return_value = []
    metadata.holds.return_value = set()
    monkeypatch.setattr(commands, "_check_environment", Mock())
    monkeypatch.setattr(commands.RunContext, "create", Mock(return_value=context))
    monkeypatch.setattr(commands, "PythonAptMetaSource", Mock(return_value=metadata))
    monkeypatch.setattr(
        commands, "simulate_dist_upgrade", Mock(return_value=parse_simulation("", "", 0))
    )
    monkeypatch.setattr(commands.system_backend, "collect", Mock(return_value=host))
    monkeypatch.setattr(
        commands.system_backend, "query_dashboard", Mock(return_value=DashboardInfo(True, True))
    )
    monkeypatch.setattr(commands.gpu_backend, "query_gpu", Mock(return_value=GpuInfo(None, None)))


def test_scan_refresh_lock_busy_exits_23_and_notes_report(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(commands, "_is_root", lambda: True)
    fs = FsRoot(tmp_path)
    _write(fs, "/proc/300/cmdline", "/usr/bin/dpkg\0")
    _write(fs, "/proc/300/status", "Name:\tdpkg\nPPid:\t1\n")
    _write(fs, "/proc/1/cmdline", "")
    _write(fs, "/proc/1/status", "Name:\tsystemd\nPPid:\t0\n")
    _write(fs, "/proc/locks", _lock_line(fs, "/var/lib/dpkg/lock-frontend", 300))
    _patch_scan_backends(monkeypatch, _context(tmp_path))
    monkeypatch.setattr(
        proc, "refresh_apt_lists", lambda: (_ for _ in ()).throw(AssertionError("must not run"))
    )
    import json

    assert main(["--format", "json", "scan", "--refresh"]) == 23
    report = json.loads(capsys.readouterr().out)
    assert report["refresh"]["status"] == "skipped-lock"
    assert "held by PID 300" in report["refresh"]["detail"]


def test_scan_refresh_success_records_outcome(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(commands, "_is_root", lambda: True)
    _unlocked_fs(tmp_path)
    _patch_scan_backends(monkeypatch, _context(tmp_path))
    monkeypatch.setattr(proc, "refresh_apt_lists", lambda: ProcResult((), 0, "", ""))
    import json

    assert main(["--format", "json", "scan", "--refresh"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["refresh"]["status"] == "ok"


def test_scan_without_refresh_has_no_outcome(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _patch_scan_backends(monkeypatch, _context(tmp_path))
    import json

    assert main(["--format", "json", "scan"]) == 0
    assert json.loads(capsys.readouterr().out)["refresh"] is None


def test_state_round_trip_preserves_refresh(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from uptriage.model import HostSummary, RefreshOutcome, ScanReport
    from uptriage.report.state import report_from_dict

    report = ScanReport(
        "0.3.0",
        datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        HostSummary("generic", "x86", "ubuntu", "noble", "6.8"),
        refresh=RefreshOutcome("skipped-lock", "held by PID 5"),
    )
    restored = report_from_dict(report.to_dict())
    assert restored.refresh is not None
    assert restored.refresh.status == "skipped-lock"
    assert restored.refresh.detail == "held by PID 5"
    assert report_from_dict(report.to_dict() | {"refresh": None}).refresh is None


def test_scan_refresh_write_state_stores_outcome(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(commands, "_is_root", lambda: True)
    _unlocked_fs(tmp_path)
    _patch_scan_backends(monkeypatch, _context(tmp_path))
    monkeypatch.setattr(proc, "refresh_apt_lists", lambda: ProcResult((), 0, "", ""))
    import json

    assert main(["scan", "--refresh", "--write-state", "--quiet"]) == 0
    capsys.readouterr()
    state = json.loads((tmp_path / "var/lib/uptriage/state.json").read_text())
    assert state["refresh"]["status"] == "ok"


def test_implicit_no_tui_scan_has_all_scan_attributes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`uptriage --no-tui` dispatches to scan with parser defaults, not the scan subparser."""
    _patch_scan_backends(monkeypatch, _context(tmp_path))
    import json

    assert main(["--no-tui", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["refresh"] is None
