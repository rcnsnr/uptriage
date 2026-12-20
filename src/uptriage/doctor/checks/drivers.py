"""NVIDIA driver checks: vendor track, CUDA repository pins, branches, loaded module."""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass

from uptriage.doctor.catalog import finding
from uptriage.doctor.inputs import DoctorInput
from uptriage.model import Finding, TrackState
from uptriage.policy.matchers import FLAVOR_INFIX

_CUDA_SITE = "developer.download.nvidia.com/compute/cuda"
# Unversioned names the CUDA repository uses for its newest branch (plan 01 K-1).
_CUDA_UNVERSIONED = (
    "nvidia-open",
    "nvidia-driver-open",
    "nvidia-dkms-open",
    "nvidia-kernel-source-open",
    "libnvidia-compute",
)
_DRIVER_BRANCH = re.compile(r"^(?:nvidia-driver|libnvidia-compute)-(\d{3})(?:-server)?(?:-open)?$")
_TRANSITIONAL_NAME = re.compile(
    r"^(?:nvidia-driver-\d{3}(?:-server)?(?:-open)?"
    r"|linux-modules-nvidia-\d{3}(?:-server)?(?:-open)?-.+)$"
)
_COHERENT = re.compile(r'^CoherentGPUMemoryMode:[ \t]*"?([^"\r\n]*)"?[ \t]*$', re.MULTILINE)
_UPSTREAM = re.compile(r"^(?:\d+:)?([^-]+)")


@dataclass(frozen=True, slots=True)
class Pin:
    packages: tuple[str, ...]
    pin: str
    priority: int


def parse_preferences(text: str) -> list[Pin]:
    """Parse APT preferences stanzas; malformed stanzas are skipped."""
    pins: list[Pin] = []
    for stanza in re.split(r"\n\s*\n", text):
        fields: dict[str, str] = {}
        for line in stanza.splitlines():
            if line.lstrip().startswith("#") or ":" not in line:
                continue
            key, _, value = line.partition(":")
            fields[key.strip().casefold()] = value.strip()
        try:
            priority = int(fields["pin-priority"])
        except (KeyError, ValueError):
            continue
        if "package" in fields and "pin" in fields:
            pins.append(Pin(tuple(fields["package"].split()), fields["pin"], priority))
    return pins


def _matches_package(pattern: str, name: str) -> bool:
    if pattern.startswith("/") and pattern.endswith("/") and len(pattern) > 1:
        try:
            return re.search(pattern[1:-1], name) is not None
        except re.error:
            return False
    return fnmatch.fnmatchcase(name, pattern)


def _targets_cuda(pin: Pin, label: str) -> bool:
    kind, _, rest = pin.pin.strip().partition(" ")
    if kind.casefold() == "release":
        wanted = f"l={label}".casefold()
        return any(part.strip().casefold() == wanted for part in rest.split(","))
    # APT matches an origin pin against the exact host name; a substring check
    # would also match look-alike hosts such as "developer.download.nvidia.com.evil".
    if kind.casefold() == "origin":
        return rest.strip().strip('"').casefold() == "developer.download.nvidia.com"
    return False


def unpinned_cuda_packages(data: DoctorInput, names: tuple[str, ...]) -> list[str]:
    label = str(data.profile.driver.get("cuda_repo_label", "NVIDIA CUDA"))
    pins: list[Pin] = []
    for name in (
        "/etc/apt/preferences",
        *(
            "/" + path.relative_to(data.fs.root).as_posix()
            for path in data.fs.glob("/etc/apt/preferences.d/*")
        ),
    ):
        pins.extend(parse_preferences(data.fs.read_text(name) or ""))
    blocking = [pin for pin in pins if pin.priority < 0 and _targets_cuda(pin, label)]
    return [
        name
        for name in names
        if not any(_matches_package(item, name) for pin in blocking for item in pin.packages)
    ]


def check_vendor_track(data: DoctorInput) -> list[Finding]:
    track = data.host.vendor_track
    if track not in (TrackState.AHEAD, TrackState.BEHIND, TrackState.TORN):
        return []
    detail = f" ({data.host.vendor_track_detail})" if data.host.vendor_track_detail else ""
    return [finding("UPT-DRV-001", [f"Vendor track: {track.value}{detail}"])]


