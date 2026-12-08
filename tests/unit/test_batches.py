"""The planner accepts only exact, repeatably simulated APT changes."""

from __future__ import annotations

from dataclasses import replace

import pytest

from uptriage.backends.apt_sim import SimEntry, SimulationResult
from uptriage.errors import RemovalRequired
from uptriage.model import (
    Action,
    Classification,
    HostSummary,
    Origin,
    PackageUpdate,
    Plane,
    ScanReport,
    Tier,
    TrackState,
)
from uptriage.policy.batches import (
    PlanSelection,
    build_plan,
    package_key,
    resolve_simulation_key,
    simulation_key,
)
from uptriage.policy.classify import classify
from uptriage.policy.impact import evaluate
from uptriage.profiles import load_profiles

_PROFILE = load_profiles()["gb10-dgxos"]
_HOST = HostSummary(
    profile_id="gb10-dgxos",
    device_class="gb10",
    os="ubuntu",
    codename="noble",
    os_version="24.04",
    running_kernel="6.17.0-1019-nvidia",
    driver_branch=580,
    driver_flavor="open",
    driver_source="ubuntu-restricted",
    dashboard_present=False,
    dashboard_active=False,
)
_UBUNTU = Origin(
    origin="Ubuntu",
    label="Ubuntu",
    suite="noble-security",
    codename="noble",
    component="main",
    site="ubuntu.example",
    trusted=True,
    priority=500,
)


def _baseline(item: Classification) -> Classification:
    update = item.update
    tier, rule, reasons, flags = classify(
        update,
        _PROFILE,
        current_branch=_HOST.driver_branch,
        codename=_HOST.codename,
        os_version="24.04",
    )
    impacts, _ = evaluate(update, _PROFILE, headless=True)
    return Classification(update, tier, rule, impacts, reasons, flags | item.flags)


def item(
    name: str,
    *,
    origin: Origin = _UBUNTU,
    action: Action = Action.UPGRADE,
    installed: str | None = "1.0",
    version: str = "2.0",
    arch: str = "arm64",
    flags: frozenset[str] = frozenset(),
) -> Classification:
    update = PackageUpdate(
        Plane.APT,
        name,
        version,
        arch=arch,
        installed_version=installed,
        action=action,
        origins=(origin,),
    )
    return _baseline(Classification(update, Tier.T4_THIRD_PARTY, "", flags=flags))


def result(*entries: SimEntry) -> SimulationResult:
    return SimulationResult(entries, (), (), (), (), removal_required=False, exit_code=0)


def requested_entry(key: str, version: str, old: str | None = "1.0") -> SimEntry:
    base, _, arch = key.partition(":")
    return SimEntry(base, "UPGRADE" if old else "NEW_INSTALL", old, version, arch or None)


def exact(pairs: list[tuple[str, str]], allow_new: bool) -> SimulationResult:
    return result(*(requested_entry(key, version) for key, version in pairs))


def plan(updates, *, host: HostSummary = _HOST, selection: PlanSelection | None = None, **kw):
    defaults = {
        "fingerprint": "test-snapshot",
        "profile": _PROFILE,
        "classify_dependency": lambda entry: None,
        "simulate": exact,
        "baseline": _baseline,
        "installed": lambda key: None,
    }
    defaults.update(kw)
    scan = ScanReport("0.1.0", "2026-11-27T00:00:00Z", host, tuple(updates))
    return build_plan(scan, selection or PlanSelection(), **defaults)


def test_batches_have_stable_order_versions_and_site_boundaries():
    updates = [
        item("normal", origin=replace(_UBUNTU, suite="noble-updates")),
        item("security"),
        item("apt"),
        item("third-aa", origin=replace(_UBUNTU, origin="External", site="aaa.example")),
        item("third-bb", origin=replace(_UBUNTU, origin="External", site="bbb.example")),
        item("ppa", origin=replace(_UBUNTU, origin="LP-PPA-example", site="ppa.launchpad.net")),
        item("nvidia-settings"),
    ]
    selection = PlanSelection(
        tiers=frozenset(tier for tier in Tier if tier is not Tier.FW), include_vendor=True
    )
    first = plan(updates, selection=selection)
    second = plan(reversed(updates), selection=selection)
    assert first.plan_id == second.plan_id
    assert first.batches == second.batches
    assert [batch.batch_id for batch in first.batches] == [
        "B0-pkgmgmt",
        "B1-security",
        "B2-updates",
        "B3-thirdparty-aaa.example",
        "B3-thirdparty-bbb.example",
        "B4-ppa",
        "B5-vendor",
    ]
    assert all(batch.simulated_ok for batch in first.batches)
    assert first.batches[0].packages == (("apt:arm64", "2.0"),)
    assert {gate.gate_id for gate in first.gates} == {"G-SELF"}


