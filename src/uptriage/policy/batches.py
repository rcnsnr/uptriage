"""Build exact APT update batches from the scan, then resolve them with simulation."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Collection
from dataclasses import dataclass, replace

from uptriage.backends.apt_sim import SimEntry, SimulationResult
from uptriage.backends.dkms import DkmsModule
from uptriage.errors import RemovalRequired
from uptriage.model import (
    Action,
    Batch,
    Classification,
    GateResult,
    HostSummary,
    Impact,
    PackageUpdate,
    Plan,
    Plane,
    ScanReport,
    Severity,
    Tier,
)
from uptriage.policy.classify import TIER_RANK
from uptriage.policy.gates import (
    blocking_gate,
    evaluate_batch,
    inspect_only,
    inspect_only_reason,
)
from uptriage.profiles import Profile
from uptriage.util.validate import package_version_pair

DEFAULT_TIERS = frozenset({Tier.T2_SECURITY, Tier.T3_UPDATES, Tier.T4_THIRD_PARTY})
_GUARDED_TIERS = frozenset({Tier.T0_PLATFORM, Tier.T1_VENDOR, Tier.T5_PPA, Tier.FW})
_MAX_SIMULATIONS = 3
_SAFE_SITE = re.compile(r"[a-z0-9][a-z0-9.-]{0,79}")
_ABI_PACKAGE = re.compile(
    r"^linux-(?:image(?:-unsigned)?|headers|tools|modules(?:-extra)?|"
    r"(?:modules|objects|signatures)-nvidia(?:-\d{3}(?:-server)?(?:-open)?)?)"
    r"-\d+\.\d+\.\d+-\d+(?:-[a-z0-9]+)*$"
)
_DEFERRED = (
    (Action.HELD, "held", "G-HELD", "The package is held."),
    (Action.PHASED_DEFERRED, "phased", "G-PHASED", "APT deferred this phased update."),
    (Action.KEPT_BACK, "kept_back", "G-KEPT-BACK", "APT kept this package back."),
)
_FIXED_BATCH_IDS = {
    Tier.T2_SECURITY: "B1-security",
    Tier.T3_UPDATES: "B2-updates",
    Tier.T5_PPA: "B4-ppa",
    Tier.T1_VENDOR: "B5-vendor",
    Tier.T0_PLATFORM: "B6-platform",
}
_BATCH_TIERS = {batch_id[:2]: tier for tier, batch_id in _FIXED_BATCH_IDS.items()}
_BATCH_TIERS["B3"] = Tier.T4_THIRD_PARTY
_RECOVERABLE_GATES = {
    "G-CROSS-TIER-DEP",
    "G-DOWNGRADE",
    "G-HELD",
    "G-KEPT-BACK",
    "G-PHASED",
    "G-REMOVE",
}


@dataclass(frozen=True, slots=True)
class PlanSelection:
    tiers: frozenset[Tier] = DEFAULT_TIERS
    packages: frozenset[str] | None = None
    include_vendor: bool = False
    include_platform: bool = False
    allow_branch_change: bool = False
    defer_dashboard: bool = True


def _qualified(name: str, arch: str | None) -> str:
    return f"{name}:{arch}" if arch and arch != "all" and ":" not in name else name


def package_key(update: PackageUpdate) -> str:
    """Use a concrete architecture qualifier whenever APT knows one."""
    return _qualified(update.name, update.arch)


def simulation_key(entry: SimEntry) -> str:
    return _qualified(entry.name, entry.arch)


def resolve_simulation_key(entry: SimEntry, approved: Collection[str]) -> str:
    """Match APT's unqualified output to an exact key only when unambiguous."""
    key = simulation_key(entry)
    if key in approved or ":" in key or entry.arch == "all":
        return key
    matches = tuple(name for name in approved if name.partition(":")[0] == key)
    return matches[0] if len(matches) == 1 else key


@dataclass(frozen=True, slots=True)
class _Candidate:
    selection: Classification
    physical: Classification
    tier: Tier

    @property
    def key(self) -> str:
        return package_key(self.selection.update)

    @property
    def version(self) -> str:
        return self.selection.update.candidate_version

    @property
    def impacts(self) -> frozenset[Impact]:
        return self.physical.impacts | self.selection.impacts


def _candidate(
    selection: Classification, baseline: Callable[[Classification], Classification]
) -> _Candidate:
    physical = baseline(selection)
    guarded = _GUARDED_TIERS & {selection.tier, physical.tier}
    tier = max(guarded, key=TIER_RANK.__getitem__, default=selection.tier)
    return _Candidate(selection, physical, tier)