def check_cuda_pins(data: DoctorInput) -> list[Finding]:
    cuda = sorted(
        {entry.file for entry in data.sources if any(_CUDA_SITE in u for u in entry.uris)}
    )
    if not cuda or not data.nvidia_expected:
        return []
    names = list(_CUDA_UNVERSIONED)
    if branch := data.host.driver_branch:
        # Only the host's own flavor combination needs pinning; requiring pins for
        # flavors the host does not use would be noise. Unknown flavor falls back
        # to the two most common combinations.
        infix = FLAVOR_INFIX.get(data.host.driver_flavor or "")
        if infix is None:
            driver_names = [f"nvidia-driver-{branch}", f"nvidia-driver-{branch}-open"]
            compute = f"libnvidia-compute-{branch}"
        else:
            driver_names = [f"nvidia-driver-{branch}{infix}"]
            compute = f"libnvidia-compute-{branch}{'-server' if 'server' in infix else ''}"
        names += [*driver_names, compute]
    unpinned = unpinned_cuda_packages(data, tuple(names))
    if not unpinned:
        return []
    return [
        finding(
            "UPT-DRV-002",
            [f"CUDA repository source: {name}" for name in cuda]
            + [f"Not pinned below 0: {', '.join(unpinned)}"],
        )
    ]


def check_transitional(data: DoctorInput) -> list[Finding]:
    found = sorted(
        package.name
        for package in data.packages.values()
        if _TRANSITIONAL_NAME.match(package.name) and "transitional" in package.summary.casefold()
    )
    return [finding("UPT-DRV-003", found)] if found else []


def check_userspace_mismatch(data: DoctorInput) -> list[Finding]:
    loaded = data.system.loaded_module_version
    branch = data.host.driver_branch
    package = next(
        (
            data.packages[name]
            for name in (f"libnvidia-compute-{branch}", f"libnvidia-compute-{branch}-server")
            if branch and name in data.packages
        ),
        None,
    )
    if not loaded or package is None:
        return []
    match = _UPSTREAM.match(package.version)
    if match is None or match.group(1) == loaded:
        return []
    return [
        finding(
            "UPT-DRV-004",
            [f"Loaded module: {loaded}", f"{package.name}: {package.version}"],
        )
    ]


def check_dkms_and_prebuilt(data: DoctorInput) -> list[Finding]:
    both = [
        f"{kernel.version}: prebuilt nvidia-{kernel.nvidia_module_branch} and DKMS module"
        for kernel in data.system.kernels
        if kernel.has_dkms_module and kernel.nvidia_module_branch is not None
    ]
    return [finding("UPT-DRV-005", both)] if both else []


def check_memory_mode(data: DoctorInput) -> list[Finding]:
    match = _COHERENT.search(data.fs.read_text("/proc/driver/nvidia/params") or "")
    if match is None:
        return []
    value = match.group(1).strip() or "(empty)"
    return [finding("UPT-DRV-006", [f"CoherentGPUMemoryMode: {value}"])]


def check_mixed_branches(data: DoctorInput) -> list[Finding]:
    branches: dict[str, list[str]] = {}
    for package in data.packages.values():
        match = _DRIVER_BRANCH.match(package.name)
        if match and "transitional" not in package.summary.casefold():
            branches.setdefault(match.group(1), []).append(package.name)
    if len(branches) < 2:  # noqa: PLR2004
        return []
    return [
        finding(
            "UPT-DRV-007",
            [
                f"Branch {branch}: {', '.join(sorted(names))}"
                for branch, names in sorted(branches.items())
            ],
        )
    ]


def check_module_loaded(data: DoctorInput) -> list[Finding]:
    if not data.nvidia_expected or data.system.loaded_module_version or data.host.driver_version:
        return []
    return [finding("UPT-DRV-008", ["/proc/driver/nvidia/version is missing or unreadable"])]


CHECKS = (
    check_vendor_track,
    check_cuda_pins,
    check_transitional,
    check_userspace_mismatch,
    check_dkms_and_prebuilt,
    check_memory_mode,
    check_mixed_branches,
    check_module_loaded,
)
