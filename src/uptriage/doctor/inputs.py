"""Read-only data shared by doctor checks, gathered once per run."""

from __future__ import annotations

import re
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

from uptriage.backends.apt_meta import SourceEntry, parse_source_files
from uptriage.backends.system import FsRoot, SystemInfo
from uptriage.context import Config
from uptriage.model import Classification, HostSummary
from uptriage.profiles import Profile
from uptriage.util.proc import Runner

_FIELD = re.compile(r"([A-Za-z0-9][A-Za-z0-9-]*):[ \t]*(.*)")
_NVIDIA_VENDOR = "0x10de"


@dataclass(frozen=True, slots=True)
class DpkgPackage:
    name: str
    version: str
    arch: str
    source: str
    summary: str  # first line of Description
    selection: str  # install, hold, deinstall or purge


def read_dpkg_status(fs: FsRoot) -> dict[str, DpkgPackage]:
    """Parse installed packages from /var/lib/dpkg/status without running dpkg."""
    packages: dict[str, DpkgPackage] = {}
    text = fs.read_text("/var/lib/dpkg/status") or ""
    for paragraph in re.split(r"\n\s*\n", text):
        fields: dict[str, str] = {}
        for line in paragraph.splitlines():
            if (match := _FIELD.match(line)) is not None:
                fields[match.group(1).casefold()] = match.group(2).strip()
        status = fields.get("status", "").split()
        name = fields.get("package")
        if not name or len(status) != 3 or status[2] != "installed":  # noqa: PLR2004
            continue
        packages.setdefault(
            name,
            DpkgPackage(
                name=name,
                version=fields.get("version", ""),
                arch=fields.get("architecture", ""),
                source=fields.get("source", name).split()[0] if fields.get("source") else name,
                summary=fields.get("description", ""),
                selection=status[0],
            ),
        )
    return packages


def owned_files(fs: FsRoot, prefix: str = "/etc/apt/") -> dict[str, str]:
    """Map files under ``prefix`` to the package that ships them (like ``dpkg -S``)."""
    owners: dict[str, str] = {}
    for listing in fs.glob("/var/lib/dpkg/info/*.list"):
        package = listing.name.removesuffix(".list").partition(":")[0]
        try:
            lines = listing.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            if line.startswith(prefix):
                owners.setdefault(line, package)
    return owners


def _relative_sources(fs: FsRoot, owners: Mapping[str, str]) -> tuple[SourceEntry, ...]:
    entries: list[SourceEntry] = []
    for entry in parse_source_files(fs):
        try:
            name = "/" + Path(entry.file).relative_to(fs.root).as_posix()
        except ValueError:
            name = entry.file
        entries.append(replace(entry, file=name, owner=owners.get(name)))
    return tuple(entries)


def _free_bytes(path: Path) -> int:
    return shutil.disk_usage(path).free


def nvidia_present(fs: FsRoot) -> bool:
    return any(
        (fs.read_text(f"/sys/bus/pci/devices/{device.parent.name}/vendor") or "").strip()
        == _NVIDIA_VENDOR
        for device in fs.glob("/sys/bus/pci/devices/*/vendor")
    )


@dataclass(frozen=True, slots=True)
class DoctorInput:
    fs: FsRoot
    runner: Runner
    system: SystemInfo
    host: HostSummary
    profile: Profile
    config: Config
    packages: Mapping[str, DpkgPackage]
    owners: Mapping[str, str]
    sources: tuple[SourceEntry, ...]
    updates: tuple[Classification, ...] = ()
    now: datetime = field(default_factory=lambda: datetime.now(UTC))
    disk_free: Callable[[Path], int] = _free_bytes

    @property
    def nvidia_expected(self) -> bool:
        """The host should run an NVIDIA driver (GB10 profile or NVIDIA hardware)."""
        return (
            (self.profile.gpu.vendor == "nvidia" and self.profile.gpu.require_module)
            or self.system.loaded_module_version is not None
            or nvidia_present(self.fs)
        )


def collect_input(
    fs: FsRoot,
    runner: Runner,
    *,
    system: SystemInfo,
    host: HostSummary,
    profile: Profile,
    config: Config,
    updates: tuple[Classification, ...] = (),
    now: datetime | None = None,
    disk_free: Callable[[Path], int] | None = None,
) -> DoctorInput:
    owners = owned_files(fs)
    return DoctorInput(
        fs=fs,
        runner=runner,
        system=system,
        host=host,
        profile=profile,
        config=config,
        packages=read_dpkg_status(fs),
        owners=owners,
        sources=_relative_sources(fs, owners),
        updates=updates,
        now=now or datetime.now(UTC),
        disk_free=disk_free or _free_bytes,
    )
