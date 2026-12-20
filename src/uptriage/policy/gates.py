"""Safety checks over the package changes resolved for a plan batch."""

from __future__ import annotations

from collections.abc import Callable

from uptriage.backends.dkms import DkmsModule, supports_kernel
from uptriage.model import (
    Classification,
    GateResult,
    HostSummary,
    PackageUpdate,
    Severity,
    Tier,
    TrackState,
)
from uptriage.policy.firmware import known_bad_firmware
from uptriage.policy.matchers import (
    FLAVOR_INFIX,
    is_dkms_package,
    kernel_version_of,
    package_branch,
)
from uptriage.profiles import Profile, matches_any

INSPECT_ONLY_RULE = "RULE.GPU.INSPECT_ONLY"

_FIRST_CDMM_BRANCH = 615


def blocking_gate(
    gate_id: str, subjects: tuple[str, ...], reason: str, remediation: str | None = None
) -> GateResult:
    return GateResult(
        gate_id,
        Severity.CRITICAL,
        True,
        subjects,
        reason,
        remediation,
    )


def inspect_only(update: PackageUpdate, profile: Profile) -> bool:
    """Packages a profile reports but never applies (ADR-025: AMD is read-only first)."""
    gpu = profile.gpu
    name = update.name.split(":", 1)[0]
    return matches_any(name, gpu.inspect_only_globs) is not None or any(
        origin.site in gpu.inspect_only_sites for origin in update.origins if origin.site
    )


def inspect_only_reason(profile: Profile) -> str:
    return (
        f"{INSPECT_ONLY_RULE}: {profile.gpu.vendor.upper()} GPU packages are inspect-only "
        "until hardware validation (ADR-025)."
    )


def _gpu_branch(item: Classification, profile: Profile) -> int | None:
    return package_branch(item.update.name, item.update.candidate_version, profile)


def _is_gpu_platform(item: Classification, profile: Profile) -> bool:
    return item.tier is Tier.T0_PLATFORM and (
        item.rule_id.startswith("TIER.T0.GPU_") or _gpu_branch(item, profile) is not None
    )


def _primary_origin(item: Classification, profile: Profile) -> bool:
    if profile.driver.get("primary_source") != "ubuntu-restricted":
        return False
    known_ubuntu_origins = profile.tier_lists("T2").get("origins", [])
    return all(
        origin.trusted
        and origin.origin in known_ubuntu_origins
        and origin.component == "restricted"
        for origin in item.update.origins
    ) and bool(item.update.origins)


def _gpu_gates(
    items: tuple[Classification, ...],
    host: HostSummary,
    profile: Profile,
    *,
    allow_branch_change: bool,
) -> tuple[tuple[GateResult, ...], frozenset[int]]:
    gates: list[GateResult] = []
    gpu_items = tuple(item for item in items if _is_gpu_platform(item, profile))
    foreign = tuple(
        item.update.name
        for item in gpu_items
        if "from_cuda_repo" in item.flags or not _primary_origin(item, profile)
    )
    if foreign:
        gates.append(
            blocking_gate(
                "G-FOREIGN",
                foreign,
                "The GPU update is not exclusively from the profile's primary driver source.",
                "Use candidates from the configured primary Ubuntu driver repository.",
            )
        )
    dkms = tuple(item.update.name for item in items if is_dkms_package(item.update.name))
    if dkms and host.driver_source == "ubuntu-restricted":
        gates.append(
            blocking_gate(
                "G-DKMS",
                dkms,
                "The batch introduces or changes DKMS packages on a precompiled NVIDIA stack.",
                "Use the precompiled modules for this driver and kernel.",
            )
        )

    branches = {
        item.update.name: branch
        for item in gpu_items
        if "transitional" not in item.flags and (branch := _gpu_branch(item, profile)) is not None
    }
    targets = frozenset(branches.values())
    changed = tuple(name for name, branch in branches.items() if branch != host.driver_branch)
    if len(targets) > 1:
        gates.append(
            blocking_gate(
                "G-BRANCH", tuple(branches), "The batch mixes incompatible NVIDIA driver branches."
            )
        )
    elif changed:
        target = next(iter(targets))
        verifiable = host.driver_branch is not None
        authorized = allow_branch_change and verifiable
        detail = f"NVIDIA driver branch {host.driver_branch or 'unknown'} → {target}."
        if host.gpu_memory_mode is not None:
            detail += f" Current GPU memory mode: {host.gpu_memory_mode}."
        if target >= _FIRST_CDMM_BRANCH:
            detail += " Review the coherent GPU memory mode before proceeding."
        gates.append(
            GateResult(
                "G-BRANCH",
                Severity.WARNING if authorized else Severity.CRITICAL,
                not authorized,
                changed,
                detail,
                "Review driver, GPU memory mode, and workload compatibility.",
                "--allow-branch-change" if verifiable else None,
            )
        )
    return tuple(gates), targets


