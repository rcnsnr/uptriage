"""RunContext: shared runtime state passed through the layers."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from uptriage.errors import ConfigError

DEFAULT_CONFIG_PATH = Path("/etc/uptriage/config.toml")


@dataclass(frozen=True, slots=True)
class Config:
    """Effective configuration (file values merged over built-in defaults)."""

    profile: str = "auto"
    planes: tuple[str, ...] = ("apt", "snap", "flatpak", "fwupd")
    refresh_in_timer: bool = True
    cluster: bool = False
    apply_tiers: tuple[str, ...] = ("security", "updates", "third-party")
    include_vendor: bool = False
    platform_mode: str = "manual"
    allow_branch_change: bool = False
    ppa_tier: str = "T5"
    overrides: tuple[dict[str, Any], ...] = ()
    gates_gpu_busy: str = "defer"
    gates_min_free_mb: int = 2048
    vendor_ota_metadata_dir: str = "/opt/nvidia/spark-ota-check/metadata"
    vendor_dashboard: str = "defer-platform"
    report_state_dir: str = "/var/lib/uptriage"
    report_motd: bool = True
    report_prometheus_textfile: str = ""
    signals_online: bool = False
    signals_forum: bool = False
    signals_hosts: tuple[str, ...] = ()
    raw: dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def from_dict(data: dict[str, Any]) -> Config:
        """Build Config from parsed TOML. Unknown keys warn; wrong types raise."""
        known_top = {
            "general",
            "scan",
            "policy",
            "gates",
            "apply",
            "report",
            "notify",
            "rollback",
            "kernel",
            "verify",
            "vendor",
            "signals",
        }
        for key in data:
            if key not in known_top:
                import sys

                print(f"uptriage: warning: unknown config section [{key}]", file=sys.stderr)
        general = data.get("general", {})
        scan = data.get("scan", {})
        policy = data.get("policy", {})
        gates = data.get("gates", {})
        vendor = data.get("vendor", {})
        report = data.get("report", {})
        signals = data.get("signals", {})

        def _str_list(value: Any, key: str) -> tuple[str, ...]:
            if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
                raise ConfigError(f"config key {key} must be a list of strings")
            return tuple(value)

        overrides_raw = policy.get("override", [])
        if not isinstance(overrides_raw, list):
            raise ConfigError("policy.override must be an array of tables")
        return Config(
            profile=str(general.get("profile", "auto")),
            planes=_str_list(
                scan.get("planes", ["apt", "snap", "flatpak", "fwupd"]), "scan.planes"
            ),
            refresh_in_timer=scan.get("refresh_in_timer", True) is not False,
            cluster=bool(policy.get("cluster", False)),
            apply_tiers=_str_list(
                policy.get("apply_tiers", ["security", "updates", "third-party"]),
                "policy.apply_tiers",
            ),
            include_vendor=bool(policy.get("include_vendor", False)),
            platform_mode=str(policy.get("platform", "manual")),
            allow_branch_change=bool(policy.get("allow_branch_change", False)),
            ppa_tier=str(policy.get("ppa_tier", "T5")),
            overrides=tuple(dict(o) for o in overrides_raw),
            gates_gpu_busy=str(gates.get("gpu_busy", "defer")),
            gates_min_free_mb=int(gates.get("min_free_mb", 2048)),
            vendor_ota_metadata_dir=str(
                vendor.get("ota_metadata_dir", "/opt/nvidia/spark-ota-check/metadata")
            ),
            vendor_dashboard=str(vendor.get("dashboard", "defer-platform")),
            report_state_dir=str(report.get("state_dir", "/var/lib/uptriage")),
            report_motd=bool(report.get("motd", True)),
            report_prometheus_textfile=str(report.get("prometheus_textfile", "")),
            signals_online=signals.get("online", False) is True,
            signals_forum=signals.get("forum", False) is True,
            signals_hosts=_str_list(signals.get("hosts", []), "signals.hosts"),
            raw=data,
        )


def load_config(path: Path | None, *, is_root: bool) -> Config:
    """Load config file if present; enforce ownership/permission safety when root."""
    if path is None:
        path = DEFAULT_CONFIG_PATH
    if not path.exists():
        return Config()
    if is_root:
        st = path.stat()
        if st.st_uid != 0:
            raise ConfigError(f"{path}: not owned by root; refusing to run as root")
        if st.st_mode & 0o022:
            raise ConfigError(f"{path}: group/world-writable; refusing to run as root")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    return Config.from_dict(data)


@dataclass(slots=True)
class RunContext:
    is_root: bool
    config: Config
    root: Path = Path("/")  # filesystem root; tests point at fixtures

    @staticmethod
    def create(config_path: Path | None = None, *, root: Path | None = None) -> RunContext:
        is_root = os.geteuid() == 0
        config = load_config(config_path, is_root=is_root)
        return RunContext(is_root=is_root, config=config, root=root or Path("/"))
