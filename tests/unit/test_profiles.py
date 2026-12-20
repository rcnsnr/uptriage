"""Profile schema validation and detection."""

from dataclasses import replace
from pathlib import Path

import pytest

from uptriage.backends.system import OsRelease, SystemInfo
from uptriage.errors import ConfigError
from uptriage.profiles import detect_profile, load_builtin_profiles, load_profiles


def _gx10() -> SystemInfo:
    return SystemInfo(
        dmi={"product_family": "DGX Spark"},
        os_release=OsRelease("ubuntu", "24.04", "noble"),
        dgx_release={"DGX_NAME": "DGX Spark"},
        running_kernel="7.0.0-1025-nvidia",
        kernels=(),
        loaded_module_version="595.99.02",
        gpu_memory_mode=None,
        default_target="graphical.target",
        arch="aarch64",
    )


def test_profile_selection_for_dgxos_plain_ubuntu_and_x86():
    profiles = load_profiles()
    dgxos = detect_profile(profiles, _gx10(), "NVIDIA GB10")
    ubuntu = detect_profile(profiles, replace(_gx10(), dgx_release={}, dmi={}), "NVIDIA GB10")
    generic = detect_profile(profiles, replace(_gx10(), arch="x86_64"), None)

    assert (dgxos.profile.id, dgxos.score) == ("gb10-dgxos", 7)
    assert all(signal.matched for signal in dgxos.signal_results)
    assert (ubuntu.profile.id, ubuntu.score) == ("gb10-ubuntu", 5)
    assert (generic.profile.id, generic.score) == ("generic", 0)


def test_forced_incompatible_profile_keeps_signal_results():
    system = replace(_gx10(), dgx_release={})
    result = detect_profile(load_profiles(), system, "NVIDIA GB10", forced_id="gb10-dgxos")

    assert result.forced and not result.compatible
    assert result.score == 5
    assert any(signal.signal.required and not signal.matched for signal in result.signal_results)


def test_incompatible_profile_score_threshold_is_reported():
    system = replace(_gx10(), dmi={})
    result = detect_profile(load_profiles(), system, None, forced_id="gb10-dgxos")
    assert result.forced and not result.compatible
    assert result.score == 3


def _write_profile(directory: Path, contents: str) -> Path:
    path = directory / "local-profile.toml"
    path.write_text('[profile]\nid = "local"\nname = "Local"\n' + contents, encoding="utf-8")
    return path


def test_local_custom_profile_participates_in_auto_detection(tmp_path: Path):
    _write_profile(
        tmp_path,
        """
[detect]
signals = [{kind = "gpu_name", equals = "NVIDIA GB10", score = 10, required = true}]
""",
    )
    profiles = load_profiles(tmp_path)
    assert detect_profile(profiles, _gx10(), "NVIDIA GB10").profile.id == "local"
    assert detect_profile(profiles, _gx10(), None).profile.id == "gb10-dgxos"


def test_unknown_profile_field_warns(tmp_path: Path):
    _write_profile(tmp_path, 'example_option = "unused"\n')
    with pytest.warns(UserWarning, match=r"profile\.example_option"):
        assert "local" in load_profiles(tmp_path)


@pytest.mark.parametrize(
    ("suffix", "error"),
    [
        ('min_score = "4"\n', "wrong type for profile.min_score"),
        ("min_score = true\n", "wrong type for profile.min_score"),
        ('[detect]\nsignals = [{kind = "arch", score = 1}]\n', "one nonempty comparator"),
        ('[detect]\nsignals = [{kind = "dmi", equals = "sample"}]\n', "signal requires field"),
        ('[driver]\nbranch_name_regexes = ["["]\n', "invalid driver branch regex"),
        ('[driver]\nbranch_name_regexes = ["example"]\n', "requires one group"),
        ('[tiers.T0]\nbinary_globs = "sample"\n', "wrong type for T0.binary_globs"),
        ('[[tiers.T0.rules]]\nrule_id = "TIER.T0.KERNEL_IMAGE"\n', "requires a pattern"),
        ('[[impacts]]\nimpact = "WRONG"\n', "invalid impact type"),
        ('[[impacts]]\nimpact = "REBOOT"\nglobs = ["sample"]\n', "requires an ID and pattern"),
        ("[invalid\n", "invalid profile"),
        ('[gpu]\nvendor = "intel"\n', "gpu.vendor must be"),
        ('[gpu]\nmodule_source = "binary"\n', "gpu.module_source must be"),
        ('[gpu]\npci_vendor = "10de"\n', "gpu.pci_vendor must look like"),
        ("[gpu]\nrequire_module = 1\n", "wrong type for gpu.require_module"),
    ],
)
def test_invalid_profile_fields_are_rejected(tmp_path: Path, suffix: str, error: str):
    _write_profile(tmp_path, suffix)
    with pytest.raises(ConfigError, match=error):
        load_profiles(tmp_path)


def test_root_refuses_writable_local_profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    path = _write_profile(tmp_path, "")
    path.chmod(0o666)
    monkeypatch.setattr("uptriage.profiles.os.geteuid", lambda: 0)
    with pytest.raises(ConfigError, match="must be root-owned"):
        load_profiles(tmp_path)


def test_unknown_forced_profile_is_an_error():
    with pytest.raises(ConfigError, match="unknown profile 'missing'"):
        detect_profile(load_profiles(), _gx10(), None, forced_id="missing")


def test_builtin_gpu_stacks():
    profiles = load_builtin_profiles()
    for name in ("gb10-dgxos", "gb10-ubuntu"):
        gpu = profiles[name].gpu
        assert (gpu.vendor, gpu.module_source, gpu.module_name) == ("nvidia", "prebuilt", "nvidia")
        assert gpu.pci_vendor == "0x10de" and gpu.require_module
    generic = profiles["generic"].gpu
    assert (generic.vendor, generic.require_module, generic.module_name) == ("none", False, None)
