"""One-line status for `uptriage status` and scripts (plan 05 T4.1)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from uptriage.model import ScanReport, TrackState
from uptriage.report.summary import critical_findings, scanned_at, security_count, tier_counts

STALE_AFTER = timedelta(hours=24)


def render(report: ScanReport, *, now: datetime | None = None) -> str:
    total = len(report.updates)
    parts = []
    if total:
        counts = tier_counts(report)
        parts.append(f"{total} pending ({', '.join(f'{word} {n}' for word, n in counts)})")
        security = security_count(report)
        if security > dict(counts).get("security", 0):
            parts.append(f"{security} security")
    else:
        parts.append("up to date")
    if report.reboot_required:
        parts.append("reboot required")
    if any(gate.blocking for gate in report.gates):
        parts.append("gate blocked")
    if critical := critical_findings(report):
        parts.append(f"{critical} critical finding(s)")
    if report.host.vendor_track in (TrackState.AHEAD, TrackState.BEHIND, TrackState.TORN):
        parts.append(f"vendor track {report.host.vendor_track.value}")
    when = scanned_at(report)
    if when is not None and (now or datetime.now(UTC)) - when > STALE_AFTER:
        parts.append(f"stale: scanned {when:%Y-%m-%d %H:%M} UTC")
    return "uptriage: " + " · ".join(parts) + "\n"
