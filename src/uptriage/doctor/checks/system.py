"""Host-level checks: Dashboard, headless use, pending reboot, disk space, OEM."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from uptriage.doctor.catalog import finding
from uptriage.doctor.inputs import DoctorInput
from uptriage.model import Finding
from uptriage.report.values import unavailable

_REBOOT_PENDING = timedelta(days=7)
_MIB = 1024 * 1024


def check_dashboard(data: DoctorInput) -> list[Finding]:
    if not data.host.dashboard_present:
        return []
    state = {
        True: "active",
        False: "inactive",
        None: unavailable("service state unreadable"),
    }[data.host.dashboard_active]
    return [
        finding(
            "UPT-DASH-001",
            [f"Dashboard admin service: {state}", f"Vendor track: {data.host.vendor_track.value}"],
        )
    ]


def check_headless(data: DoctorInput) -> list[Finding]:
    if not data.system.headless:
        return []
    return [finding("UPT-SYS-001", [f"Default target: {data.system.default_target}"])]


def check_pending_reboot(data: DoctorInput) -> list[Finding]:
    for name in ("/run/reboot-required", "/var/run/reboot-required"):
        path = data.fs.path(name)
        try:
            since = datetime.fromtimestamp(path.stat().st_mtime, UTC)
        except OSError:
            continue
        age = data.now - since
        if age > _REBOOT_PENDING:
            return [finding("UPT-SYS-002", [f"{name} since {since:%Y-%m-%d} ({age.days} days)"])]
        return []
    return []


def check_disk_space(data: DoctorInput) -> list[Finding]:
    minimum = data.config.gates_min_free_mb * _MIB
    evidence = []
    for name in ("/", "/boot"):
        path = data.fs.path(name)
        if not path.is_dir():
            continue
        try:
            free = data.disk_free(path)
        except OSError:
            continue
        if free < minimum:
            evidence.append(f"{name}: {free // _MIB} MiB free (minimum {minimum // _MIB} MiB)")
    return [finding("UPT-SYS-003", evidence)] if evidence else []


def check_oem(data: DoctorInput) -> list[Finding]:
    vendor = data.system.dmi.get("sys_vendor", "")
    if data.profile.device_class != "gb10" or not vendor or vendor.upper().startswith("NVIDIA"):
        return []
    product = data.system.dmi.get("product_name", "")
    return [finding("UPT-OEM-001", [f"DMI vendor: {vendor}", f"DMI product: {product}"])]


CHECKS = (check_dashboard, check_headless, check_pending_reboot, check_disk_space, check_oem)
