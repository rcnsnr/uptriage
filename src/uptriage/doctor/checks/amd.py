"""AMD GPU firmware report (ADR-025: read-only), from amdgpu's sysfs fw_version files."""

from __future__ import annotations

from uptriage.doctor.catalog import finding
from uptriage.doctor.inputs import DoctorInput
from uptriage.model import Finding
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


def check_amd_firmware(data: DoctorInput) -> list[Finding]:
    if data.profile.gpu.vendor != "amd":
        return []
    lines = firmware_versions(data) or [
        "fw_version: " + unavailable("amdgpu does not expose firmware versions in sysfs here")
    ]
    return [finding("UPT-AMD-001", lines)]


CHECKS = (check_amd_firmware,)
