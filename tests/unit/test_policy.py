"""Policy engine tests: tier classification rules and traps from plan 04/06."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

from uptriage.backends.apt_meta import FixtureAptMetaSource
from uptriage.errors import ConfigError
from uptriage.model import Action, Impact, Origin, PackageUpdate, Plane, Tier
from uptriage.policy import impact as impact_policy
from uptriage.policy.classify import classify
from uptriage.policy.matchers import package_branch
from uptriage.profiles import load_profiles


def mkorigin(label, suite, site):
    return Origin(
        origin="Ubuntu" if label == "Ubuntu" else label,
        label=label,
        suite=suite,
        codename=suite,
        component="main",
        site=site,
        trusted=True,
        priority=500,
    )


def prof():
    return load_profiles()["gb10-dgxos"]


def upd(
    name,
    *,
    src=None,
    label="Ubuntu",
    suite="noble-updates",
    site="ports.ubuntu.com",
    installed="1.0",
    candidate="1.1",
    summary="",
):
    return PackageUpdate(
        plane=Plane.APT,
        name=name,
        source_name=src,
        arch="arm64",
        installed_version=installed,
        candidate_version=candidate,
        action=Action.UPGRADE,
        origins=(mkorigin(label, suite, site),),
        extra=(("summary", summary),) if summary else (),
    )


def cls(update, **kw):
    kw.setdefault("codename", "noble")
    kw.setdefault("os_version", "24.04")
    kw.setdefault("current_branch", 595)
    return classify(update, prof(), **kw)


# --- T0 identity rules ---


def test_kernel_image_is_t0():
    tier, rule, _, _ = cls(upd("linux-image-7.0.0-1025-nvidia", src="linux-signed-nvidia-7.0.0"))
    assert tier is Tier.T0_PLATFORM and rule == "TIER.T0.KERNEL_IMAGE"


def test_gpu_kernel_module_is_t0():
    tier, rule, _, _ = cls(
        upd(
            "linux-modules-nvidia-595-open-7.0.0-1025-nvidia",
            src="linux-restricted-modules-nvidia-7.0.0",
        )
    )
    assert tier is Tier.T0_PLATFORM and rule == "TIER.T0.GPU_KERNEL_MODULE"


def test_nvidia_driver_userland_is_t0():
    tier, rule, _, _ = cls(upd("libnvidia-compute-595", src="nvidia-graphics-drivers-595"))
    assert tier is Tier.T0_PLATFORM and rule == "TIER.T0.GPU_DRIVER"


def test_cuda_repo_driver_is_t0_foreign():
    u = upd(
        "nvidia-driver-595-open",
        src="nvidia-graphics-drivers-595",
        label="NVIDIA CUDA",
        site="developer.download.nvidia.com",
        suite="-",
    )
    tier, rule, _, flags = cls(u)
    assert tier is Tier.T0_PLATFORM
    assert rule == "TIER.T0.GPU_DRIVER_FOREIGN"
    assert "from_cuda_repo" in flags


def test_bootloader_is_t0():
    tier, rule, _, _ = cls(upd("shim-signed"))
    assert tier is Tier.T0_PLATFORM and rule == "TIER.T0.BOOTLOADER"


@pytest.mark.parametrize(
    ("package", "source", "expected"),
    [
        ("linux-headers-7.0.0-1025-nvidia", "linux-headers-test", "TIER.T0.KERNEL_MODULES"),
        ("linux-tools-7.0.0-1025-nvidia", None, "TIER.T0.KERNEL_MODULES"),
        ("linux-nvidia", None, "TIER.T0.KERNEL_MODULES"),
        ("linux-image-test", None, "TIER.T0.KERNEL_IMAGE"),
        ("linux-meta-test", "linux-meta-nvidia-7.0.0", "TIER.T0.KERNEL_IMAGE"),
        (
            "linux-objects-test",
            "linux-restricted-modules-nvidia-7.0.0",
            "TIER.T0.GPU_KERNEL_MODULE",
        ),
        ("grub-efi-arm64-signed", "grub2-signed", "TIER.T0.BOOTLOADER"),
        ("test-driver-binary", "nvidia-graphics-drivers-595", "TIER.T0.GPU_DRIVER"),
    ],
)
def test_platform_rules_win_over_security(package, source, expected):
    tier, rule, reasons, flags = cls(upd(package, src=source, suite="noble-security"))
    assert (tier, rule) == (Tier.T0_PLATFORM, expected)
    assert "security" in flags
    assert "pattern" in reasons[0]


def test_generic_profile_has_no_gpu_driver_identity_rule():
    profile = load_profiles()["generic"]
    update = upd("nvidia-utils-595", src="nvidia-graphics-drivers-595", suite="noble-security")
    tier, rule, _, flags = classify(update, profile, codename="noble")
    assert (tier, rule) == (Tier.T2_SECURITY, "TIER.T2.SECURITY_POCKET")
    assert flags == {"security"}


def test_only_cluster_mode_promotes_fabric_packages():
    update = upd("rdma-core")
    assert cls(update, cluster=True)[:2] == (Tier.T0_PLATFORM, "TIER.T0.CLUSTER_FABRIC")
    assert cls(update, cluster=False)[0] is Tier.T3_UPDATES
    assert "fabric" in cls(update, cluster=False)[3]


def test_profile_override_wins_and_keeps_policy_evidence():
    update = upd("linux-image-test:arm64", suite="noble-security")
    overrides = ({"match": {"package": "linux-image-test"}, "tier": "T4", "reason": "test policy"},)
    tier, rule, reasons, flags = cls(update, overrides=overrides)
    assert (tier, rule) == (Tier.T4_THIRD_PARTY, "USER.OVERRIDE")
    assert reasons[0] == "test policy"
    assert any("platform pattern" in reason for reason in reasons[1:])
    assert "security" in flags
    assert cls(upd("linux-image-other"), overrides=overrides)[0] is Tier.T0_PLATFORM


def test_invalid_override_tier_is_rejected():
    override = {"match": {"package": "*"}, "tier": "invalid"}
    with pytest.raises(ConfigError, match="invalid policy override tier"):
        cls(upd("libc6"), overrides=(override,))


@pytest.mark.parametrize(
    ("plane", "tier", "rule_id"),
    [
        (Plane.FWUPD, Tier.FW, "TIER.FW.DEVICE"),
        (Plane.SNAP, Tier.T4_THIRD_PARTY, "TIER.T4.SNAP"),
        (Plane.FLATPAK, Tier.T4_THIRD_PARTY, "TIER.T4.FLATPAK"),
    ],
)
def test_distinct_plane_rules_and_override(plane, tier, rule_id):
    update = replace(upd("device-app"), plane=plane)
    assert cls(update)[:2] == (tier, rule_id)
    override = {"match": {"package": "device-app"}, "tier": "T1", "reason": "test policy"}
    assert cls(update, overrides=(override,))[:2] == (Tier.T1_VENDOR, "USER.OVERRIDE")


# --- TRAPS (plan 06 test requirements) ---


def test_trap_linux_firmware_amd_not_t0():
    """linux-firmware-amd-graphics must NOT be T0 (not part of nvidia driver)."""
    tier, _, _, _ = cls(upd("linux-firmware-amd-graphics"))
    assert tier is not Tier.T0_PLATFORM


def test_trap_nvidia_modprobe_is_t1_not_t0():
    tier, _, _, _ = cls(
        upd("nvidia-modprobe", label="NVIDIA CUDA", suite="-", site="developer.download.nvidia.com")
    )
    assert tier is Tier.T1_VENDOR


def test_trap_nvidia_settings_is_t1_not_t0():
    tier, _, _, _ = cls(upd("nvidia-settings"))
    assert tier is Tier.T1_VENDOR


def test_trap_libnvidia_container_not_t0():
    """libnvidia-container1 is container tooling, not the driver."""
    u = upd(
        "libnvidia-container1", label="NVIDIA Container Toolkit", site="nvidia.github.io", suite="-"
    )
    tier, _, _, _ = cls(u)
    assert tier is not Tier.T0_PLATFORM
    assert tier is Tier.T1_VENDOR


def test_suiteless_cuda_repo_detected_by_label():
    u = upd("somevendorpkg", label="NVIDIA CUDA", suite="-", site="developer.download.nvidia.com")
    tier, rule, _, flags = cls(u)
    assert tier is Tier.T1_VENDOR and rule == "TIER.T1.VENDOR_REPO"
    assert "from_cuda_repo" in flags
    assert "vendor_ppa" not in flags


def test_vendor_owned_cuda_source_is_not_a_ppa():
    u = upd("vendor-tool", label="NVIDIA CUDA", site="developer.download.nvidia.com", suite=None)
    origin = replace(u.origins[0], source_file_owner="cuda-keyring")
    _, rule, _, flags = cls(replace(u, origins=(origin,)))
    assert rule == "TIER.T1.VENDOR_REPO"
    assert flags == {"from_cuda_repo"}


def test_vendor_ppa_requires_vendor_owned_source_and_ppa_site():
    u = upd("vendor-tool", label="Test PPA", site="ppa.launchpadcontent.net", suite="noble")
    assert cls(u)[:2] == (Tier.T5_PPA, "TIER.T5.PPA")
    origin = replace(u.origins[0], source_file_owner="nvidia-spark-test")
    tier, rule, _, flags = cls(replace(u, origins=(origin,)))
    assert (tier, rule) == (Tier.T1_VENDOR, "TIER.T1.VENDOR_PPA")
    assert flags == {"vendor_ppa"}


def test_multi_origin_container_toolkit_keeps_both_vendor_reasons():
    update = upd("nvidia-container-toolkit")
    origins = (
        mkorigin("NVIDIA CUDA", None, "developer.download.nvidia.com"),
        mkorigin("NVIDIA Container Toolkit", None, "nvidia.github.io"),
    )
    tier, rule, reasons, flags = cls(replace(update, origins=origins))
    assert (tier, rule) == (Tier.T1_VENDOR, "TIER.T1.VENDOR_PACKAGE")
    assert any("NVIDIA CUDA" in reason for reason in reasons)
    assert any("nvidia.github.io" in reason for reason in reasons)
    assert flags == {"from_cuda_repo"}


# --- T2 / T3 / T4 / T5 ---


def test_security_pocket_is_t2():
    u = upd("libc6", suite="noble-security")
    tier, rule, _, flags = cls(u)
    assert tier is Tier.T2_SECURITY and "security" in flags


def test_security_suffix_requires_a_recognized_origin():
    update = upd(
        "test-package", label="Test Repository", suite="noble-security", site="apt.example"
    )
    tier, _, _, flags = cls(update)
    assert tier is Tier.T4_THIRD_PARTY
    assert "security" not in flags


def test_multi_origin_prefers_security():
    """Candidate present in both -updates and -security: security wins."""
    u = PackageUpdate(
        plane=Plane.APT,
        name="libssl3t64",
        arch="arm64",
        installed_version="3.0",
        candidate_version="3.1",
        action=Action.UPGRADE,
        origins=(
            mkorigin("Ubuntu", "noble-updates", "ports.ubuntu.com"),
            mkorigin("Ubuntu", "noble-security", "security.ubuntu.com"),
        ),
    )
    tier, rule, reasons, flags = cls(u)
    assert tier is Tier.T2_SECURITY
    assert "security" in flags


def test_ubuntu_updates_is_t3():
    tier, rule, _, _ = cls(upd("curl"))
    assert tier is Tier.T3_UPDATES


def test_ppa_is_t5():
    u = upd("some-ppa-package", label="", suite="noble", site="ppa.launchpadcontent.net", src=None)
    tier, rule, _, _ = cls(u)
    assert tier is Tier.T5_PPA


def test_proposed_and_backports_follow_the_running_codename():
    proposed = upd("plain", suite="plucky-proposed")
    backports = upd("plain", suite="plucky-backports")
    assert cls(proposed, codename="plucky")[:2] == (Tier.T5_PPA, "TIER.T5.PROPOSED")
    assert cls(proposed, codename="plucky")[3] == {"proposed"}
    assert cls(proposed, codename="noble")[0] is Tier.T4_THIRD_PARTY
    assert cls(backports, codename="plucky")[:2] == (Tier.T3_UPDATES, "TIER.T3.UBUNTU")
    assert cls(backports, codename="plucky")[3] == {"backports"}


def test_other_origins_remain_in_the_reasons():
    update = upd("sample", suite="noble-updates")
    other = mkorigin("Sample Repository", "stable", "apt.example")
    proposed = mkorigin("Ubuntu", "noble-proposed", "ports.ubuntu.com")
    tier, _, reasons, flags = cls(replace(update, origins=(other, proposed, *update.origins)))
    assert tier is Tier.T3_UPDATES
    assert any("apt.example" in reason for reason in reasons)
    assert flags == {"proposed"}


def test_unknown_origin_falls_back_t4():
    u = upd("random-tool", label="RandomCorp", suite="stable", site="deb.random.example")
    tier, rule, _, _ = cls(u)
    assert tier is Tier.T4_THIRD_PARTY


# --- driver branch detection table ---


@pytest.mark.parametrize(
    "name,expected_branch",
    [
        ("libnvidia-compute-595", 595),
        ("nvidia-driver-595-open", 595),
        ("nvidia-kernel-common-595", 595),
        ("linux-modules-nvidia-595-open-7.0.0-1025-nvidia", 595),
        ("linux-modules-nvidia-595-open-nvidia-hwe-24.04", 595),
        ("nvidia-firmware-595-595.99.02", 595),
        ("xserver-xorg-video-nvidia-580", 580),
        ("xserver-xorg-video-nvidia-580:arm64", 580),
        ("nvidia-container-toolkit", None),
        ("libnvidia-container1", None),
        ("nvidia-modprobe", None),
    ],
)
def test_branch_regex_table(name, expected_branch):
    assert package_branch(name, None, prof()) == expected_branch


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("nvidia-open", 620),
        ("libnvidia-compute:arm64", 620),
        ("nvidia-driver-open", 620),
        ("nvidia-modprobe:arm64", None),
        ("nvidia-settings", None),
    ],
)
def test_candidate_version_branch_fallback(name, expected):
    assert package_branch(name, "1:620.70.06-1ubuntu1", prof()) == expected


def test_driver_branch_change_flagged():
    u = upd(
        "libnvidia-compute-595",
        src="nvidia-graphics-drivers-595",
        installed="595.99.02-0ubuntu1",
        candidate="595.103.00-0ubuntu1",
    )
    u620 = upd(
        "libnvidia-compute-620",
        src="nvidia-graphics-drivers-620",
        installed="595.99.02",
        candidate="620.70.10",
    )
    _, _, _, flags_same = cls(u)
    assert "driver_branch_change" not in flags_same
    # paket 595'ten 620'ye gecis icin: kurulu dal 595, aday dal 620
    _, _, _, flags_change = cls(u620)
    assert "driver_branch_change" in flags_change


def test_transitional_flag():
    u = upd(
        "nvidia-driver-590-open",
        src="nvidia-graphics-drivers-590",
        summary="transitional package for nvidia-driver-595-open",
    )
    _, _, _, flags = cls(u)
    assert "transitional" in flags
    assert "driver_branch_change" not in flags


def test_only_same_driver_role_dependency_counts_as_transitional():
    update = upd("nvidia-driver-590-open")
    transition = replace(update, extra=(("sole_dependency", "nvidia-driver-595-open"),))
    assert cls(transition)[3] == {"transitional"}
    different_role = replace(update, extra=(("sole_dependency", "nvidia-kernel-common-595"),))
    assert cls(different_role)[3] == {"driver_branch_change"}


@pytest.mark.parametrize(
    ("action", "flag"),
    [
        (Action.KEPT_BACK, "kept_back"),
        (Action.HELD, "held"),
        (Action.PHASED_DEFERRED, "phased"),
        (Action.NEW_INSTALL, "new_dependency"),
    ],
)
def test_simulation_actions_keep_flags_independent_of_tier(action, flag):
    tier, _, _, flags = cls(replace(upd("plain"), action=action))
    assert tier is Tier.T3_UPDATES
    assert flags == {flag}


# --- impact rules ---


def imp(name, headless=False, profile=None, **kw):
    u = upd(name, **kw)
    impacts, _ = impact_policy.evaluate(u, profile or prof(), headless=headless)
    return impacts


def test_kernel_needs_reboot():
    assert Impact.REBOOT in imp("linux-image-7.0.0-1025-nvidia")


def test_mesa_session_restart_on_desktop():
    assert Impact.SESSION_RESTART in imp("libgl1-mesa-dri", headless=False)


def test_no_session_restart_when_headless():
    assert Impact.SESSION_RESTART not in imp("libgl1-mesa-dri", headless=True)


def test_no_session_restart_when_target_is_unknown():
    assert imp("libgl1-mesa-dri", headless=None) == {Impact.NONE}


def test_container_toolkit_restarts_containers():
    assert Impact.CONTAINER_RESTART in imp("nvidia-container-toolkit")


def test_plain_lib_none():
    assert imp("libpng16-16t64") == {Impact.NONE}


@pytest.mark.parametrize(
    ("name", "impact", "rule_id"),
    [
        ("linux-firmware-amd-graphics", Impact.REBOOT, "IMPACT.REBOOT.FIRMWARE_PKG"),
        ("dbus", Impact.REBOOT, "IMPACT.REBOOT.CORE"),
        ("libnvidia-compute-595", Impact.GPU_USERSPACE_MISMATCH, "IMPACT.GPU.USERSPACE"),
        ("google-chrome-stable", Impact.APP_RESTART, "IMPACT.APP"),
        ("apt", Impact.PKG_MGMT_SELF, "IMPACT.PKGMGMT"),
        ("dgx-dashboard-core", Impact.DASHBOARD_SELF, "IMPACT.DASHBOARD"),
        ("libc6", Impact.SERVICE_RESTART, "IMPACT.SERVICE.LIB"),
    ],
)
def test_impact_rules(name, impact, rule_id):
    assert impact_policy.evaluate(upd(name), prof(), headless=False) == ({impact}, (rule_id,))
    assert impact_policy.evaluate(upd("ordinary"), prof(), headless=False) == (
        {Impact.NONE},
        ("IMPACT.NONE",),
    )


def test_service_unit_impact_uses_only_the_precomputed_fact():
    p = prof()
    impacts, rules = impact_policy.evaluate(
        upd("ordinary"), p, headless=True, has_service_unit=True
    )
    assert impacts == {Impact.SERVICE_RESTART}
    assert rules == ("IMPACT.SERVICE.UNIT",)
    _, explicit_rules = impact_policy.evaluate(
        upd("libc6"), p, headless=True, has_service_unit=True
    )
    assert explicit_rules == ("IMPACT.SERVICE.LIB",)


def test_firmware_impact_flags_are_exact_matches():
    update = replace(upd("device"), plane=Plane.FWUPD)
    invalid = replace(update, extra=(("flags", "not-needs-reboot"),))
    assert impact_policy.evaluate(invalid, prof(), headless=False) == (
        {Impact.NONE},
        ("IMPACT.NONE",),
    )
    valid = replace(update, extra=(("flags", "needs-reboot, needs-shutdown"),))
    assert impact_policy.evaluate(valid, prof(), headless=False) == (
        {Impact.REBOOT, Impact.SHUTDOWN},
        ("IMPACT.FW.SHUTDOWN", "IMPACT.FW.REBOOT"),
    )


def test_reference_snapshot_distribution(fixtures_dir: Path):
    root = fixtures_dir / "snapshot-2026-11-17"
    updates = FixtureAptMetaSource(root / "apt-meta.json").upgradable()
    expected = json.loads((root / "expected" / "summary.json").read_text(encoding="utf-8"))
    profile = prof()
    actual = Counter(
        classify(update, profile, codename="noble", os_version="24.04")[0].value
        for update in updates
    )
    assert {tier.value: actual[tier.value] for tier in Tier} == expected
