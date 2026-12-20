"""Regression tests pinned to real Ubuntu archive naming (review F6).

The expected names below were extracted from the noble restricted binary-amd64
Packages indices (noble, noble-updates, noble-security) and from the unpacked
linux-modules-nvidia-535-server-open .deb, which installs its modules into
/lib/modules/<kver>/kernel/nvidia-535srv-open/.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from uptriage.backends.system import FsRoot, discover_kernels
from uptriage.model import TrackState
from uptriage.policy.matchers import package_branch
from uptriage.profiles import load_profiles


def nvidia_profile():
    return load_profiles()["ubuntu-nvidia"]


# Every name in this table exists in the noble restricted index.
@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("nvidia-driver-535", 535),
        ("nvidia-driver-535-open", 535),
        ("nvidia-driver-535-server", 535),
        ("nvidia-driver-535-server-open", 535),
        ("nvidia-driver-570-server-open", 570),
        ("nvidia-utils-535-server", 535),
        ("libnvidia-compute-535-server", 535),
        ("libnvidia-compute-570-server", 570),
        ("nvidia-dkms-535-server-open", 535),
        ("nvidia-dkms-570-open", 570),
        ("nvidia-kernel-source-535-open", 535),
        ("linux-modules-nvidia-535-6.8.0-71-generic", 535),
        ("linux-modules-nvidia-535-open-6.8.0-71-generic", 535),
        ("linux-modules-nvidia-535-server-6.8.0-71-generic", 535),
        ("linux-modules-nvidia-535-server-open-6.8.0-71-generic", 535),
        ("linux-modules-nvidia-535-open-aws-6.14", 535),
        ("linux-modules-nvidia-470-server-6.11.0-1014-aws", 470),
        ("linux-modules-nvidia-525-server-open-azure-fde-lts-24.04", 525),
        ("xserver-xorg-video-nvidia-535", 535),
        ("xserver-xorg-video-nvidia-535-server", 535),
    ],
)
def test_branch_extraction_matches_real_archive_names(name, expected):
    assert package_branch(name, None, nvidia_profile()) == expected


def test_module_dir_flavor_detection_matches_real_deb_layout(tmp_path: Path) -> None:
    """The unpacked server-open .deb installs into nvidia-535srv-open/."""
    layout = (
        ("6.11.0-29-generic", "nvidia-535srv-open", "server-open"),
        ("6.11.0-30-generic", "nvidia-535srv", "server"),
        ("6.11.0-31-generic", "nvidia-535-open", "open"),
        ("6.11.0-32-generic", "nvidia-535", "proprietary"),
    )
    for version, dirname, _flavor in layout:
        module_dir = tmp_path / "lib/modules" / version / "kernel" / dirname
        module_dir.mkdir(parents=True)
        (module_dir / "nvidia.ko").write_text("")
        (tmp_path / "boot").mkdir(exist_ok=True)
        (tmp_path / "boot" / f"vmlinuz-{version}").write_text("")
    kernels = {k.version: k for k in discover_kernels(FsRoot(tmp_path), running="")}
    for version, _dirname, flavor in layout:
        assert kernels[version].nvidia_module_flavor == flavor
    assert kernels["6.11.0-29-generic"].nvidia_module_branch == 535


def test_kernel_gate_uses_server_flavored_module_names() -> None:
    """G-KMOD must look for linux-modules-nvidia-<branch>-server-open-<kver>."""
    from uptriage.model import Classification, HostSummary, PackageUpdate, Plane, Tier
    from uptriage.policy.gates import evaluate_batch

    profile = nvidia_profile()
    host = HostSummary(
        profile_id="ubuntu-nvidia",
        device_class="nvidia",
        os="ubuntu",
        codename="noble",
        running_kernel="6.8.0-70-generic",
        driver_branch=535,
        driver_flavor="server-open",
        driver_source="ubuntu-restricted",
    )
    update = PackageUpdate(
        Plane.APT,
        "linux-image-6.8.0-71-generic",
        "6.8.0-71.71",
        arch="amd64",
        installed_version=None,
    )
    item = Classification(
        update=update, tier=Tier.T0_PLATFORM, rule_id="TIER.T0.KERNEL_IMAGE", reasons=()
    )
    kernel = "6.8.0-71-generic"
    correct = f"linux-modules-nvidia-535-server-open-{kernel}"
    wrong = f"linux-modules-nvidia-535-open-{kernel}"
    installed = {correct: "535.1"}.get

    gates, _ = evaluate_batch(
        (item,),
        host,
        profile,
        includes_platform=True,
        allow_branch_change=False,
        installed=installed,
    )
    assert not any(gate.gate_id == "G-KMOD" for gate in gates)
    # the proprietary and plain-open module names must not satisfy a server-open host
    gates, _ = evaluate_batch(
        (item,),
        host,
        profile,
        includes_platform=True,
        allow_branch_change=False,
        installed={wrong: "535.1"}.get,
    )
    assert any(gate.gate_id == "G-KMOD" and gate.blocking for gate in gates)


def test_kernel_gate_unknown_flavor_accepts_any_real_variant() -> None:
    from uptriage.model import Classification, HostSummary, PackageUpdate, Plane, Tier
    from uptriage.policy.gates import evaluate_batch

    profile = nvidia_profile()
    host = HostSummary(
        profile_id="ubuntu-nvidia",
        device_class="nvidia",
        os="ubuntu",
        codename="noble",
        running_kernel="6.8.0-70-generic",
        driver_branch=535,
        driver_flavor=None,
        driver_source="ubuntu-restricted",
    )
    update = PackageUpdate(
        Plane.APT,
        "linux-image-6.8.0-71-generic",
        "6.8.0-71.71",
        arch="amd64",
        installed_version=None,
    )
    item = Classification(
        update=update, tier=Tier.T0_PLATFORM, rule_id="TIER.T0.KERNEL_IMAGE", reasons=()
    )
    for infix in ("", "-open", "-server", "-server-open"):
        installed = {f"linux-modules-nvidia-535{infix}-6.8.0-71-generic": "535.1"}.get
        gates, _ = evaluate_batch(
            (item,),
            host,
            profile,
            includes_platform=True,
            allow_branch_change=False,
            installed=installed,
        )
        assert not any(gate.gate_id == "G-KMOD" for gate in gates), infix


def test_driver_source_detection_accepts_real_restricted_sources() -> None:
    """_host_summary must resolve ubuntu-restricted for every real source flavor."""
    from unittest.mock import Mock

    from uptriage.backends.gpu import GpuInfo
    from uptriage.backends.system import KernelInfo, OsRelease, SystemInfo
    from uptriage.commands import _host_summary
    from uptriage.profiles import DetectionResult

    os_data = OsRelease("ubuntu", "24.04", "noble")
    running = "6.8.0-71-generic"
    for infix, source in (
        ("", "linux-restricted-modules"),
        ("-open", "linux-restricted-modules-hwe-6.11"),
        ("-server", "linux-restricted-modules-lowlatency"),
        ("-server-open", "linux-restricted-modules-nvidia-6.17"),
        ("-open", "linux-restricted-signatures-hwe-6.11"),
    ):
        kernel = KernelInfo(running, True, 535, "open", False, True)
        sysinfo = SystemInfo({}, os_data, {}, running, (kernel,), None, None, None, "x86_64")
        detection = Mock(spec=DetectionResult)
        detection.profile = nvidia_profile()
        detection.profile_id = "ubuntu-nvidia"
        meta = Mock()
        package = f"linux-modules-nvidia-535{infix}-{running}"
        meta.installed_source.side_effect = (
            lambda name, p=package, s=source: s if name == p else None
        )
        host = _host_summary(
            sysinfo,
            GpuInfo(None, None),
            detection,
            535,
            (TrackState.NOT_APPLICABLE, None),
            Mock(present=False, active=False),
            meta,
        )
        assert host.driver_source == "ubuntu-restricted", (infix, source)


def test_driver_source_stays_unknown_for_foreign_sources() -> None:
    from unittest.mock import Mock

    from uptriage.backends.gpu import GpuInfo
    from uptriage.backends.system import KernelInfo, OsRelease, SystemInfo
    from uptriage.commands import _host_summary
    from uptriage.profiles import DetectionResult

    os_data = OsRelease("ubuntu", "24.04", "noble")
    running = "6.8.0-71-generic"
    kernel = KernelInfo(running, True, 535, "open", False, True)
    sysinfo = SystemInfo({}, os_data, {}, running, (kernel,), None, None, None, "x86_64")
    detection = Mock(spec=DetectionResult)
    detection.profile = nvidia_profile()
    meta = Mock()
    # a locally-built or CUDA-repo module package is not Ubuntu restricted evidence
    meta.installed_source.return_value = "nvidia-graphics-drivers-535"
    host = _host_summary(
        sysinfo,
        GpuInfo(None, None),
        detection,
        535,
        (TrackState.NOT_APPLICABLE, None),
        Mock(present=False, active=False),
        meta,
    )
    assert host.driver_source == "unknown"
