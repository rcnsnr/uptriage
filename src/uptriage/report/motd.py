"""MOTD summary: at most six plain-text lines, no ANSI (plan 05 T4.1)."""

from __future__ import annotations

from uptriage.model import ScanReport, TrackState
from uptriage.report.summary import critical_findings, scanned_at, security_count, tier_counts

MAX_LINES = 6
FOOTER = "  Details: uptriage scan"


def render(report: ScanReport) -> str:
    when = scanned_at(report)
    stamp = f" (scan {when:%Y-%m-%d %H:%M} UTC)" if when else ""
    lines = []
    if report.updates:
        security = security_count(report)
        extra = f", {security} security" if security else ""
        lines.append(f"uptriage: {len(report.updates)} update(s) pending{extra}{stamp}")
        lines.append("  " + " · ".join(f"{word} {count}" for word, count in tier_counts(report)))
    else:
        lines.append(f"uptriage: no pending updates{stamp}")
    if report.reboot_required:
        lines.append("  ! Reboot required; run `uptriage preboot` first")
    if any(gate.blocking for gate in report.gates):
        lines.append("  ! A safety gate blocks part of the update plan")
    if critical := critical_findings(report):
        lines.append(f"  ! {critical} critical doctor finding(s); run `uptriage doctor`")
    if report.host.vendor_track in (TrackState.AHEAD, TrackState.BEHIND, TrackState.TORN):
        lines.append(f"  Vendor track: {report.host.vendor_track.value}")
    if len(lines) > 1:
        lines = [*lines[: MAX_LINES - 1], FOOTER]
    return "\n".join(lines) + "\n"
