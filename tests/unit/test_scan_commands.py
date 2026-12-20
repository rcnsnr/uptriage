"""Exercise the public scan entry point with deterministic backend data."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from uptriage import commands
from uptriage.backends.apt_sim import parse_simulation
from uptriage.backends.gpu import GpuInfo
from uptriage.backends.system import DashboardInfo, OsRelease, SystemInfo
from uptriage.cli import main
from uptriage.context import Config, RunContext
from uptriage.model import Origin, PackageUpdate, Plane


def test_scan_json_reports_apt_dispositions_and_filters_rows(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    os_data = OsRelease("ubuntu", "24.04", "noble")
    host = SystemInfo({}, os_data, {}, "7.0.0-1000", (), None, None, None, "x86_64")
    security = Origin("Ubuntu", "Ubuntu", "noble-security", "noble", "main", None, True, 500)
    ordinary = Origin("Ubuntu", "Ubuntu", "noble-updates", "noble", "main", None, True, 500)
    metadata = Mock()
    metadata.upgradable.return_value = [
        PackageUpdate(
            Plane.APT,
            name,
            "2.0",
            arch="amd64",
            installed_version="1.0",
            origins=(origin,),
        )
        for name, origin in (
            ("test-held", security),
            ("test-phased", security),
            ("test-kept", security),
            ("test-ordinary", ordinary),
        )
    ]
    metadata.holds.return_value = {"test-held:amd64"}
    simulation = parse_simulation(
        "The following upgrades have been deferred due to phasing:\n  test-phased\n"
        "The following packages have been kept back:\n  test-kept:amd64\n",
        "",
        0,
    )
    monkeypatch.setattr(commands, "_check_environment", Mock())
    monkeypatch.setattr(
        commands.RunContext, "create", Mock(return_value=RunContext(False, Config(), tmp_path))
    )
    monkeypatch.setattr(commands, "PythonAptMetaSource", Mock(return_value=metadata))
    monkeypatch.setattr(commands, "simulate_dist_upgrade", Mock(return_value=simulation))
    monkeypatch.setattr(commands.system_backend, "collect", Mock(return_value=host))
    monkeypatch.setattr(
        commands.system_backend, "query_dashboard", Mock(return_value=DashboardInfo(True, True))
    )
    monkeypatch.setattr(commands.gpu_backend, "query_gpu", Mock(return_value=GpuInfo(None, None)))

    assert main(["--format", "json", "scan", "--tier", "T2"]) == 11
    data = json.loads(capsys.readouterr().out)
    assert data["host"]["headless"] is None
    assert data["host"]["dashboard_active"] is True
    assert data["summary"]["total"] == 3
    assert data["planes"]["apt"] == "ok"
    assert {update["name"]: set(update["flags"]) for update in data["updates"]} == {
        "test-held": {"security", "held"},
        "test-phased": {"security", "phased"},
        "test-kept": {"security", "kept_back"},
    }


def test_planes_argument_validation(capsys: pytest.CaptureFixture[str]) -> None:
    from uptriage.cli import build_parser

    parser = build_parser()
    assert parser.parse_args(["scan"]).planes == ("apt",)
    assert parser.parse_args(["scan", "--planes", "apt"]).planes == ("apt",)
    assert parser.parse_args(["scan", "--planes", "apt,apt"]).planes == ("apt",)
    for value, fragment in (
        ("snap", "not implemented yet"),
        ("apt,flatpak", "not implemented yet"),
        ("foo", "unknown plane"),
        ("", "at least one plane"),
    ):
        with pytest.raises(SystemExit):
            parser.parse_args(["scan", "--planes", value])
        assert fragment in capsys.readouterr().err


def _scan_harness(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, updates: list[PackageUpdate]
) -> Mock:
    os_data = OsRelease("ubuntu", "24.04", "noble")
    host = SystemInfo({}, os_data, {}, "7.0.0-1000", (), None, None, None, "x86_64")
    metadata = Mock()
    metadata.upgradable.return_value = updates
    metadata.holds.return_value = set()
    monkeypatch.setattr(commands, "_check_environment", Mock())
    monkeypatch.setattr(
        commands.RunContext, "create", Mock(return_value=RunContext(False, Config(), tmp_path))
    )
    monkeypatch.setattr(commands, "PythonAptMetaSource", Mock(return_value=metadata))
    monkeypatch.setattr(
        commands, "simulate_dist_upgrade", Mock(return_value=parse_simulation("", "", 0))
    )
    monkeypatch.setattr(commands.system_backend, "collect", Mock(return_value=host))
    monkeypatch.setattr(
        commands.system_backend, "query_dashboard", Mock(return_value=DashboardInfo(True, True))
    )
    monkeypatch.setattr(commands.gpu_backend, "query_gpu", Mock(return_value=GpuInfo(None, None)))
    return metadata


def _update(name: str) -> PackageUpdate:
    origin = Origin("Ubuntu", "Ubuntu", "noble-updates", "noble", "main", None, True, 500)
    return PackageUpdate(
        Plane.APT, name, "2.0", arch="amd64", installed_version="1.0", origins=(origin,)
    )


def test_scan_evaluates_gates_over_the_real_pending_set(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Review F4: scan must produce gates itself; the fabricated-report tests cannot."""
    _scan_harness(monkeypatch, tmp_path, [_update("linux-firmware"), _update("test-ordinary")])
    assert main(["scan", "--profile", "ubuntu-amd", "--format", "json"]) == 20
    data = json.loads(capsys.readouterr().out)
    gates = {gate["gate_id"]: gate for gate in data["gates"]}
    assert "G-INSPECT-ONLY" in gates
    assert gates["G-INSPECT-ONLY"]["blocking"] is True
    assert "linux-firmware" in gates["G-INSPECT-ONLY"]["subjects"]
    assert "gate_blocked" in data["summary"]["status_flags"]
    assert main(["scan", "--profile", "ubuntu-amd"]) == 20
    text = capsys.readouterr().out
    assert "Safety gates" in text and "G-INSPECT-ONLY" in text and "blocking" in text


def test_scan_without_gate_relevant_updates_stays_clean(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    _scan_harness(monkeypatch, tmp_path, [_update("test-ordinary")])
    assert main(["scan", "--profile", "ubuntu-amd", "--format", "json"]) == 10
    data = json.loads(capsys.readouterr().out)
    assert data["gates"] == []
    assert "gate_blocked" not in data["summary"]["status_flags"]
