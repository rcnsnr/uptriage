"""JSON report output (schema v1)."""

from __future__ import annotations

import json

from uptriage.model import ScanReport


def render(report: ScanReport) -> str:
    return json.dumps(report.to_dict(), indent=2, sort_keys=False) + "\n"
