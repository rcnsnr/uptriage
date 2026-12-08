"""T1.1: read-only discovery using a synthetic filesystem and process results."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from uptriage.backends.gpu import GpuInfo, compute_apps_running, query_gpu
from uptriage.backends.system import (
    DashboardInfo,
    FsRoot,
    collect,
    dgx_ota_history,
    query_dashboard,
    read_nvidia_module,
    read_nvidia_procfs,
)
from uptriage.util.proc import ProcResult

_DASHBOARD_UNIT = "dgx-dashboard-admin.service"
_DASHBOARD_EXE = "/opt/nvidia/dgx-dashboard/dashboard-admin"
_DASHBOARD_QUERY = (
    "/usr/bin/systemctl",
    "show",
    "--property=LoadState",
    "--property=ActiveState",
    "--",
    _DASHBOARD_UNIT,
)


class FixtureRunner:
    def __init__(self, commands: Mapping[tuple[str, ...], tuple[int, str]]) -> None:
        self._commands = commands

    def run(
        self, argv: Sequence[str], *, timeout: float, env_extra: Mapping[str, str] | None = None
    ) -> ProcResult:
        args = tuple(argv)
        code, stdout = self._commands[args]
        return ProcResult(args, code, stdout, "")


def _write(fs: FsRoot, path: str, content: str) -> None:
    target = fs.path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def test_collect_discovers_gx10_without_running_uname_for_kernel(tmp_path: Path) -> None:
    fs = FsRoot(tmp_path)
    _write(fs, "/etc/os-release", 'ID=ubuntu\nVERSION_ID="24.04"\nVERSION_CODENAME=noble\n')
    _write(
        fs,
        "/etc/dgx-release",
        'DGX_NAME="DGX Spark"\nDGX_SERIAL_NUMBER="[redacted]"\n'
        'DGX_OTA_VERSION="7.5.0"\nDGX_OTA_DATE="2026-08-01"\n'
        'DGX_OTA_VERSION="7.6.0"\nDGX_OTA_DATE="2026-09-01"\n',
    )
    _write(fs, "/sys/class/dmi/id/product_name", "GX10")
    _write(fs, "/sys/class/dmi/id/sys_vendor", "ASUSTeK COMPUTER INC.")
    _write(fs, "/proc/sys/kernel/osrelease", "7.0.0-1025-nvidia\n")
    _write(
        fs,
        "/proc/driver/nvidia/version",
        "NVRM version: NVIDIA UNIX Open Kernel Module for aarch64  595.99.02  Release Build\n",
    )
    _write(fs, "/proc/driver/nvidia/params", 'CoherentGPUMemoryMode: "CDMM"\n')
    _write(fs, "/boot/vmlinuz-7.0.0-1025-nvidia", "")
    _write(fs, "/lib/modules/7.0.0-1025-nvidia/kernel/nvidia-595-open/nvidia.ko.zst", "")
    _write(fs, "/lib/modules/7.0.0-1019-nvidia/updates/dkms/nvidia.ko", "")
    _write(fs, "/var/run/reboot-required", "")
    sysinfo = collect(
        fs,
        FixtureRunner(
            {
                ("/usr/bin/uname", "-m"): (0, "aarch64\n"),
                ("/usr/bin/systemctl", "get-default"): (0, "graphical.target\n"),
            }
        ),
    )

    assert sysinfo.dmi == {"sys_vendor": "ASUSTeK COMPUTER INC.", "product_name": "GX10"}
    assert sysinfo.os_release.codename == "noble"
    assert sysinfo.dgx_release == {
        "DGX_NAME": "DGX Spark",
        "DGX_OTA_VERSION": "7.6.0",
        "DGX_OTA_DATE": "2026-09-01",
    }
    assert dgx_ota_history(fs) == (("7.5.0", "2026-08-01"), ("7.6.0", "2026-09-01"))
    assert sysinfo.running_kernel == "7.0.0-1025-nvidia"
    assert sysinfo.loaded_module_version == "595.99.02"
    assert sysinfo.loaded_module_flavor == "open"
    assert sysinfo.gpu_memory_mode == "CDMM"
    assert sysinfo.reboot_required
    assert sysinfo.arch == "aarch64"
    assert sysinfo.headless is False

    orphan, running = sysinfo.kernels
    assert orphan.has_dkms_module and not orphan.has_image and not orphan.running
    assert running.nvidia_module_branch == 595 and running.nvidia_module_flavor == "open"
    assert running.has_image and running.running and not running.has_dkms_module


def test_unknown_target_and_offline_default_symlink(tmp_path: Path) -> None:
    fs = FsRoot(tmp_path)
    blank = collect(fs)
    assert blank.default_target is None and blank.headless is None
    assert blank.running_kernel == "" and blank.arch == ""
    assert not blank.reboot_required and blank.kernels == ()
    assert read_nvidia_procfs(fs) == (None, None)

    link = fs.path("/etc/systemd/system/default.target")
    link.parent.mkdir(parents=True)
    link.symlink_to("/usr/lib/systemd/system/multi-user.target")
    assert collect(fs).headless is True


def test_module_version_flavor_and_sysfs_fallback(tmp_path: Path) -> None:
    fs = FsRoot(tmp_path)
    _write(
        fs,
        "/proc/driver/nvidia/version",
        "NVRM version: NVIDIA UNIX x86_64 Kernel Module  580.42.01  Release Build\n",
    )
    assert read_nvidia_module(fs) == ("580.42.01", "proprietary")
    _write(fs, "/proc/driver/nvidia/version", "unknown\n")
    _write(fs, "/sys/module/nvidia/version", "595.99.02\n")
    assert read_nvidia_module(fs) == ("595.99.02", None)


@pytest.mark.parametrize(
    ("code", "stdout", "exe_exists", "expected"),
    [
        (0, "LoadState=loaded\nActiveState=active\n", False, DashboardInfo(True, True)),
        (0, "LoadState=loaded\nActiveState=inactive\n", True, DashboardInfo(True, False)),
        (0, "LoadState=loaded\nActiveState=activating\n", True, DashboardInfo(True, None)),
        (0, "LoadState=not-found\nActiveState=inactive\n", False, DashboardInfo(False, False)),
        (0, "LoadState=not-found\nActiveState=inactive\n", True, DashboardInfo(True, False)),
        (1, "", False, DashboardInfo(None, None)),
        (1, "", True, DashboardInfo(True, None)),
    ],
)
def test_dashboard_presence_and_activity(
    tmp_path: Path, code: int, stdout: str, exe_exists: bool, expected: DashboardInfo
) -> None:
    fs = FsRoot(tmp_path)
    if exe_exists:
        _write(fs, _DASHBOARD_EXE, "")
    runner = FixtureRunner({_DASHBOARD_QUERY: (code, stdout)})
    assert query_dashboard(fs, runner, unit=_DASHBOARD_UNIT, executable=_DASHBOARD_EXE) == expected


def test_gpu_pci_fallback_and_proc_model(tmp_path: Path) -> None:
    fs = FsRoot(tmp_path)
    _write(fs, "/sys/module/nvidia/version", "595.99.02\n")
    proc = "/proc/driver/nvidia/gpus/0000:00:01.0/information"
    pci = "/sys/bus/pci/devices/0000:00:01.0"
    _write(fs, proc, "Model: Unknown\n")
    assert query_gpu(fs) == GpuInfo(None, "595.99.02")
    _write(fs, f"{pci}/vendor", "0x10de\n")
    _write(fs, f"{pci}/device", "0x2e12\n")
    assert query_gpu(fs) == GpuInfo("NVIDIA GB10", "595.99.02")
    _write(fs, f"{pci}/device", "0x0000\n")
    _write(fs, proc, "Model: NVIDIA example GPU\n")
    assert query_gpu(fs) == GpuInfo("NVIDIA example GPU", "595.99.02")


def test_compute_activity_reports_visible_uvm_client(tmp_path: Path) -> None:
    fs = FsRoot(tmp_path)
    assert compute_apps_running(fs) is None
    fd = fs.path("/proc/123/fd/4")
    fd.parent.mkdir(parents=True)
    assert compute_apps_running(fs) is False
    fd.symlink_to("/dev/nvidia-uvm")
    assert compute_apps_running(fs) is True


def test_compute_activity_reports_incomplete_process_visibility(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fs = FsRoot(tmp_path)
    fd = fs.path("/proc/123/fd/4")
    fd.parent.mkdir(parents=True)
    fd.symlink_to("/dev/null")
    original = Path.readlink

    def readlink(path: Path) -> Path:
        if path == fd:
            raise PermissionError
        return original(path)

    monkeypatch.setattr(Path, "readlink", readlink)
    assert compute_apps_running(fs) is None


def test_reference_gx10_kernel_fixture(fixtures_dir: Path) -> None:
    reference = fixtures_dir / "gx10-2026-11-27"
    expected = json.loads((reference / "expected/host.json").read_text(encoding="utf-8"))
    fs = FsRoot(reference / "root")
    sysinfo = collect(
        fs,
        FixtureRunner(
            {
                ("/usr/bin/uname", "-r"): (0, expected["running_kernel"]),
                ("/usr/bin/uname", "-m"): (0, "aarch64"),
                ("/usr/bin/systemctl", "get-default"): (0, "graphical.target"),
            }
        ),
    )

    assert sysinfo.dmi["sys_vendor"] == expected["vendor"]
    assert sysinfo.dmi["product_name"] == expected["product"]
    assert sysinfo.running_kernel == expected["running_kernel"]
    assert sysinfo.loaded_module_version is not None
    assert int(sysinfo.loaded_module_version.split(".")[0]) == expected["driver_branch"]
    assert query_gpu(fs).name == "NVIDIA GB10"
    assert [
        {
            "version": kernel.version,
            "has_image": kernel.has_image,
            "nvidia_module_branch": kernel.nvidia_module_branch,
        }
        for kernel in sysinfo.kernels
    ] == expected["kernels"]
