"""explain, profile and preboot commands with fixture discovery data."""

from __future__ import annotations

import builtins
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from uptriage import commands
from uptriage.cli import main
from uptriage.context import Config, RunContext
from uptriage.errors import EnvironmentUnsupported
from uptriage.model import (
    Action,
    Classification,
    HostSummary,
    Impact,
    Origin,
    PackageUpdate,
    Plane,
    ScanReport,
    Tier,
)
from uptriage.util.proc import ProcResult

GX10 = Path(__file__).resolve().parents[1] / "fixtures" / "gx10-2026-11-27"


class FixtureRunner:
    def run(
        self, argv: Sequence[str], *, timeout: float, env_extra: Mapping[str, str] | None = None
    ) -> ProcResult:
        args = tuple(argv)
        output = {
            ("/usr/bin/uname", "-r"): "7.0.0-1025-nvidia\n",
            ("/usr/bin/uname", "-m"): "aarch64\n",
            ("/usr/bin/systemctl", "get-default"): "graphical.target\n",
        }
        return ProcResult(args, 0 if args in output else 1, output.get(args, ""), "")


def _item(name: str, tier: Tier, *, flags: frozenset[str] = frozenset()) -> Classification:
    origin = Origin(
        "Ubuntu",
        "Ubuntu",
        "noble-security",
        "noble",
        "main",
        "ports",
        True,
        500,
        version_priority=990,
    )
    update = PackageUpdate(
        Plane.APT,
        name,
        "2.0",
        source_name=name,
        arch="arm64",
        installed_version="1.0",
        action=Action.UPGRADE,
        origins=(origin,),
    )
    return Classification(update, tier, "TIER.TEST", frozenset({Impact.NONE}), ("why",), flags)


@pytest.fixture
def report(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ScanReport:
    scan = ScanReport(
        "test",
        "now",
        HostSummary("gb10-dgxos", "gb10", "ubuntu", "noble", "7.0"),
        updates=(
            _item("vendor-tool", Tier.T1_VENDOR, flags=frozenset({"from_cuda_repo"})),
            _item("linux-image-nvidia", Tier.T0_PLATFORM),
            _item("plain", Tier.T3_UPDATES),
        ),
    )
    snapshot = Mock(report=scan, context=RunContext(False, Config(), tmp_path))
    monkeypatch.setattr(commands, "gather_snapshot", Mock(return_value=snapshot))
    return scan


def test_explain_text_lists_origin_tier_and_default_policy(
    report: ScanReport, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["explain", "vendor-tool:arm64"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0].split() == ["vendor-tool", "1.0", "->", "2.0", "(UPGRADE)"]
    assert "Origin         : Ubuntu (ports, suite: noble-security, source priority 500" in out
    assert ", candidate priority 990)" in out
    assert "Tier           : T1_VENDOR   [TIER.TEST]" in out
    assert "Flags          : from_cuda_repo" in out
    assert "unless --include-vendor" in out
    assert main(["explain", "linux-image-nvidia"]) == 0
    assert "never applied automatically (platform)" in capsys.readouterr().out
    assert main(["explain", "plain"]) == 0
    assert "Default policy" not in capsys.readouterr().out


def test_explain_json_and_missing_package(
    report: ScanReport, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["explain", "plain", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["rule_id"] == "TIER.TEST"
    assert main(["explain", "absent"]) == 1
    assert "no pending update for package 'absent'" in capsys.readouterr().err


@pytest.fixture
def gx10(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(commands, "_check_environment", Mock())
    monkeypatch.setattr(
        commands.RunContext, "create", Mock(return_value=RunContext(False, Config(), GX10 / "root"))
    )
    monkeypatch.setattr(commands, "RealRunner", FixtureRunner)


def test_profile_reports_detection_signals(gx10: None, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["profile"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("profile: gb10-dgxos — ")
    assert lines[1].startswith("score  : ") and "[forced]" not in lines[1]
    assert any(line.startswith("  [ok ] ") for line in lines[2:])


def test_forced_mismatching_profile_warns(gx10: None, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["profile", "--profile", "generic"]) == 0
    captured = capsys.readouterr()
    assert "[forced]" in captured.out
    assert captured.err == "" or "does not match" in captured.err


def test_preboot_checks_the_newest_kernel_module(
    gx10: None, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["preboot"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "Boot kernel: 7.0.0-1025-nvidia (estimated)",
        "Kernel and required module are available",
    ]
    assert main(["preboot", "--kernel", "6.17.0-1008-nvidia", "--format", "json"]) == 20
    assert json.loads(capsys.readouterr().out) == {
        "kernel": "6.17.0-1008-nvidia",
        "estimated": False,
        "ok": False,
        "reason": "No verified NVIDIA branch 595 module",
    }
    assert main(["preboot", "--kernel", "6.17.0-1008-nvidia"]) == 20
    assert "DO NOT REBOOT: No verified" in capsys.readouterr().out


def test_environment_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(commands, "sys", SimpleNamespace(platform="darwin"))
    with pytest.raises(EnvironmentUnsupported, match="Linux"):
        commands._check_environment()
    monkeypatch.setattr(commands, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(commands.os, "access", lambda path, mode: path != "/usr/bin/dpkg")
    with pytest.raises(EnvironmentUnsupported, match="/usr/bin/dpkg"):
        commands._check_environment()
    monkeypatch.setattr(commands.os, "access", lambda path, mode: True)
    actual = builtins.__import__

    def no_apt(name: str, *args: object, **kwargs: object) -> object:
        if name in {"apt", "apt_pkg"}:
            raise ImportError(name)
        return actual(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", no_apt)
    with pytest.raises(EnvironmentUnsupported, match="python3-apt"):
        commands._check_environment()
