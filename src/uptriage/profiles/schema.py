"""Validation for the profile TOML format."""

from __future__ import annotations

import re
import warnings
from typing import Any

from uptriage.errors import ConfigError
from uptriage.model import Impact

PLATFORM_RULE_IDS = frozenset(
    {
        "TIER.T0.KERNEL_IMAGE",
        "TIER.T0.KERNEL_MODULES",
        "TIER.T0.GPU_KERNEL_MODULE",
        "TIER.T0.GPU_DRIVER",
        "TIER.T0.BOOTLOADER",
    }
)

_PATTERNS = {"binary_globs": list[str], "source_globs": list[str]}
_FIELDS: dict[str, dict[str, Any]] = {
    "profile": {"id": str, "name": str, "device_class": str, "min_score": int},
    "detect": {"signals": list},
    "signal": {
        "kind": str,
        "score": int,
        "equals": str,
        "contains": str,
        "key": str,
        "field": str,
        "required": bool,
    },
    "driver": {
        "primary_source": str,
        "module_dir_pattern": str,
        "module_meta_pattern": str,
        "module_pkg_pattern": str,
        "branch_check_exclude": list[str],
        "branch_name_regexes": list[str],
        "branch_version_globs": list[str],
        "cuda_repo_label": str,
    },
    "gpu": {
        "vendor": str,
        "module_source": str,
        "module_name": str,
        "pci_vendor": str,
        "require_module": bool,
        "inspect_only_globs": list[str],
        "inspect_only_sites": list[str],
    },
    "vendor_ota": {"metadata_dir": str, "recipe_glob": str, "torn_threshold_pct": int},
    "dashboard": {"admin_unit": str, "admin_exe": str},
    "tiers": dict.fromkeys(("T0", "T0_cluster", "T1", "T2", "T3", "T5"), dict),
    "T0": {**_PATTERNS, "binary_exclude": list[str], "rules": list},
    "T0_rule": {**_PATTERNS, "rule_id": str},
    "T0_cluster": {"binary_globs": list[str]},
    "T1": {
        "binary_globs": list[str],
        "origin_labels": list[str],
        "sites": list[str],
        "vendor_source_owner_globs": list[str],
    },
    "T2": {"origins": list[str], "suite_suffixes": list[str]},
    "T3": {"origins": list[str], "suites": list[str], "flag_suites": dict[str, str]},
    "T5": {"ppa_sites": list[str], "proposed_suites": list[str]},
    "impact": {
        "impact": str,
        "rule_id": str,
        "globs": list[str],
        "exclude_globs": list[str],
        "only_when_not_headless": bool,
        "note": str,
    },
    "": {
        **dict.fromkeys(
            ("profile", "detect", "gpu", "driver", "vendor_ota", "dashboard", "tiers"), dict
        ),
        "impacts": list,
    },
}


def _matches(value: Any, expected: Any) -> bool:
    if expected == list[str]:
        return isinstance(value, list) and all(isinstance(item, str) and item for item in value)
    if expected == dict[str, str]:
        return isinstance(value, dict) and all(isinstance(item, str) for item in value.values())
    return type(value) is expected


def _check_fields(table: Any, section: str, source: str) -> None:
    if not isinstance(table, dict):
        raise ConfigError(f"invalid profile {source}: expected a table for {section}")
    for key, value in table.items():
        path = f"{section}.{key}" if section else key
        expected = _FIELDS[section].get(key)
        if expected is None:
            warnings.warn(f"unknown profile key {source}: {path}", stacklevel=3)
        elif not _matches(value, expected):
            raise ConfigError(f"invalid profile {source}: wrong type for {path}")


def _check_detection(detect: dict[str, Any], source: str) -> None:
    selectors = {
        "arch": None,
        "gpu_name": None,
        "dgx_release": "key",
        "dmi": "field",
        "pci_vendor": None,
    }
    for signal in detect.get("signals", []):
        _check_fields(signal, "signal", source)
        kind = signal.get("kind")
        if kind not in selectors:
            raise ConfigError(f"invalid profile {source}: unknown signal kind {kind!r}")
        selector = selectors[kind]
        if selector is not None and not signal.get(selector):
            raise ConfigError(f"invalid profile {source}: {kind} signal requires {selector}")
        if bool(signal.get("equals")) == bool(signal.get("contains")):
            raise ConfigError(f"invalid profile {source}: signal requires one nonempty comparator")
        if signal.get("score", 0) < 0:
            raise ConfigError(f"invalid profile {source}: signal score must be nonnegative")


def _check_rules(data: dict[str, Any], source: str) -> None:
    tiers = data.get("tiers", {})
    for tier in _FIELDS["tiers"]:
        _check_fields(tiers.get(tier, {}), tier, source)
    for rule in tiers.get("T0", {}).get("rules", []):
        _check_fields(rule, "T0_rule", source)
        if rule.get("rule_id") not in PLATFORM_RULE_IDS:
            raise ConfigError(f"invalid profile {source}: unknown platform rule ID")
        if not (rule.get("binary_globs") or rule.get("source_globs")):
            raise ConfigError(f"invalid profile {source}: platform rule requires a pattern")
    for rule in data.get("impacts", []):
        _check_fields(rule, "impact", source)
        if rule.get("impact") not in Impact.__members__ or rule["impact"] == "NONE":
            raise ConfigError(f"invalid profile {source}: invalid impact type")
        if not rule.get("rule_id") or not rule.get("globs"):
            raise ConfigError(f"invalid profile {source}: impact rule requires an ID and pattern")


GPU_VENDORS = frozenset({"nvidia", "amd", "none"})
MODULE_SOURCES = frozenset({"prebuilt", "dkms", "inkernel"})


def _check_gpu(gpu: dict[str, Any], source: str) -> None:
    if gpu.get("vendor", "none") not in GPU_VENDORS:
        raise ConfigError(f"invalid profile {source}: gpu.vendor must be nvidia, amd or none")
    if gpu.get("module_source", "prebuilt") not in MODULE_SOURCES:
        raise ConfigError(
            f"invalid profile {source}: gpu.module_source must be prebuilt, dkms or inkernel"
        )
    pci = gpu.get("pci_vendor")
    if pci is not None and not re.fullmatch(r"0x[0-9a-f]{4}", pci):
        raise ConfigError(f"invalid profile {source}: gpu.pci_vendor must look like 0x10de")


def validate(data: dict[str, Any], source: str) -> None:
    """Warn about unknown fields and reject invalid types and rule definitions."""
    _check_fields(data, "", source)
    for section, expected in _FIELDS[""].items():
        if expected is dict:
            _check_fields(data.get(section, {}), section, source)
    meta = data.get("profile", {})
    if not meta.get("id") or not meta.get("name") or meta.get("min_score", 0) < 0:
        raise ConfigError(f"invalid profile {source}: id, name and nonnegative min_score required")
    _check_detection(data.get("detect", {}), source)
    _check_gpu(data.get("gpu", {}), source)
    _check_rules(data, source)
    for pattern in data.get("driver", {}).get("branch_name_regexes", []):
        try:
            compiled = re.compile(pattern)
        except re.error as exc:
            raise ConfigError(f"invalid profile {source}: invalid driver branch regex") from exc
        if compiled.groups != 1:
            raise ConfigError(f"invalid profile {source}: driver branch regex requires one group")
