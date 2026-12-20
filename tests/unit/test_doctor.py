"""Doctor checks against the reference GX10 fixture and synthetic edge cases (T2.3)."""

from __future__ import annotations

import os
import shutil
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from uptriage.backends import gpu as gpu_backend
from uptriage.backends.system import FsRoot, collect
from uptriage.backends.vendor_ota import detect_track
from uptriage.context import Config
from uptriage.doctor import CHECKS, run_checks
from uptriage.doctor.catalog import SPECS, doc_url
from uptriage.doctor.checks import (
    amd,
    apt,
    drivers,
    kernels,
    release,
    repos,
    secureboot,
    system,
)
from uptriage.doctor.inputs import DoctorInput, collect_input, read_dpkg_status
from uptriage.model import (
    Action,
    Classification,
    HostSummary,
    Origin,
    PackageUpdate,
    Plane,
    Severity,
    Tier,
    TrackState,
)
from uptriage.profiles import detect_profile, load_builtin_profiles
from uptriage.util.proc import APT_SIMULATION_PREFIX, ProcResult

GX10 = Path(__file__).resolve().parents[1] / "fixtures" / "gx10-2026-11-27" / "root"
NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
GIB = 1024**3


class Runner:
    def __init__(self, outputs: Mapping[tuple[str, ...], tuple[int, str]] | None = None) -> None:
        self.outputs = dict(outputs or {})
        self.calls: list[tuple[str, ...]] = []

    def run(
        self, argv: Sequence[str], *, timeout: float, env_extra: Mapping[str, str] | None = None
    ) -> ProcResult:
        args = tuple(argv)
        self.calls.append(args)
        defaults = {
            ("/usr/bin/uname", "-r"): (0, "7.0.0-1025-nvidia\n"),
            ("/usr/bin/uname", "-m"): (0, "aarch64\n"),
            ("/usr/bin/systemctl", "get-default"): (0, "graphical.target\n"),
        }
        code, stdout = {**defaults, **self.outputs}.get(args, (0, ""))
        return ProcResult(args, code, stdout, "")


def _input(root: Path, runner: Runner | None = None, **host_changes: object) -> DoctorInput:
    fs = FsRoot(root)
    runner = runner or Runner()
    sysinfo = collect(fs, runner)
    gpu = gpu_backend.query_gpu(fs)
    profile = detect_profile(load_builtin_profiles(), sysinfo, gpu.name).profile
    installed = {name: package.version for name, package in read_dpkg_status(fs).items()}
    track, detail = detect_track(
        fs.path("/opt/nvidia/spark-ota-check/metadata"),
        sysinfo.loaded_module_version,
        installed.get,
        root_owned=False,
    )
    host = HostSummary(
        profile_id=profile.id,
        device_class=profile.device_class,
        os="ubuntu",
        codename="noble",
        running_kernel=sysinfo.running_kernel,
        vendor=sysinfo.dmi.get("sys_vendor"),
        product=sysinfo.dmi.get("product_name"),
        driver_version=sysinfo.loaded_module_version,
        driver_branch=595,
        vendor_track=track,
        vendor_track_detail=detail,
        dashboard_present=True,
        dashboard_active=True,
    )
    return collect_input(
        fs,
        runner,
        system=sysinfo,
        host=replace(host, **host_changes),  # type: ignore[arg-type]
        profile=profile,
        config=Config(),
        now=NOW,
        disk_free=lambda path: 100 * GIB,
    )


