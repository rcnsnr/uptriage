"""Core data model for uptriage.

All dataclasses are frozen with slots. Serialization uses snake_case keys
and is validated against report/schema/report.v1.json.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any


class Plane(enum.Enum):
    APT = "apt"
    SNAP = "snap"
    FLATPAK = "flatpak"
    FWUPD = "fwupd"


class Tier(enum.Enum):
    T0_PLATFORM = "T0_PLATFORM"
    T1_VENDOR = "T1_VENDOR"
    T2_SECURITY = "T2_SECURITY"
    T3_UPDATES = "T3_UPDATES"
    T4_THIRD_PARTY = "T4_THIRD_PARTY"
    T5_PPA = "T5_PPA"
    FW = "FW"


# Precedence for multi-origin candidates: higher wins (plan 04 section 2).
TIER_PRECEDENCE = (
    Tier.T4_THIRD_PARTY,
    Tier.T5_PPA,
    Tier.T3_UPDATES,
    Tier.T2_SECURITY,
    Tier.T1_VENDOR,
    Tier.FW,
    Tier.T0_PLATFORM,
)

TIER_SHORT = {
    Tier.T0_PLATFORM: "T0",
    Tier.T1_VENDOR: "T1",
    Tier.T2_SECURITY: "T2",
    Tier.T3_UPDATES: "T3",
    Tier.T4_THIRD_PARTY: "T4",
    Tier.T5_PPA: "T5",
    Tier.FW: "FW",
}


class Impact(enum.Enum):
    NONE = "NONE"
    SERVICE_RESTART = "SERVICE_RESTART"
    CONTAINER_RESTART = "CONTAINER_RESTART"
    SESSION_RESTART = "SESSION_RESTART"
    APP_RESTART = "APP_RESTART"
    PKG_MGMT_SELF = "PKG_MGMT_SELF"
    DASHBOARD_SELF = "DASHBOARD_SELF"
    GPU_USERSPACE_MISMATCH = "GPU_USERSPACE_MISMATCH"
    REBOOT = "REBOOT"
    SHUTDOWN = "SHUTDOWN"


class Action(enum.Enum):
    UPGRADE = "UPGRADE"
    NEW_INSTALL = "NEW_INSTALL"
    REMOVE = "REMOVE"
    DOWNGRADE = "DOWNGRADE"
    KEPT_BACK = "KEPT_BACK"
    PHASED_DEFERRED = "PHASED_DEFERRED"
    HELD = "HELD"


class Severity(enum.Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class TrackState(enum.Enum):
    ON_TRACK = "ON_TRACK"
    AHEAD = "AHEAD"
    BEHIND = "BEHIND"
    TORN = "TORN"
    UNKNOWN = "UNKNOWN"
    NOT_APPLICABLE = "NOT_APPLICABLE"


@dataclass(frozen=True, slots=True)
class Origin:
    origin: str | None
    label: str | None
    suite: str | None
    codename: str | None
    component: str | None
    site: str | None
    trusted: bool
    priority: int
    source_file: str | None = None
    source_file_owner: str | None = None
    version_priority: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "origin": self.origin,
            "label": self.label,
            "suite": self.suite,
            "codename": self.codename,
            "component": self.component,
            "site": self.site,
            "trusted": self.trusted,
            "priority": self.priority,
            "source_file": self.source_file,
            "source_file_owner": self.source_file_owner,
            "version_priority": self.version_priority,
        }


@dataclass(frozen=True, slots=True)
class PackageUpdate:
    plane: Plane
    name: str
    candidate_version: str
    source_name: str | None = None
    arch: str | None = None
    installed_version: str | None = None
    action: Action = Action.UPGRADE
    origins: tuple[Origin, ...] = ()
    is_security: bool = False
    section: str | None = None
    priority_field: str | None = None
    is_auto_installed: bool | None = None
    download_size: int | None = None
    extra: tuple[tuple[str, str], ...] = ()

    def extra_dict(self) -> dict[str, str]:
        return dict(self.extra)

    def to_dict(self) -> dict[str, Any]:
        return {
            "plane": self.plane.value,
            "name": self.name,
            "source_name": self.source_name,
            "arch": self.arch,
            "installed_version": self.installed_version,
            "candidate_version": self.candidate_version,
            "action": self.action.value,
            "origins": [o.to_dict() for o in self.origins],
            "is_security": self.is_security,
            "section": self.section,
            "priority_field": self.priority_field,
            "is_auto_installed": self.is_auto_installed,
            "download_size": self.download_size,
            "extra": self.extra_dict(),
        }


@dataclass(frozen=True, slots=True)
class Classification:
    update: PackageUpdate
    tier: Tier
    rule_id: str
    impacts: frozenset[Impact] = frozenset()
    reasons: tuple[str, ...] = ()
    flags: frozenset[str] = frozenset()

    def to_dict(self) -> dict[str, Any]:
        d = self.update.to_dict()
        d["tier"] = self.tier.value
        d["impacts"] = sorted(i.value for i in self.impacts)
        d["rule_id"] = self.rule_id
        d["reasons"] = list(self.reasons)
        d["flags"] = sorted(self.flags)
        return d


@dataclass(frozen=True, slots=True)
class GateResult:
    gate_id: str
    severity: Severity
    blocking: bool
    subjects: tuple[str, ...]
    reason: str
    remediation: str | None = None
    override_flag: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate_id": self.gate_id,
            "severity": self.severity.value,
            "blocking": self.blocking,
            "subjects": list(self.subjects),
            "reason": self.reason,
            "remediation": self.remediation,
            "override_flag": self.override_flag,
        }


@dataclass(frozen=True, slots=True)
class Batch:
    batch_id: str
    tier: Tier | None
    packages: tuple[tuple[str, str], ...]
    impacts: frozenset[Impact] = frozenset()
    requires_reboot: bool = False
    simulated_ok: bool = False
    simulation_notes: tuple[str, ...] = ()
    new_packages: tuple[str, ...] = ()
    target_driver_branch: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "batch_id": self.batch_id,
            "tier": self.tier.value if self.tier else None,
            "packages": [[n, v] for n, v in self.packages],
            "impacts": sorted(i.value for i in self.impacts),
            "requires_reboot": self.requires_reboot,
            "simulated_ok": self.simulated_ok,
            "simulation_notes": list(self.simulation_notes),
            "new_packages": list(self.new_packages),
            "target_driver_branch": self.target_driver_branch,
        }


@dataclass(frozen=True, slots=True)
class HostSummary:
    profile_id: str
    device_class: str
    os: str
    codename: str
    running_kernel: str
    vendor: str | None = None
    product: str | None = None
    dgx_os_version: str | None = None
    driver_version: str | None = None
    driver_branch: int | None = None
    driver_flavor: str | None = None
    driver_source: str = "unknown"
    gpu_memory_mode: str | None = None
    vendor_track: TrackState = TrackState.UNKNOWN
    vendor_track_detail: str | None = None
    headless: bool | None = None
    dashboard_present: bool | None = None
    dashboard_active: bool | None = None
    os_version: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "profile_id": self.profile_id,
            "device_class": self.device_class,
            "vendor": self.vendor,
            "product": self.product,
            "os": self.os,
            "codename": self.codename,
            "dgx_os_version": self.dgx_os_version,
            "running_kernel": self.running_kernel,
            "driver_version": self.driver_version,
            "driver_branch": self.driver_branch,
            "driver_flavor": self.driver_flavor,
            "driver_source": self.driver_source,
            "gpu_memory_mode": self.gpu_memory_mode,
            "vendor_track": self.vendor_track.value,
            "vendor_track_detail": self.vendor_track_detail,
            "headless": self.headless,
            "dashboard_present": self.dashboard_present,
            "dashboard_active": self.dashboard_active,
        }


@dataclass(frozen=True, slots=True)
class Plan:
    plan_id: str
    created_at: str
    host: HostSummary
    apt_lists_fingerprint: str
    batches: tuple[Batch, ...] = ()
    excluded: tuple[Classification, ...] = ()
    gates: tuple[GateResult, ...] = ()
    blocked: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "created_at": self.created_at,
            "host": self.host.to_dict(),
            "apt_lists_fingerprint": self.apt_lists_fingerprint,
            "batches": [b.to_dict() for b in self.batches],
            "excluded": [c.to_dict() for c in self.excluded],
            "gates": [g.to_dict() for g in self.gates],
            "blocked": self.blocked,
        }


@dataclass(frozen=True, slots=True)
class Finding:
    finding_id: str
    severity: Severity
    title: str
    evidence: tuple[str, ...]
    recommendation: str
    doc_url: str
    fixable: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "finding_id": self.finding_id,
            "severity": self.severity.value,
            "title": self.title,
            "evidence": list(self.evidence),
            "recommendation": self.recommendation,
            "doc_url": self.doc_url,
            "fixable": self.fixable,
        }


@dataclass(frozen=True, slots=True)
class RefreshOutcome:
    """Result of the `scan --refresh` list update (plan 05 T4.3); absent without `--refresh`."""

    status: str  # ok | skipped-lock | skipped-config | failed
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"status": self.status, "detail": self.detail}


@dataclass(frozen=True, slots=True)
class ScanReport:
    """Top-level scan result; serialized as report schema v1."""

    tool_version: str
    generated_at: str
    host: HostSummary
    updates: tuple[Classification, ...] = ()
    gates: tuple[GateResult, ...] = ()
    findings: tuple[Finding, ...] = ()
    planes: tuple[tuple[str, str], ...] = ()
    reboot_required: bool = False
    schema: str = field(default="uptriage.report/v1")
    simulation_notes: tuple[str, ...] = ()
    refresh: RefreshOutcome | None = None

    def status_flags(self) -> list[str]:
        flags: list[str] = []
        tiers = {c.tier for c in self.updates}
        has_security = Tier.T2_SECURITY in tiers or any("security" in c.flags for c in self.updates)
        if has_security:
            flags.append("security_pending")
        if tiers & {Tier.T3_UPDATES, Tier.T4_THIRD_PARTY, Tier.T5_PPA}:
            flags.append("updates_pending")
        if Tier.T1_VENDOR in tiers:
            flags.append("vendor_pending")
        if Tier.T0_PLATFORM in tiers:
            flags.append("platform_pending")
        if Tier.FW in tiers:
            flags.append("firmware_pending")
        if self.reboot_required:
            flags.append("reboot_required")
        if any(g.blocking for g in self.gates):
            flags.append("gate_blocked")
        if any(f.severity is Severity.CRITICAL for f in self.findings):
            flags.append("critical_finding")
        if self.host.vendor_track in (TrackState.AHEAD, TrackState.BEHIND, TrackState.TORN):
            flags.append("off_vendor_track")
        return sorted(flags)

    def summary(self) -> dict[str, Any]:
        by_tier = {t.value: 0 for t in Tier}
        for c in self.updates:
            by_tier[c.tier.value] += 1
        return {
            "total": len(self.updates),
            "by_tier": by_tier,
            "reboot_required": self.reboot_required,
            "status_flags": self.status_flags(),
        }

    def exit_code(self) -> int:
        """Exit code contract from plan 03 section 6.3 (highest wins)."""
        flags = set(self.status_flags())
        if "gate_blocked" in flags or "critical_finding" in flags:
            return 20
        if "reboot_required" in flags:
            return 13
        if "platform_pending" in flags or "firmware_pending" in flags or "vendor_pending" in flags:
            return 12
        if "security_pending" in flags:
            return 11
        if "updates_pending" in flags:
            return 10
        return 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "tool_version": self.tool_version,
            "generated_at": self.generated_at,
            "host": self.host.to_dict(),
            "summary": self.summary(),
            "updates": [c.to_dict() for c in self.updates],
            "gates": [g.to_dict() for g in self.gates],
            "findings": [f.to_dict() for f in self.findings],
            "planes": dict(self.planes),
            "simulation_notes": list(self.simulation_notes),
            "refresh": self.refresh.to_dict() if self.refresh else None,
        }
