"""Build and approve plans consistently across CLI and interactive frontends."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from uptriage.apply.executor import ApplyResult, execute_plan
from uptriage.apply.preflight import check_host
from uptriage.apply.state import (
    STATE_DIRECTORY,
    apt_lists_fingerprint,
    package_state_fingerprint,
    read_record,
    record_path,
    trusted_directory,
    write_record,
)
from uptriage.backends.apt_meta import PythonAptMetaSource
from uptriage.backends.apt_sim import SimEntry, simulate_install_list
from uptriage.backends.dkms import read_dkms_modules
from uptriage.backends.gpu import compute_apps_running
from uptriage.backends.system import FsRoot, collect
from uptriage.commands import ScanSnapshot, gather_snapshot
from uptriage.errors import GateBlocked, LockBusy, PermissionRequired, PostBootBlocked
from uptriage.model import Action, Batch, Classification, Impact, PackageUpdate, Plan, Tier
from uptriage.policy import impact as impact_policy
from uptriage.policy.batches import PlanSelection, build_plan, package_key, simulation_key
from uptriage.policy.classify import classify
from uptriage.profiles import Profile, load_builtin_profiles
from uptriage.report.values import unavailable
from uptriage.util.lock import ProcessLock
from uptriage.verify.kernel import check_boot, host_uses_dkms

_TIERS = {
    "security": Tier.T2_SECURITY,
    "updates": Tier.T3_UPDATES,
    "third-party": Tier.T4_THIRD_PARTY,
    "ppa": Tier.T5_PPA,
}
_GPU_IMPACTS = frozenset({Impact.GPU_USERSPACE_MISMATCH, Impact.CONTAINER_RESTART, Impact.REBOOT})


def _classify(snapshot: ScanSnapshot, update: PackageUpdate, profile: Profile) -> Classification:
    host = snapshot.report.host
    tier, rule, reasons, flags = classify(
        update,
        profile,
        cluster=snapshot.context.config.cluster,
        codename=host.codename,
        os_version=host.os_version or "",
        current_branch=host.driver_branch,
    )
    impacts, _ = impact_policy.evaluate(update, profile, headless=host.headless)
    return Classification(update, tier, rule, impacts, reasons, flags)


def make_plan(snapshot: ScanSnapshot, selection: PlanSelection) -> Plan:
    fs = FsRoot(snapshot.context.root)
    protected_profile = load_builtin_profiles()["gb10-dgxos"]
    fingerprint = apt_lists_fingerprint(fs)

    def baseline(item: Classification) -> Classification:
        actual = _classify(snapshot, item.update, snapshot.profile)
        protected = (
            actual
            if snapshot.profile.id == protected_profile.id
            else _classify(snapshot, item.update, protected_profile)
        )
        if protected.tier in (Tier.T0_PLATFORM, Tier.T1_VENDOR) and actual.tier not in (
            Tier.T0_PLATFORM,
            protected.tier,
        ):
            actual = protected
        return Classification(
            item.update,
            actual.tier,
            actual.rule_id,
            item.impacts | actual.impacts,
            actual.reasons,
            actual.flags | item.flags,
        )

    def dependency(entry: SimEntry) -> Classification | None:
        if entry.new_version is None:
            return None
        update = snapshot.meta.update_for(
            simulation_key(entry), entry.new_version, Action(entry.action)
        )
        return baseline(_classify(snapshot, update, snapshot.profile)) if update else None

    def new_dependency(roots: tuple[Classification, ...], item: Classification) -> bool:
        return any(snapshot.meta.depends_on(root.update, item.update) for root in roots)

    plan = build_plan(
        snapshot.report,
        selection,
        fingerprint=fingerprint,
        profile=snapshot.profile,
        classify_dependency=dependency,
        simulate=lambda packages, allow_new: simulate_install_list(
            snapshot.runner, packages, allow_new=allow_new
        ),
        baseline=baseline,
        installed=snapshot.meta.installed,
        allows_new_dependency=new_dependency,
        dkms_modules=read_dkms_modules(fs),
    )
    if apt_lists_fingerprint(fs) != fingerprint:
        raise GateBlocked("G-STALE: APT inputs changed while planning")
    return plan


def selection_from_args(args: argparse.Namespace, snapshot: ScanSnapshot) -> PlanSelection:
    if args.allow_branch_change and not args.include_platform:
        raise GateBlocked("--allow-branch-change requires --include-platform")
    names = args.tiers.split(",") if args.tiers else snapshot.context.config.apply_tiers
    try:
        tiers = frozenset(_TIERS[name.strip()] for name in names)
    except KeyError as exc:
        choices = ", ".join(_TIERS)
        raise GateBlocked(f"unknown update tier; available tiers: {choices}") from exc
    return PlanSelection(
        tiers=tiers,
        packages=frozenset(args.package) if args.package else None,
        include_vendor=args.include_vendor,
        include_platform=args.include_platform,
        allow_branch_change=args.allow_branch_change,
        defer_dashboard=snapshot.context.config.vendor_dashboard == "defer-platform",
    )


def _selection_record(selection: PlanSelection) -> dict[str, Any]:
    return {
        "tiers": sorted(tier.value for tier in selection.tiers),
        "packages": sorted(selection.packages) if selection.packages is not None else None,
        "include_vendor": selection.include_vendor,
        "include_platform": selection.include_platform,
        "allow_branch_change": selection.allow_branch_change,
        "defer_dashboard": selection.defer_dashboard,
    }


def _stored_selection(data: Any) -> PlanSelection:
    try:
        if not isinstance(data, dict) or not isinstance(data["tiers"], list):
            raise ValueError
        packages = data["packages"]
        if packages is not None and (
            not isinstance(packages, list) or not all(isinstance(item, str) for item in packages)
        ):
            raise ValueError
        bools = tuple(
            data[key]
            for key in (
                "include_vendor",
                "include_platform",
                "allow_branch_change",
                "defer_dashboard",
            )
        )
        if not all(type(value) is bool for value in bools):
            raise ValueError
        return PlanSelection(
            tiers=frozenset(Tier(name) for name in data["tiers"]),
            packages=frozenset(packages) if packages is not None else None,
            include_vendor=bools[0],
            include_platform=bools[1],
            allow_branch_change=bools[2],
            defer_dashboard=bools[3],
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise GateBlocked("invalid package selection in the saved plan") from exc


def _store(plan: Plan, selection: PlanSelection, fs: FsRoot) -> Path:
    state = trusted_directory(fs.path(STATE_DIRECTORY))
    directory = trusted_directory(state / "plans")
    path = record_path(directory, plan.plan_id)
    write_record(path, {**plan.to_dict(), "selection": _selection_record(selection)})
    return path


def _restore(fs: FsRoot, plan_id: str) -> tuple[PlanSelection, dict[str, Any]]:
    state = trusted_directory(fs.path(STATE_DIRECTORY))
    directory = trusted_directory(state / "plans")
    data = read_record(record_path(directory, plan_id))
    if data.get("plan_id") != plan_id:
        raise GateBlocked("G-STALE: the saved plan ID does not match its record")
    try:
        created = datetime.fromisoformat(data["created_at"])
        age = datetime.now(UTC) - created
    except (KeyError, TypeError, ValueError) as exc:
        raise GateBlocked("G-STALE: invalid saved plan timestamp") from exc
    if not timedelta(0) <= age < timedelta(hours=24):
        raise GateBlocked("G-STALE: the plan has expired; build a new one")
    if data.get("apt_lists_fingerprint") != apt_lists_fingerprint(fs):
        raise GateBlocked("G-STALE: APT inputs changed; build a new plan")
    return _stored_selection(data.get("selection")), data


def render_plan(plan: Plan) -> str:
    lines = [f"Plan {plan.plan_id} for {plan.host.profile_id}"]
    for batch in plan.batches:
        lines.append(f"  {batch.batch_id} ({len(batch.packages)} packages)")
        lines.extend(f"    {name}={version}" for name, version in batch.packages)
    for gate in plan.gates:
        subjects = ", ".join(gate.subjects)
        lines.append(f"  {gate.severity.value} {gate.gate_id}: {gate.reason} [{subjects}]")
    if not plan.batches:
        lines.append("  No eligible updates.")
    return "\n".join(lines)


def cmd_plan(args: argparse.Namespace) -> int:
    if args.save and os.geteuid() != 0:
        raise PermissionRequired("saving a plan requires root")
    snapshot = gather_snapshot(args, trusted_builtin=args.save)
    selection = selection_from_args(args, snapshot)
    plan = make_plan(snapshot, selection)
    if args.save:
        _store(plan, selection, FsRoot(snapshot.context.root))
    print(json.dumps(plan.to_dict(), indent=2) if args.format == "json" else render_plan(plan))
    return 20 if plan.blocked else 0


def _platform_safety(snapshot: ScanSnapshot, plan: Plan, fs: FsRoot) -> None:
    if not any(batch.tier is Tier.T0_PLATFORM for batch in plan.batches):
        return
    if snapshot.profile.gpu.require_module and plan.host.driver_branch is None:
        raise GateBlocked("G-KMOD: cannot verify the active NVIDIA driver branch")
    if plan.host.dashboard_present is None:
        raise GateBlocked("G-PLATFORM-DEFER: Dashboard presence could not be verified")
    check = check_boot(
        fs,
        snapshot.system.kernels,
        branch=plan.host.driver_branch,
        require_nvidia=snapshot.profile.gpu.require_module,
        dkms_host=host_uses_dkms(snapshot.system.kernels),
    )
    if check.estimated or not check.ok:
        raise GateBlocked("G-KMOD: cannot verify a working boot kernel before the platform change")


def _check_gpu_safety(fs: FsRoot, batches: tuple[Batch, ...]) -> None:
    sensitive = any(batch.impacts & _GPU_IMPACTS for batch in batches)
    if sensitive and compute_apps_running(fs) is not False:
        raise LockBusy("G-GPUBUSY: GPU activity is present or could not be excluded")


def _check_approved_plan(plan: Plan, saved: dict[str, Any] | None, preview: Plan | None) -> None:
    if saved is not None:
        saved_host = saved.get("host")
        if (
            saved.get("batches") != [batch.to_dict() for batch in plan.batches]
            or not isinstance(saved_host, dict)
            or saved_host.get("profile_id") != plan.host.profile_id
        ):
            raise GateBlocked("G-STALE: the approved batches changed; build a new plan")
    if preview is not None and (
        preview.batches != plan.batches
        or preview.apt_lists_fingerprint != plan.apt_lists_fingerprint
    ):
        raise GateBlocked("G-STALE: the preview changed; open a new preview")


def perform_apply(
    args: argparse.Namespace,
    approve: Callable[[Plan], bool],
    *,
    selected: PlanSelection | None = None,
    preview: Plan | None = None,
    on_progress: Callable[[str], None] | None = None,
) -> ApplyResult | None:
    if os.geteuid() != 0:
        raise PermissionRequired("applying a package plan requires root")
    fs = FsRoot(Path("/"))
    state = trusted_directory(fs.path(STATE_DIRECTORY))
    with ProcessLock(state / "apply.lock"):
        fingerprint = apt_lists_fingerprint(fs)
        approved_state = package_state_fingerprint(fs)
        snapshot = gather_snapshot(args, trusted_builtin=True)
        if (
            apt_lists_fingerprint(fs) != fingerprint
            or package_state_fingerprint(fs) != approved_state
        ):
            raise GateBlocked(
                "G-STALE: APT inputs or installed package state changed during discovery"
            )
        runner = snapshot.runner
        saved = None
        if args.plan:
            selection, saved = _restore(fs, args.plan)
        else:
            selection = selected or selection_from_args(args, snapshot)
        plan = make_plan(snapshot, selection)
        _check_approved_plan(plan, saved, preview)
        if plan.blocked:
            reasons = "; ".join(gate.reason for gate in plan.gates if gate.blocking)
            raise GateBlocked(reasons or "plan has blocking safety checks")
        if not plan.batches:
            return None
        _platform_safety(snapshot, plan, fs)
        approved_packages = {name for batch in plan.batches for name, _ in batch.packages}
        size = sum(
            item.update.download_size or 0
            for item in snapshot.report.updates
            if package_key(item.update) in approved_packages
        )
        check_host(
            fs, runner, min_free_mb=snapshot.context.config.gates_min_free_mb, download_size=size
        )
        _check_gpu_safety(fs, plan.batches)
        if not approve(plan):
            return ApplyResult("", 22, (), "User cancelled before any APT changes")
        if package_state_fingerprint(fs) != approved_state:
            raise GateBlocked("G-STALE: installed package state changed while waiting for approval")

        meta = snapshot.meta

        def refresh() -> None:
            nonlocal meta, approved_state
            meta = PythonAptMetaSource(fs, runner)
            approved_state = package_state_fingerprint(fs)

        def before_install(batch: Batch) -> None:
            if package_state_fingerprint(fs) != approved_state:
                raise GateBlocked("G-STALE: installed package state changed before installation")
            _check_gpu_safety(fs, (batch,))

        def verify_platform() -> None:
            system = collect(fs, runner)
            batch = next(batch for batch in plan.batches if batch.tier is Tier.T0_PLATFORM)
            target_branch = batch.target_driver_branch or plan.host.driver_branch
            result = check_boot(
                fs,
                system.kernels,
                branch=target_branch,
                require_nvidia=snapshot.profile.gpu.require_module,
                dkms_host=host_uses_dkms(system.kernels),
            )
            if not result.ok or result.estimated:
                reason = (
                    "default boot entry could not be verified"
                    if result.estimated
                    else result.reason
                )
                raise PostBootBlocked(f"P-KMOD: DO NOT REBOOT: {reason}")

        transactions = trusted_directory(state / "transactions")
        return execute_plan(
            plan,
            fs,
            runner,
            transactions,
            installed=lambda name: meta.installed(name),
            refresh_metadata=refresh,
            verify_platform=verify_platform,
            before_install=before_install,
            download_only=args.download_only,
            archive=snapshot.context.config.raw.get("rollback", {}).get("archive", True) is True,
            on_progress=on_progress,
        )


def cmd_apply(args: argparse.Namespace) -> int:
    if args.plan and (
        args.tiers
        or args.package
        or args.include_vendor
        or args.include_platform
        or args.allow_branch_change
    ):
        raise GateBlocked("use either a saved plan or package selection arguments")

    def approve(plan: Plan) -> bool:
        platform = any(batch.tier is Tier.T0_PLATFORM for batch in plan.batches)
        interactive = sys.stdin.isatty() and sys.stderr.isatty()
        if args.yes and not platform and (args.tiers or args.plan):
            return True
        if not interactive:
            raise GateBlocked(
                "a terminal is required, or pass --yes with explicit non-platform tiers"
            )
        print(render_plan(plan), file=sys.stderr)
        if platform:
            if input("Type APPLY PLATFORM to confirm: ").strip() != "APPLY PLATFORM":
                return False
            if any(gate.gate_id == "G-BRANCH" for gate in plan.gates):
                return (
                    input("Type CHANGE DRIVER BRANCH to confirm: ").strip()
                    == "CHANGE DRIVER BRANCH"
                )
            return True
        return input("Proceed with this plan? [y/N] ").strip().lower() in {"y", "yes"}

    result = perform_apply(args, approve)
    if result is None:
        result = ApplyResult("", 0, (), "No eligible updates")
    if args.format == "json":
        print(json.dumps(result.to_dict(), indent=2))
    else:
        print(result.detail)
        if result.transaction:
            print(f"Transaction: {result.transaction}")
        if result.reboot_required:
            print("Reboot required.")
    return result.exit_code


_ROLLBACK_REASONS = {
    "not_cached": "not in the APT cache when the transaction started",
    "copy_failed": "copying from the APT cache failed",
}


def _render_rollback(archive: dict[str, Any]) -> str:
    """List the archived .deb files that a best-effort rollback could use (ADR-021)."""
    if not archive:
        return "  Rollback archive: no packages were recorded"
    lines = ["  Rollback archive:"]
    for package, entry in sorted(archive.items()):
        details = entry if isinstance(entry, dict) else {}
        version = details.get("version") or unavailable("version not recorded")
        status = str(details.get("status", ""))
        file = details.get("file") or unavailable(_ROLLBACK_REASONS.get(status, "not archived"))
        lines.append(f"    {package} {version}  {file}")
    return "\n".join(lines)


def _history_records(args: argparse.Namespace) -> list[dict[str, Any]]:
    state = Path(STATE_DIRECTORY)
    try:
        base = trusted_directory(state, create=False)
        directory = trusted_directory(base / "transactions", create=False)
    except FileNotFoundError:
        if args.show:
            raise GateBlocked("no matching transaction") from None
        return []
    if args.show:
        target = trusted_directory(record_path(directory, args.show, ""), create=False)
        record = read_record(target / "result.json")
        if (target / "rollback.json").exists():
            record["rollback"] = read_record(target / "rollback.json")
        return [record]
    candidates = sorted(
        directory.iterdir(), key=lambda path: path.lstat().st_mtime_ns, reverse=True
    )
    return [
        read_record(trusted_directory(path, create=False) / "result.json")
        for path in candidates[: args.last]
    ]


def cmd_history(args: argparse.Namespace) -> int:
    if os.geteuid() != 0:
        raise PermissionRequired("local transaction records require root")
    if args.last < 0:
        raise GateBlocked("--last requires a nonnegative limit")
    records = _history_records(args)
    if args.format == "json":
        print(json.dumps(records, indent=2))
    else:
        for record in records:
            print(f"{record['transaction']}  {record['started_at']}  {record['detail']}")
            if "rollback" in record:
                print(_render_rollback(record["rollback"]))
        if not records:
            print("No recorded package transactions.")
    return 0
