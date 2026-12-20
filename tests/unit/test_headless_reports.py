"""State files, MOTD, Prometheus and one-line formats (plan 10 A5 / 05 T4.1)."""

from __future__ import annotations

import json
import os
import stat
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from uptriage import commands
from uptriage.cli import main
from uptriage.commands import ScanSnapshot
from uptriage.context import Config, RunContext
from uptriage.errors import GateBlocked
from uptriage.model import (
    Action,
    Classification,
    Finding,
    GateResult,
    HostSummary,
    Impact,
    Origin,
    PackageUpdate,
    Plane,
    ScanReport,
    Severity,
    Tier,
    TrackState,
)
from uptriage.report import motd, oneline, prometheus
from uptriage.report.state import (
    atomic_write,
    read_state,
    report_from_dict,
    state_directory,
    write_state,
)

MOTD_SCRIPT = Path(__file__).resolve().parents[2] / "data" / "motd" / "88-uptriage"
ORIGIN = Origin("Ubuntu", "Ubuntu", "noble-security", "noble", "main", "ports", True, 500)


def _item(name: str, tier: Tier, flags: frozenset[str] = frozenset()) -> Classification:
    update = PackageUpdate(
        Plane.APT,
        name,
        "2.0",
        source_name=name,
        arch="arm64",
        installed_version="1.0",
        action=Action.UPGRADE,
        origins=(ORIGIN,),
        is_security=tier is Tier.T2_SECURITY,
        download_size=10,
        extra=(("key", "value"),),
    )
    return Classification(update, tier, "TIER.TEST", frozenset({Impact.REBOOT}), ("why",), flags)


def _report(**changes: object) -> ScanReport:
    values: dict[str, object] = {
        "tool_version": "test",
        "generated_at": "2026-12-20T08:00:00Z",
        "host": HostSummary(
            "gb10-dgxos",
            "gb10",
            "ubuntu",
            "noble",
            "7.0",
            driver_version="595.99.02",
            driver_branch=595,
            vendor_track=TrackState.AHEAD,
            vendor_track_detail="ahead",
            headless=True,
            dashboard_present=True,
            dashboard_active=False,
        ),
        "updates": (
            _item("libexample", Tier.T2_SECURITY),
            _item("linux-image-nvidia", Tier.T0_PLATFORM),
            _item("vendor-security", Tier.T1_VENDOR, frozenset({"security"})),
        ),
        "gates": (GateResult("G-TEST", Severity.CRITICAL, True, ("x",), "blocked"),),
        "findings": (
            Finding("UPT-KRN-001", Severity.CRITICAL, "t", ("e",), "r", "u", True),
            Finding("UPT-OEM-001", Severity.INFO, "t", (), "r", "u"),
        ),
        "planes": (("apt", "ok"), ("snap", "unimplemented")),
        "reboot_required": True,
        "simulation_notes": ("note",),
    }
    values.update(changes)
    return ScanReport(**values)  # type: ignore[arg-type]


def test_state_round_trips_through_json() -> None:
    report = _report()
    data = json.loads(json.dumps(report.to_dict()))
    assert report_from_dict(data).to_dict() == report.to_dict()
    for bad in ([], {"schema": "other"}, {"schema": "uptriage.report/v1"}):
        with pytest.raises(ValueError):
            report_from_dict(bad)


def test_atomic_write_replaces_and_cleans_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "file.txt"
    atomic_write(target, "one")
    atomic_write(target, "two")
    assert target.read_text() == "two"
    assert stat.S_IMODE(target.stat().st_mode) == 0o644
    monkeypatch.setattr("uptriage.report.state.os.replace", Mock(side_effect=OSError("full")))
    with pytest.raises(OSError, match="full"):
        atomic_write(target, "three")
    assert sorted(path.name for path in tmp_path.iterdir()) == ["file.txt"]
    assert target.read_text() == "two"


