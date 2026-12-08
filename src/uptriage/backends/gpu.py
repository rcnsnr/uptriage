"""Read-only GPU hardware and compute activity discovery."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from uptriage.backends.system import FsRoot, read_nvidia_module

# NVIDIA's supported GPU table identifies PCI device 10de:2e12 as GB10.
# https://github.com/NVIDIA/open-gpu-kernel-modules#compatible-gpus
_GB10_DEVICE = ("0x10de", "0x2e12")
_UVM_DEVICE = "/dev/nvidia-uvm"


@dataclass(frozen=True, slots=True)
class GpuInfo:
    name: str | None
    driver_version: str | None


def _read_model(information: Path) -> str | None:
    try:
        with information.open(encoding="utf-8", errors="replace") as data:
            for line in data:
                if line.startswith("Model:"):
                    model = line.partition(":")[2].strip()
                    return model if model and model.casefold() != "unknown" else None
    except OSError:
        pass
    return None


def _has_gb10(fs: FsRoot) -> bool:
    for device in fs.glob("/sys/bus/pci/devices/*/vendor"):
        vendor = fs.read_text(f"/sys/bus/pci/devices/{device.parent.name}/vendor") or ""
        if vendor.strip().casefold() != _GB10_DEVICE[0]:
            continue
        device_id = fs.read_text(f"/sys/bus/pci/devices/{device.parent.name}/device") or ""
        if device_id.strip().casefold() == _GB10_DEVICE[1]:
            return True
    return False


def query_gpu(fs: FsRoot) -> GpuInfo:
    """Read the GPU model and loaded module version without initializing NVML."""
    driver_version, _ = read_nvidia_module(fs)
    if _has_gb10(fs):
        return GpuInfo(name="NVIDIA GB10", driver_version=driver_version)
    for information in fs.glob("/proc/driver/nvidia/gpus/*/information"):
        name = _read_model(information)
        if name is not None:
            return GpuInfo(name=name, driver_version=driver_version)
    return GpuInfo(name=None, driver_version=driver_version)


def compute_apps_running(fs: FsRoot) -> bool | None:
    """Check for NVIDIA UVM users, returning None if process access is incomplete."""
    try:
        processes = tuple(fs.path("/proc").iterdir())
    except OSError:
        return None
    incomplete = False
    for process in processes:
        if not process.name.isdecimal():
            continue
        try:
            for fd in (process / "fd").iterdir():
                try:
                    target = str(fd.readlink()).removesuffix(" (deleted)")
                except (FileNotFoundError, ProcessLookupError):
                    continue  # descriptors can be closed while this snapshot is read
                if target == _UVM_DEVICE:
                    return True
        except (FileNotFoundError, ProcessLookupError):
            continue  # a process can exit during the snapshot
        except OSError:
            incomplete = True
    return None if incomplete else False
