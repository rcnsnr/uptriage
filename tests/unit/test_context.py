"""Configuration parsing and the root-only safety checks."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from uptriage.context import Config, RunContext, load_config
from uptriage.errors import ConfigError


def test_defaults_and_overrides(capsys: pytest.CaptureFixture[str]) -> None:
    config = Config.from_dict(
        {
            "general": {"profile": "generic"},
            "scan": {"planes": ["apt"]},
            "policy": {
                "cluster": True,
                "apply_tiers": ["security"],
                "include_vendor": True,
                "platform": "interactive",
                "allow_branch_change": True,
                "ppa_tier": "T4",
                "override": [{"package": "a", "tier": "T5"}],
            },
            "gates": {"gpu_busy": "block", "min_free_mb": 10},
            "vendor": {"ota_metadata_dir": "/srv/ota", "dashboard": "ignore"},
            "mystery": {},
        }
    )
    assert "unknown config section [mystery]" in capsys.readouterr().err
    assert config.profile == "generic" and config.planes == ("apt",)
    assert config.cluster and config.include_vendor and config.allow_branch_change
    assert config.apply_tiers == ("security",) and config.platform_mode == "interactive"
    assert config.overrides == ({"package": "a", "tier": "T5"},) and config.ppa_tier == "T4"
    assert (config.gates_gpu_busy, config.gates_min_free_mb) == ("block", 10)
    assert (config.vendor_ota_metadata_dir, config.vendor_dashboard) == ("/srv/ota", "ignore")
    assert Config.from_dict({}) == Config(raw={})


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"scan": {"planes": "apt"}}, "scan.planes"),
        ({"policy": {"apply_tiers": [1]}}, "policy.apply_tiers"),
        ({"policy": {"override": {"package": "a"}}}, "policy.override"),
    ],
)
def test_wrong_types_raise(data: dict[str, object], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        Config.from_dict(data)


def test_load_config_reads_toml_or_defaults(tmp_path: Path) -> None:
    assert load_config(tmp_path / "missing.toml", is_root=False) == Config()
    path = tmp_path / "config.toml"
    path.write_text('[general]\nprofile = "generic"\n')
    assert load_config(path, is_root=False).profile == "generic"
    path.write_text("[general\n")
    with pytest.raises(ConfigError, match="config.toml"):
        load_config(path, is_root=False)
    context = RunContext.create(path.with_name("absent.toml"), root=tmp_path)
    assert context.root == tmp_path and context.config == Config()


def test_default_config_path_is_used_when_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("uptriage.context.DEFAULT_CONFIG_PATH", Path("/nonexistent/uptriage.toml"))
    assert load_config(None, is_root=True) == Config()


def _config_path(uid: int, mode: int) -> Mock:
    path = Mock(spec=Path)
    path.exists.return_value = True
    path.stat.return_value = SimpleNamespace(st_uid=uid, st_mode=mode)
    path.read_text.return_value = '[general]\nprofile = "generic"\n'
    path.__str__ = lambda self: "/etc/uptriage/config.toml"  # type: ignore[method-assign]
    return path


def test_root_refuses_unsafe_config_files() -> None:
    with pytest.raises(ConfigError, match="not owned by root"):
        load_config(_config_path(1000, 0o100644), is_root=True)
    with pytest.raises(ConfigError, match="group/world-writable"):
        load_config(_config_path(0, 0o100664), is_root=True)
    assert load_config(_config_path(0, 0o100644), is_root=True).profile == "generic"