def test_dashboard_deferral_and_physical_tiers_survive_override():
    platform = replace(item("linux-headers-6.17.0-1021-nvidia"), tier=Tier.T2_SECURITY)
    vendor = replace(item("nvidia-settings"), tier=Tier.T2_SECURITY)
    ppa = replace(
        item("custom", origin=replace(_UBUNTU, origin="LP-PPA-example", site="ppa.launchpad.net")),
        tier=Tier.T2_SECURITY,
    )
    host = replace(_HOST, dashboard_present=True, dashboard_active=True)
    assert plan([platform, vendor, ppa], host=host).batches == ()
    assert {gate.gate_id for gate in plan([platform, vendor], host=host).gates} == {
        "G-PLATFORM-DEFER"
    }
    included = plan(
        [platform, vendor],
        host=host,
        selection=PlanSelection(include_vendor=True, include_platform=True),
    )
    assert {batch.batch_id for batch in included.batches} == {"B5-vendor", "B6-platform"}
    assert not included.blocked


def test_vendor_update_requires_known_dashboard_status():
    unknown = replace(_HOST, dashboard_present=None, dashboard_active=None)
    blocked = plan(
        [item("nvidia-settings")], host=unknown, selection=PlanSelection(include_vendor=True)
    )
    assert blocked.blocked and blocked.batches == ()
    assert blocked.gates[0].gate_id == "G-PLATFORM-DEFER"


def test_held_phased_kept_back_and_untrusted_candidates_remain_excluded():
    updates = [
        item("held", action=Action.HELD),
        item("phased", flags=frozenset({"phased"})),
        item("kept-back", action=Action.KEPT_BACK),
        item("untrusted", origin=replace(_UBUNTU, trusted=False)),
        item("no-origin"),
        item("security"),
    ]
    updates[4] = replace(updates[4], update=replace(updates[4].update, origins=()))
    result = plan(updates)
    assert {gate.gate_id for gate in result.gates} == {
        "G-HELD",
        "G-PHASED",
        "G-KEPT-BACK",
        "G-ORIGIN",
    }
    assert len(result.excluded) == 5
    assert result.batches[0].packages == (("security:arm64", "2.0"),)
    assert not result.blocked


def test_architecture_disambiguation_never_chooses_the_wrong_candidate():
    arm, amd = item("multiarch"), item("multiarch", arch="amd64")
    ambiguous = plan([arm, amd], selection=PlanSelection(packages=frozenset({"multiarch"})))
    assert ambiguous.blocked and not ambiguous.batches
    assert ambiguous.gates[0].gate_id == "G-SELECTION"
    exact_plan = plan([arm, amd], selection=PlanSelection(packages=frozenset({"multiarch:amd64"})))
    assert exact_plan.batches[0].packages == (("multiarch:amd64", "2.0"),)
    without_arch = SimEntry("multiarch", "UPGRADE", "1", "2")
    assert package_key(arm.update) == "multiarch:arm64"
    assert simulation_key(without_arch) == "multiarch"
    assert (
        resolve_simulation_key(without_arch, ("multiarch:amd64", "multiarch:arm64")) == "multiarch"
    )
    assert resolve_simulation_key(without_arch, ("multiarch:arm64",)) == "multiarch:arm64"
    assert package_key(item("common", arch="all").update) == "common"


def test_plans_exact_updates_dependencies_and_resimulates_to_fixpoint():
    update = item("a-security")
    dependency = item("z-helper", origin=replace(_UBUNTU, suite="noble-updates"))
    calls = []

    def simulate(pairs, allow_new):
        assert not allow_new
        calls.append(tuple(pairs))
        return result(
            requested_entry("a-security:arm64", "2.0"),
            requested_entry("z-helper:arm64", "2.0"),
        )

    selected = PlanSelection(packages=frozenset({"a-security"}))
    got = plan(
        [update, dependency],
        selection=selected,
        simulate=simulate,
    )
    assert calls == [
        (("a-security:arm64", "2.0"),),
        (("a-security:arm64", "2.0"), ("z-helper:arm64", "2.0")),
    ]
    assert got.batches[0].tier is Tier.T2_SECURITY
    assert got.batches[0].packages == calls[-1]
    assert got.batches[0].simulated_ok and not got.blocked
    assert not any(
        package_key(item.update) in dict(got.batches[0].packages) for item in got.excluded
    )


