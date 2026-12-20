"""Short headline values shared by the MOTD and one-line formats."""

from __future__ import annotations

from datetime import UTC, datetime

from uptriage.model import ScanReport, Severity, Tier

TIER_WORDS = (
    (Tier.T0_PLATFORM, "platform"),
    (Tier.T1_VENDOR, "vendor"),
    (Tier.T2_SECURITY, "security"),
    (Tier.T3_UPDATES, "updates"),
    (Tier.T4_THIRD_PARTY, "third-party"),
    (Tier.T5_PPA, "ppa"),
    (Tier.FW, "firmware"),
)


def scanned_at(report: ScanReport) -> datetime | None:
    try:
        return datetime.strptime(report.generated_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        return None


def tier_counts(report: ScanReport) -> list[tuple[str, int]]:
    counts = {tier: 0 for tier, _ in TIER_WORDS}
    for item in report.updates:
        counts[item.tier] += 1
    return [(word, counts[tier]) for tier, word in TIER_WORDS if counts[tier]]


def security_count(report: ScanReport) -> int:
    return sum(item.tier is Tier.T2_SECURITY or "security" in item.flags for item in report.updates)


def critical_findings(report: ScanReport) -> int:
    return sum(item.severity is Severity.CRITICAL for item in report.findings)
