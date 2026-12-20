"""APT and dpkg state: holds, consistency, phasing, list freshness, automation."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from uptriage.apply.preflight import dpkg_is_clean
from uptriage.backends.apt_sim import check_dependencies
from uptriage.doctor.catalog import finding
from uptriage.doctor.inputs import DoctorInput
from uptriage.model import Finding, Severity

_STALE_LISTS = timedelta(days=3)
_PERIODIC = re.compile(
    r'^\s*APT::Periodic::(Update-Package-Lists|Unattended-Upgrade)\s+"([^"]*)"\s*;', re.MULTILINE
)
_NEEDRESTART = re.compile(r"""^\s*\$nrconf\{restart\}\s*=\s*['"](\w)['"]""", re.MULTILINE)


def check_holds(data: DoctorInput) -> list[Finding]:
    held = sorted(name for name, package in data.packages.items() if package.selection == "hold")
    if not held:
        return []
    blocked = sorted(
        item.update.name.partition(":")[0]
        for item in data.updates
        if item.update.name.partition(":")[0] in held
        and (item.update.is_security or "security" in item.flags)
    )
    evidence = [f"Held: {', '.join(held)}"]
    if blocked:
        evidence.append(f"Security updates blocked by holds: {', '.join(blocked)}")
    return [finding("UPT-APT-001", evidence, severity=Severity.WARNING if blocked else None)]


def check_consistency(data: DoctorInput) -> list[Finding]:
    evidence = []
    try:
        if not dpkg_is_clean(data.runner):
            evidence.append("dpkg --audit reports unfinished or broken packages")
        if not check_dependencies(data.runner):
            evidence.append("apt-get check reports unmet dependencies")
    except (OSError, ValueError) as exc:
        evidence.append(f"The consistency check could not run: {exc}")
    return [finding("UPT-APT-002", evidence)] if evidence else []


def check_phasing(data: DoctorInput) -> list[Finding]:
    phased = sorted(item.update.name for item in data.updates if "phased" in item.flags)
    return [finding("UPT-APT-003", phased)] if phased else []


def check_list_age(data: DoctorInput) -> list[Finding]:
    lists = [
        *data.fs.glob("/var/lib/apt/lists/*_InRelease"),
        *data.fs.glob("/var/lib/apt/lists/*_Release"),
    ]
    times = [path.stat().st_mtime for path in lists if path.is_file()]
    if not times:
        return []
    newest = datetime.fromtimestamp(max(times), UTC)
    age = data.now - newest
    if age <= _STALE_LISTS:
        return []
    return [finding("UPT-APT-004", [f"Newest Release file: {newest:%Y-%m-%d} ({age.days} days)"])]


def _apt_config_text(data: DoctorInput) -> str:
    names = [
        "/" + path.relative_to(data.fs.root).as_posix()
        for path in data.fs.glob("/etc/apt/apt.conf.d/*")
        if path.is_file()
    ]
    return "\n".join(data.fs.read_text(name) or "" for name in [*names, "/etc/apt/apt.conf"])


def check_automatic_updates(data: DoctorInput) -> list[Finding]:
    settings = dict(_PERIODIC.findall(_apt_config_text(data)))
    lists = settings.get("Update-Package-Lists", "0")
    unattended = settings.get("Unattended-Upgrade", "0")
    if lists != "0" or (unattended != "0" and "unattended-upgrades" in data.packages):
        return []
    return [
        finding(
            "UPT-AUTO-001",
            [
                f'APT::Periodic::Update-Package-Lists "{lists}"',
                f'APT::Periodic::Unattended-Upgrade "{unattended}"',
                "unattended-upgrades is "
                + ("installed" if "unattended-upgrades" in data.packages else "not installed"),
            ],
        )
    ]


def check_needrestart(data: DoctorInput) -> list[Finding]:
    if "needrestart" not in data.packages:
        return []
    names = ["/etc/needrestart/needrestart.conf"] + [
        "/" + path.relative_to(data.fs.root).as_posix()
        for path in data.fs.glob("/etc/needrestart/conf.d/*.conf")
    ]
    modes = [mode for name in names for mode in _NEEDRESTART.findall(data.fs.read_text(name) or "")]
    mode = modes[-1] if modes else None
    if mode == "l":
        return []
    detail = (
        f"$nrconf{{restart}} = '{mode}'"
        if mode
        else "restart mode not configured (automatic when not interactive)"
    )
    return [finding("UPT-AUTO-002", [detail])]


CHECKS = (
    check_holds,
    check_consistency,
    check_phasing,
    check_list_age,
    check_automatic_updates,
    check_needrestart,
)
