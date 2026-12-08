"""T0.2: model to_dict round-trips through JSON."""

from __future__ import annotations

import json
from importlib import resources

from jsonschema import Draft202012Validator, FormatChecker

from uptriage.model import (
    Action,
    Classification,
    HostSummary,
    Impact,
    Origin,
    PackageUpdate,
    Plane,
    ScanReport,
    Tier,
    TrackState,
)
from uptriage.report import json_out


def sample_classification() -> Classification:
    update = PackageUpdate(
        plane=Plane.APT,
        name="libc6",
        source_name="glibc",
        arch="arm64",
        installed_version="2.39-0ubuntu8",
        candidate_version="2.39-0ubuntu8.6",
        action=Action.UPGRADE,
        origins=(
            Origin(
                origin="Ubuntu",
                label="Ubuntu",
                suite="noble-security",
                codename="noble",
                component="main",
                site="ports.ubuntu.com",
                trusted=True,
                priority=500,
            ),
        ),
        is_security=True,
    )
    return Classification(
        update=update,
        tier=Tier.T2_SECURITY,
        rule_id="TIER.T2.SECURITY_POCKET",
        impacts=frozenset({Impact.SERVICE_RESTART}),
        reasons=("Candidate is published in noble-security",),
        flags=frozenset({"security"}),
    )


def test_classification_json_roundtrip() -> None:
    c = sample_classification()
    encoded = json.dumps(c.to_dict())
    decoded = json.loads(encoded)
    assert decoded["name"] == "libc6"
    assert decoded["tier"] == "T2_SECURITY"
    assert decoded["impacts"] == ["SERVICE_RESTART"]
    assert decoded["origins"][0]["suite"] == "noble-security"
    assert decoded["flags"] == ["security"]


def test_scan_report_exit_codes() -> None:
    host = HostSummary(
        profile_id="gb10-dgxos",
        device_class="gb10",
        os="ubuntu",
        codename="noble",
        running_kernel="7.0.0-1025-nvidia",
        vendor_track=TrackState.AHEAD,
    )
    sec = ScanReport(
        tool_version="0",
        generated_at="2026-01-01T00:00:00Z",
        host=host,
        updates=(sample_classification(),),
    )
    assert sec.exit_code() == 11
    empty = ScanReport(tool_version="0", generated_at="2026-01-01T00:00:00Z", host=host)
    assert empty.exit_code() == 0
    reboot = ScanReport(
        tool_version="0",
        generated_at="2026-01-01T00:00:00Z",
        host=host,
        reboot_required=True,
    )
    assert reboot.exit_code() == 13


def test_summary_counts() -> None:
    host = HostSummary(
        profile_id="generic",
        device_class="generic",
        os="ubuntu",
        codename="noble",
        running_kernel="x",
    )
    report = ScanReport(
        tool_version="0",
        generated_at="t",
        host=host,
        updates=(sample_classification(),),
    )
    summary = report.summary()
    assert summary["total"] == 1
    assert summary["by_tier"]["T2_SECURITY"] == 1
    assert summary["by_tier"]["T0_PLATFORM"] == 0


def test_scan_json_validates_against_packaged_schema() -> None:
    host = HostSummary("generic", "generic", "ubuntu", "noble", "6.8")
    report = ScanReport(
        "0",
        "2026-01-01T00:00:00Z",
        host,
        updates=(sample_classification(),),
        simulation_notes=("Simulation did not plan removals.",),
    )
    data = json.loads(json_out.render(report))
    schema = json.loads(
        resources.files("uptriage.report").joinpath("schema/report.v1.json").read_text()
    )
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    validator.validate(data)
    data["updates"][0]["origins"][0]["priority"] = "500"
    assert not validator.is_valid(data)
