"""Tier and flag classification over package metadata and a device profile."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from uptriage.errors import ConfigError
from uptriage.model import TIER_PRECEDENCE, TIER_SHORT, Action, Origin, PackageUpdate, Plane, Tier
from uptriage.policy.matchers import (
    any_glob,
    driver_branch_change,
    is_dkms_package,
    is_transitional,
)
from uptriage.profiles import Profile

TIER_RANK = {tier: rank for rank, tier in enumerate(TIER_PRECEDENCE)}

_GPU_RULES = (
    "TIER.T0.GPU_DRIVER",
    "TIER.T0.GPU_DRIVER_FOREIGN",
    "TIER.T0.GPU_KERNEL_MODULE",
)


@dataclass(frozen=True, slots=True)
class TierVerdict:
    tier: Tier
    rule_id: str
    reason: str


_PLANE_VERDICTS = {
    Plane.FWUPD: TierVerdict(Tier.FW, "TIER.FW.DEVICE", "firmware update plane"),
    Plane.SNAP: TierVerdict(Tier.T4_THIRD_PARTY, "TIER.T4.SNAP", "snap package"),
    Plane.FLATPAK: TierVerdict(Tier.T4_THIRD_PARTY, "TIER.T4.FLATPAK", "flatpak package"),
}
_THIRD_PARTY = TierVerdict(
    Tier.T4_THIRD_PARTY, "TIER.T4.THIRD_PARTY", "no other rule matched; third-party"
)
_ACTION_FLAGS = {
    Action.NEW_INSTALL: "new_dependency",
    Action.PHASED_DEFERRED: "phased",
    Action.KEPT_BACK: "kept_back",
    Action.HELD: "held",
}


def _user_override(
    update: PackageUpdate, overrides: tuple[dict[str, Any], ...]
) -> TierVerdict | None:
    base_name = update.name.split(":", 1)[0]
    for override in overrides:
        match = override.get("match", {})
        package_pattern = match.get("package")
        source_pattern = match.get("source")
        label = match.get("origin_label")
        site = match.get("site")
        if (
            (
                package_pattern
                and (
                    any_glob(update.name, [package_pattern])
                    or any_glob(base_name, [package_pattern])
                )
            )
            or (source_pattern and any_glob(update.source_name, [source_pattern]))
            or (label and any(origin.label == label for origin in update.origins))
            or (site and any(origin.site == site for origin in update.origins))
        ):
            tier = _tier_from_short(str(override.get("tier", "T4")))
            return TierVerdict(tier, "USER.OVERRIDE", str(override.get("reason", "user override")))
    return None


def _tier_from_short(name: str) -> Tier:
    normalized = name.upper().replace("-", "_")
    for tier in Tier:
        if normalized in (tier.name, TIER_SHORT[tier]):
            return tier
    raise ConfigError(f"invalid policy override tier {name!r}")


def _platform_verdict(
    update: PackageUpdate, profile: Profile, *, cluster: bool, from_cuda: bool
) -> TierVerdict | None:
    """Use the profile's ordered rules to classify platform package identities."""
    platform = profile.tier_lists("T0")
    name = update.name.split(":", 1)[0]
    if any_glob(name, platform.get("binary_exclude", [])):
        return None

    legacy_rule = {**platform, "rule_id": "TIER.T0.PLATFORM"}
    for group in (*platform.get("rules", []), legacy_rule):
        binary_match = any_glob(name, group.get("binary_globs", []))
        source_match = any_glob(update.source_name, group.get("source_globs", []))
        if not binary_match and not source_match:
            continue
        reason = (
            f"package {name} matches platform pattern {binary_match}"
            if binary_match
            else f"source package {update.source_name} matches platform pattern {source_match}"
        )
        rule_id: str = group["rule_id"]
        if rule_id == "TIER.T0.GPU_DRIVER" and from_cuda:
            rule_id = "TIER.T0.GPU_DRIVER_FOREIGN"
            reason += " and the candidate is served by the CUDA repository"
        return TierVerdict(Tier.T0_PLATFORM, rule_id, reason)

    if cluster and (
        hit := any_glob(name, profile.tier_lists("T0_cluster").get("binary_globs", []))
    ):
        return TierVerdict(
            Tier.T0_PLATFORM,
            "TIER.T0.CLUSTER_FABRIC",
            f"cluster fabric package {name} matches {hit}",
        )
    return None


def _vendor_package(update: PackageUpdate, profile: Profile) -> TierVerdict | None:
    name = update.name.split(":", 1)[0]
    if hit := any_glob(name, profile.tier_lists("T1").get("binary_globs", [])):
        return TierVerdict(
            Tier.T1_VENDOR, "TIER.T1.VENDOR_PACKAGE", f"vendor package {name} matches {hit}"
        )
    return None


def _vendor_origin(
    origin: Origin, vendor: dict[str, Any], *, ppa: bool, owner: str | None
) -> TierVerdict | None:
    if origin.label in vendor.get("origin_labels", []):
        return TierVerdict(
            Tier.T1_VENDOR,
            "TIER.T1.VENDOR_REPO",
            f"origin label {origin.label!r} is a vendor repository",
        )
    if origin.site in vendor.get("sites", []):
        return TierVerdict(
            Tier.T1_VENDOR,
            "TIER.T1.VENDOR_REPO",
            f"origin site {origin.site} is a vendor repository",
        )
    if owner:
        rule = "TIER.T1.VENDOR_PPA" if ppa else "TIER.T1.VENDOR_REPO"
        return TierVerdict(Tier.T1_VENDOR, rule, f"repository file owned by vendor package {owner}")
    return None