@pytest.mark.parametrize("mode", ["ppa", "unknown-version", "untrusted"])
def test_unapproved_implicit_update_excludes_its_only_root(mode):
    root = item("a-security")
    ppa = replace(_UBUNTU, origin="LP-PPA-example", site="ppa.launchpad.net")
    dependency = item("z-helper", origin=ppa if mode == "ppa" else replace(_UBUNTU, trusted=False))
    version = "different-version" if mode == "unknown-version" else "2.0"

    def simulate(pairs, allow_new):
        return result(
            requested_entry("a-security:arm64", "2.0"), requested_entry("z-helper:arm64", version)
        )

    selected = PlanSelection(packages=frozenset({"a-security"}))
    resolved = plan([root, dependency], selection=selected, simulate=simulate)
    assert resolved.batches == ()
    assert {item.update.name for item in resolved.excluded} == {"a-security", "z-helper"}
    assert resolved.gates[0].gate_id == "G-CROSS-TIER-DEP"


@pytest.mark.parametrize("kind", ["removal", "removal-exception", "downgrade"])
def test_explicit_simulations_cannot_remove_or_downgrade_packages(kind):
    def simulate(pairs, allow_new):
        if pairs[0][0].startswith("unrelated"):
            return exact(pairs, allow_new)
        if kind == "removal-exception":
            raise RemovalRequired("removal")
        if kind == "removal":
            return result(SimEntry("old", "REMOVE", "1.0", None))
        return result(SimEntry("old", "DOWNGRADE", "2.0", "1.0"))

    unrelated = item("unrelated", origin=replace(_UBUNTU, suite="noble-updates"))
    got = plan([item("root-causing-problem"), unrelated], simulate=simulate)
    assert got.gates[0].gate_id == ("G-DOWNGRADE" if kind == "downgrade" else "G-REMOVE")
    assert not got.blocked
    assert got.excluded[0].update.name == "root-causing-problem"
    assert got.batches[0].batch_id == "B2-updates"


def test_removal_root_is_excluded_while_its_safe_same_tier_peer_is_kept():
    attempts = []

    def simulate(pairs, allow_new):
        attempts.append(tuple(pairs))
        if any(key.startswith("a-conflict:") for key, _ in pairs):
            raise RemovalRequired("would remove a package")
        return exact(pairs, allow_new)

    got = plan([item("a-conflict"), item("z-safe")], simulate=simulate)
    assert len(attempts) == 3
    assert not got.blocked
    assert got.batches[0].packages == (("z-safe:arm64", "2.0"),)
    assert [item.update.name for item in got.excluded] == ["a-conflict"]
    gate = got.gates[0]
    assert gate.gate_id == "G-REMOVE"
    assert gate.subjects == ("a-conflict:arm64",)
    assert not gate.blocking


def test_removal_conflict_does_not_split_a_platform_batch():
    calls = []

    def simulate(pairs, allow_new):
        calls.append(pairs)
        raise RemovalRequired("would remove a package")

    got = plan(
        [item("linux-headers-6.17.0-1021-nvidia"), item("linux-tools-6.17.0-1021-nvidia")],
        selection=PlanSelection(include_platform=True),
        simulate=simulate,
    )
    assert len(calls) == 1
    assert got.blocked and not got.batches[0].simulated_ok
    assert got.gates[0].gate_id == "G-REMOVE"


def test_new_kernel_without_matching_module_blocks_platform_batch():
    kernel = item("linux-image-6.17.0-1021-nvidia")
    security = item("normal-security")
    got = plan([kernel, security], selection=PlanSelection(include_platform=True))
    assert got.blocked
    assert [batch.batch_id for batch in got.batches] == ["B1-security", "B6-platform"]
    assert got.batches[0].simulated_ok
    kmod = next(gate for gate in got.gates if gate.gate_id == "G-KMOD")
    assert kmod.blocking
    assert kmod.subjects == ("6.17.0-1021-nvidia",)


def test_kernel_module_found_in_installed_versions_satisfies_kmod():
    def installed(key):
        return "1.0" if key == "linux-modules-nvidia-580-open-6.17.0-1021-nvidia" else None

    host = replace(_HOST, vendor_track=TrackState.AHEAD)
    got = plan(
        [item("linux-image-6.17.0-1021-nvidia")],
        host=host,
        selection=PlanSelection(include_platform=True),
        installed=installed,
    )
    assert not got.blocked
    assert [gate.gate_id for gate in got.gates] == ["G-OFFTRACK"]
    assert got.batches[0].requires_reboot