def _kernel_gate(
    items: tuple[Classification, ...],
    host: HostSummary,
    profile: Profile,
    targets: frozenset[int],
    installed: Callable[[str], str | None],
) -> GateResult | None:
    kernel_versions = {
        version for item in items if (version := kernel_version_of(item.update.name)) is not None
    }
    if len(targets) == 1 and host.driver_branch not in targets:
        kernel_versions.add(host.running_kernel)
    if not kernel_versions or (not profile.driver and host.driver_branch is None):
        return None
    if host.driver_source == "dkms":
        return None  # DKMS-built modules are checked by G-DKMS-BUILD, not by package name

    branch = next(iter(targets)) if len(targets) == 1 else host.driver_branch
    module_pattern = profile.driver.get("module_pkg_pattern")
    if branch is None or not module_pattern:
        return blocking_gate(
            "G-KMOD",
            tuple(sorted(kernel_versions)),
            "The NVIDIA branch or matching precompiled module package could not be established.",
            "Verify the detected profile and active driver before planning a kernel update.",
        )

    package_names = {item.update.name.split(":", 1)[0] for item in items}
    # Real archive naming: linux-modules-nvidia-<branch>[-server][-open]-<kver>.
    # A known driver flavor pins the exact infix; an unknown flavor accepts any,
    # since presence of any variant is the best available evidence then.
    infixes = (
        (FLAVOR_INFIX[host.driver_flavor],)
        if host.driver_flavor in FLAVOR_INFIX
        else tuple(sorted(set(FLAVOR_INFIX.values())))
    )
    missing: list[str] = []
    for kernel in sorted(kernel_versions):
        modules = [
            profile.fill(module_pattern, codename=host.codename, os_version=host.os_version or "")
            .replace("{branch}", str(branch))
            .replace("{open}", infix)
            .replace("{kver}", kernel)
            for infix in infixes
        ]
        if not any(module in package_names or installed(module) is not None for module in modules):
            missing.append(kernel)
    if missing:
        return blocking_gate(
            "G-KMOD",
            tuple(missing),
            f"The listed kernels have no matching installed or planned NVIDIA {branch} module.",
            "Wait for matching kernel modules and plan again before rebooting.",
        )
    return None


def _dkms_gate(
    items: tuple[Classification, ...],
    dkms_modules: tuple[DkmsModule, ...],
    installed: Callable[[str], str | None],
) -> GateResult | None:
    kernels = sorted(
        {version for item in items if (version := kernel_version_of(item.update.name)) is not None}
    )
    if not kernels or not dkms_modules:
        return None
    planned = {item.update.name.split(":", 1)[0] for item in items}
    problems: list[str] = []
    for kernel in kernels:
        headers = f"linux-headers-{kernel}"
        if headers not in planned and installed(headers) is None:
            problems.append(f"{kernel}: {headers} is neither installed nor planned")
        problems.extend(
            f"{kernel}: DKMS {module.name} {module.version} excludes this kernel "
            f"(BUILD_EXCLUSIVE_KERNEL {module.build_exclusive_kernel})"
            for module in dkms_modules
            if not supports_kernel(module, kernel)
        )
    if not problems:
        return None
    return blocking_gate(
        "G-DKMS-BUILD",
        tuple(kernels),
        "DKMS cannot build every installed module for the new kernel: " + "; ".join(problems),
        "Plan the matching kernel headers, or wait for a DKMS module that supports the kernel.",
    )


def _firmware_gate(items: tuple[Classification, ...], profile: Profile) -> GateResult | None:
    hits = [
        (item, record)
        for item in items
        for record in known_bad_firmware()
        if record.matches_package(
            item.update.name, item.update.candidate_version, profile.gpu.vendor
        )
    ]
    if not hits:
        return None
    reasons = "; ".join(
        f"{record.record_id} {item.update.name} {item.update.candidate_version}: "
        f"{record.component}. {record.summary} Sources: {', '.join(record.sources)}"
        for item, record in hits
    )
    return blocking_gate(
        "G-FW-KNOWNBAD",
        tuple(sorted({item.update.name for item, _ in hits})),
        f"Known-bad firmware: {reasons}",
        "Wait for a fixed firmware release, or update manually after reading the sources.",
    )


def evaluate_batch(
    items: tuple[Classification, ...],
    host: HostSummary,
    profile: Profile,
    *,
    includes_platform: bool,
    allow_branch_change: bool,
    installed: Callable[[str], str | None],
    dkms_modules: tuple[DkmsModule, ...] = (),
) -> tuple[tuple[GateResult, ...], int | None]:
    gpu_gates, targets = _gpu_gates(items, host, profile, allow_branch_change=allow_branch_change)
    gates = list(gpu_gates)
    if held := tuple(item.update.name for item in items if inspect_only(item.update, profile)):
        gates.append(
            blocking_gate(
                "G-INSPECT-ONLY",
                held,
                inspect_only_reason(profile),
                "Update these packages yourself after checking vendor guidance.",
            )
        )
    if firmware_gate := _firmware_gate(items, profile):
        gates.append(firmware_gate)
    if includes_platform:
        if dkms_gate := _dkms_gate(items, dkms_modules, installed):
            gates.append(dkms_gate)
        if any(gate.gate_id == "G-BRANCH" and gate.blocking for gate in gpu_gates):
            targets = frozenset()
        if kernel_gate := _kernel_gate(items, host, profile, targets, installed):
            gates.append(kernel_gate)
        if host.vendor_track in (TrackState.AHEAD, TrackState.BEHIND, TrackState.TORN):
            gates.append(
                GateResult(
                    "G-OFFTRACK",
                    Severity.WARNING,
                    False,
                    tuple(item.update.name for item in items if item.tier is Tier.T0_PLATFORM),
                    f"The system is {host.vendor_track.value} relative to the NVIDIA OTA track.",
                    "Review the vendor track and available recovery kernel before proceeding.",
                )
            )
    target_branch = None
    if (
        includes_platform
        and allow_branch_change
        and host.driver_branch is not None
        and len(targets) == 1
        and host.driver_branch not in targets
        and not any(gate.blocking for gate in gates)
    ):
        target_branch = next(iter(targets))
    return tuple(gates), target_branch
