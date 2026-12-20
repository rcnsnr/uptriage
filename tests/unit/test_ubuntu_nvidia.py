"""Ubuntu/Debian + NVIDIA profile (ADR-024, plan 10 B2)."""

from __future__ import annotations

import shutil
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from uptriage.backends import gpu as gpu_backend
from uptriage.backends.system import FsRoot, collect
from uptriage.context import Config
from uptriage.doctor.checks import kernels, secureboot
from uptriage.doctor.inputs import collect_input
from uptriage.model import Action, Classification, HostSummary, PackageUpdate, Plane, Tier
from uptriage.policy.classify import classify
from uptriage.policy.gates import evaluate_batch
from uptriage.profiles import detect_profile, load_builtin_profiles
from uptriage.util.proc import ProcResult

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
X86 = FIXTURES / "x86-nvidia-synthetic" / "root"
GX10 = FIXTURES / "gx10-2026-11-27" / "root"
EFI = "sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
MOK = "sys/firmware/efi/mok-variables/MokListRT"
CERT = b"0\x82synthetic-mok-certificate"


class Runner:
    def __init__(self, machine: str, kernel: str) -> None:
        self.outputs = {("/usr/bin/uname", "-m"): machine, ("/usr/bin/uname", "-r"): kernel}

    def run(
        self, argv: Sequence[str], *, timeout: float, env_extra: Mapping[str, str] | None = None
    ) -> ProcResult:
        output = self.outputs.get(tuple(argv))
        return ProcResult(tuple(argv), 0 if output else 1, output or "", "")


def _detect(root: Path, machine: str, kernel: str) -> str:
    fs = FsRoot(root)
    sysinfo = collect(fs, Runner(machine, kernel))
    return detect_profile(
        load_builtin_profiles(), sysinfo, gpu_backend.query_gpu(fs).name
    ).profile.id


def test_detection_prefers_gb10_and_recognizes_other_nvidia_hosts(tmp_path: Path) -> None:
    assert _detect(X86, "x86_64", "6.8.0-51-generic") == "ubuntu-nvidia"
    assert _detect(GX10, "aarch64", "7.0.0-1025-nvidia") == "gb10-dgxos"
    other = tmp_path / "root"
    shutil.copytree(X86, other)
    (other / "sys/bus/pci/devices/0000:01:00.0/class").write_text("0x020000\n")
    assert _detect(other, "x86_64", "6.8.0-51-generic") == "generic"


def test_x86_kernel_modules_and_flavors(tmp_path: Path) -> None:
    root = tmp_path / "root"
    shutil.copytree(X86, root)
    proprietary = root / "lib/modules/6.8.0-50-generic/kernel"
    (proprietary / "nvidia-580-open").rename(proprietary / "nvidia-580")
    sysinfo = collect(FsRoot(root), Runner("x86_64", "6.8.0-51-generic"))
    by_version = {kernel.version: kernel for kernel in sysinfo.kernels}
    assert by_version["6.8.0-51-generic"].nvidia_module_flavor == "open"
    assert by_version["6.8.0-50-generic"].nvidia_module_flavor == "proprietary"
    assert {kernel.nvidia_module_branch for kernel in sysinfo.kernels} == {580}
    assert sysinfo.display_pci_vendors == ("0x10de",)


def _kernel_item(version: str) -> Classification:
    profile = load_builtin_profiles()["ubuntu-nvidia"]
    update = PackageUpdate(
        Plane.APT, f"linux-image-{version}", "6.8.0-52.53", action=Action.NEW_INSTALL
    )
    tier, rule, reasons, flags = classify(update, profile, codename="noble", os_version="24.04")
    return Classification(update, tier, rule, reasons=reasons, flags=flags)