def test_foreign_driver_branch_change_and_dkms_are_independent_blocks():
    cuda = replace(_UBUNTU, label="NVIDIA CUDA", site="developer.download.nvidia.com", suite=None)
    items = [
        item("nvidia-open", version="620.99.01", origin=cuda),
        item("nvidia-dkms-620", origin=cuda),
    ]
    got = plan(items, selection=PlanSelection(include_platform=True))
    assert {gate.gate_id for gate in got.gates if gate.blocking} >= {
        "G-BRANCH",
        "G-DKMS",
        "G-FOREIGN",
    }
    allowed = plan(items, selection=PlanSelection(include_platform=True, allow_branch_change=True))
    assert next(gate for gate in allowed.gates if gate.gate_id == "G-BRANCH").blocking is False
    assert allowed.blocked
    assert allowed.batches[0].target_driver_branch is None


def test_only_explicit_verifiable_branch_change_sets_post_boot_target():
    driver = item("nvidia-driver-595-open", origin=replace(_UBUNTU, component="restricted"))
    module = "linux-modules-nvidia-595-open-6.17.0-1019-nvidia"

    def installed(name: str) -> str | None:
        return "2.0" if name == module else None

    refused = plan([driver], selection=PlanSelection(include_platform=True), installed=installed)
    assert refused.blocked
    assert refused.batches[0].target_driver_branch is None

    approved = plan(
        [driver],
        selection=PlanSelection(include_platform=True, allow_branch_change=True),
        installed=installed,
    )
    assert not approved.blocked
    assert approved.batches[0].target_driver_branch == 595

    unknown = replace(_HOST, driver_branch=None)
    blocked = plan(
        [driver],
        host=unknown,
        selection=PlanSelection(include_platform=True, allow_branch_change=True),
        installed=installed,
    )
    assert blocked.blocked
    assert blocked.batches[0].target_driver_branch is None


@pytest.mark.parametrize("linked", [True, False])
def test_only_verified_platform_abi_dependencies_can_be_new_installs(linked):
    kernel = item("linux-image-6.17.0-1021-nvidia")
    new_module = item(
        "linux-modules-nvidia-580-open-6.17.0-1021-nvidia",
        origin=replace(_UBUNTU, component="restricted"),
        action=Action.NEW_INSTALL,
        installed=None,
    )

    def simulate(pairs, allow_new):
        assert allow_new
        return result(
            requested_entry(package_key(kernel.update), kernel.update.candidate_version),
            requested_entry(
                package_key(new_module.update), new_module.update.candidate_version, old=None
            ),
        )

    got = plan(
        [kernel],
        selection=PlanSelection(include_platform=True),
        simulate=simulate,
        classify_dependency=lambda entry: new_module,
        allows_new_dependency=lambda roots, dependency: linked and roots == (kernel,),
    )
    if linked:
        assert got.batches[0].simulated_ok and not got.blocked
        assert (package_key(new_module.update), new_module.update.candidate_version) in got.batches[
            0
        ].packages
        assert got.batches[0].new_packages == (package_key(new_module.update),)
    else:
        assert not got.batches and got.gates[0].gate_id == "G-CROSS-TIER-DEP"


def test_manually_selected_platform_cannot_introduce_non_abi_packages():
    kernel = item("linux-headers-6.17.0-1021-nvidia")
    driver = item(
        "nvidia-driver-580-open",
        origin=replace(_UBUNTU, component="restricted"),
        action=Action.NEW_INSTALL,
        installed=None,
    )

    def simulate(pairs, allow_new):
        return result(
            requested_entry(package_key(kernel.update), kernel.update.candidate_version),
            requested_entry(package_key(driver.update), driver.update.candidate_version, old=None),
        )

    got = plan(
        [kernel],
        selection=PlanSelection(include_platform=True),
        simulate=simulate,
        classify_dependency=lambda entry: driver,
        allows_new_dependency=lambda roots, dependency: True,
    )
    assert got.gates[0].gate_id == "G-CROSS-TIER-DEP"
    assert got.batches == ()


def test_simulation_stops_after_three_expansion_rounds():
    root = item("first")
    dependencies = [item(f"extra-{index}") for index in range(3)]
    calls = []

    def simulate(pairs, allow_new):
        addition = dependencies[len(calls)]
        calls.append(pairs)
        closure = [*pairs, (package_key(addition.update), addition.update.candidate_version)]
        return exact(closure, allow_new)

    got = plan(
        [root, *dependencies],
        selection=PlanSelection(packages=frozenset({"first"})),
        simulate=simulate,
    )
    assert len(calls) == 3
    assert got.blocked
    assert not got.batches[0].simulated_ok
    assert got.gates[0].gate_id == "G-SIMULATION"
