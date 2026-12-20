"""Command implementations: scan, explain, profile (v0.1 read-only)."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from uptriage import __version__, signals
from uptriage.backends import gpu as gpu_backend
from uptriage.backends import system as system_backend
from uptriage.backends.apt_meta import PythonAptMetaSource
from uptriage.backends.apt_sim import SimulationResult, simulate_dist_upgrade
from uptriage.backends.dashboard import dashboard_update
from uptriage.backends.dkms import read_dkms_modules
from uptriage.backends.locks import lock_holders
from uptriage.backends.system import FsRoot
from uptriage.backends.vendor_ota import detect_track
from uptriage.context import RunContext
from uptriage.errors import ConfigError, EnvironmentUnsupported, GateBlocked, PermissionRequired
from uptriage.model import (
    TIER_SHORT,
    Classification,
    Finding,
    HostSummary,
    PackageUpdate,
    RefreshOutcome,
    ScanReport,
    Severity,
    Tier,
    TrackState,
)
from uptriage.policy import impact as impact_policy
from uptriage.policy.classify import classify
from uptriage.policy.gates import evaluate_batch
from uptriage.profiles import DetectionResult, Profile, detect_profile, load_profiles
from uptriage.report.values import unavailable
from uptriage.util import log as log_util
from uptriage.util.proc import RealRunner, Runner

log = log_util.get("commands")


def _is_root() -> bool:
    return os.geteuid() == 0


def _check_environment() -> None:
    if sys.platform != "linux":
        raise EnvironmentUnsupported("Linux with APT and dpkg is required")
    for path in ("/usr/bin/apt-get", "/usr/bin/dpkg", "/usr/bin/dpkg-query"):
        if not os.access(path, os.X_OK):
            raise EnvironmentUnsupported(f"required executable is unavailable: {path}")
    try:
        import apt  # noqa: F401
        import apt_pkg  # noqa: F401
    except ImportError as exc:
        raise EnvironmentUnsupported(
            "use the system Python with the python3-apt system package"
        ) from exc


def _service_unit_checker(fs: FsRoot) -> Callable[[PackageUpdate], bool]:
    cache: dict[tuple[str, str | None], bool] = {}

    def check(update: PackageUpdate) -> bool:
        name = update.name.split(":", 1)[0]
        key = (name, update.arch)
        if key not in cache:
            stems = [name, f"{name}:{update.arch}"] if update.arch else [name]
            cache[key] = any(
                line.endswith(".service")
                for stem in stems
                for line in (fs.read_text(f"/var/lib/dpkg/info/{stem}.list") or "").splitlines()
            )
        return cache[key]

    return check


@dataclass(frozen=True, slots=True)
class ScanSnapshot:
    report: ScanReport
    context: RunContext
    system: system_backend.SystemInfo
    profile: Profile
    meta: PythonAptMetaSource
    runner: Runner


def _detect(
    args: argparse.Namespace,
    ctx: RunContext,
    sysinfo: system_backend.SystemInfo,
    gpu: gpu_backend.GpuInfo,
    *,
    trusted_builtin: bool = False,
) -> DetectionResult:
    local_profiles = FsRoot(ctx.root).path("/etc/uptriage/profiles.d")
    forced_id = args.profile or ctx.config.profile
    if trusted_builtin and forced_id not in (None, "auto"):
        raise GateBlocked("apply requires automatic detection with built-in profiles")
    detection = detect_profile(
        load_profiles(extra_dir=None if trusted_builtin else local_profiles),
        sysinfo,
        gpu.name,
        forced_id=forced_id,
    )
    if detection.forced and not detection.compatible:
        print(
            f"uptriage: warning: profile {detection.profile.id!r} does not match this host",
            file=sys.stderr,
        )
    return detection


def _flagged(names: set[str], update: PackageUpdate) -> bool:
    name = update.name.split(":", 1)[0]
    return name in names or (bool(update.arch) and f"{name}:{update.arch}" in names)


def _simulation_summary(simulation: SimulationResult) -> tuple[str, tuple[str, ...]]:
    if simulation.exit_code or simulation.unparsed_lines:
        return (
            "simulation_unavailable",
            ("APT simulation was incomplete; holding and phasing may be partial.",),
        )
    counts = (
        (simulation.removals(), "removal(s)"),
        (simulation.new_installs(), "new package(s)"),
        (simulation.downgrades(), "downgrade(s)"),
    )
    return "ok", tuple(
        f"Full APT simulation includes {len(entries)} {description}."
        for entries, description in counts
        if entries
    )


def gather_snapshot(args: argparse.Namespace, *, trusted_builtin: bool = False) -> ScanSnapshot:
    """Discover a read-only snapshot for both scan and planning."""
    _check_environment()
    ctx = RunContext.create(Path(args.config) if args.config else None)
    fs = FsRoot(ctx.root)
    runner = RealRunner()

    sysinfo = system_backend.collect(fs, runner)
    gpu = gpu_backend.query_gpu(fs)
    detection = _detect(args, ctx, sysinfo, gpu, trusted_builtin=trusted_builtin)
    profile = detection.profile

    running_module = next((kernel for kernel in sysinfo.kernels if kernel.running), None)
    version = sysinfo.loaded_module_version or gpu.driver_version
    major = version.partition(".")[0] if version else ""
    driver_branch = int(major) if major.isdecimal() else None
    if driver_branch is None and running_module:
        driver_branch = running_module.nvidia_module_branch
    with ThreadPoolExecutor(max_workers=1) as workers:
        simulated = workers.submit(simulate_dist_upgrade, runner, timeout=5)
        meta = PythonAptMetaSource(fs, runner)
        updates = meta.upgradable()
        held = meta.holds()
        simulation = simulated.result()
    track: tuple[TrackState, str | None] = (TrackState.NOT_APPLICABLE, None)
    if profile.vendor_ota:
        metadata_path = fs.path(ctx.config.vendor_ota_metadata_dir)
        track = detect_track(
            metadata_path,
            version,
            meta.installed,
            threshold_pct=profile.vendor_ota.get("torn_threshold_pct", 70),
        )
    dashboard = system_backend.query_dashboard(
        fs,
        runner,
        unit=profile.dashboard.get("admin_unit"),
        executable=profile.dashboard.get("admin_exe"),
    )
    host = _host_summary(sysinfo, gpu, detection, driver_branch, track, dashboard, meta)
    apt_status, simulation_notes = _simulation_summary(simulation)
    phased = set(simulation.phased)
    kept = set(simulation.kept_back)

    service_check = _service_unit_checker(fs)
    classifications: list[Classification] = []
    for update in updates:
        tier, rule_id, reasons, flags = classify(
            update,
            profile,
            overrides=ctx.config.overrides,
            cluster=ctx.config.cluster,
            codename=sysinfo.os_release.codename,
            os_version=sysinfo.os_release.version_id,
            current_branch=driver_branch,
        )
        impacts, _impact_rules = impact_policy.evaluate(
            update, profile, headless=sysinfo.headless, has_service_unit=service_check(update)
        )
        disposition = {
            label
            for label, names in (("held", held), ("phased", phased), ("kept_back", kept))
            if _flagged(names, update)
        }
        classifications.append(
            Classification(
                update=update,
                tier=tier,
                rule_id=rule_id,
                impacts=impacts,
                reasons=reasons,
                flags=flags | disposition,
            )
        )

    # Scan-time gate evaluation: the whole pending set as one virtual batch under
    # the default policy (no branch-change authorization). Apply-time gates that
    # need exact resolution (G-REMOVE, G-SIMULATION) only exist in plan/apply.
    gates, _scan_target_branch = evaluate_batch(
        tuple(classifications),
        host,
        profile,
        includes_platform=any(item.tier is Tier.T0_PLATFORM for item in classifications),
        allow_branch_change=False,
        installed=meta.installed,
        dkms_modules=read_dkms_modules(fs),
    )
    report = ScanReport(
        tool_version=__version__,
        generated_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        host=host,
        updates=tuple(classifications),
        gates=gates,
        planes=(
            ("apt", apt_status),
            ("snap", "unimplemented"),
            ("flatpak", "unimplemented"),
            ("fwupd", "unimplemented"),
        ),
        reboot_required=sysinfo.reboot_required,
        simulation_notes=simulation_notes,
    )
    return ScanSnapshot(report, ctx, sysinfo, profile, meta, runner)


def _host_summary(
    sysinfo: system_backend.SystemInfo,
    gpu: gpu_backend.GpuInfo,
    detection: DetectionResult,
    driver_branch: int | None,
    track: tuple[TrackState, str | None],
    dashboard: system_backend.DashboardInfo,
    meta: PythonAptMetaSource,
) -> HostSummary:
    dgx = sysinfo.dgx_release
    driver_version = gpu.driver_version or sysinfo.loaded_module_version
    running_module = next((kernel for kernel in sysinfo.kernels if kernel.running), None)
    # The running kernel's module directory carries the full flavor including the
    # server axis (nvidia-<branch>srv[-open]); /proc only knows open/proprietary.
    flavor = (running_module.nvidia_module_flavor if running_module else None) or (
        sysinfo.loaded_module_flavor
    )
    driver_source = "unknown"
    if running_module and running_module.has_dkms_module:
        driver_source = "dkms"
    elif (
        running_module
        and running_module.nvidia_module_branch
        and not running_module.has_dkms_module
    ):
        # Real archive naming (validated against the noble restricted index):
        # linux-modules-nvidia-<branch>[-server][-open]-<kver>, built from a
        # linux-restricted-modules[signatures][-<flavor>[-<ver>]] source package.
        # Trying every flavor infix is safe: any hit is positive evidence.
        candidates = [
            f"linux-modules-nvidia-{driver_branch}{infix}-{sysinfo.running_kernel}"
            for infix in ("", "-open", "-server", "-server-open")
        ]
        sources = {
            source
            for package in candidates
            if (source := meta.installed_source(package)) is not None
        }
        restricted = re.compile(r"^linux-restricted-(modules|signatures)(-|$)")
        if any(restricted.match(source) for source in sources):
            driver_source = "ubuntu-restricted"
    return HostSummary(
        profile_id=detection.profile.id,
        device_class=detection.profile.device_class,
        vendor=sysinfo.dmi.get("sys_vendor"),
        product=sysinfo.dmi.get("product_name"),
        os=sysinfo.os_release.os_id,
        codename=sysinfo.os_release.codename,
        os_version=sysinfo.os_release.version_id,
        dgx_os_version=dgx.get("DGX_SWBUILD_VERSION"),
        running_kernel=sysinfo.running_kernel,
        driver_version=driver_version,
        driver_branch=driver_branch,
        driver_flavor=flavor,
        driver_source=driver_source,
        gpu_memory_mode=sysinfo.gpu_memory_mode,
        vendor_track=track[0],
        vendor_track_detail=track[1],
        headless=sysinfo.headless,
        dashboard_present=dashboard.present,
        dashboard_active=dashboard.active,
    )


def gather_findings(
    snapshot: ScanSnapshot,
    *,
    only: frozenset[str] | None = None,
    minimum: Severity = Severity.INFO,
) -> tuple[Finding, ...]:
    """Run the read-only doctor checks on an existing scan snapshot."""
    from uptriage.doctor import run_checks
    from uptriage.doctor.inputs import collect_input

    data = collect_input(
        FsRoot(snapshot.context.root),
        snapshot.runner,
        system=snapshot.system,
        host=snapshot.report.host,
        profile=snapshot.profile,
        config=snapshot.context.config,
        updates=snapshot.report.updates,
    )
    return run_checks(data, only=only, minimum=minimum)


def _finding_ids(value: str | None) -> frozenset[str] | None:
    if not value:
        return None
    from uptriage.doctor.catalog import SPECS

    ids = frozenset(item.strip().upper() for item in value.split(",") if item.strip())
    if unknown := sorted(ids - SPECS.keys()):
        raise ConfigError(f"unknown finding ID(s): {', '.join(unknown)}")
    return ids


def cmd_doctor(args: argparse.Namespace) -> int:
    only = _finding_ids(args.only)
    snapshot = gather_snapshot(args)
    findings = gather_findings(snapshot, only=only, minimum=Severity(args.severity.upper()))
    from uptriage.report import text

    if args.format == "json":
        import json

        document = {
            "schema": "uptriage.doctor/v1",
            "tool_version": snapshot.report.tool_version,
            "generated_at": snapshot.report.generated_at,
            "host": snapshot.report.host.to_dict(),
            "findings": [item.to_dict() for item in findings],
        }
        sys.stdout.write(json.dumps(document, indent=2) + "\n")
    else:
        sys.stdout.write(text.render_findings(findings, color=args.color))
    return 20 if any(item.severity is Severity.CRITICAL for item in findings) else 0


def _refresh_lists(context: RunContext) -> RefreshOutcome:
    """`scan --refresh`: update the APT lists unless the lock is held (plan 05 T4.3).

    The scan still proceeds with the existing lists when the refresh is skipped or
    fails; the outcome is recorded in the report. Under systemd the timer service
    is the caller, so `[scan] refresh_in_timer = false` skips the update there.
    """
    if os.environ.get("INVOCATION_ID") and not context.config.refresh_in_timer:
        return RefreshOutcome("skipped-config", "scan.refresh_in_timer is false")
    holders = lock_holders(FsRoot(context.root))
    if holders is None:
        return RefreshOutcome("skipped-lock", "cannot inspect package-manager locks")
    if holders:
        dashboard = dashboard_update(holders)
        holder = dashboard or holders[0]
        owner = " (DGX Dashboard update in progress)" if dashboard else ""
        return RefreshOutcome("skipped-lock", f"{holder.path} held by PID {holder.pid}{owner}")
    from uptriage.util.proc import refresh_apt_lists

    result = refresh_apt_lists()
    if result.returncode:
        lines = (result.stderr.strip() or result.stdout.strip()).splitlines()
        detail = lines[-1][:200] if lines else f"apt-get update exited {result.returncode}"
        log.warning("apt-get update failed; scanning with the existing lists: %s", detail)
        return RefreshOutcome("failed", detail)
    return RefreshOutcome("ok")


def cmd_scan(args: argparse.Namespace) -> int:
    if (args.write_state or args.notify or args.refresh) and not _is_root():
        raise PermissionRequired("state, notification and list refresh options require root")
    refresh: RefreshOutcome | None = None
    if args.refresh:
        context = RunContext.create(Path(args.config) if args.config else None)
        refresh = _refresh_lists(context)
    snapshot = gather_snapshot(args)
    report = snapshot.report
    if args.with_doctor or args.write_state or args.notify:
        report = replace(report, findings=gather_findings(snapshot))
    report = _with_signals(report, snapshot.context, record=args.write_state)
    if refresh is not None:
        report = replace(report, refresh=refresh)
    if args.write_state:
        _write_state(snapshot.context, report)
    if args.notify:
        _notify(snapshot.context, report)
    from uptriage.report import json_out, text

    if args.tier:
        report_view = replace(
            report,
            updates=tuple(item for item in report.updates if TIER_SHORT[item.tier] in args.tier),
        )
    else:
        report_view = report

    if args.format == "json":
        sys.stdout.write(json_out.render(report_view))
    else:
        sys.stdout.write(text.render(report_view, color=args.color))
    code = report.exit_code()
    if refresh is not None and refresh.status == "skipped-lock":
        code = max(code, 23)
    return code


def _with_signals(
    report: ScanReport,
    context: RunContext,
    *,
    record: bool,
    fetch: signals.Fetch | None = None,
) -> ScanReport:
    """Attach the wait signal (ADR-026). Without `[signals] online = true` no network is used."""
    config = context.config
    directory = FsRoot(context.root).path(config.report_state_dir)
    first_seen_path, cache_path = signals.state_paths(directory)
    now = datetime.now(UTC)
    stored = signals.load_first_seen(directory)
    updates = report.updates
    if record:
        stored = signals.record_first_seen(stored, updates, now.date())
        from uptriage.report.state import atomic_write, state_directory

        state_directory(directory)
        atomic_write(first_seen_path, json.dumps(stored, indent=2, sort_keys=True) + "\n")
    updates = signals.annotate_first_seen(updates, stored, now.date())
    if config.signals_online:
        settings = signals.OnlineSettings(
            True, config.signals_forum, config.signals_hosts or signals.DEFAULT_HOSTS
        )
        updates = signals.annotate_online(
            updates,
            settings,
            fetch or signals.urllib_fetch,
            cache_path=cache_path if signals.can_write(directory) else None,
            now=now,
        )
    return replace(report, updates=updates)


def _notify(context: RunContext, report: ScanReport) -> None:
    from uptriage import notify
    from uptriage.report.state import state_directory

    settings = notify.NotifySettings.from_config(context.config.raw)
    channels = notify.build_channels(settings)
    if not channels:
        log.warning("--notify was given but no notification channel is configured")
        return
    directory = state_directory(FsRoot(context.root).path(context.config.report_state_dir))
    notify.dispatch(report, channels, settings, directory)


def cmd_notify(args: argparse.Namespace) -> int:
    """`notify test`: send one message to every configured channel and report each result."""
    from uptriage import notify

    if not _is_root():
        raise PermissionRequired("notify test reads root-owned secret files; run it as root")
    context = RunContext.create(Path(args.config) if args.config else None)
    settings = notify.NotifySettings.from_config(context.config.raw)
    channels = notify.build_channels(settings)
    if not channels:
        print("uptriage: no notification channel is configured", file=sys.stderr)
        return 1
    report = ScanReport(
        __version__,
        datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        HostSummary("test", "test", "", "", ""),
    )
    event = notify.Event("test", "uptriage test notification", "This is a test message.", "t")
    failed = 0
    for channel in channels:
        try:
            channel.send(event, report, hostname=None)
            print(f"{channel.name}: sent")
        except (OSError, ValueError) as exc:
            failed += 1
            print(f"{channel.name}: failed ({exc})", file=sys.stderr)
    return 1 if failed else 0


def cmd_timer(args: argparse.Namespace) -> int:
    return run_timer(args)


def run_timer(args: argparse.Namespace, runner: Runner | None = None) -> int:
    """`timer enable|disable|status scan`; the packaged timers are never enabled by default."""
    from uptriage.util.proc import UPTRIAGE_TIMERS, change_timer

    unit = UPTRIAGE_TIMERS[args.name]
    if args.action == "status":
        runner = runner or RealRunner()
        states = {}
        for query in ("is-enabled", "is-active"):
            result = runner.run(["/usr/bin/systemctl", query, "--", unit], timeout=10)
            states[query] = result.stdout.strip() or ("unknown" if result.returncode else "")
        print(f"{unit}: {states['is-enabled']}, {states['is-active']}")
        return 0
    result = change_timer(args.action, unit, runner=runner)
    if result.returncode:
        print(f"uptriage: systemctl {args.action} failed: {result.stderr.strip()}", file=sys.stderr)
        return 1
    print(f"{unit}: {args.action}d")
    return 0


def _write_state(context: RunContext, report: ScanReport) -> None:
    from uptriage.report.state import write_state

    config = context.config
    fs = FsRoot(context.root)
    textfile = config.report_prometheus_textfile
    write_state(
        fs.path(config.report_state_dir),
        report,
        motd=config.report_motd,
        prometheus_textfile=fs.path(textfile) if textfile else None,
    )


def _stored_report(args: argparse.Namespace) -> ScanReport:
    from uptriage.report.state import read_state

    context = RunContext.create(Path(args.config) if args.config else None)
    return read_state(FsRoot(context.root).path(context.config.report_state_dir))


def cmd_report(args: argparse.Namespace) -> int:
    report = _stored_report(args)
    from uptriage.report import json_out, motd, oneline, prometheus, text

    renderers: dict[str, Callable[[ScanReport], str]] = {
        "json": json_out.render,
        "motd": motd.render,
        "prometheus": prometheus.render,
        "oneline": oneline.render,
    }
    render = renderers.get(args.format)
    sys.stdout.write(render(report) if render else text.render(report, color=args.color))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    report = _stored_report(args)
    from uptriage.report import oneline

    sys.stdout.write(oneline.render(report))
    return report.exit_code()


def cmd_explain(args: argparse.Namespace) -> int:
    snapshot = gather_snapshot(args)
    report = _with_signals(snapshot.report, snapshot.context, record=False)
    for item in report.updates:
        update = item.update
        if args.package in {update.name, f"{update.name.split(':')[0]}:{update.arch}"}:
            if args.format == "json":
                sys.stdout.write(json.dumps(item.to_dict(), indent=2) + "\n")
            else:
                _render_explain(item, report)
            return 0
    print(f"uptriage: no pending update for package {args.package!r}", file=sys.stderr)
    return 1


def _render_explain(item: Classification, report: ScanReport) -> None:
    u = item.update
    print(f"{u.name} {u.installed_version or '-'} -> {u.candidate_version}   ({u.action.value})")
    source = u.source_name or unavailable("APT did not report a source package")
    print(f"  Source package : {source}")
    for o in u.origins:
        suite = o.suite or "-"
        version_priority = (
            f", candidate priority {o.version_priority}" if o.version_priority is not None else ""
        )
        print(
            f"  Origin         : {o.label or o.origin or unavailable('no origin label')} "
            f"({o.site}, suite: {suite}, "
            f"source priority {o.priority}{version_priority})"
        )
    print(f"  Tier           : {item.tier.value}   [{item.rule_id}]")
    for reason in item.reasons:
        print(f"                   - {reason}")
    impacts = ", ".join(sorted(i.value for i in item.impacts))
    print(f"  Impacts        : {impacts}")
    if item.flags:
        print(f"  Flags          : {', '.join(sorted(item.flags))}")
    for line in signals.describe(item):
        print(f"  Wait signal    : {line}")
    if item.tier.value.startswith("T1"):
        print("  Default policy : not applied by `uptriage apply` unless --include-vendor")
    elif item.tier.value.startswith("T0"):
        print("  Default policy : never applied automatically (platform)")


def cmd_profile(args: argparse.Namespace) -> int:
    _check_environment()
    ctx = RunContext.create(Path(args.config) if args.config else None)
    fs = FsRoot(ctx.root)
    runner = RealRunner()
    sysinfo = system_backend.collect(fs, runner)
    gpu = gpu_backend.query_gpu(fs)
    detection = _detect(args, ctx, sysinfo, gpu)
    print(f"profile: {detection.profile.id} — {detection.profile.name}")
    print(
        f"score  : {detection.score} (min {detection.profile.min_score})"
        + (" [forced]" if detection.forced else "")
    )
    for result in detection.signal_results:
        mark = "ok " if result.matched else "no "
        req = " required" if result.signal.required else ""
        print(f"  [{mark}] {result.signal.kind}{req}: {result.detail} (+{result.signal.score})")
    return 0


def cmd_preboot(args: argparse.Namespace) -> int:
    from uptriage.verify.kernel import check_boot, host_uses_dkms

    ctx = RunContext.create(Path(args.config) if args.config else None)
    fs = FsRoot(ctx.root)
    system = system_backend.collect(fs, RealRunner())
    gpu = gpu_backend.query_gpu(fs)
    detection = _detect(args, ctx, system, gpu)
    version = system.loaded_module_version or gpu.driver_version or ""
    major = version.partition(".")[0]
    branch = int(major) if major.isdecimal() else None
    check = check_boot(
        fs,
        system.kernels,
        branch=branch,
        require_nvidia=detection.profile.gpu.require_module or bool(gpu.name),
        selected=args.kernel,
        dkms_host=host_uses_dkms(system.kernels),
    )
    if args.format == "json":
        import json
        from dataclasses import asdict

        print(json.dumps(asdict(check), indent=2))
    else:
        estimate = " (estimated)" if check.estimated else ""
        kernel = check.kernel or unavailable("no installed kernel image found")
        print(f"Boot kernel: {kernel}{estimate}")
        print(check.reason if check.ok else f"DO NOT REBOOT: {check.reason}")
    return 0 if check.ok else 20
