"""Kernel checks: GPU modules per kernel, boot default, fallbacks and retention."""

from __future__ import annotations

from uptriage.backends.apt_sim import simulate_autoremove
from uptriage.backends.system import KernelInfo
from uptriage.doctor.catalog import finding
from uptriage.doctor.inputs import DoctorInput
from uptriage.model import Finding, Severity
from uptriage.verify.kernel import default_kernel

_MAX_KERNELS = 4


def _good(kernel: KernelInfo, branch: int | None) -> bool:
    return kernel.has_image and (
        kernel.has_dkms_module or (branch is not None and kernel.nvidia_module_branch == branch)
    )


def _problem(kernel: KernelInfo, branch: int | None) -> str | None:
    if not kernel.has_image or _good(kernel, branch):
        return None
    if kernel.nvidia_module_branch is None:
        return f"{kernel.version}: no NVIDIA module"
    current = f"running branch {branch}" if branch else "running branch unknown"
    return f"{kernel.version}: NVIDIA {kernel.nvidia_module_branch} module ({current})"


def check_kernel_modules(data: DoctorInput) -> list[Finding]:
    if not data.nvidia_expected:
        return []
    branch = data.host.driver_branch
    problems = {
        kernel.version: problem
        for kernel in data.system.kernels
        if (problem := _problem(kernel, branch)) is not None
    }
    if not problems:
        return []
    default, estimated = default_kernel(data.fs, data.system.kernels)
    evidence = list(problems.values())
    severity = None
    if default in problems:
        severity = Severity.CRITICAL
        note = " (estimated: newest installed kernel)" if estimated else ""
        evidence.append(f"Default boot kernel {default} is affected{note}")
    return [finding("UPT-KRN-001", evidence, severity=severity)]


def check_default_kernel(data: DoctorInput) -> list[Finding]:
    default, estimated = default_kernel(data.fs, data.system.kernels)
    if estimated or default is None or default == data.system.running_kernel:
        return []
    return [
        finding(
            "UPT-KRN-002",
            [f"Running kernel: {data.system.running_kernel}", f"Default boot kernel: {default}"],
        )
    ]


def _fallbacks(data: DoctorInput) -> list[KernelInfo]:
    branch = data.host.driver_branch
    return [
        kernel for kernel in data.system.kernels if not kernel.running and _good(kernel, branch)
    ]


def check_fallback_kernel(data: DoctorInput) -> list[Finding]:
    if not data.nvidia_expected or data.host.driver_branch is None or _fallbacks(data):
        return []
    return [
        finding(
            "UPT-KRN-003",
            [f"Only the running kernel {data.system.running_kernel} has a matching module"],
        )
    ]


def check_autoremove(data: DoctorInput) -> list[Finding]:
    fallbacks = {kernel.version for kernel in _fallbacks(data)}
    if not data.nvidia_expected or not fallbacks:
        return []
    try:
        simulation = simulate_autoremove(data.runner)
    except (OSError, ValueError):
        return []
    removed = sorted(
        version
        for entry in simulation.removals()
        if (name := entry.name.partition(":")[0]).startswith("linux-image-")
        and (version := name.removeprefix("linux-image-")) in fallbacks
    )
    if not removed:
        return []
    return [finding("UPT-KRN-004", [f"autoremove would remove linux-image-{v}" for v in removed])]


def check_orphan_modules(data: DoctorInput) -> list[Finding]:
    orphans = [
        f"/lib/modules/{kernel.version}" for kernel in data.system.kernels if not kernel.has_image
    ]
    return [finding("UPT-KRN-005", orphans)] if orphans else []


def check_kernel_count(data: DoctorInput) -> list[Finding]:
    installed = [kernel.version for kernel in data.system.kernels if kernel.has_image]
    if len(installed) <= _MAX_KERNELS:
        return []
    return [finding("UPT-KRN-006", [f"{len(installed)} kernels: {', '.join(installed)}"])]


CHECKS = (
    check_kernel_modules,
    check_default_kernel,
    check_fallback_kernel,
    check_autoremove,
    check_orphan_modules,
    check_kernel_count,
)
