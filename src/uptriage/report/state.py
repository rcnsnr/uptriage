"""Scan state files for headless use (plan 05 T4.1).

`scan --write-state` stores the last report as JSON plus pre-rendered MOTD and
Prometheus text. Every file is written atomically (temporary file + rename),
so readers such as node_exporter or the MOTD script never see half a file.
"""

from __future__ import annotations

import json
import os
import stat
import tempfile
from pathlib import Path
from typing import Any

from uptriage.errors import GateBlocked
from uptriage.model import (
    Action,
    Classification,
    Finding,
    GateResult,
    HostSummary,
    Impact,
    Origin,
    PackageUpdate,
    Plane,
    RefreshOutcome,
    ScanReport,
    Severity,
    Tier,
    TrackState,
)

STATE_FILE = "state.json"
DOCTOR_FILE = "doctor.json"
MOTD_FILE = "motd.txt"


def _origin(data: dict[str, Any]) -> Origin:
    return Origin(
        origin=data.get("origin"),
        label=data.get("label"),
        suite=data.get("suite"),
        codename=data.get("codename"),
        component=data.get("component"),
        site=data.get("site"),
        trusted=bool(data.get("trusted", False)),
        priority=int(data.get("priority", 0)),
        source_file=data.get("source_file"),
        source_file_owner=data.get("source_file_owner"),
        version_priority=data.get("version_priority"),
    )


def _classification(data: dict[str, Any]) -> Classification:
    update = PackageUpdate(
        plane=Plane(data["plane"]),
        name=str(data["name"]),
        candidate_version=str(data["candidate_version"]),
        source_name=data.get("source_name"),
        arch=data.get("arch"),
        installed_version=data.get("installed_version"),
        action=Action(data.get("action", "UPGRADE")),
        origins=tuple(_origin(item) for item in data.get("origins", [])),
        is_security=bool(data.get("is_security", False)),
        section=data.get("section"),
        priority_field=data.get("priority_field"),
        is_auto_installed=data.get("is_auto_installed"),
        download_size=data.get("download_size"),
        extra=tuple(sorted((str(k), str(v)) for k, v in data.get("extra", {}).items())),
    )
    return Classification(
        update=update,
        tier=Tier(data["tier"]),
        rule_id=str(data["rule_id"]),
        impacts=frozenset(Impact(value) for value in data.get("impacts", [])),
        reasons=tuple(str(reason) for reason in data.get("reasons", [])),
        flags=frozenset(str(flag) for flag in data.get("flags", [])),
    )


def _host(data: dict[str, Any]) -> HostSummary:
    return HostSummary(
        profile_id=str(data["profile_id"]),
        device_class=str(data["device_class"]),
        os=str(data["os"]),
        codename=str(data["codename"]),
        running_kernel=str(data["running_kernel"]),
        vendor=data.get("vendor"),
        product=data.get("product"),
        dgx_os_version=data.get("dgx_os_version"),
        driver_version=data.get("driver_version"),
        driver_branch=data.get("driver_branch"),
        driver_flavor=data.get("driver_flavor"),
        driver_source=str(data.get("driver_source", "unknown")),
        gpu_memory_mode=data.get("gpu_memory_mode"),
        vendor_track=TrackState(data.get("vendor_track", "UNKNOWN")),
        vendor_track_detail=data.get("vendor_track_detail"),
        headless=data.get("headless"),
        dashboard_present=data.get("dashboard_present"),
        dashboard_active=data.get("dashboard_active"),
    )


def _gate(data: dict[str, Any]) -> GateResult:
    return GateResult(
        gate_id=str(data["gate_id"]),
        severity=Severity(data["severity"]),
        blocking=bool(data["blocking"]),
        subjects=tuple(str(item) for item in data.get("subjects", [])),
        reason=str(data["reason"]),
        remediation=data.get("remediation"),
        override_flag=data.get("override_flag"),
    )


def _finding(data: dict[str, Any]) -> Finding:
    return Finding(
        finding_id=str(data["finding_id"]),
        severity=Severity(data["severity"]),
        title=str(data["title"]),
        evidence=tuple(str(item) for item in data.get("evidence", [])),
        recommendation=str(data["recommendation"]),
        doc_url=str(data["doc_url"]),
        fixable=bool(data.get("fixable", False)),
    )


def _refresh(data: Any) -> RefreshOutcome | None:
    if not isinstance(data, dict) or not data.get("status"):
        return None
    return RefreshOutcome(str(data["status"]), str(data.get("detail", "")))


def report_from_dict(data: Any) -> ScanReport:
    """Rebuild a ScanReport from schema v1 JSON; raises ValueError when malformed."""
    try:
        if not isinstance(data, dict) or data.get("schema") != "uptriage.report/v1":
            raise ValueError("not an uptriage.report/v1 document")
        return ScanReport(
            tool_version=str(data["tool_version"]),
            generated_at=str(data["generated_at"]),
            host=_host(data["host"]),
            updates=tuple(_classification(item) for item in data.get("updates", [])),
            gates=tuple(_gate(item) for item in data.get("gates", [])),
            findings=tuple(_finding(item) for item in data.get("findings", [])),
            planes=tuple((str(k), str(v)) for k, v in data.get("planes", {}).items()),
            reboot_required=bool(data.get("summary", {}).get("reboot_required", False)),
            simulation_notes=tuple(str(note) for note in data.get("simulation_notes", [])),
            refresh=_refresh(data.get("refresh")),
        )
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"malformed state: {exc}") from exc


def atomic_write(path: Path, text: str, *, mode: int = 0o644) -> None:
    """Replace ``path`` with ``text`` so readers never see a partial file."""
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def state_directory(path: Path) -> Path:
    """Create or reuse a state directory owned by this user.

    Directories uptriage creates are world-readable (0755) so unprivileged
    `uptriage status` and the MOTD can read them; a pre-existing directory the
    administrator tightened deliberately (e.g. 0700) is left untouched.
    """
    path.mkdir(mode=0o755, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise GateBlocked(f"unsafe state directory {path}")
    return path


def write_state(
    directory: Path,
    report: ScanReport,
    *,
    motd: bool = True,
    prometheus_textfile: Path | None = None,
) -> None:
    from uptriage.report import json_out, prometheus
    from uptriage.report import motd as motd_report

    state = state_directory(directory)
    atomic_write(state / STATE_FILE, json_out.render(report))
    doctor = {
        "schema": "uptriage.doctor/v1",
        "tool_version": report.tool_version,
        "generated_at": report.generated_at,
        "host": report.host.to_dict(),
        "findings": [item.to_dict() for item in report.findings],
    }
    atomic_write(state / DOCTOR_FILE, json.dumps(doctor, indent=2) + "\n")
    if motd:
        atomic_write(state / MOTD_FILE, motd_report.render(report))
    else:
        (state / MOTD_FILE).unlink(missing_ok=True)
    if prometheus_textfile is not None:
        atomic_write(prometheus_textfile, prometheus.render(report))


def read_state(directory: Path) -> ScanReport:
    path = directory / STATE_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise GateBlocked(
            f"no scan state at {path}; run `uptriage scan --write-state` as root"
        ) from None
    except (OSError, ValueError) as exc:
        raise GateBlocked(f"cannot read scan state {path}: {exc}") from exc
    try:
        return report_from_dict(data)
    except ValueError as exc:
        raise GateBlocked(f"cannot read scan state {path}: {exc}") from exc