def _origin_verdicts(
    update: PackageUpdate, profile: Profile, codename: str, os_version: str
) -> tuple[list[TierVerdict], set[str]]:
    """Classify each origin and collect its facts independently of the winning tier."""
    vendor = profile.tier_lists("T1")
    security = profile.tier_lists("T2")
    ubuntu = profile.tier_lists("T3")
    experimental = profile.tier_lists("T5")
    security_suffixes = tuple(
        profile.filled_list(
            security.get("suite_suffixes", []), codename=codename, os_version=os_version
        )
    )
    ubuntu_suites = profile.filled_list(
        ubuntu.get("suites", []), codename=codename, os_version=os_version
    )
    proposed_suites = profile.filled_list(
        experimental.get("proposed_suites", []), codename=codename, os_version=os_version
    )
    suite_flags = {
        profile.fill(suite, codename=codename, os_version=os_version): flag
        for suite, flag in ubuntu.get("flag_suites", {}).items()
    }
    cuda_label = profile.driver.get("cuda_repo_label")
    verdicts: list[TierVerdict] = []
    flags: set[str] = set()

    for origin in update.origins:
        suite = origin.suite or ""
        is_security = origin.origin in security.get("origins", []) and suite.endswith(
            security_suffixes
        )
        is_ubuntu = origin.origin in ubuntu.get("origins", []) and suite in ubuntu_suites
        is_proposed = suite in proposed_suites
        is_ppa = origin.site in experimental.get("ppa_sites", [])
        owner = origin.source_file_owner
        vendor_owner = (
            owner if any_glob(owner, vendor.get("vendor_source_owner_globs", [])) else None
        )

        if is_security:
            flags.add("security")
        if is_proposed:
            flags.add("proposed")
        if is_ubuntu and suite in suite_flags:
            flags.add(suite_flags[suite])
        if is_ppa and vendor_owner:
            flags.add("vendor_ppa")
        if cuda_label and origin.label == cuda_label:
            flags.add("from_cuda_repo")

        if vendor_match := _vendor_origin(origin, vendor, ppa=is_ppa, owner=vendor_owner):
            verdicts.append(vendor_match)
        elif is_security:
            verdicts.append(
                TierVerdict(
                    Tier.T2_SECURITY,
                    "TIER.T2.SECURITY_POCKET",
                    f"candidate is published in {suite}",
                )
            )
        elif is_ubuntu and not is_proposed:
            verdicts.append(TierVerdict(Tier.T3_UPDATES, "TIER.T3.UBUNTU", f"Ubuntu suite {suite}"))
        elif is_proposed:
            verdicts.append(
                TierVerdict(Tier.T5_PPA, "TIER.T5.PROPOSED", f"suite {suite} is -proposed")
            )
        elif is_ppa:
            verdicts.append(TierVerdict(Tier.T5_PPA, "TIER.T5.PPA", f"PPA site {origin.site}"))
        else:
            origin_name = origin.site or origin.label or origin.origin or "unknown"
            verdicts.append(
                TierVerdict(
                    Tier.T4_THIRD_PARTY, _THIRD_PARTY.rule_id, f"third-party origin {origin_name}"
                )
            )
    return verdicts, flags


def _package_flags(
    update: PackageUpdate,
    profile: Profile,
    *,
    cluster: bool,
    current_branch: int | None,
    platform: TierVerdict | None,
) -> set[str]:
    flags: set[str] = set()
    transitional = is_transitional(update, profile)
    if transitional:
        flags.add("transitional")
    if update.is_security:
        flags.add("security")
    if update.action in _ACTION_FLAGS:
        flags.add(_ACTION_FLAGS[update.action])
    if is_dkms_package(update.name):
        flags.add("dkms")
    name = update.name.split(":", 1)[0]
    if not cluster and any_glob(name, profile.tier_lists("T0_cluster").get("binary_globs", [])):
        flags.add("fabric")
    if driver_branch_change(
        update,
        current_branch=current_branch,
        profile=profile,
        is_t0_gpu=platform is not None and platform.rule_id in _GPU_RULES,
        transitional=transitional,
    ):
        flags.add("driver_branch_change")
    return flags


def classify(
    update: PackageUpdate,
    profile: Profile,
    *,
    overrides: tuple[dict[str, Any], ...] = (),
    cluster: bool = False,
    codename: str = "",
    os_version: str = "",
    current_branch: int | None = None,
) -> tuple[Tier, str, tuple[str, ...], frozenset[str]]:
    """Return the winning tier, rule, ordered reasons and independent flags."""
    origins, flags = _origin_verdicts(update, profile, codename, os_version)
    plane_verdict = _PLANE_VERDICTS.get(update.plane)
    platform: TierVerdict | None = None
    candidates: list[TierVerdict]
    if plane_verdict is None:
        platform = _platform_verdict(
            update, profile, cluster=cluster, from_cuda="from_cuda_repo" in flags
        )
        identity = platform or _vendor_package(update, profile)
        candidates = [identity, *origins] if identity is not None else origins
    else:
        candidates = [plane_verdict]

    override = _user_override(update, overrides)
    verdict = (
        override
        if override is not None
        else max(candidates, key=lambda item: TIER_RANK[item.tier], default=_THIRD_PARTY)
    )
    reasons = tuple(
        dict.fromkeys([verdict.reason, *(v.reason for v in candidates if v is not verdict)])
    )
    flags.update(
        _package_flags(
            update, profile, cluster=cluster, current_branch=current_branch, platform=platform
        )
    )
    return verdict.tier, verdict.rule_id, reasons, frozenset(flags)