def _tier_allowed(tier: Tier, selection: PlanSelection) -> bool:
    if tier is Tier.T0_PLATFORM:
        return selection.include_platform
    if tier is Tier.T1_VENDOR:
        return selection.include_vendor
    return tier is not Tier.FW and tier in selection.tiers


def _informational(gate_id: str, names: tuple[str, ...], reason: str) -> GateResult:
    return GateResult(gate_id, Severity.INFO, False, names, reason)


def _deferred(candidate: _Candidate) -> tuple[str, str] | None:
    item = candidate.selection
    for action, flag, gate_id, reason in _DEFERRED:
        if item.update.action is action or flag in (item.flags | candidate.physical.flags):
            return gate_id, reason
    return None


def _unverified(candidate: _Candidate) -> str | None:
    try:
        package_version_pair(candidate.key, candidate.version)
    except ValueError:
        return "The package identity or version is invalid."
    origins = candidate.selection.update.origins
    if not origins or any(not origin.trusted for origin in origins):
        return "No exclusively trusted origin was established for the candidate version."
    return None


def _exclude(
    candidate: _Candidate, selection: PlanSelection, host: HostSummary, profile: Profile
) -> tuple[str, GateResult | None] | None:
    item = candidate.selection
    if item.update.plane is not Plane.APT:
        return "This plan covers APT packages.", None
    if deferred := _deferred(candidate):
        gate_id, reason = deferred
        return reason, _informational(gate_id, (candidate.key,), reason)
    if item.update.action is not Action.UPGRADE or not item.update.installed_version:
        return "Only installed package upgrades are accepted as plan roots.", None
    if inspect_only(item.update, profile):
        reason = inspect_only_reason(profile)
        return reason, _informational("G-INSPECT-ONLY", (candidate.key,), reason)

    protected = candidate.tier in {Tier.T0_PLATFORM, Tier.T1_VENDOR}
    deferred_to_dashboard = protected and selection.defer_dashboard
    if not _tier_allowed(candidate.tier, selection):
        if deferred_to_dashboard and host.dashboard_present:
            reason = "Deferred to NVIDIA DGX Dashboard."
            return reason, _informational("G-PLATFORM-DEFER", (candidate.key,), reason)
        return f"The {candidate.tier.value} tier was not selected.", None
    if deferred_to_dashboard and profile.dashboard and host.dashboard_present is None:
        reason = "Dashboard availability could not be verified for a platform or vendor update."
        return reason, blocking_gate("G-PLATFORM-DEFER", (candidate.key,), reason)
    if unverified := _unverified(candidate):
        return unverified, GateResult(
            "G-ORIGIN", Severity.WARNING, False, (candidate.key,), unverified
        )
    return None


def _third_party_batch(candidate: _Candidate) -> str:
    origins = sorted(
        candidate.selection.update.origins, key=lambda item: (-item.priority, item.site or "")
    )
    site = next((origin.site.casefold() for origin in origins if origin.site), "local")
    if not _SAFE_SITE.fullmatch(site):
        site = "site-" + hashlib.sha256(site.encode()).hexdigest()[:16]
    return f"B3-thirdparty-{site}"


def _batch_id(candidate: _Candidate) -> str:
    if (
        candidate.tier not in {Tier.T0_PLATFORM, Tier.T1_VENDOR}
        and Impact.PKG_MGMT_SELF in candidate.impacts
    ):
        return "B0-pkgmgmt"
    if candidate.tier is Tier.T4_THIRD_PARTY:
        return _third_party_batch(candidate)
    return _FIXED_BATCH_IDS[candidate.tier]


def _approved_requests(
    keys: Collection[str], requested: frozenset[str] | None
) -> tuple[frozenset[str], tuple[GateResult, ...]]:
    if requested is None:
        return frozenset(keys), ()

    chosen: set[str] = set()
    gates: list[GateResult] = []
    for name in sorted(requested):
        matches = [name] if name in keys else [key for key in keys if key.partition(":")[0] == name]
        if len(matches) == 1:
            chosen.add(matches[0])
        else:
            reason = (
                "Use an architecture-qualified package name to select one pending update."
                if matches
                else "No pending update matched the selected package."
            )
            gates.append(blocking_gate("G-SELECTION", (name,), reason))
    return frozenset(chosen), tuple(gates)


