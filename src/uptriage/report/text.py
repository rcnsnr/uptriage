"""Human-readable text report (plan 05 T1.7).

Header: host summary. Then one table per tier. Then a summary line.
Colors only on TTY unless NO_COLOR is set.
"""

from __future__ import annotations

import os
import sys

from uptriage.model import (
    TIER_SHORT,
    Classification,
    Finding,
    HostSummary,
    ScanReport,
    Severity,
    Tier,
    TrackState,
)
from uptriage.report.values import unavailable

TIER_TITLES = {
    Tier.T0_PLATFORM: "T0 Platform (kernel/driver — never automatic)",
    Tier.T1_VENDOR: "T1 Vendor (NVIDIA repos — deferred to Dashboard)",
    Tier.T2_SECURITY: "T2 Security (Ubuntu -security)",
    Tier.T3_UPDATES: "T3 Updates (Ubuntu)",
    Tier.T4_THIRD_PARTY: "T4 Third-party",
    Tier.T5_PPA: "T5 PPA / proposed",
    Tier.FW: "FW Firmware",
}

TIER_ORDER = (
    Tier.T0_PLATFORM,
    Tier.T1_VENDOR,
    Tier.T2_SECURITY,
    Tier.T3_UPDATES,
    Tier.T4_THIRD_PARTY,
    Tier.T5_PPA,
    Tier.FW,
)

COLORS = {
    "reset": "\033[0m",
    "bold": "\033[1m",
    "red": "\033[31m",
    "yellow": "\033[33m",
    "green": "\033[32m",
    "dim": "\033[2m",
}


def _use_color(mode: str) -> bool:
    if mode == "never" or os.environ.get("NO_COLOR") is not None:
        return False
    if mode == "always":
        return True
    return sys.stdout.isatty()


def _host_lines(host: HostSummary) -> list[str]:
    lines: list[str] = []
    track = host.vendor_track.value
    if host.vendor_track_detail:
        track += f" — {host.vendor_track_detail}"
    elif host.vendor_track is TrackState.UNKNOWN:
        track = unavailable("vendor OTA recipes were not evaluated")
    if host.driver_version:
        driver = host.driver_version
        if host.driver_branch:
            driver += f" (branch {host.driver_branch}, {host.driver_source})"
    elif host.device_class == "amd":
        driver = "amdgpu (in-kernel; versions in `uptriage doctor`)"
    else:
        driver = unavailable("no loaded NVIDIA module reported")
    session = {
        True: " · headless",
        False: "",
        None: f" · session {unavailable('default systemd target unreadable')}",
    }[host.headless]
    lines.append(
        f"  kernel {host.running_kernel} · driver {driver} · vendor track {track}{session}"
    )
    if host.dashboard_present:
        state = {
            True: "active",
            False: "inactive",
            None: unavailable("service state unreadable"),
        }[host.dashboard_active]
        lines.append(f"  dashboard {state}")
    return lines


def render(report: ScanReport, *, color: str = "auto", tier_filter: set[str] | None = None) -> str:
    use_color = _use_color(color)
    c = COLORS if use_color else dict.fromkeys(COLORS, "")
    lines: list[str] = []
    host = report.host

    lines.append(
        f"{c['bold']}uptriage scan — {host.product or host.device_class} "
        f"({host.profile_id}){c['reset']}"
    )
    lines.extend(_host_lines(host))
    lines.append("")

    by_tier: dict[Tier, list[Classification]] = {t: [] for t in Tier}
    for item in report.updates:
        if tier_filter and TIER_SHORT[item.tier] not in tier_filter:
            continue
        by_tier[item.tier].append(item)

    for tier in TIER_ORDER:
        items = by_tier[tier]
        if not items:
            continue
        color_key = (
            "red"
            if tier in (Tier.T0_PLATFORM, Tier.FW)
            else ("yellow" if tier in (Tier.T1_VENDOR, Tier.T5_PPA) else "green")
        )
        lines.append(f"{c[color_key]}{c['bold']}{TIER_TITLES[tier]} ({len(items)}){c['reset']}")
        for item in sorted(items, key=lambda x: x.update.name):
            u = item.update
            impacts = ",".join(sorted(i.value for i in item.impacts if i.value != "NONE"))
            impact_str = f"  [{impacts}]" if impacts else ""
            flag_str = ""
            interesting = sorted(
                f
                for f in item.flags
                if f
                in (
                    "security",
                    "from_cuda_repo",
                    "driver_branch_change",
                    "vendor_ppa",
                    "dkms",
                    "held",
                    "phased",
                    "kept_back",
                )
            )
            if interesting:
                flag_str = f"  ({', '.join(interesting)})"
            lines.append(
                f"  {u.name:<44} {u.installed_version or '-'} -> {u.candidate_version}"
                f"{impact_str}{flag_str}" + (f" — {item.reasons[0]}" if item.reasons else "")
            )
        lines.append("")

    if report.findings:
        lines.append(f"{c['bold']}Doctor findings ({len(report.findings)}){c['reset']}")
        lines.extend(_finding_lines(report.findings, c))
        lines.append("")

    if report.gates:
        lines.append(f"{c['bold']}Safety gates ({len(report.gates)}){c['reset']}")
        for gate in report.gates:
            color = c["red"] if gate.blocking else c["yellow"]
            state = "blocking" if gate.blocking else "warning"
            lines.append(f"  {color}{state:<9}{c['reset']} {gate.gate_id}  {gate.reason}")
            if gate.remediation:
                lines.append(f"             -> {gate.remediation}")
        lines.append("")

    summary = report.summary()
    flags = summary["status_flags"]
    lines.append(
        f"{c['bold']}total {summary['total']} update(s){c['reset']}"
        + (f" — flags: {', '.join(flags)}" if flags else " — nothing pending")
    )
    lines.extend(f"  {note}" for note in report.simulation_notes)
    if report.refresh is not None and report.refresh.status != "ok":
        detail = f" — {report.refresh.detail}" if report.refresh.detail else ""
        lines.append(
            f"  list refresh {report.refresh.status}{detail}; results use the existing lists"
        )
    if summary["total"]:
        lines.append(
            f"{c['dim']}next: uptriage explain <package> for details; "
            f"uptriage plan to simulate the update batches{c['reset']}"
        )
    return "\n".join(lines) + "\n"


_SEVERITY_COLORS = {Severity.CRITICAL: "red", Severity.WARNING: "yellow", Severity.INFO: "dim"}


def _finding_lines(findings: tuple[Finding, ...], c: dict[str, str]) -> list[str]:
    lines: list[str] = []
    for item in findings:
        color = c[_SEVERITY_COLORS[item.severity]]
        lines.append(
            f"  {color}{item.severity.value:<8}{c['reset']} {item.finding_id}  {item.title}"
        )
        lines.extend(f"             {evidence}" for evidence in item.evidence)
        lines.append(f"             -> {item.recommendation}")
        lines.append(f"             {c['dim']}{item.doc_url}{c['reset']}")
    return lines


def render_findings(findings: tuple[Finding, ...], *, color: str = "auto") -> str:
    """Doctor report: one block per finding, most severe first."""
    c = COLORS if _use_color(color) else dict.fromkeys(COLORS, "")
    if not findings:
        return "uptriage doctor — no findings\n"
    counts = {
        severity: sum(item.severity is severity for item in findings) for severity in Severity
    }
    header = ", ".join(
        f"{count} {severity.value.lower()}" for severity, count in counts.items() if count
    )
    lines = [f"{c['bold']}uptriage doctor — {header}{c['reset']}", *_finding_lines(findings, c)]
    return "\n".join(lines) + "\n"