@pytest.fixture
def gx10(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    shutil.copytree(GX10, root)
    return root


def _ids(data: DoctorInput) -> set[str]:
    return {item.finding_id for item in run_checks(data)}


def test_reference_gx10_finding_set() -> None:
    data = _input(GX10)
    assert data.host.vendor_track is TrackState.AHEAD
    findings = run_checks(data)
    assert {item.finding_id for item in findings} == {
        "UPT-DRV-001",
        "UPT-DRV-002",
        "UPT-DRV-003",
        "UPT-DRV-006",
        "UPT-KRN-001",
        "UPT-KRN-005",
        "UPT-KRN-006",
        "UPT-REPO-001",
        "UPT-REPO-002",
        "UPT-REPO-003",
        "UPT-REPO-004",
        "UPT-REPO-005",
        "UPT-AUTO-001",
        "UPT-DASH-001",
        "UPT-OEM-001",
    }
    by_id = {item.finding_id: item for item in findings}
    assert by_id["UPT-KRN-001"].evidence == (
        "6.11.0-1014-nvidia: no NVIDIA module",
        "6.14.0-1015-nvidia: no NVIDIA module",
        "6.17.0-1008-nvidia: NVIDIA 590 module (running branch 595)",
        "6.17.0-1031-nvidia: no NVIDIA module",
    )
    assert by_id["UPT-KRN-001"].severity is Severity.WARNING
    assert by_id["UPT-KRN-005"].evidence == tuple(
        f"/lib/modules/6.17.0-10{n}-nvidia" for n in (14, 18, 21)
    )
    duplicates = by_id["UPT-REPO-001"].evidence
    assert len(duplicates) == 2
    assert all("google-chrome" in line or "infisical" in line for line in duplicates), duplicates
    assert by_id["UPT-REPO-002"].evidence == (
        "pipewire-debian/pipewire-upstream "
        "(/etc/apt/sources.list.d/pipewire-debian-ubuntu-pipewire-upstream-noble.sources)",
    )
    assert len(by_id["UPT-REPO-003"].evidence) == 3
    assert len(by_id["UPT-REPO-004"].evidence) == 3
    assert by_id["UPT-REPO-005"].evidence[0].endswith(".sources.dpkg-dist")
    assert by_id["UPT-DRV-003"].evidence == (
        "linux-modules-nvidia-590-open-nvidia-hwe-24.04",
        "nvidia-driver-590-open",
    )
    assert "nvidia-open" in by_id["UPT-DRV-002"].evidence[-1]
    assert "nvidia-driver-595-open" in by_id["UPT-DRV-002"].evidence[-1]
    assert by_id["UPT-DRV-006"].evidence == ("CoherentGPUMemoryMode: (empty)",)
    assert [item.severity for item in findings] == sorted(
        (item.severity for item in findings),
        key=lambda severity: ["CRITICAL", "WARNING", "INFO"].index(severity.value),
    )


def test_every_check_is_registered_and_cataloged() -> None:
    modules = (drivers, secureboot, amd, kernels, repos, release, apt, system)
    assert set(CHECKS) == {check for module in modules for check in module.CHECKS}
    assert all(doc_url(key).endswith(f"/docs/findings/{key}.md") for key in SPECS)
    docs = Path(__file__).resolve().parents[2] / "docs" / "findings"
    for key in SPECS:
        assert (docs / f"{key}.md").is_file(), key
        assert (docs / f"{key}-tr.md").is_file(), key


def test_only_and_minimum_severity_filters() -> None:
    data = _input(GX10)
    assert {item.finding_id for item in run_checks(data, only={"UPT-OEM-001"})} == {"UPT-OEM-001"}
    warnings = run_checks(data, minimum=Severity.WARNING)
    assert warnings and all(item.severity is not Severity.INFO for item in warnings)


def test_failing_check_is_logged_not_fatal(caplog: pytest.LogCaptureFixture) -> None:
    def broken(data: DoctorInput) -> list:  # type: ignore[type-arg]
        raise OSError("unreadable")

    assert run_checks(_input(GX10), checks=(broken,)) == ()
    assert "broken could not complete: unreadable" in caplog.text


def _write(root: Path, path: str, text: str) -> Path:
    target = root / path.lstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return target


def _status(root: Path, *paragraphs: str) -> None:
    status = root / "var/lib/dpkg/status"
    status.write_text(status.read_text() + "\n" + "\n".join(paragraphs))


def test_driver_checks_detect_mismatch_dkms_mixed_branches_and_missing_module(
    gx10: Path,
) -> None:
    _status(
        gx10,
        "Package: libnvidia-compute-580\nStatus: install ok installed\nVersion: 580.95.05-1\n"
        "Description: NVIDIA libcompute package\n",
    )
    dkms = gx10 / "lib/modules/7.0.0-1025-nvidia/updates/dkms"
    dkms.mkdir(parents=True)
    (dkms / "nvidia.ko.zst").write_text("")
    (gx10 / "var/lib/dpkg/status").write_text(
        (gx10 / "var/lib/dpkg/status")
        .read_text()
        .replace(
            "libnvidia-compute-595\nStatus: install ok installed\nArchitecture: arm64\n"
            "Source: nvidia-graphics-drivers-595\nVersion: 595.99.02",
            "libnvidia-compute-595\nStatus: install ok installed\nArchitecture: arm64\n"
            "Source: nvidia-graphics-drivers-595\nVersion: 595.100.01",
        )
    )
    ids = _ids(_input(gx10))
    assert {"UPT-DRV-004", "UPT-DRV-005", "UPT-DRV-007"} <= ids
    (gx10 / "proc/driver/nvidia/version").unlink()
    (gx10 / "proc/driver/nvidia/params").unlink()
    data = _input(gx10, driver_version=None)
    ids = _ids(data)
    assert "UPT-DRV-008" in ids and "UPT-DRV-004" not in ids and "UPT-DRV-006" not in ids


def test_cuda_driver_packages_are_quiet_when_pinned(gx10: Path) -> None:
    _write(
        gx10,
        "/etc/apt/preferences.d/uptriage-cuda-driver",
        "Package: nvidia-open nvidia-driver-open nvidia-dkms-open nvidia-kernel-source-open\n"
        "Pin: release l=NVIDIA CUDA\nPin-Priority: -1\n\n"
        "Package: /^(lib)?nvidia-(driver|compute)(-595)?(-open)?$/\n"
        "Pin: origin developer.download.nvidia.com\nPin-Priority: -1\n\n"
        "Package: broken\nPin-Priority: high\n\nPackage: /[/\nPin: release l=NVIDIA CUDA\n"
        "Pin-Priority: -1\n",
    )
    assert "UPT-DRV-002" not in _ids(_input(gx10))
    for name in gx10.glob("etc/apt/sources.list.d/cuda*"):
        name.unlink()
    assert "UPT-DRV-002" not in _ids(_input(gx10))


def test_cuda_pins_require_exact_hosts_and_labels(gx10: Path) -> None:
    _write(
        gx10,
        "/etc/apt/preferences.d/uptriage-cuda-driver",
        # APT matches an origin pin against the exact host and release keys are
        # exact comma-separated components, so look-alikes must not silence the
        # finding: a substring check would accept both of these.
        "Package: nvidia-open\n"
        "Pin: origin developer.download.nvidia.com.evil.example\nPin-Priority: -1\n\n"
        "Package: nvidia-driver-open\n"
        "Pin: release xl=NVIDIA CUDA\nPin-Priority: -1\n\n",
    )
    assert "UPT-DRV-002" in _ids(_input(gx10))


def test_track_states_that_are_not_reported() -> None:
    for state in (TrackState.ON_TRACK, TrackState.UNKNOWN, TrackState.NOT_APPLICABLE):
        assert drivers.check_vendor_track(_input(GX10, vendor_track=state)) == []
    torn = drivers.check_vendor_track(
        _input(GX10, vendor_track=TrackState.TORN, vendor_track_detail=None)
    )
    assert torn[0].evidence == ("Vendor track: TORN",)


def _grub(root: Path, kernel: str) -> None:
    _write(
        root, "/boot/grub/grub.cfg", f"menuentry 'Ubuntu' {{\n  linux /boot/vmlinuz-{kernel}\n}}\n"
    )


def test_kernel_checks_for_default_boot_and_fallbacks(gx10: Path) -> None:
    _grub(gx10, "6.17.0-1031-nvidia")
    data = _input(gx10)
    krn = kernels.check_kernel_modules(data)[0]
    assert krn.severity is Severity.CRITICAL
    assert krn.evidence[-1] == "Default boot kernel 6.17.0-1031-nvidia is affected"
    assert kernels.check_default_kernel(data)[0].evidence == (
        "Running kernel: 7.0.0-1025-nvidia",
        "Default boot kernel: 6.17.0-1031-nvidia",
    )
    _grub(gx10, "7.0.0-1025-nvidia")
    assert kernels.check_default_kernel(_input(gx10)) == []
    for version in ("7.0.0-1019-nvidia", "7.0.0-1024-nvidia"):
        (gx10 / f"boot/vmlinuz-{version}").unlink()
    data = _input(gx10)
    assert kernels.check_fallback_kernel(data)[0].evidence == (
        "Only the running kernel 7.0.0-1025-nvidia has a matching module",
    )
    assert kernels.check_autoremove(data) == []
    assert kernels.check_kernel_count(data)[0].evidence[0].startswith("5 kernels: ")


def test_kernel_module_checks_skip_hosts_without_nvidia(tmp_path: Path) -> None:
    root = tmp_path / "root"
    _write(root, "/etc/os-release", 'ID=ubuntu\nVERSION_ID="24.04"\nVERSION_CODENAME=noble\n')
    _write(root, "/boot/vmlinuz-6.8.0-50-generic", "")
    _write(root, "/var/lib/dpkg/status", "")
    data = _input(root, driver_branch=None, driver_version=None)
    assert not data.nvidia_expected
    assert _ids(data) <= {"UPT-DASH-001", "UPT-AUTO-001"}


def test_autoremove_of_a_known_good_kernel_is_reported() -> None:
    removal = "Remv linux-image-7.0.0-1019-nvidia [7.0.0-1019.19]\nRemv unrelated [1]\n"
    runner = Runner({(*APT_SIMULATION_PREFIX, "autoremove"): (0, removal)})
    findings = kernels.check_autoremove(_input(GX10, runner))
    assert findings[0].evidence == ("autoremove would remove linux-image-7.0.0-1019-nvidia",)
    assert findings[0].fixable


def _update(
    name: str, *, sites: tuple[str, ...] = ("a.example",), flags: frozenset[str] = frozenset()
) -> Classification:
    origins = tuple(
        Origin("Ubuntu", "Ubuntu", "noble-security", "noble", "main", site, True, 500)
        for site in sites
    )
    update = PackageUpdate(
        Plane.APT, name, "2.0", installed_version="1.0", action=Action.UPGRADE, origins=origins
    )
    return Classification(update, Tier.T2_SECURITY, "TIER.TEST", flags=flags)


def test_repository_checks_for_origins_and_proposed(gx10: Path) -> None:
    _write(
        gx10,
        "/etc/apt/sources.list.d/proposed.list",
        "deb http://ports.ubuntu.com/ubuntu-ports noble-proposed main\n",
    )
    _write(gx10, "/etc/apt/trusted.gpg", "legacy")
    data = replace(
        _input(gx10),
        updates=(_update("nvidia-container-toolkit", sites=("one.example", "two.example")),),
    )
    assert repos.check_proposed(data)[0].evidence == (
        "/etc/apt/sources.list.d/proposed.list: noble-proposed",
    )
    assert repos.check_multiple_origins(data)[0].evidence == (
        "nvidia-container-toolkit 2.0: one.example, two.example",
    )
    assert repos.check_global_keys(data)[-1].evidence[-1] == (
        "/etc/apt/trusted.gpg: legacy global keyring"
    )


def test_apt_checks_for_holds_consistency_phasing_and_list_age(gx10: Path) -> None:
    _status(
        gx10,
        "Package: held-tool\nStatus: hold ok installed\nVersion: 1.0\nDescription: tool\n",
    )
    runner = Runner(
        {
            ("/usr/bin/dpkg", "--audit"): (0, "The following packages are only half configured\n"),
            (*APT_SIMULATION_PREFIX, "check"): (100, ""),
        }
    )
    release = _write(gx10, "/var/lib/apt/lists/ports_dists_noble_InRelease", "")
    old = (NOW - timedelta(days=10)).timestamp()
    os.utime(release, (old, old))
    data = replace(
        _input(gx10, runner),
        updates=(
            _update("held-tool", flags=frozenset({"security"})),
            _update("slow-rollout", flags=frozenset({"phased"})),
        ),
    )
    holds = apt.check_holds(data)[0]
    assert holds.severity is Severity.WARNING
    assert holds.evidence == ("Held: held-tool", "Security updates blocked by holds: held-tool")
    assert apt.check_consistency(data)[0].evidence == (
        "dpkg --audit reports unfinished or broken packages",
        "apt-get check reports unmet dependencies",
    )
    assert apt.check_phasing(data)[0].evidence == ("slow-rollout",)
    assert apt.check_list_age(data)[0].evidence == ("Newest Release file: 2026-11-17 (10 days)",)
    os.utime(release, (NOW.timestamp(), NOW.timestamp()))
    assert apt.check_list_age(_input(gx10)) == []
    assert apt.check_holds(replace(data, updates=()))[0].severity is Severity.INFO


def test_automatic_update_and_needrestart_settings(gx10: Path) -> None:
    _write(
        gx10,
        "/etc/apt/apt.conf.d/zz-local-auto-upgrades",
        'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n',
    )
    _status(
        gx10,
        "Package: needrestart\nStatus: install ok installed\nVersion: 3.6\nDescription: x\n",
    )
    data = _input(gx10)
    assert apt.check_automatic_updates(data) == []
    assert apt.check_needrestart(data)[0].evidence == (
        "restart mode not configured (automatic when not interactive)",
    )
    _write(gx10, "/etc/needrestart/needrestart.conf", "$nrconf{restart} = 'i';\n")
    _write(gx10, "/etc/needrestart/conf.d/50-local.conf", "$nrconf{restart} = 'a';\n")
    assert apt.check_needrestart(_input(gx10))[0].evidence == ("$nrconf{restart} = 'a'",)
    _write(gx10, "/etc/needrestart/conf.d/90-list.conf", "$nrconf{restart} = 'l';\n")
    assert apt.check_needrestart(_input(gx10)) == []


def test_system_checks(gx10: Path) -> None:
    reboot = _write(gx10, "/run/reboot-required", "")
    old = (NOW - timedelta(days=9)).timestamp()
    os.utime(reboot, (old, old))
    (gx10 / "boot").mkdir(exist_ok=True)
    data = replace(
        _input(gx10, Runner({("/usr/bin/systemctl", "get-default"): (0, "multi-user.target\n")})),
        disk_free=lambda path: 10 * 1024 * 1024,
    )
    assert system.check_headless(data)[0].evidence == ("Default target: multi-user.target",)
    assert system.check_pending_reboot(data)[0].evidence == (
        "/run/reboot-required since 2026-11-18 (9 days)",
    )
    assert system.check_disk_space(data)[0].evidence == (
        "/: 10 MiB free (minimum 2048 MiB)",
        "/boot: 10 MiB free (minimum 2048 MiB)",
    )
    os.utime(reboot, (NOW.timestamp(), NOW.timestamp()))
    assert system.check_pending_reboot(data) == []
    inactive = _input(gx10, dashboard_active=None, dashboard_present=True)
    assert (
        system.check_dashboard(inactive)[0].evidence[0]
        == "Dashboard admin service: — (service state unreadable)"
    )
    assert system.check_dashboard(_input(gx10, dashboard_present=False)) == []
    (gx10 / "sys/class/dmi/id/sys_vendor").write_text("NVIDIA\n")
    assert system.check_oem(_input(gx10)) == []


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (None, None),
        ("[DEFAULT]\nPrompt=never\n", None),
        ("[DEFAULT]\nPrompt=lts\n", "Prompt=lts"),
        ("[DEFAULT]\n# Prompt=never\nPrompt=normal\n", "Prompt=normal"),
        ("[DEFAULT]\n", "no Prompt setting (Ubuntu defaults to lts)"),
    ],
)
def test_release_upgrade_prompt_is_reported_not_changed(
    gx10: Path, content: str | None, expected: str | None
) -> None:
    path = gx10 / "etc/update-manager/release-upgrades"
    if content is not None:
        _write(gx10, "/etc/update-manager/release-upgrades", content)
    findings = release.check_release_prompt(_input(gx10))
    if expected is None:
        assert findings == []
        return
    assert findings[0].evidence == (
        f"/etc/update-manager/release-upgrades: {expected}",
        "DGX OS follows NVIDIA's OTA schedule, not Ubuntu's release schedule",
    )
    assert path.read_text() == content
    assert "release-upgrade" not in findings[0].recommendation