@dataclass(frozen=True, slots=True)
class _Resolver:
    selection: PlanSelection
    host: HostSummary
    profile: Profile
    known: dict[str, _Candidate]
    classify_dependency: Callable[[SimEntry], Classification | None]
    simulate: Callable[[list[tuple[str, str]], bool], SimulationResult]
    baseline: Callable[[Classification], Classification]
    installed: Callable[[str], str | None]
    allows_new_dependency: Callable[[tuple[Classification, ...], Classification], bool] | None
    dkms_modules: tuple[DkmsModule, ...] = ()

    def dependency(self, entry: SimEntry) -> _Candidate | None:
        key = resolve_simulation_key(entry, self.known.keys())
        known = self.known.get(key)
        if known is not None and known.version == entry.new_version:
            return known
        resolved = self.classify_dependency(entry)
        if (
            resolved is None
            or resolved.update.candidate_version != entry.new_version
            or resolved.update.plane is not Plane.APT
        ):
            return None
        candidate = _candidate(resolved, self.baseline)
        return (
            candidate if resolve_simulation_key(entry, (candidate.key,)) == candidate.key else None
        )


def _dependency_block(
    batch_id: str,
    roots: tuple[_Candidate, ...],
    entry: SimEntry,
    dependency: _Candidate,
    resolver: _Resolver,
) -> str | None:
    selection = resolver.selection
    if deferred := _deferred(dependency):
        return deferred[1]
    if reason := _unverified(dependency):
        return reason
    if not _tier_allowed(dependency.tier, selection):
        return f"The dependency belongs to the unselected {dependency.tier.value} tier."

    if entry.action == "NEW_INSTALL":
        allows_new = resolver.allows_new_dependency
        if (
            batch_id != "B6-platform"
            or dependency.physical.tier is not Tier.T0_PLATFORM
            or not _ABI_PACKAGE.fullmatch(dependency.key.partition(":")[0])
            or allows_new is None
            or not allows_new(tuple(root.selection for root in roots), dependency.selection)
        ):
            return "Only proven kernel ABI dependencies can introduce a new package."

    dependency_batch = _batch_id(dependency)
    if (
        batch_id.startswith("B3-")
        and dependency_batch.startswith("B3-")
        and batch_id != dependency_batch
    ):
        return "The dependency belongs to a different third-party repository batch."
    if dependency_batch[:2] <= batch_id[:2]:
        return None
    if batch_id in {"B0-pkgmgmt", "B1-security"} and dependency.tier is Tier.T3_UPDATES:
        # T3 dependencies of T2 or package-management upgrades must be explicitly selected.
        return None
    if batch_id == "B0-pkgmgmt" and dependency.tier is Tier.T2_SECURITY:
        return None
    return "The dependency belongs to a later, separately approved batch."


def _result_gate(result: SimulationResult, subjects: tuple[str, ...]) -> GateResult | None:
    removals = tuple(entry.name for entry in result.removals())
    if result.removal_required or removals:
        return blocking_gate(
            "G-REMOVE", removals or subjects, "The APT simulation requires removal."
        )
    downgrades = result.downgraded_section or tuple(entry.name for entry in result.downgrades())
    if downgrades:
        return blocking_gate("G-DOWNGRADE", downgrades, "The APT simulation requires a downgrade.")
    for names, rule, reason in (
        (result.held_changed, "G-HELD", "The APT simulation would change a held package."),
        (result.phased, "G-PHASED", "The APT simulation deferred packages due to phasing."),
        (result.kept_back, "G-KEPT-BACK", "The APT simulation kept packages back."),
    ):
        if names:
            return blocking_gate(rule, names, reason)
    if result.exit_code != 0 or result.unparsed_lines:
        return blocking_gate(
            "G-SIMULATION", subjects, "APT could not return a complete, successful simulation."
        )
    return None


def _changes(
    batch_id: str,
    roots: tuple[_Candidate, ...],
    planned: dict[str, _Candidate],
    result: SimulationResult,
    resolver: _Resolver,
) -> tuple[tuple[_Candidate, ...], GateResult | None]:
    additions: list[_Candidate] = []
    seen: set[str] = set()
    for entry in result.entries:
        key = resolve_simulation_key(entry, planned.keys())
        candidate = planned.get(key)
        if candidate is not None:
            if (
                candidate.version != entry.new_version
                or candidate.selection.update.installed_version != entry.old_version
                or (entry.action == "NEW_INSTALL")
                != (candidate.selection.update.installed_version is None)
                or key in seen
            ):
                return (), blocking_gate(
                    "G-SIMULATION",
                    (key,),
                    "APT returned a duplicate or a different planned version.",
                )
            seen.add(key)
            continue

        dependency = resolver.dependency(entry)
        failure = (
            _dependency_block(batch_id, roots, entry, dependency, resolver)
            if dependency is not None
            else "The simulated dependency's exact version or origin could not be resolved."
        )
        if failure or dependency is None:
            return (), blocking_gate("G-CROSS-TIER-DEP", (key,), failure or "Unknown dependency.")
        if dependency.key in seen:
            return (), blocking_gate(
                "G-SIMULATION", (dependency.key,), "APT returned a duplicate dependency."
            )
        seen.add(dependency.key)
        additions.append(dependency)

    missing = tuple(
        key for key in planned.keys() - seen if resolver.installed(key) != planned[key].version
    )
    if missing:
        return (), blocking_gate(
            "G-SIMULATION",
            tuple(sorted(missing)),
            "APT did not confirm the planned exact versions.",
        )
    return tuple(additions), None


