"""Doctor finding catalog (plan 04 section 10): IDs, default severities and guidance."""

from __future__ import annotations

from dataclasses import dataclass

from uptriage.model import Finding, Severity

DOC_BASE = "https://github.com/rcnsnr/uptriage/blob/main/docs/findings/"


@dataclass(frozen=True, slots=True)
class FindingSpec:
    finding_id: str
    severity: Severity
    title: str
    recommendation: str
    fixable: bool = False


_INFO, _WARN, _CRIT = Severity.INFO, Severity.WARNING, Severity.CRITICAL

SPECS: dict[str, FindingSpec] = {
    spec.finding_id: spec
    for spec in (
        FindingSpec(
            "UPT-DRV-001",
            _WARN,
            "The installed NVIDIA driver is off the vendor OTA track",
            "Decide the driver branch deliberately; the Dashboard may report the system as torn. "
            "Do not downgrade blindly.",
        ),
        FindingSpec(
            "UPT-DRV-002",
            _WARN,
            "GPU driver packages from the CUDA repository are not pinned away",
            "Pin the CUDA repository's driver packages to priority -1 so the Ubuntu "
            "prebuilt driver stack stays the source (plan 04 section 11).",
            fixable=True,
        ),
        FindingSpec(
            "UPT-DRV-003",
            _INFO,
            "Transitional NVIDIA driver packages are installed",
            "Keep them; Ubuntu uses them to move between driver branches.",
        ),
        FindingSpec(
            "UPT-DRV-004",
            _CRIT,
            "The loaded NVIDIA module differs from the installed userspace driver",
            "Reboot to load the matching module; NVML reports a driver/library mismatch "
            "until then.",
        ),
        FindingSpec(
            "UPT-DRV-005",
            _WARN,
            "Both a prebuilt and a DKMS NVIDIA module are installed for a kernel",
            "Consider removing the DKMS driver package; uptriage does not remove it.",
        ),
        FindingSpec(
            "UPT-DRV-006",
            _INFO,
            "GPU memory mode",
            "Informational; a driver branch change can change this mode.",
        ),
        FindingSpec(
            "UPT-DRV-007",
            _WARN,
            "Driver packages from more than one NVIDIA branch are installed",
            "Check which branch is in use; mixed branches can conflict.",
        ),
        FindingSpec(
            "UPT-DRV-008",
            _CRIT,
            "No NVIDIA kernel module is loaded",
            "Check `lsmod | grep nvidia`, `dmesg` and `nvidia-smi`; the GPU is unusable.",
        ),
        FindingSpec(
            "UPT-SB-001",
            _WARN,
            "Secure Boot may reject the DKMS-built NVIDIA module",
            "Confirm that the DKMS signing key is enrolled as a MOK before rebooting, or use "
            "Ubuntu's signed prebuilt modules.",
        ),
        FindingSpec(
            "UPT-AMD-001",
            _INFO,
            "AMD GPU firmware versions (read-only support)",
            "Check firmware against known regressions before updating linux-firmware; uptriage "
            "does not apply AMD GPU packages yet (ADR-025).",
        ),
        FindingSpec(
            "UPT-KRN-001",
            _WARN,
            "Installed kernels lack a matching NVIDIA module",
            "Do not boot these kernels; remove them or install their module package.",
        ),
        FindingSpec(
            "UPT-KRN-002",
            _INFO,
            "The default boot kernel differs from the running kernel",
            "A reboot is pending; run `uptriage preboot` first.",
        ),
        FindingSpec(
            "UPT-KRN-003",
            _WARN,
            "No backup kernel has a matching NVIDIA module",
            "Keep the previous kernel with its module as a fallback.",
        ),
        FindingSpec(
            "UPT-KRN-004",
            _WARN,
            "`apt-get autoremove` would remove a known-good backup kernel",
            "Do not run autoremove until another known-good kernel is protected.",
            fixable=True,
        ),
        FindingSpec(
            "UPT-KRN-005",
            _INFO,
            "Leftover module directories without a kernel image",
            "Informational; these directories are not bootable kernels.",
        ),
        FindingSpec(
            "UPT-KRN-006",
            _INFO,
            "More than four kernels are installed",
            "Define a retention policy: the running kernel plus one known-good fallback.",
        ),
        FindingSpec(
            "UPT-REPO-001",
            _WARN,
            "The same repository is defined in more than one source file",
            "Remove the duplicate definition.",
        ),
        FindingSpec(
            "UPT-REPO-002",
            _INFO,
            "A PPA not installed by the vendor is enabled",
            "Confirm that its packages should override Ubuntu's.",
        ),
        FindingSpec(
            "UPT-REPO-003",
            _INFO,
            "Vendor-installed PPAs are enabled",
            "Expected; leave them in place.",
        ),
        FindingSpec(
            "UPT-REPO-004",
            _WARN,
            "Globally trusted APT keys without an owning package",
            "Scope each key to its repository with Signed-By instead of trusted.gpg(.d).",
        ),
        FindingSpec(
            "UPT-REPO-005",
            _INFO,
            "Unmerged package configuration files under /etc/apt",
            "Review the vendor's new configuration and merge or remove it.",
        ),
        FindingSpec(
            "UPT-REPO-006",
            _INFO,
            "The same update is offered by more than one repository",
            "Informational: the candidate depends on pinning and repository priority.",
        ),
        FindingSpec(
            "UPT-REPO-007",
            _WARN,
            "The -proposed pocket is enabled",
            "Disable -proposed unless you are testing pre-release updates.",
        ),
        FindingSpec(
            "UPT-REL-001",
            _INFO,
            "Ubuntu offers release upgrades on this system",
            "A release upgrade is your manual decision; uptriage never runs, schedules or "
            "offers one. On DGX OS, wait until NVIDIA supports the new release.",
        ),
        FindingSpec(
            "UPT-APT-001",
            _INFO,
            "Packages are held",
            "Prefer uptriage's gates over holds; holds also block security fixes.",
        ),
        FindingSpec(
            "UPT-APT-002",
            _CRIT,
            "dpkg or APT reports an inconsistent package state",
            "Repair it first, for example with `sudo dpkg --configure -a`.",
        ),
        FindingSpec(
            "UPT-APT-003",
            _INFO,
            "Updates are deferred by phasing",
            "Informational; Ubuntu releases them to this host later.",
        ),
        FindingSpec(
            "UPT-APT-004",
            _WARN,
            "APT package lists are stale",
            "Refresh the lists (`sudo apt-get update`) or enable the uptriage scan timer.",
        ),
        FindingSpec(
            "UPT-AUTO-001",
            _INFO,
            "Automatic updates are fully disabled",
            "Consider the uptriage scan timer to be told about pending updates.",
        ),
        FindingSpec(
            "UPT-AUTO-002",
            _INFO,
            "needrestart may restart services automatically",
            "uptriage sets NEEDRESTART_SUSPEND; other tools may still restart services.",
        ),
        FindingSpec(
            "UPT-DASH-001",
            _INFO,
            "The DGX Dashboard is installed",
            "Let the Dashboard handle platform and vendor updates; never run both at once.",
        ),
        FindingSpec(
            "UPT-SYS-001",
            _INFO,
            "This system is headless",
            "The scan timer, MOTD summary and notifications suit headless use.",
        ),
        FindingSpec(
            "UPT-SYS-002",
            _WARN,
            "A reboot has been pending for a long time",
            "Plan a reboot; run `uptriage preboot` first.",
        ),
        FindingSpec(
            "UPT-SYS-003",
            _WARN,
            "Free disk space is low",
            "Free space before installing updates.",
        ),
        FindingSpec(
            "UPT-OEM-001",
            _INFO,
            "This device is not an NVIDIA Founders Edition",
            "NVIDIA's update guidance targets the Founders Edition; follow your OEM's guidance "
            "for firmware.",
        ),
    )
}


def doc_url(finding_id: str) -> str:
    return f"{DOC_BASE}{finding_id}.md"


def finding(
    finding_id: str, evidence: list[str] | tuple[str, ...], *, severity: Severity | None = None
) -> Finding:
    """Build a finding from its catalog entry."""
    spec = SPECS[finding_id]
    return Finding(
        finding_id=finding_id,
        severity=severity or spec.severity,
        title=spec.title,
        evidence=tuple(evidence),
        recommendation=spec.recommendation,
        doc_url=doc_url(finding_id),
        fixable=spec.fixable,
    )
