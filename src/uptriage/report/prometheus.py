"""Prometheus textfile metrics (plan 05 T4.1; names frozen per AQ-14).

Metric names and labels are a public interface; see docs/headless.md.
"""

from __future__ import annotations

from uptriage.model import TIER_SHORT, ScanReport, Severity, Tier, TrackState
from uptriage.report.summary import scanned_at, security_count

_HELP = {
    "uptriage_updates_pending": "Pending updates by risk tier.",
    "uptriage_security_updates_pending": "Pending security updates.",
    "uptriage_gate_blocked": "1 if a blocking safety gate was reported.",
    "uptriage_reboot_required": "1 if the system reports that a reboot is required.",
    "uptriage_vendor_track": "1 for the current vendor OTA track state.",
    "uptriage_driver_branch": "Running NVIDIA driver branch (NaN if unknown).",
    "uptriage_findings": "Doctor findings by severity.",
    "uptriage_last_scan_timestamp_seconds": "Time of the last scan (Unix seconds).",
    "uptriage_scan_success": "1 if the APT plane was scanned successfully.",
}


def _header(name: str) -> list[str]:
    return [f"# HELP {name} {_HELP[name]}", f"# TYPE {name} gauge"]


def render(report: ScanReport) -> str:
    lines: list[str] = []
    lines += _header("uptriage_updates_pending")
    for tier in Tier:
        count = sum(item.tier is tier for item in report.updates)
        lines.append(f'uptriage_updates_pending{{tier="{TIER_SHORT[tier]}"}} {count}')
    lines += _header("uptriage_security_updates_pending")
    lines.append(f"uptriage_security_updates_pending {security_count(report)}")
    lines += _header("uptriage_gate_blocked")
    lines.append(f"uptriage_gate_blocked {int(any(g.blocking for g in report.gates))}")
    lines += _header("uptriage_reboot_required")
    lines.append(f"uptriage_reboot_required {int(report.reboot_required)}")
    lines += _header("uptriage_vendor_track")
    for state in TrackState:
        value = int(report.host.vendor_track is state)
        lines.append(f'uptriage_vendor_track{{state="{state.value}"}} {value}')
    lines += _header("uptriage_driver_branch")
    branch = report.host.driver_branch
    lines.append(f"uptriage_driver_branch {branch if branch is not None else 'NaN'}")
    lines += _header("uptriage_findings")
    for severity in Severity:
        count = sum(item.severity is severity for item in report.findings)
        lines.append(f'uptriage_findings{{severity="{severity.value}"}} {count}')
    when = scanned_at(report)
    lines += _header("uptriage_last_scan_timestamp_seconds")
    lines.append(f"uptriage_last_scan_timestamp_seconds {int(when.timestamp()) if when else 'NaN'}")
    lines += _header("uptriage_scan_success")
    lines.append(f"uptriage_scan_success {int(dict(report.planes).get('apt') == 'ok')}")
    return "\n".join(lines) + "\n"
