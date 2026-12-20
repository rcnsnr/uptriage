"""System discovery backend (plan 03 section 5.1).

Collects the host summary read-only. All file access goes through FsRoot so
tests can point at a fixture tree. Privacy rule: any dgx-release key whose
name contains SERIAL is omitted from the parsed result.
"""

from __future__ import annotations

import platform
import re
from dataclasses import dataclass
from pathlib import Path

from uptriage.util.proc import Runner

DMI_FIELDS = ("sys_vendor", "product_name", "product_family", "board_name")
# DMI serial fields are intentionally absent — never read them.

_NVRM_RE = re.compile(
    r"^NVRM version:[ \t]+NVIDIA UNIX(?P<description>[^\n]*?\bKernel Module)"
    r"(?: for \S+)?[ \t]+(?P<version>\d+\.\d+(?:\.\d+)?)(?=\s|$)",
    re.MULTILINE,
)
_NVIDIA_VERSION_RE = re.compile(r"\d+\.\d+(?:\.\d+)?")
_MODULE_DIR_RE = re.compile(r"^nvidia-(\d+)(srv)?(?:-(open|proprietary))?$")
_COHERENT_RE = re.compile(r'^CoherentGPUMemoryMode:\s*"?([^"\s]+)"?', re.MULTILINE)


@dataclass(frozen=True, slots=True)
class FsRoot:
    """Filesystem root abstraction. Production uses Path('/'); tests use fixtures."""

    root: Path

    def path(self, absolute: str) -> Path:
        """Map an absolute path like '/etc/os-release' into this root."""
        return self.root / absolute.lstrip("/")

    def read_text(self, absolute: str) -> str | None:
        try:
            return self.path(absolute).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

    def exists(self, absolute: str) -> bool:
        return self.path(absolute).exists()

    def glob(self, pattern: str) -> list[Path]:
        """Glob with an absolute-style pattern like '/boot/vmlinuz-*'."""
        return sorted(self.root.glob(pattern.lstrip("/")))


@dataclass(frozen=True, slots=True)
class KernelInfo:
    version: str
    has_image: bool
    nvidia_module_branch: int | None  # from /lib/modules/<k>/kernel/nvidia-<branch>-open
    nvidia_module_flavor: str | None
    has_dkms_module: bool
    running: bool


@dataclass(frozen=True, slots=True)
class OsRelease:
    os_id: str
    version_id: str
    codename: str


@dataclass(frozen=True, slots=True)
class SystemInfo:
    dmi: dict[str, str]
    os_release: OsRelease
    dgx_release: dict[str, str]  # already serial-free
    running_kernel: str
    kernels: tuple[KernelInfo, ...]
    loaded_module_version: str | None  # /proc/driver/nvidia/version
    gpu_memory_mode: str | None
    default_target: str | None  # systemctl get-default
    arch: str
    loaded_module_flavor: str | None = None
    reboot_required: bool = False
    display_pci_vendors: tuple[str, ...] = ()  # PCI vendor IDs of display controllers

    @property
    def headless(self) -> bool | None:
        if self.default_target is None:
            return None
        return self.default_target != "graphical.target"


@dataclass(frozen=True, slots=True)
class DashboardInfo:
    present: bool | None
    active: bool | None


def parse_key_value_file(text: str, *, drop_serial: bool = False) -> dict[str, str]:
    """Parse KEY="value" lines. Drops SERIAL keys entirely when requested."""
    result: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if drop_serial and "SERIAL" in key.upper():
            continue
        result[key] = value.strip().strip('"')
    return result


def display_pci_vendors(fs: FsRoot) -> tuple[str, ...]:
    """PCI vendor IDs of display controllers (class 0x03xxxx), read from sysfs."""
    vendors: set[str] = set()
    for device in fs.glob("/sys/bus/pci/devices/*/class"):
        base = f"/sys/bus/pci/devices/{device.parent.name}"
        if (fs.read_text(f"{base}/class") or "").strip().casefold().startswith("0x03"):
            vendor = (fs.read_text(f"{base}/vendor") or "").strip().casefold()
            if vendor:
                vendors.add(vendor)
    return tuple(sorted(vendors))


