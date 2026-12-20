"""AMD GPU firmware report (ADR-025: read-only), from amdgpu's sysfs fw_version files."""

from __future__ import annotations

from uptriage.doctor.catalog import finding
from uptriage.doctor.inputs import DoctorInput
from uptriage.model import Finding, Severity
from uptriage.policy.firmware import known_bad_firmware
from uptriage.report.values import unavailable

_FW_VERSIONS = "/sys/class/drm/card*/device/fw_version/*"


def firmware_versions(data: DoctorInput) -> list[str]:
    """One line per firmware block; unreadable values carry their reason."""
    lines = []
    for path in data.fs.glob(_FW_VERSIONS):
        card = path.parent.parent.parent.name
        name = path.name.removesuffix("_fw_version")
        try:
            value = path.read_text(encoding="utf-8", errors="replace").strip()
        except PermissionError:
            value = unavailable("permission denied; root may be required")
        except OSError as exc:
            value = unavailable(f"unreadable: {exc.strerror or exc}")
        lines.append(f"{card} {name}: {value or unavailable('empty value')}")
    return lines


def known_bad_loaded(data: DoctorInput) -> list[str]:
    """Known-bad firmware records whose sysfs version is currently loaded."""
    values: dict[str, str] = {}
    for path in data.fs.glob(_FW_VERSIONS):
        try:
            values[path.name.removesuffix("_fw_version")] = path.read_text().strip().casefold()
        except OSError:
            continue
    return [
        f"Known-bad firmware {record.record_id}: {record.component}. {record.summary} "
        f"Sources: {', '.join(record.sources)}"
        for record in known_bad_firmware()
        if record.gpu_vendor in (None, "amd")
        and record.sysfs
        and all(values.get(name) == value.casefold() for name, value in record.sysfs)
    ]


def check_amd_firmware(data: DoctorInput) -> list[Finding]:
    if data.profile.gpu.vendor != "amd":
        return []
    lines = firmware_versions(data) or [
        "fw_version: " + unavailable("amdgpu does not expose firmware versions in sysfs here")
    ]
    bad = known_bad_loaded(data)
    return [finding("UPT-AMD-001", lines + bad, severity=Severity.WARNING if bad else None)]


CHECKS = (check_amd_firmware,)