def test_state_directory_permissions(tmp_path: Path) -> None:
    created = state_directory(tmp_path / "state")
    assert stat.S_IMODE(created.stat().st_mode) == 0o755
    created.chmod(0o700)
    state_directory(created)
    assert stat.S_IMODE(created.stat().st_mode) == 0o700
    created.chmod(0o775)
    with pytest.raises(GateBlocked, match="unsafe state directory"):
        state_directory(created)


def test_write_and_read_state(tmp_path: Path) -> None:
    state = tmp_path / "state"
    metrics = tmp_path / "metrics.prom"
    write_state(state, _report(), prometheus_textfile=metrics)
    assert sorted(path.name for path in state.iterdir()) == [
        "doctor.json",
        "motd.txt",
        "state.json",
    ]
    assert json.loads((state / "doctor.json").read_text())["findings"][0]["finding_id"] == (
        "UPT-KRN-001"
    )
    assert read_state(state).to_dict() == _report().to_dict()
    assert metrics.read_text().startswith("# HELP uptriage_updates_pending")
    write_state(state, _report(), motd=False)
    assert not (state / "motd.txt").exists()
    (state / "state.json").write_text("{}")
    with pytest.raises(GateBlocked, match="malformed|not an uptriage"):
        read_state(state)
    (state / "state.json").write_text("not json")
    with pytest.raises(GateBlocked, match="cannot read scan state"):
        read_state(state)
    with pytest.raises(GateBlocked, match="uptriage scan --write-state"):
        read_state(tmp_path / "missing")


def test_motd_is_short_and_plain() -> None:
    text = motd.render(_report())
    lines = text.splitlines()
    assert len(lines) == motd.MAX_LINES
    assert "\033" not in text
    assert lines[0] == "uptriage: 3 update(s) pending, 2 security (scan 2026-12-20 08:00 UTC)"
    assert lines[1] == "  platform 1 · vendor 1 · security 1"
    assert lines[-1] == motd.FOOTER
    quiet = _report(
        updates=(),
        gates=(),
        findings=(),
        reboot_required=False,
        host=HostSummary("generic", "generic", "ubuntu", "noble", "6.8"),
    )
    assert motd.render(quiet) == "uptriage: no pending updates (scan 2026-12-20 08:00 UTC)\n"
    assert motd.render(
        _report(generated_at="later", updates=(), gates=(), findings=(), reboot_required=True)
    ).splitlines() == [
        "uptriage: no pending updates",
        "  ! Reboot required; run `uptriage preboot` first",
        "  Vendor track: AHEAD",
        motd.FOOTER,
    ]


def test_prometheus_metric_names_are_frozen() -> None:
    text = prometheus.render(_report())
    names = {
        line.split("{")[0].split()[0] for line in text.splitlines() if not line.startswith("#")
    }
    assert names == {
        "uptriage_updates_pending",
        "uptriage_security_updates_pending",
        "uptriage_gate_blocked",
        "uptriage_reboot_required",
        "uptriage_vendor_track",
        "uptriage_driver_branch",
        "uptriage_findings",
        "uptriage_last_scan_timestamp_seconds",
        "uptriage_scan_success",
    }
    for line in (
        'uptriage_updates_pending{tier="T0"} 1',
        'uptriage_updates_pending{tier="T3"} 0',
        "uptriage_security_updates_pending 2",
        "uptriage_gate_blocked 1",
        "uptriage_reboot_required 1",
        'uptriage_vendor_track{state="AHEAD"} 1',
        'uptriage_vendor_track{state="ON_TRACK"} 0',
        "uptriage_driver_branch 595",
        'uptriage_findings{severity="CRITICAL"} 1',
        "uptriage_last_scan_timestamp_seconds 1797753600",
        "uptriage_scan_success 1",
    ):
        assert line in text.splitlines(), line
    unknown = prometheus.render(
        _report(
            generated_at="?",
            planes=(),
            host=HostSummary("generic", "generic", "ubuntu", "noble", "6.8"),
        )
    )
    assert "uptriage_driver_branch NaN" in unknown
    assert "uptriage_last_scan_timestamp_seconds NaN" in unknown
    assert "uptriage_scan_success 0" in unknown