def _batch(
    batch_id: str,
    candidates: Collection[_Candidate],
    *,
    ok: bool,
    notes: tuple[str, ...] = (),
    new_packages: tuple[str, ...] = (),
    target_driver_branch: int | None = None,
) -> Batch:
    ordered = sorted(candidates, key=lambda item: item.key)
    impacts = frozenset(impact for candidate in ordered for impact in candidate.impacts)
    if len(impacts) > 1:
        impacts = impacts - {Impact.NONE}
    return Batch(
        batch_id,
        _BATCH_TIERS.get(batch_id[:2]),
        tuple((item.key, item.version) for item in ordered),
        impacts,
        requires_reboot=Impact.REBOOT in impacts,
        simulated_ok=ok,
        simulation_notes=notes,
        new_packages=new_packages,
        target_driver_branch=target_driver_branch,
    )


@dataclass(frozen=True, slots=True)
class _BatchResolution:
    batch: Batch
    gates: tuple[GateResult, ...]
    rounds: int


def _solve_batch(
    batch_id: str, roots: tuple[_Candidate, ...], resolver: _Resolver, rounds: int
) -> _BatchResolution:
    planned = {item.key: item for item in roots}
    allow_new = batch_id == "B6-platform" and resolver.allows_new_dependency is not None
    for round_number in range(1, rounds + 1):
        pairs = sorted((name, candidate.version) for name, candidate in planned.items())
        try:
            result = resolver.simulate(pairs, allow_new)
        except RemovalRequired:
            removal_gate = blocking_gate(
                "G-REMOVE", tuple(planned), "The APT simulation requires removal."
            )
            batch = _batch(batch_id, planned.values(), ok=False, notes=(removal_gate.reason,))
            return _BatchResolution(batch, (removal_gate,), round_number)

        gate = _result_gate(result, tuple(planned))
        if gate is not None:
            batch = _batch(batch_id, planned.values(), ok=False, notes=(gate.reason,))
            return _BatchResolution(batch, (gate,), round_number)
        additions, gate = _changes(batch_id, roots, planned, result, resolver)
        if gate is not None:
            batch = _batch(batch_id, planned.values(), ok=False, notes=(gate.reason,))
            return _BatchResolution(batch, (gate,), round_number)
        if not additions:
            checks, target_driver_branch = evaluate_batch(
                tuple(item.physical for item in planned.values()),
                resolver.host,
                resolver.profile,
                includes_platform=batch_id == "B6-platform",
                allow_branch_change=resolver.selection.allow_branch_change,
                installed=resolver.installed,
                dkms_modules=resolver.dkms_modules,
            )
            notes = (
                ("APT simulated the exact package versions.",)
                if len(planned) == len(roots)
                else ("APT simulated the exact package versions with pinned dependencies.",)
            )
            new_packages = tuple(
                sorted(
                    resolve_simulation_key(entry, planned.keys()) for entry in result.new_installs()
                )
            )
            batch = _batch(
                batch_id,
                planned.values(),
                ok=True,
                notes=notes,
                new_packages=new_packages,
                target_driver_branch=target_driver_branch,
            )
            return _BatchResolution(batch, checks, round_number)
        planned.update((item.key, item) for item in additions)

    gate = blocking_gate(
        "G-SIMULATION",
        tuple(planned),
        "The exact APT batch did not converge within its simulation budget.",
    )
    batch = _batch(batch_id, planned.values(), ok=False, notes=(gate.reason,))
    return _BatchResolution(batch, (gate,), rounds)


def _excluded(candidate: _Candidate, reason: str) -> Classification:
    item = candidate.selection
    return replace(item, reasons=(*item.reasons, reason))


