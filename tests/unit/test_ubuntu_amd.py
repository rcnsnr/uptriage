"""Read-only AMD support (ADR-025, plan 10 B3)."""

from __future__ import annotations

import shutil
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from uptriage.backends import gpu as gpu_backend
from uptriage.backends.apt_sim import SimEntry, SimulationResult
from uptriage.backends.system import FsRoot, collect
from uptriage.context import Config
from uptriage.doctor.checks import amd
from uptriage.doctor.inputs import collect_input
from uptriage.model import (
    Classification,
    HostSummary,
    Origin,
    PackageUpdate,
    Plane,
    ScanReport,
    Tier,
)
from uptriage.policy.batches import PlanSelection, build_plan
from uptriage.policy.classify import classify
from uptriage.policy.gates import INSPECT_ONLY_RULE, evaluate_batch
from uptriage.profiles import detect_profile, load_builtin_profiles
from uptriage.report import text
from uptriage.util.proc import ProcResult

STRIX = Path(__file__).resolve().parents[1] / "fixtures" / "strix-halo-synthetic" / "root"
PROFILE = load_builtin_profiles()["ubuntu-amd"]
HOST = HostSummary("ubuntu-amd", "amd", "ubuntu", "noble", "6.14.0-37-generic", os_version="24.04")
UBUNTU = Origin("Ubuntu", "Ubuntu", "noble-security", "noble", "main", "archive", True, 500)
RADEON = Origin("repo.radeon.com", "", "noble", "noble", "main", "repo.radeon.com", True, 500)


class Runner:
    def run(
        self, argv: Sequence[str], *, timeout: float, env_extra: Mapping[str, str] | None = None
    ) -> ProcResult:
        outputs = {
            ("/usr/bin/uname", "-m"): "x86_64",
            ("/usr/bin/uname", "-r"): "6.14.0-37-generic",
        }
        return ProcResult(tuple(argv), 0, outputs.get(tuple(argv), ""), "")


def _item(name: str, origin: Origin = UBUNTU) -> Classification:
    update = PackageUpdate(
        Plane.APT, name, "2.0", arch="amd64", installed_version="1.0", origins=(origin,)
    )
    tier, rule, reasons, flags = classify(update, PROFILE, codename="noble", os_version="24.04")
    return Classification(update, tier, rule, reasons=reasons, flags=flags)


def test_strix_halo_is_detected_as_read_only_amd() -> None:
    fs = FsRoot(STRIX)
    sysinfo = collect(fs, Runner())
    detection = detect_profile(load_builtin_profiles(), sysinfo, gpu_backend.query_gpu(fs).name)
    assert detection.profile.id == "ubuntu-amd"
    assert detection.profile.gpu.vendor == "amd" and not detection.profile.gpu.require_module


def test_amd_packages_are_classified_by_origin() -> None:
    assert _item("linux-firmware").tier is Tier.T2_SECURITY
    assert _item("rocm-core", RADEON).tier is Tier.T1_VENDOR
    assert _item("amdgpu-dkms", RADEON).tier is Tier.T0_PLATFORM


def _exact(pairs: list[tuple[str, str]], allow_new: bool) -> SimulationResult:
    entries = tuple(
        SimEntry(key.partition(":")[0], "UPGRADE", "1.0", version, key.partition(":")[2] or None)
        for key, version in pairs
    )
    return SimulationResult(entries, (), (), (), (), removal_required=False, exit_code=0)


def test_plan_reports_amd_packages_but_never_includes_them() -> None:
    updates = (_item("linux-firmware"), _item("libssl3"), _item("rocm-core", RADEON))
    selection = PlanSelection(
        tiers=frozenset({Tier.T2_SECURITY, Tier.T1_VENDOR}), include_vendor=True
    )
    plan = build_plan(
        ScanReport("test", "2026-12-20T00:00:00Z", HOST, updates),
        selection,
        fingerprint="test",
        profile=PROFILE,
        classify_dependency=lambda entry: None,
        simulate=_exact,
        baseline=lambda item: item,
        installed=lambda key: None,
    )
    planned = {name for batch in plan.batches for name, _ in batch.packages}
    assert planned == {"libssl3:amd64"}
    excluded = {item.update.name: item.reasons[-1] for item in plan.excluded}
    assert set(excluded) == {"linux-firmware", "rocm-core"}
    assert all(reason.startswith(INSPECT_ONLY_RULE) for reason in excluded.values())
    assert {gate.gate_id for gate in plan.gates} == {"G-INSPECT-ONLY"}
    assert not plan.blocked


def test_inspect_only_dependency_blocks_the_batch() -> None:
    gates, _ = evaluate_batch(
        (_item("libssl3"), _item("linux-firmware")),
        HOST,
        PROFILE,
        includes_platform=False,
        allow_branch_change=False,
        installed=lambda name: None,
    )
    assert [(gate.gate_id, gate.blocking, gate.subjects) for gate in gates] == [
        ("G-INSPECT-ONLY", True, ("linux-firmware",))
    ]
    nvidia = load_builtin_profiles()["ubuntu-nvidia"]
    gates, _ = evaluate_batch(
        (_item("linux-firmware"),),
        HOST,
        nvidia,
        includes_platform=False,
        allow_branch_change=False,
        installed=lambda name: None,
    )
    assert gates == ()


def _doctor(root: Path) -> object:
    fs = FsRoot(root)
    return collect_input(
        fs, Runner(), system=collect(fs, Runner()), host=HOST, profile=PROFILE, config=Config()
    )


def test_amd_firmware_report_with_reasons(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    report = amd.check_amd_firmware(_doctor(STRIX))  # type: ignore[arg-type]
    assert report[0].evidence[:3] == (
        "card1 mec: 0x00000025",
        "card1 mes: 0x00000083",
        "card1 smc: 0x004d6200",
    )
    assert report[0].severity.value == "WARNING"
    assert report[0].evidence[3].startswith("Known-bad firmware FW-2025-001: ")
    assert "https://gitlab.freedesktop.org/drm/amd/-/issues/4738" in report[0].evidence[3]
    root = tmp_path / "root"
    shutil.copytree(STRIX, root)
    fw = root / "sys/class/drm/card1/device/fw_version"
    (fw / "mec_fw_version").write_text("")
    original = Path.read_text

    def guarded(path: Path, *args: object, **kwargs: object) -> str:
        if path.name == "smc_fw_version":
            raise PermissionError
        if path.name == "mes_fw_version":
            raise OSError(5, "Input/output error")
        return original(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", guarded)
    assert amd.check_amd_firmware(_doctor(root))[0].evidence == (  # type: ignore[arg-type]
        "card1 mec: — (empty value)",
        "card1 mes: — (unreadable: Input/output error)",
        "card1 smc: — (permission denied; root may be required)",
    )
    monkeypatch.setattr(Path, "read_text", original)
    shutil.rmtree(fw)
    assert amd.check_amd_firmware(_doctor(root))[0].evidence == (  # type: ignore[arg-type]
        "fw_version: — (amdgpu does not expose firmware versions in sysfs here)",
    )
    nvidia = replace(_doctor(root), profile=load_builtin_profiles()["ubuntu-nvidia"])  # type: ignore[type-var]
    assert amd.check_amd_firmware(nvidia) == []


def test_text_report_describes_the_amd_driver() -> None:
    lines = text.render(ScanReport("test", "now", HOST), color="never").splitlines()
    assert "driver amdgpu (in-kernel; versions in `uptriage doctor`)" in lines[1]
