"""G-DKMS-BUILD and G-FW-KNOWNBAD (plan 10 B4)."""

from __future__ import annotations

from pathlib import Path

import pytest

from uptriage.backends.dkms import DkmsModule, read_dkms_modules, supports_kernel
from uptriage.backends.system import FsRoot
from uptriage.errors import ConfigError
from uptriage.model import Action, Classification, HostSummary, Origin, PackageUpdate, Plane
from uptriage.policy.classify import classify
from uptriage.policy.firmware import known_bad_firmware, parse_records
from uptriage.policy.gates import evaluate_batch
from uptriage.profiles import load_builtin_profiles

PROFILES = load_builtin_profiles()
UBUNTU = Origin("Ubuntu", "Ubuntu", "noble-updates", "noble", "main", "archive", True, 500)
HOST = HostSummary(
    "ubuntu-nvidia",
    "nvidia",
    "ubuntu",
    "noble",
    "6.8.0-51-generic",
    driver_branch=580,
    driver_flavor="open",
    driver_source="dkms",
    os_version="24.04",
)
NVIDIA_DKMS = DkmsModule("nvidia", "580.95.05", None, ("6.8.0-51-generic",))


def _item(name: str, version: str = "2.0", profile: str = "ubuntu-nvidia") -> Classification:
    update = PackageUpdate(
        Plane.APT, name, version, installed_version="1.0", action=Action.UPGRADE, origins=(UBUNTU,)
    )
    tier, rule, reasons, flags = classify(
        update, PROFILES[profile], codename="noble", os_version="24.04"
    )
    return Classification(update, tier, rule, reasons=reasons, flags=flags)


def _gates(
    items: tuple[Classification, ...],
    *,
    profile: str = "ubuntu-nvidia",
    dkms: tuple[DkmsModule, ...] = (NVIDIA_DKMS,),
    installed: frozenset[str] = frozenset(),
    host: HostSummary = HOST,
) -> dict[str, str]:
    gates, _ = evaluate_batch(
        items,
        host,
        PROFILES[profile],
        includes_platform=True,
        allow_branch_change=False,
        installed=lambda name: "1" if name in installed else None,
        dkms_modules=dkms,
    )
    return {gate.gate_id: gate.reason for gate in gates if gate.blocking}


def test_dkms_gate_requires_headers_for_new_kernels() -> None:
    kernel = _item("linux-image-6.8.0-52-generic")
    reason = _gates((kernel,))["G-DKMS-BUILD"]
    assert "linux-headers-6.8.0-52-generic is neither installed nor planned" in reason
    assert _gates((kernel, _item("linux-headers-6.8.0-52-generic"))) == {}
    assert _gates((kernel,), installed=frozenset({"linux-headers-6.8.0-52-generic"})) == {}
    assert _gates((kernel,), dkms=()) == {}
    assert _gates((_item("libssl3"),)) == {}


def test_dkms_gate_honors_build_exclusive_kernel() -> None:
    limited = DkmsModule("amdgpu", "6.10.5", r"^6\.8\.", ())
    kernel = _item("linux-image-6.11.0-9-generic")
    headers = _item("linux-headers-6.11.0-9-generic")
    reason = _gates((kernel, headers), dkms=(NVIDIA_DKMS, limited))["G-DKMS-BUILD"]
    assert "DKMS amdgpu 6.10.5 excludes this kernel" in reason
    assert supports_kernel(limited, "6.8.0-51-generic")
    assert not supports_kernel(DkmsModule("x", "1", "[", ()), "6.8.0")


def test_read_dkms_modules(tmp_path: Path) -> None:
    root = tmp_path
    source = root / "var/lib/dkms/nvidia/580.95.05/source"
    source.mkdir(parents=True)
    (source / "dkms.conf").write_text('PACKAGE_NAME="nvidia"\nBUILD_EXCLUSIVE_KERNEL="^6\\."\n')
    (root / "var/lib/dkms/nvidia/580.95.05/6.8.0-51-generic").mkdir()
    (root / "var/lib/dkms/nvidia/kernel-6.8.0-51-generic-x86_64").mkdir()
    (root / "var/lib/dkms/nvidia/notes").write_text("")
    (root / "var/lib/dkms/other/build").mkdir(parents=True)
    assert read_dkms_modules(FsRoot(root)) == (
        DkmsModule("nvidia", "580.95.05", "^6\\.", ("6.8.0-51-generic",)),
    )
    assert read_dkms_modules(FsRoot(tmp_path / "missing")) == ()


def test_known_bad_firmware_blocks_with_sources() -> None:
    amd_host = HostSummary("ubuntu-amd", "amd", "ubuntu", "noble", "6.14.0-37-generic")
    bad = _item("linux-firmware", "20251125.git1-0ubuntu1", "ubuntu-amd")
    reason = _gates((bad,), profile="ubuntu-amd", dkms=(), host=amd_host)["G-FW-KNOWNBAD"]
    assert reason.startswith("Known-bad firmware: FW-2025-001 linux-firmware 20251125")
    assert "https://gitlab.com/kernel-firmware/linux-firmware/-/commit/" in reason
    fixed = _item("linux-firmware", "20251212.git1-0ubuntu1", "ubuntu-amd")
    assert "G-FW-KNOWNBAD" not in _gates((fixed,), profile="ubuntu-amd", dkms=(), host=amd_host)
    nvidia = _item("linux-firmware", "20251125.git1-0ubuntu1")
    assert "G-FW-KNOWNBAD" not in _gates((nvidia,), dkms=())


def test_known_bad_records_require_sources() -> None:
    record = known_bad_firmware()[0]
    assert record.sources and record.sysfs == (("mes", "0x00000083"),)
    for text in (
        '[[firmware]]\nid = "x"\n',
        '[[firmware]]\nid = "x"\npackage = "p"\nversions = ["1"]\ncomponent = "c"\n'
        'summary = "s"\nsources = []\n',
        "[[firmware\n",
    ):
        with pytest.raises(ConfigError):
            parse_records(text)
