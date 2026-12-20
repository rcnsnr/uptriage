"""The doctor command and `scan --with-doctor` (T2.4)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from unittest.mock import Mock

import pytest

from uptriage import commands
from uptriage.backends.system import FsRoot, collect
from uptriage.cli import main
from uptriage.commands import ScanSnapshot
from uptriage.context import Config, RunContext
from uptriage.model import Finding, HostSummary, ScanReport, Severity, TrackState
from uptriage.profiles import load_builtin_profiles
from uptriage.report import text
from uptriage.util.proc import ProcResult

GX10 = Path(__file__).resolve().parents[1] / "fixtures" / "gx10-2026-11-27" / "root"


class Runner:
    def run(
        self, argv: Sequence[str], *, timeout: float, env_extra: Mapping[str, str] | None = None
    ) -> ProcResult:
        outputs = {("/usr/bin/uname", "-r"): "7.0.0-1025-nvidia\n"}
        return ProcResult(tuple(argv), 0, outputs.get(tuple(argv), ""), "")


@pytest.fixture
def snapshot(monkeypatch: pytest.MonkeyPatch) -> ScanSnapshot:
    runner = Runner()
    host = HostSummary(
        "gb10-dgxos",
        "gb10",
        "ubuntu",
        "noble",
        "7.0.0-1025-nvidia",
        driver_version="595.99.02",
        driver_branch=595,
        vendor_track=TrackState.AHEAD,
        dashboard_present=True,
        dashboard_active=True,
    )
    result = ScanSnapshot(
        report=ScanReport("test", "2026-11-27T00:00:00Z", host),
        context=RunContext(False, Config(), GX10),
        system=collect(FsRoot(GX10), runner),
        profile=load_builtin_profiles()["gb10-dgxos"],
        meta=Mock(),
        runner=runner,
    )
    monkeypatch.setattr(commands, "gather_snapshot", Mock(return_value=result))
    return result


def test_doctor_text_lists_findings_by_severity(
    snapshot: ScanSnapshot, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["doctor", "--color", "never"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("uptriage doctor — ")
    assert "WARNING  UPT-KRN-001  Installed kernels lack a matching NVIDIA module" in out
    assert "             6.11.0-1014-nvidia: no NVIDIA module" in out
    assert out.index("WARNING ") < out.index("INFO ")
    assert "docs/findings/UPT-OEM-001.md" in out


def test_doctor_json_filters_and_validates_ids(
    snapshot: ScanSnapshot, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["doctor", "--format", "json", "--only", "upt-oem-001,UPT-KRN-005"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert document["schema"] == "uptriage.doctor/v1"
    assert [item["finding_id"] for item in document["findings"]] == ["UPT-KRN-005", "UPT-OEM-001"]
    assert main(["doctor", "--severity", "warning", "--format", "json"]) == 0
    severities = {item["severity"] for item in json.loads(capsys.readouterr().out)["findings"]}
    assert severities == {"WARNING"}
    assert main(["doctor", "--only", "UPT-NOPE-001"]) == 1
    assert "unknown finding ID(s): UPT-NOPE-001" in capsys.readouterr().err


def test_doctor_exits_20_only_for_critical_findings(
    snapshot: ScanSnapshot, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    critical = Finding("UPT-DRV-008", Severity.CRITICAL, "No module", ("x",), "fix", "url")
    monkeypatch.setattr(commands, "gather_findings", Mock(return_value=(critical,)))
    assert main(["doctor"]) == 20
    monkeypatch.setattr(commands, "gather_findings", Mock(return_value=()))
    assert main(["doctor"]) == 0
    assert capsys.readouterr().out.endswith("uptriage doctor — no findings\n")


def test_scan_with_doctor_adds_findings(
    snapshot: ScanSnapshot, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["scan", "--with-doctor", "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert "UPT-OEM-001" in {item["finding_id"] for item in data["findings"]}
    assert main(["scan", "--with-doctor", "--color", "never"]) == 0
    assert "Doctor findings (" in capsys.readouterr().out


def test_finding_colors() -> None:
    finding = Finding("UPT-SYS-003", Severity.WARNING, "Low disk", ("/: 1 MiB",), "free", "url")
    assert "\033[33mWARNING " in text.render_findings((finding,), color="always")