def read_dmi(fs: FsRoot) -> dict[str, str]:
    out: dict[str, str] = {}
    for field in DMI_FIELDS:
        value = fs.read_text(f"/sys/class/dmi/id/{field}")
        if value is not None:
            out[field] = value.strip()
    return out


def read_os_release(fs: FsRoot) -> OsRelease:
    data = parse_key_value_file(fs.read_text("/etc/os-release") or "")
    return OsRelease(
        os_id=data.get("ID", "unknown"),
        version_id=data.get("VERSION_ID", ""),
        codename=data.get("VERSION_CODENAME", ""),
    )


def read_dgx_release(fs: FsRoot) -> dict[str, str]:
    """Parse /etc/dgx-release without retaining SERIAL fields in the result.

    Note: the file appends one DGX_OTA_VERSION/DGX_OTA_DATE pair per applied OTA;
    later keys overwrite earlier ones here, and ota_history() keeps the sequence.
    """
    text = fs.read_text("/etc/dgx-release")
    if text is None:
        return {}
    return parse_key_value_file(text, drop_serial=True)


def dgx_ota_history(fs: FsRoot) -> tuple[tuple[str, str], ...]:
    """Ordered (version, date) pairs of applied OTAs from /etc/dgx-release."""
    text = fs.read_text("/etc/dgx-release")
    if text is None:
        return ()
    pairs: list[tuple[str, str]] = []
    version: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("DGX_OTA_VERSION="):
            version = line.partition("=")[2].strip().strip('"')
        elif line.startswith("DGX_OTA_DATE=") and version is not None:
            pairs.append((version, line.partition("=")[2].strip().strip('"')))
            version = None
    return tuple(pairs)


def _query(runner: Runner | None, argv: list[str]) -> str | None:
    if runner is None:
        return None
    try:
        result = runner.run(argv, timeout=5)
    except (OSError, ValueError):
        return None
    if result.returncode == 0:
        return result.stdout.strip() or None
    return None


def running_kernel(fs: FsRoot, runner: Runner | None) -> str:
    from_proc = (fs.read_text("/proc/sys/kernel/osrelease") or "").strip()
    if from_proc:
        return from_proc
    from_runner = _query(runner, ["/usr/bin/uname", "-r"])
    if from_runner:
        return from_runner
    return platform.release() if fs.root == Path("/") else ""


def discover_kernels(fs: FsRoot, running: str) -> tuple[KernelInfo, ...]:
    versions: set[str] = set()
    for image in fs.glob("/boot/vmlinuz-*"):
        versions.add(image.name.removeprefix("vmlinuz-"))
    modules_root = fs.path("/lib/modules")
    if modules_root.is_dir():
        for entry in modules_root.iterdir():
            if entry.is_dir() and entry.name[0].isdigit():
                versions.add(entry.name)

    infos: list[KernelInfo] = []
    for version in sorted(versions):
        has_image = fs.path(f"/boot/vmlinuz-{version}").is_file()
        branch: int | None = None
        flavor: str | None = None
        mod_dir = fs.path(f"/lib/modules/{version}/kernel")
        if mod_dir.is_dir():
            for child in sorted(mod_dir.iterdir()):
                match = _MODULE_DIR_RE.match(child.name)
                if match:
                    has_module = any(child.glob("nvidia.ko*"))
                    if has_module:
                        branch = int(match.group(1))
                        # Real archive layout: server modules live in nvidia-<branch>srv*
                        # directories; the flavor axis matters for module package names.
                        kind = match.group(3)
                        if match.group(2):
                            flavor = "server-open" if kind == "open" else "server"
                        else:
                            flavor = kind or "proprietary"
                        break
        dkms_dir = fs.path(f"/lib/modules/{version}/updates/dkms")
        has_dkms = dkms_dir.is_dir() and any(dkms_dir.glob("nvidia.ko*"))
        infos.append(
            KernelInfo(
                version=version,
                has_image=has_image,
                nvidia_module_branch=branch,
                nvidia_module_flavor=flavor,
                has_dkms_module=has_dkms,
                running=(version == running),
            )
        )
    return tuple(infos)