@pytest.mark.parametrize(
    ("flavor", "module"),
    [
        ("open", "linux-modules-nvidia-580-open-6.8.0-52-generic"),
        ("proprietary", "linux-modules-nvidia-580-6.8.0-52-generic"),
    ],
)
def test_kmod_gate_uses_generic_flavor_module_names(flavor: str, module: str) -> None:
    profile = load_builtin_profiles()["ubuntu-nvidia"]
    item = _kernel_item("6.8.0-52-generic")
    assert item.tier is Tier.T0_PLATFORM
    host = HostSummary(
        "ubuntu-nvidia",
        "nvidia",
        "ubuntu",
        "noble",
        "6.8.0-51-generic",
        driver_branch=580,
        driver_flavor=flavor,
        os_version="24.04",
    )

    def gates(installed: set[str]) -> list[str]:
        result, _ = evaluate_batch(
            (item,),
            host,
            profile,
            includes_platform=True,
            allow_branch_change=False,
            installed=lambda name: "1" if name in installed else None,
        )
        return [gate.gate_id for gate in result if gate.blocking]

    assert gates(set()) == ["G-KMOD"]
    assert gates({module}) == []
    dkms = replace(host, driver_source="dkms")
    result, _ = evaluate_batch(
        (item,),
        dkms,
        profile,
        includes_platform=True,
        allow_branch_change=False,
        installed=lambda name: None,
    )
    assert "G-KMOD" not in [gate.gate_id for gate in result]


def _doctor(root: Path) -> object:
    fs = FsRoot(root)
    runner = Runner("x86_64", "6.8.0-51-generic")
    sysinfo = collect(fs, runner)
    profile = load_builtin_profiles()["ubuntu-nvidia"]
    host = HostSummary(
        "ubuntu-nvidia",
        "nvidia",
        "ubuntu",
        "noble",
        sysinfo.running_kernel,
        driver_branch=580,
        driver_version=sysinfo.loaded_module_version,
    )
    return collect_input(
        fs,
        runner,
        system=sysinfo,
        host=host,
        profile=profile,
        config=Config(),
        disk_free=lambda path: 1 << 40,
    )


def test_x86_doctor_has_no_kernel_module_findings() -> None:
    data = _doctor(X86)
    assert data.nvidia_expected  # type: ignore[attr-defined]
    assert kernels.check_kernel_modules(data) == []  # type: ignore[arg-type]
    assert secureboot.check_secure_boot_dkms(data) == []  # type: ignore[arg-type]


def _secure_boot_host(tmp_path: Path, *, enabled: bool) -> Path:
    root = tmp_path / "root"
    shutil.copytree(X86, root)
    dkms = root / "lib/modules/6.8.0-51-generic/updates/dkms"
    dkms.mkdir(parents=True)
    (dkms / "nvidia.ko.zst").write_bytes(b"")
    efi = root / EFI
    efi.parent.mkdir(parents=True)
    efi.write_bytes(b"\x06\x00\x00\x00" + (b"\x01" if enabled else b"\x00"))
    return root


def test_secure_boot_with_unenrolled_dkms_key(tmp_path: Path) -> None:
    root = _secure_boot_host(tmp_path, enabled=True)
    findings = secureboot.check_secure_boot_dkms(_doctor(root))  # type: ignore[arg-type]
    assert findings[0].evidence == (
        "Secure Boot: enabled",
        "DKMS NVIDIA module for: 6.8.0-51-generic",
        "/var/lib/shim-signed/mok/MOK.der is missing; the DKMS signing key is unknown",
    )
    cert = root / "var/lib/shim-signed/mok/MOK.der"
    cert.parent.mkdir(parents=True)
    cert.write_bytes(CERT)
    findings = secureboot.check_secure_boot_dkms(_doctor(root))  # type: ignore[arg-type]
    assert findings[0].evidence[-1] == "The enrolled MOK list (MokListRT) is not readable"
    (root / MOK).parent.mkdir(parents=True)
    (root / MOK).write_bytes(b"other enrolled keys")
    findings = secureboot.check_secure_boot_dkms(_doctor(root))  # type: ignore[arg-type]
    assert findings[0].evidence[-1].endswith("is not in the enrolled MOK list (MokListRT)")
    (root / MOK).write_bytes(b"list header" + CERT + b"tail")
    assert secureboot.check_secure_boot_dkms(_doctor(root)) == []  # type: ignore[arg-type]


def test_secure_boot_disabled_or_unknown_is_quiet(tmp_path: Path) -> None:
    root = _secure_boot_host(tmp_path, enabled=False)
    assert secureboot.check_secure_boot_dkms(_doctor(root)) == []  # type: ignore[arg-type]
    (root / EFI).write_bytes(b"\x06")
    assert secureboot.check_secure_boot_dkms(_doctor(root)) == []  # type: ignore[arg-type]
