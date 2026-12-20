"""Profile loading and detection (plan 04 section 3).

A profile is data, not code: every device/pattern-specific rule lives in the
TOML files. Detection scores each profile's signals against the host and
picks the highest-scoring profile that satisfies all required signals.
"""

from __future__ import annotations

import fnmatch
import os
import stat
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

from uptriage.backends.system import SystemInfo
from uptriage.errors import ConfigError
from uptriage.profiles.schema import validate

BUILTIN_ORDER = (
    "gb10-dgxos",
    "gb10-ubuntu",
    "ubuntu-nvidia",
    "ubuntu-amd",
    "generic",
)  # most specific first


@dataclass(frozen=True, slots=True)
class Signal:
    kind: str  # arch | gpu_name | dgx_release | dmi | pci_vendor
    score: int
    equals: str | None = None
    contains: str | None = None
    key: str | None = None
    field: str | None = None
    required: bool = False


@dataclass(frozen=True, slots=True)
class ImpactRule:
    impact: str
    rule_id: str
    globs: tuple[str, ...]
    exclude_globs: tuple[str, ...] = ()
    only_when_not_headless: bool = False
    note: str | None = None


@dataclass(frozen=True, slots=True)
class GpuStack:
    """The GPU software stack a profile manages (plan 10 B1)."""

    vendor: str = "none"  # nvidia | amd | none
    module_source: str = "prebuilt"  # prebuilt | dkms | inkernel
    module_name: str | None = None  # kernel module file stem, e.g. "nvidia" or "amdgpu"
    pci_vendor: str | None = None  # PCI vendor ID, e.g. "0x10de"
    require_module: bool = False  # boot kernels must carry the GPU module
    inspect_only_globs: tuple[str, ...] = ()  # reported and planned, never applied (ADR-025)
    inspect_only_sites: tuple[str, ...] = ()

    @staticmethod
    def from_table(table: dict[str, Any]) -> GpuStack:
        return GpuStack(
            vendor=table.get("vendor", "none"),
            module_source=table.get("module_source", "prebuilt"),
            module_name=table.get("module_name"),
            pci_vendor=table.get("pci_vendor"),
            require_module=table.get("require_module", False),
            inspect_only_globs=tuple(table.get("inspect_only_globs", ())),
            inspect_only_sites=tuple(table.get("inspect_only_sites", ())),
        )


@dataclass(frozen=True, slots=True)
class Profile:
    id: str
    name: str
    device_class: str
    min_score: int
    signals: tuple[Signal, ...]
    driver: dict[str, Any]
    vendor_ota: dict[str, Any]
    dashboard: dict[str, Any]
    tiers: dict[str, Any]
    impacts: tuple[ImpactRule, ...]
    gpu: GpuStack = field(default_factory=GpuStack)
    raw: dict[str, Any] = field(default_factory=dict)

    def tier_lists(self, tier: str) -> dict[str, Any]:
        return dict(self.tiers.get(tier, {}))

    def fill(self, template: str, *, codename: str, os_version: str) -> str:
        return template.replace("{codename}", codename).replace("{os_version}", os_version)

    def filled_list(self, values: Sequence[str], *, codename: str, os_version: str) -> list[str]:
        return [self.fill(v, codename=codename, os_version=os_version) for v in values]

    def branch_regexes(self) -> list[str]:
        return list(self.driver.get("branch_name_regexes", []))

    def branch_check_exclude(self) -> tuple[str, ...]:
        return tuple(self.driver.get("branch_check_exclude", []))

    def branch_version_globs(self) -> tuple[str, ...]:
        return tuple(self.driver.get("branch_version_globs", []))


def _parse_profile(text: str, source: str) -> Profile:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid profile {source}: {exc}") from exc

    validate(data, source)
    meta = data["profile"]
    signals = tuple(
        Signal(
            kind=signal["kind"],
            score=signal.get("score", 0),
            equals=signal.get("equals"),
            contains=signal.get("contains"),
            key=signal.get("key"),
            field=signal.get("field"),
            required=signal.get("required", False),
        )
        for signal in data.get("detect", {}).get("signals", [])
    )
    impacts = tuple(
        ImpactRule(
            impact=rule["impact"],
            rule_id=rule["rule_id"],
            globs=tuple(rule["globs"]),
            exclude_globs=tuple(rule.get("exclude_globs", [])),
            only_when_not_headless=rule.get("only_when_not_headless", False),
            note=rule.get("note"),
        )
        for rule in data.get("impacts", [])
    )
    return Profile(
        id=meta["id"],
        name=meta["name"],
        device_class=meta.get("device_class", "generic"),
        min_score=meta.get("min_score", 0),
        signals=signals,
        driver=data.get("driver", {}),
        vendor_ota=data.get("vendor_ota", {}),
        dashboard=data.get("dashboard", {}),
        tiers=data.get("tiers", {}),
        impacts=impacts,
        gpu=GpuStack.from_table(data.get("gpu", {})),
        raw=data,
    )


