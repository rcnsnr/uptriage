"""Pattern matchers and driver branch detection (plan 04 sections 4-5).

Pure functions: no I/O, fully testable.
"""

from __future__ import annotations

import re

from uptriage.model import Action, PackageUpdate
from uptriage.profiles import Profile, matches_any

# nvidia-<branch>srv[-open] module directory flavors -> package name infixes,
# validated against the noble restricted index and the unpacked server-open .deb.
FLAVOR_INFIX = {
    "proprietary": "",
    "open": "-open",
    "server": "-server",
    "server-open": "-server-open",
}


def any_glob(value: str | None, globs: tuple[str, ...] | list[str]) -> str | None:
    if not value:
        return None
    return matches_any(value, globs)


def package_branch(name: str, candidate_version: str | None, profile: Profile) -> int | None:
    """Driver branch number of a package, or None (plan 04 section 5.2).

    1. Extract from the package name using the profile's regex list.
    2. For unversioned names (nvidia-open, libnvidia-compute, nvidia-driver-open):
       use the candidate version's major number.
    """
    name = name.split(":", 1)[0]
    if any_glob(name, profile.branch_check_exclude()):
        return None
    branch = _named_branch(name, profile)
    if branch:
        return int(branch.group(1))
    if candidate_version and any_glob(name, profile.branch_version_globs()):
        major = re.match(r"^(?:\d+:)?(\d{3})\.", candidate_version)
        if major:
            return int(major.group(1))
    return None


def _named_branch(name: str, profile: Profile) -> re.Match[str] | None:
    for pattern in profile.branch_regexes():
        match = re.match(pattern, name)
        if match and (branch := match.group(1)) and branch.isascii() and branch.isdecimal():
            return match
    return None


def is_transitional(update: PackageUpdate, profile: Profile) -> bool:
    extra = update.extra_dict()
    if any("transitional" in extra.get(field, "").lower() for field in ("summary", "description")):
        return True

    name = update.name.split(":", 1)[0]
    dependency = extra.get("sole_dependency", "").split(":", 1)[0]
    current = _named_branch(name, profile)
    target = _named_branch(dependency, profile)
    if current is None or target is None or current.group(1) == target.group(1):
        return False
    return (name[: current.start(1)], name[current.end(1) :]) == (
        dependency[: target.start(1)],
        dependency[target.end(1) :],
    )


def is_kernel_package(name: str) -> bool:
    base = name.split(":", 1)[0]
    return base.startswith("linux-image-")


def kernel_version_of(name: str) -> str | None:
    """linux-image-7.0.0-1025-nvidia -> 7.0.0-1025-nvidia."""
    base = name.split(":", 1)[0]
    if base.startswith("linux-image-") and not base.endswith(("-dbgsym",)):
        rest = base.removeprefix("linux-image-").removeprefix("unsigned-")
        if rest and rest[0].isdigit():
            return rest
    return None


def is_dkms_package(name: str) -> bool:
    base = name.split(":", 1)[0]
    return base == "dkms" or "-dkms" in base


def driver_branch_change(
    update: PackageUpdate,
    *,
    current_branch: int | None,
    profile: Profile,
    is_t0_gpu: bool,
    transitional: bool,
) -> bool:
    """Plan 04 section 5.3: T0 GPU driver/module package whose branch differs
    from the running branch (and is not a transitional migration package)."""
    if current_branch is None or not is_t0_gpu or transitional:
        return False
    if update.action not in (Action.UPGRADE, Action.NEW_INSTALL):
        return False
    branch = package_branch(update.name, update.candidate_version, profile)
    return branch is not None and branch != current_branch