def _recover_group(
    batch_id: str, roots: tuple[_Candidate, ...], resolver: _Resolver
) -> tuple[Batch | None, tuple[GateResult, ...], tuple[Classification, ...]]:
    first = _solve_batch(batch_id, roots, resolver, _MAX_SIMULATIONS)
    if (
        first.batch.simulated_ok
        or not first.gates
        or first.gates[0].gate_id not in _RECOVERABLE_GATES
    ):
        return first.batch, first.gates, ()

    failure = first.gates[0]
    excluded = tuple(_excluded(item, failure.reason) for item in roots)
    if len(roots) == 1:
        return None, (replace(failure, blocking=False),), excluded

    # The combined solve failed. Approve only a subset that passes on its own
    # within the original budget. Platform meta packages must stay together.
    remaining = _MAX_SIMULATIONS - first.rounds
    if remaining <= 0 or batch_id == "B6-platform":
        return first.batch, first.gates, excluded
    split = (len(roots) + 1) // 2
    for portion, remainder in ((roots[:split], roots[split:]), (roots[split:], roots[:split])):
        retry = _solve_batch(batch_id, portion, resolver, 1)
        remaining -= retry.rounds
        if retry.batch.simulated_ok and not any(gate.blocking for gate in retry.gates):
            rejected = tuple(item.key for item in remainder)
            explained = replace(failure, subjects=rejected, blocking=False)
            return (
                retry.batch,
                (explained, *retry.gates),
                tuple(_excluded(item, failure.reason) for item in remainder),
            )
        if not remaining:
            break
    return first.batch, first.gates, excluded


def build_plan(
    report: ScanReport,
    selection: PlanSelection,
    *,
    fingerprint: str,
    profile: Profile,
    classify_dependency: Callable[[SimEntry], Classification | None],
    simulate: Callable[[list[tuple[str, str]], bool], SimulationResult],
    baseline: Callable[[Classification], Classification],
    installed: Callable[[str], str | None],
    allows_new_dependency: Callable[[tuple[Classification, ...], Classification], bool]
    | None = None,
    dkms_modules: tuple[DkmsModule, ...] = (),
) -> Plan:
    """Resolve a reproducible plan from observed candidates, their safety tier and APT."""
    known: dict[str, _Candidate] = {}
    duplicate_keys: set[str] = set()
    for item in report.updates:
        candidate = _candidate(item, baseline)
        if candidate.key in known:
            duplicate_keys.add(candidate.key)
        known[candidate.key] = candidate
    requested, request_gates = _approved_requests(known.keys(), selection.packages)
    gates = list(request_gates)
    if duplicate_keys:
        gates.append(
            blocking_gate(
                "G-SELECTION",
                tuple(sorted(duplicate_keys)),
                "The scan contains multiple candidate records for the same package identity.",
            )
        )
    excluded: list[Classification] = []
    groups: dict[str, list[_Candidate]] = {}
    for name, candidate in sorted(known.items()):
        if name not in requested:
            excluded.append(_excluded(candidate, "The package was not selected."))
            continue
        disposition = _exclude(candidate, selection, report.host, profile)
        if disposition is not None:
            reason, gate = disposition
            excluded.append(_excluded(candidate, reason))
            if gate is not None:
                gates.append(gate)
            continue
        groups.setdefault(_batch_id(candidate), []).append(candidate)

    resolver = _Resolver(
        selection,
        report.host,
        profile,
        known,
        classify_dependency,
        simulate,
        baseline,
        installed,
        allows_new_dependency,
        dkms_modules,
    )
    batches: list[Batch] = []
    for batch_id, roots in sorted(groups.items()):
        batch, outcomes, rejected = _recover_group(batch_id, tuple(roots), resolver)
        excluded.extend(rejected)
        gates.extend(outcomes)
        if batch is None:
            continue
        if batch_id == "B0-pkgmgmt":
            gates.append(
                _informational(
                    "G-SELF",
                    tuple(name for name, _ in batch.packages),
                    "Package management upgrades run first.",
                )
            )
        batches.append(batch)

    record = [
        fingerprint,
        report.generated_at,
        report.host.profile_id,
        [batch.to_dict() for batch in batches],
    ]
    plan_id = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()[:20]
    included = {name for batch in batches if batch.simulated_ok for name, _ in batch.packages}
    return Plan(
        plan_id,
        report.generated_at,
        report.host,
        fingerprint,
        tuple(batches),
        tuple(item for item in excluded if package_key(item.update) not in included),
        tuple(gates),
        blocked=any(gate.blocking for gate in gates),
    )