def test_oneline_summary() -> None:
    now = datetime(2026, 12, 20, 9, tzinfo=UTC)
    assert oneline.render(_report(), now=now) == (
        "uptriage: 3 pending (platform 1, vendor 1, security 1) · 2 security · reboot required"
        " · gate blocked · 1 critical finding(s) · vendor track AHEAD\n"
    )
    fresh = _report(updates=(), gates=(), findings=(), reboot_required=False)
    later = now + timedelta(days=2)
    assert oneline.render(fresh, now=later) == (
        "uptriage: up to date · vendor track AHEAD · stale: scanned 2026-12-20 08:00 UTC\n"
    )


@pytest.fixture
def configured(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    state = tmp_path / "state"
    config = tmp_path / "config.toml"
    config.write_text(f'[report]\nstate_dir = "{state}"\nprometheus_textfile = ""\n')
    monkeypatch.setattr(
        commands.RunContext,
        "create",
        Mock(
            return_value=RunContext(
                False, Config.from_dict({"report": {"state_dir": str(state)}}), Path("/")
            )
        ),
    )
    return state


def test_scan_write_state_requires_root(configured: Path) -> None:
    if os.geteuid() == 0:
        pytest.skip("host user is root")
    assert main(["scan", "--write-state"]) == 4
    assert not configured.exists()


def test_scan_write_state_report_and_status(
    configured: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    snapshot = ScanSnapshot(
        report=_report(findings=()),
        context=RunContext(True, Config.from_dict({"report": {"state_dir": str(configured)}})),
        system=Mock(),
        profile=Mock(),
        meta=Mock(),
        runner=Mock(),
    )
    monkeypatch.setattr(commands, "os", SimpleNamespace(geteuid=lambda: 0, access=os.access))
    monkeypatch.setattr(commands, "gather_snapshot", Mock(return_value=snapshot))
    finding = Finding("UPT-OEM-001", Severity.INFO, "t", (), "r", "u")
    monkeypatch.setattr(commands, "gather_findings", Mock(return_value=(finding,)))
    assert main(["scan", "--write-state", "--format", "json"]) == 20
    capsys.readouterr()
    assert (configured / "motd.txt").read_text().startswith("uptriage: 3 update(s) pending")
    assert main(["report", "--format", "motd"]) == 0
    assert capsys.readouterr().out == (configured / "motd.txt").read_text()
    assert main(["report", "--format", "prometheus"]) == 0
    assert "uptriage_scan_success 1" in capsys.readouterr().out
    assert main(["report", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["findings"][0]["finding_id"] == "UPT-OEM-001"
    assert main(["report", "--color", "never"]) == 0
    assert capsys.readouterr().out.startswith("uptriage scan — ")
    assert main(["status"]) == 20
    assert capsys.readouterr().out.startswith("uptriage: 3 pending")
    assert main(["status", "--exit-zero"]) == 0


def test_status_without_state(configured: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["status"]) == 20
    assert "run `uptriage scan --write-state` as root" in capsys.readouterr().err


def _motd(tmp_path: Path) -> list[str]:
    script = tmp_path / "88-uptriage"
    script.write_text(
        MOTD_SCRIPT.read_text().replace("/var/lib/uptriage/motd.txt", str(tmp_path / "motd.txt"))
    )
    result = subprocess.run(  # noqa: S603 - the repository's MOTD script on a temporary path
        ["/bin/sh", str(script)], capture_output=True, text=True, timeout=10, check=True
    )
    return result.stdout.splitlines()


def test_motd_script_is_silent_without_state_and_marks_old_state(tmp_path: Path) -> None:
    assert _motd(tmp_path) == []
    state = tmp_path / "motd.txt"
    state.write_text("uptriage: no pending updates\n")
    assert _motd(tmp_path) == ["uptriage: no pending updates"]
    old = (datetime.now(UTC) - timedelta(days=2)).timestamp()
    os.utime(state, (old, old))
    assert _motd(tmp_path) == [
        "uptriage: the last update scan is older than 24 hours; run: uptriage scan"
    ]