def load_builtin_profiles() -> dict[str, Profile]:
    profiles: dict[str, Profile] = {}
    for name in BUILTIN_ORDER:
        text = resources.files("uptriage.profiles").joinpath(f"{name}.toml").read_text()
        profile = _parse_profile(text, f"builtin:{name}")
        profiles[profile.id] = profile
    return profiles


def load_profiles(extra_dir: Path | None = None) -> dict[str, Profile]:
    """Built-in profiles plus user overrides from /etc/uptriage/profiles.d/."""
    profiles = load_builtin_profiles()
    if extra_dir is not None and extra_dir.is_dir():
        for path in sorted(extra_dir.glob("*.toml")):
            profile = _parse_profile(_read_local_profile(path), str(path))
            profiles[profile.id] = profile
    return profiles


def _read_local_profile(path: Path) -> str:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        with os.fdopen(fd, encoding="utf-8") as stream:
            metadata = os.fstat(stream.fileno())
            if not stat.S_ISREG(metadata.st_mode):
                raise ConfigError(f"profile {path} must be a regular file")
            if os.geteuid() == 0 and (metadata.st_uid != 0 or metadata.st_mode & 0o022):
                raise ConfigError(f"profile {path} must be root-owned and not group/world writable")
            return stream.read()
    except (OSError, UnicodeError) as exc:
        raise ConfigError(f"cannot read profile {path}: {exc}") from exc


@dataclass(frozen=True, slots=True)
class SignalResult:
    signal: Signal
    matched: bool
    detail: str


@dataclass(frozen=True, slots=True)
class DetectionResult:
    profile: Profile
    score: int
    signal_results: tuple[SignalResult, ...]
    forced: bool = False
    compatible: bool = True


def evaluate_signal(signal: Signal, sysinfo: SystemInfo, gpu_name: str | None) -> SignalResult:
    def _cmp(value: str | None) -> tuple[bool, str]:
        if value is None:
            return False, "(absent)"
        if signal.equals is not None:
            return value.strip() == signal.equals, f"{value!r} == {signal.equals!r}"
        if signal.contains is not None:
            return signal.contains in value, f"{signal.contains!r} in {value!r}"
        return False, "(no comparator)"

    if signal.kind == "arch":
        machine = sysinfo.arch
        # uname reports aarch64; the profile uses the Debian arch name
        deb_arch = {"aarch64": "arm64", "x86_64": "amd64"}.get(machine, machine)
        matched, detail = _cmp(deb_arch)
    elif signal.kind == "gpu_name":
        matched, detail = _cmp(gpu_name)
    elif signal.kind == "dgx_release":
        value = sysinfo.dgx_release.get(signal.key or "")
        matched, detail = _cmp(value)
    elif signal.kind == "dmi":
        value = sysinfo.dmi.get(signal.field or "")
        matched, detail = _cmp(value)
    elif signal.kind == "pci_vendor":
        vendors = sysinfo.display_pci_vendors
        found = next((vendor for vendor in vendors if _cmp(vendor)[0]), None)
        matched, detail = _cmp(found) if found else (False, f"display vendors {list(vendors)}")
    else:
        matched, detail = False, f"unknown signal kind {signal.kind!r}"
    return SignalResult(signal=signal, matched=matched, detail=detail)


def score_profile(
    profile: Profile, sysinfo: SystemInfo, gpu_name: str | None
) -> tuple[int, tuple[SignalResult, ...], bool]:
    """Return (score, results, eligible). Empty signal list = always eligible (generic)."""
    if not profile.signals:
        return 0, (), True
    results = tuple(evaluate_signal(s, sysinfo, gpu_name) for s in profile.signals)
    eligible = all(r.matched for r in results if r.signal.required)
    score = sum(r.signal.score for r in results if r.matched)
    return score, results, eligible


def detect_profile(
    profiles: dict[str, Profile],
    sysinfo: SystemInfo,
    gpu_name: str | None,
    *,
    forced_id: str | None = None,
) -> DetectionResult:
    if forced_id and forced_id != "auto":
        profile = profiles.get(forced_id)
        if profile is None:
            raise ConfigError(
                f"unknown profile {forced_id!r}; available: {', '.join(sorted(profiles))}"
            )
        score, results, eligible = score_profile(profile, sysinfo, gpu_name)
        return DetectionResult(
            profile=profile,
            score=score,
            signal_results=results,
            forced=True,
            compatible=eligible and score >= profile.min_score,
        )

    candidates: list[DetectionResult] = []
    local_ids = sorted(profiles.keys() - set(BUILTIN_ORDER))
    order = (*BUILTIN_ORDER[:-1], *local_ids, "generic")
    for name in order:
        if name not in profiles:
            continue
        profile = profiles[name]
        score, results, eligible = score_profile(profile, sysinfo, gpu_name)
        if eligible and score >= profile.min_score:
            candidates.append(DetectionResult(profile, score, results))
    if candidates:
        return max(candidates, key=lambda result: result.score)
    return DetectionResult(profiles["generic"], 0, (), compatible=False)


def matches_any(value: str, globs: tuple[str, ...] | list[str]) -> str | None:
    """Return the first glob that matches, or None."""
    for glob in globs:
        if fnmatch.fnmatchcase(value, glob):
            return glob
    return None
