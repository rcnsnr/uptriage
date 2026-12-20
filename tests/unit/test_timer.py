"""`timer` command and the constrained systemctl path (T4.3); a fake Runner throughout."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import pytest

from uptriage.commands import run_timer
from uptriage.errors import PermissionRequired
from uptriage.util.proc import ProcResult, change_timer


class FakeRunner:
    def __init__(self, results: dict[tuple, ProcResult] | None = None) -> None:
        self.calls: list[list[str]] = []
        self.results = results or {}

    def run(self, argv, timeout, env_extra=None) -> ProcResult:
        self.calls.append([str(part) for part in argv])
        key = tuple(str(part) for part in argv[:2])
        return self.results.get(key, ProcResult(tuple(argv), 0, "", ""))


@pytest.fixture
def root(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(os, "geteuid", lambda: 0)


def test_change_timer_enable_and_disable_argv(root) -> None:
    runner = FakeRunner()
    assert change_timer("enable", "uptriage-scan.timer", runner=runner).returncode == 0
    change_timer("disable", "uptriage-scan.timer", runner=runner)
    assert runner.calls == [
        ["/usr/bin/systemctl", "enable", "--now", "--", "uptriage-scan.timer"],
        ["/usr/bin/systemctl", "disable", "--now", "--", "uptriage-scan.timer"],
    ]


def test_change_timer_rejects_unknown_units_and_actions(root) -> None:
    runner = FakeRunner()
    with pytest.raises(ValueError, match="unsupported"):
        change_timer("enable", "other.timer", runner=runner)
    with pytest.raises(ValueError, match="unsupported"):
        change_timer("restart", "uptriage-scan.timer", runner=runner)
    assert runner.calls == []


def test_change_timer_requires_root() -> None:
    if os.geteuid() == 0:
        pytest.skip("host user is root")
    with pytest.raises(PermissionRequired):
        change_timer("enable", "uptriage-scan.timer", runner=FakeRunner())


def test_timer_status_queries_both_states(root, capsys: pytest.CaptureFixture[str]) -> None:
    runner = FakeRunner(
        {
            ("/usr/bin/systemctl", "is-enabled"): ProcResult((), 0, "enabled\n", ""),
            ("/usr/bin/systemctl", "is-active"): ProcResult((), 3, "inactive\n", ""),
        }
    )
    args = argparse.Namespace(action="status", name="scan")
    assert run_timer(args, runner=runner) == 0
    assert "uptriage-scan.timer: enabled, inactive" in capsys.readouterr().out
    assert [call[:2] for call in runner.calls] == [
        ["/usr/bin/systemctl", "is-enabled"],
        ["/usr/bin/systemctl", "is-active"],
    ]


def test_timer_status_argv_passes_the_real_runner_allowlist(root) -> None:
    # Regression test: the fake runners in this file cannot notice when the
    # production read-only matcher rejects the argv, which once made
    # `timer status` raise PermissionError on real systems.
    from uptriage.util.proc import _allowed_read_only

    runner = FakeRunner()
    args = argparse.Namespace(action="status", name="scan")
    assert run_timer(args, runner=runner) == 0
    assert runner.calls
    for call in runner.calls:
        assert _allowed_read_only(tuple(call)), call


def test_timer_enable_reports_systemctl_failure(root, capsys: pytest.CaptureFixture[str]) -> None:
    runner = FakeRunner({("/usr/bin/systemctl", "enable"): ProcResult((), 1, "", "missing unit")})
    args = argparse.Namespace(action="enable", name="scan")
    assert run_timer(args, runner=runner) == 1
    assert "missing unit" in capsys.readouterr().err


def test_timer_enable_success_message(root, capsys: pytest.CaptureFixture[str]) -> None:
    args = argparse.Namespace(action="enable", name="scan")
    assert run_timer(args, runner=FakeRunner()) == 0
    assert "uptriage-scan.timer: enabled" in capsys.readouterr().out


def test_packaged_units_match_the_spec() -> None:
    root_dir = Path(__file__).resolve().parents[2]
    service = (root_dir / "data/systemd/uptriage-scan.service").read_text(encoding="utf-8")
    timer = (root_dir / "data/systemd/uptriage-scan.timer").read_text(encoding="utf-8")
    assert "ExecStart=/usr/bin/uptriage scan --refresh --write-state --notify" in service
    assert "Type=oneshot" in service
    # After= without Wants= is dead ordering: nothing pulls network-online in.
    assert "Wants=network-online.target" in service
    assert "After=network-online.target" in service
    for hardening in (
        "NoNewPrivileges=yes",
        "PrivateTmp=yes",
        "ProtectHome=read-only",
        "ProtectKernelTunables=yes",
        "ProtectControlGroups=yes",
        "RestrictSUIDSGID=yes",
        "LockPersonality=yes",
    ):
        assert hardening in service
    # ReadWritePaths only takes effect with ProtectSystem=strict; without it the line is inert.
    assert "ProtectSystem=strict" in service
    assert "ReadWritePaths=/var/lib/apt/lists /var/cache/apt" in service
    # StateDirectory makes systemd create /var/lib/uptriage writable before the
    # service starts; under strict the scan could not mkdir it itself. Paths in
    # ReadWritePaths must already exist, so /var/lib/uptriage and /run/uptriage
    # must not be listed there.
    assert "StateDirectory=uptriage" in service
    assert "OnCalendar=daily" in timer
    assert "Persistent=true" in timer
    assert "RandomizedDelaySec=1h" in timer
    # ADR-012: the units ship disabled; nothing in the package enables them.
    assert "[Install]" not in service
