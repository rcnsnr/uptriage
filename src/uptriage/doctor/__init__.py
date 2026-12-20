"""Doctor: read-only health and hygiene findings (plan 04 section 10)."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from uptriage.doctor.checks import (
    amd,
    apt,
    drivers,
    kernels,
    release,
    repos,
    secureboot,
    system,
)
from uptriage.doctor.inputs import DoctorInput
from uptriage.model import Finding, Severity
from uptriage.util import log as log_util

log = log_util.get("doctor")

Check = Callable[[DoctorInput], list[Finding]]
CHECKS: tuple[Check, ...] = (
    *drivers.CHECKS,
    *secureboot.CHECKS,
    *amd.CHECKS,
    *kernels.CHECKS,
    *repos.CHECKS,
    *release.CHECKS,
    *apt.CHECKS,
    *system.CHECKS,
)
SEVERITY_RANK = {Severity.CRITICAL: 0, Severity.WARNING: 1, Severity.INFO: 2}


def run_checks(
    data: DoctorInput,
    *,
    only: Iterable[str] | None = None,
    minimum: Severity = Severity.INFO,
    checks: tuple[Check, ...] = CHECKS,
) -> tuple[Finding, ...]:
    """Run every check and return findings sorted by severity, then ID."""
    wanted = set(only) if only is not None else None
    findings: list[Finding] = []
    for check in checks:
        try:
            findings.extend(check(data))
        except OSError as exc:
            log.warning("%s could not complete: %s", check.__name__, exc)
    return tuple(
        sorted(
            (
                item
                for item in findings
                if (wanted is None or item.finding_id in wanted)
                and SEVERITY_RANK[item.severity] <= SEVERITY_RANK[minimum]
            ),
            key=lambda item: (SEVERITY_RANK[item.severity], item.finding_id),
        )
    )