def read_nvidia_module(fs: FsRoot) -> tuple[str | None, str | None]:
    """Return the loaded NVIDIA module's version and flavor."""
    version_text = fs.read_text("/proc/driver/nvidia/version") or ""
    match = _NVRM_RE.search(version_text)
    if match:
        flavor = "open" if "Open" in match["description"].split() else "proprietary"
        return match["version"], flavor
    version = (fs.read_text("/sys/module/nvidia/version") or "").strip()
    if _NVIDIA_VERSION_RE.fullmatch(version):
        return version, None
    return None, None


def read_nvidia_procfs(fs: FsRoot) -> tuple[str | None, str | None]:
    """Return the loaded module version and coherent GPU memory mode."""
    module_version, _ = read_nvidia_module(fs)
    return module_version, _gpu_memory_mode(fs)


def _gpu_memory_mode(fs: FsRoot) -> str | None:
    params_text = fs.read_text("/proc/driver/nvidia/params") or ""
    match = _COHERENT_RE.search(params_text)
    return match.group(1) if match else None


def default_target(fs: FsRoot, runner: Runner | None) -> str | None:
    target = _query(runner, ["/usr/bin/systemctl", "get-default"])
    if target:
        return target if target.endswith(".target") else None
    for directory in ("/etc/systemd/system", "/usr/lib/systemd/system"):
        try:
            target = fs.path(f"{directory}/default.target").readlink().name
        except OSError:
            continue
        return target if target.endswith(".target") else None
    return None


def query_dashboard(
    fs: FsRoot,
    runner: Runner | None,
    *,
    unit: str | None,
    executable: str | None,
) -> DashboardInfo:
    """Discover the Dashboard service without starting or changing it."""
    if unit is None and executable is None:
        return DashboardInfo(False, False)
    present = None
    if executable and Path(executable).is_absolute():
        try:
            present = fs.path(executable).is_file()
        except OSError:
            pass
    if unit is None:
        return DashboardInfo(present, None)
    details = _query(
        runner,
        [
            "/usr/bin/systemctl",
            "show",
            "--property=LoadState",
            "--property=ActiveState",
            "--",
            unit,
        ],
    )
    if details is None:
        return DashboardInfo(True if present else None, None)
    properties = parse_key_value_file(details)
    load = properties.get("LoadState")
    active = properties.get("ActiveState")
    if load in ("loaded", "masked"):
        present = True
    elif load == "not-found" and not present:
        return DashboardInfo(False, False)
    if active in ("active", "reloading", "refreshing"):
        return DashboardInfo(present, True)
    if active in ("inactive", "failed"):
        return DashboardInfo(present, False)
    return DashboardInfo(present, None)


def collect(fs: FsRoot, runner: Runner | None = None) -> SystemInfo:
    """Collect all system information with read-only file and command access."""
    running = running_kernel(fs, runner)
    module_version, module_flavor = read_nvidia_module(fs)
    arch = platform.machine() if fs.root == Path("/") else _query(runner, ["/usr/bin/uname", "-m"])
    return SystemInfo(
        dmi=read_dmi(fs),
        os_release=read_os_release(fs),
        dgx_release=read_dgx_release(fs),
        running_kernel=running,
        kernels=discover_kernels(fs, running),
        loaded_module_version=module_version,
        gpu_memory_mode=_gpu_memory_mode(fs),
        default_target=default_target(fs, runner),
        arch=arch or "",
        loaded_module_flavor=module_flavor,
        display_pci_vendors=display_pci_vendors(fs),
        reboot_required=fs.exists("/run/reboot-required") or fs.exists("/var/run/reboot-required"),
    )
