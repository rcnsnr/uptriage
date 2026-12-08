"""Execute approved APT batches and keep an auditable local transaction record."""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from uptriage.apply.preflight import check_package_locks, dpkg_is_clean
from uptriage.apply.state import apt_lists_fingerprint, trusted_directory, write_record, write_text
from uptriage.backends.apt_sim import simulate_install_list
from uptriage.backends.system import FsRoot
from uptriage.errors import GateBlocked, PostBootBlocked, RemovalRequired, UptriageError
from uptriage.model import Batch, Plan, Tier
from uptriage.policy.batches import resolve_simulation_key
from uptriage.util.proc import (
    DPKG_SELECTIONS,
    DPKG_VERSIONS,
    NEEDRESTART_BATCH,
    ProcResult,
    Runner,
    apply_apt,
)

_CONFFILE_SUFFIXES = (".dpkg-dist", ".dpkg-new", ".ucf-dist")


@dataclass(frozen=True, slots=True)
class ApplyResult:
    transaction: str
    exit_code: int
    completed_batches: tuple[str, ...]
    detail: str
    reboot_required: bool = False
    conffiles: tuple[str, ...] = ()
    services: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "transaction": self.transaction,
            "exit_code": self.exit_code,
            "completed_batches": self.completed_batches,
            "detail": self.detail,
            "reboot_required": self.reboot_required,
            "conffiles": self.conffiles,
            "services": self.services,
        }


def _conffiles(fs: FsRoot) -> dict[str, int]:
    files: dict[str, int] = {}
    for marker in _CONFFILE_SUFFIXES:
        for path in fs.path("/etc").rglob(f"*{marker}"):
            try:
                files[str(path.relative_to(fs.root))] = path.lstat().st_mtime_ns
            except (FileNotFoundError, PermissionError):
                continue
    return files


def _snapshot(runner: Runner, transaction_dir: Path) -> None:
    for argv, name in ((DPKG_SELECTIONS, "selections.txt"), (DPKG_VERSIONS, "versions.txt")):
        result = runner.run(argv, timeout=30)
        if result.returncode:
            raise GateBlocked("could not record the original dpkg state")
        write_text(transaction_dir / name, result.stdout)


def _archive_cached_versions(
    fs: FsRoot,
    plan: Plan,
    installed: Callable[[str], str | None],
    transaction_dir: Path,
) -> None:
    cache = fs.path("/var/cache/apt/archives")
    archive = trusted_directory(transaction_dir / "rollback")
    records: dict[str, Any] = {}
    for package, _ in (pair for batch in plan.batches for pair in batch.packages):
        name, _, arch = package.partition(":")
        old = installed(package)
        if old is None:
            continue
        encoded = old.replace(":", "%3a")
        candidates = sorted(cache.glob(f"{name}_{encoded}_{arch or 'all'}.deb"))
        source = next(
            (path for path in candidates if path.is_file() and not path.is_symlink()), None
        )
        if source is None:
            records[package] = {"version": old, "status": "not_cached"}
            continue
        try:
            destination = archive / source.name
            shutil.copyfile(source, destination, follow_symlinks=False)
            with destination.open("rb") as handle:
                digest = hashlib.file_digest(handle, "sha256").hexdigest()
        except OSError:
            records[package] = {"version": old, "status": "copy_failed"}
            continue
        records[package] = {"version": old, "file": source.name, "sha256": digest}
    write_record(transaction_dir / "rollback.json", records)


def _verify_simulation(
    runner: Runner, batch: Batch, installed: Callable[[str], str | None]
) -> None:
    if not batch.simulated_ok:
        raise GateBlocked(f"{batch.batch_id}: batch has no successful simulation")
    expected = dict(batch.packages)
    if batch.new_packages and (
        batch.tier is not Tier.T0_PLATFORM or not set(batch.new_packages).issubset(expected)
    ):
        raise GateBlocked(f"{batch.batch_id}: unauthorized new packages")
    try:
        result = simulate_install_list(
            runner, list(batch.packages), allow_new=bool(batch.new_packages)
        )
    except RemovalRequired as exc:
        raise GateBlocked(f"{batch.batch_id}: repeat simulation requires removal") from exc
    if (
        result.exit_code
        or result.unparsed_lines
        or result.removals()
        or result.downgrades()
        or result.downgraded_section
        or result.held_changed
        or result.phased
        or result.kept_back
    ):
        raise GateBlocked(f"{batch.batch_id}: repeat simulation reports unsafe changes")
    changes: dict[str, str] = {}
    for entry in result.entries:
        name = resolve_simulation_key(entry, expected.keys())
        if (
            name not in expected
            or name in changes
            or entry.new_version != expected[name]
            or ((entry.action == "NEW_INSTALL") != (name in batch.new_packages))
        ):
            raise GateBlocked(
                f"{batch.batch_id}: repeat simulation differs from the approved batch"
            )
        changes[name] = expected[name]
    if any(installed(name) != version for name, version in expected.items() if name not in changes):
        raise GateBlocked(f"{batch.batch_id}: approved version missing from repeat simulation")


def _store_apt_log(path: Path, result: ProcResult) -> None:
    # Store no arbitrary environment; only the canonical argv and APT output.
    command = " ".join(result.argv)
    write_text(
        path,
        f"{command}\nExit status: {result.returncode}\n\n"
        f"stdout:\n{result.stdout}\n\nstderr:\n{result.stderr}\n",
    )


def _needrestart_services(runner: Runner) -> tuple[str, ...]:
    try:
        result = runner.run(NEEDRESTART_BATCH, timeout=60)
    except FileNotFoundError:
        return ()
    if result.returncode != 0:
        return ()
    return tuple(
        line.removeprefix("NEEDRESTART-SVC: ").strip()
        for line in result.stdout.splitlines()
        if line.startswith("NEEDRESTART-SVC: ")
    )


def _report_progress(on_progress: Callable[[str], None] | None, message: str) -> None:
    if on_progress is not None:
        on_progress(message)


def _download_batches(
    plan: Plan,
    fs: FsRoot,
    runner: Runner,
    installed: Callable[[str], str | None],
    transaction_dir: Path,
    on_progress: Callable[[str], None] | None,
) -> None:
    for index, batch in enumerate(plan.batches):
        if apt_lists_fingerprint(fs) != plan.apt_lists_fingerprint:
            raise GateBlocked("G-STALE: APT inputs changed before download")
        _verify_simulation(runner, batch, installed)
        check_package_locks(fs)
        _report_progress(on_progress, f"Downloading packages ({index + 1}/{len(plan.batches)})…")
        result = apply_apt(batch.packages, download_only=True, allow_new=bool(batch.new_packages))
        _store_apt_log(transaction_dir / f"download-{index}.log", result)
        if result.returncode:
            raise GateBlocked(f"APT download failed for {batch.batch_id}")


def execute_plan(
    plan: Plan,
    fs: FsRoot,
    runner: Runner,
    transactions_dir: Path,
    *,
    installed: Callable[[str], str | None],
    refresh_metadata: Callable[[], None],
    verify_platform: Callable[[], None],
    before_install: Callable[[Batch], None] | None = None,
    download_only: bool = False,
    archive: bool = True,
    on_progress: Callable[[str], None] | None = None,
) -> ApplyResult:
    if plan.blocked or not plan.batches:
        raise GateBlocked("there is no approved executable plan")
    txid = uuid4().hex
    transaction_dir = trusted_directory(transactions_dir / txid)
    write_record(transaction_dir / "plan.json", plan.to_dict())
    started = datetime.now(UTC).isoformat()
    completed: list[str] = []
    result = ApplyResult(txid, 21, (), "Transaction interrupted before completion")
    write_record(transaction_dir / "result.json", {**result.to_dict(), "started_at": started})
    attempted_install = False
    before = _conffiles(fs) if not download_only else {}
    try:
        _snapshot(runner, transaction_dir)
        if archive and not download_only:
            _archive_cached_versions(fs, plan, installed, transaction_dir)
        _download_batches(plan, fs, runner, installed, transaction_dir, on_progress)
        if download_only:
            result = ApplyResult(txid, 0, (), "All approved packages downloaded")
            return result
        for index, batch in enumerate(plan.batches):
            if apt_lists_fingerprint(fs) != plan.apt_lists_fingerprint:
                raise GateBlocked("G-STALE: APT inputs changed before installation")
            _verify_simulation(runner, batch, installed)
            check_package_locks(fs)
            if before_install is not None:
                before_install(batch)
            _report_progress(on_progress, f"Installing packages ({index + 1}/{len(plan.batches)})…")
            attempted_install = True
            step = apply_apt(batch.packages, allow_new=bool(batch.new_packages))
            _store_apt_log(transaction_dir / f"apply-{index}.log", step)
            if step.returncode or not dpkg_is_clean(runner):
                raise GateBlocked(f"{batch.batch_id}: APT or dpkg reported an incomplete batch")
            refresh_metadata()
            if any(installed(name) != version for name, version in batch.packages):
                raise GateBlocked(f"{batch.batch_id}: installed versions differ from approval")
            completed.append(batch.batch_id)
            if batch.tier is Tier.T0_PLATFORM:
                verify_platform()
        after = _conffiles(fs)
        changed = tuple(sorted(name for name, mtime in after.items() if before.get(name) != mtime))
        reboot = fs.exists("/run/reboot-required") or fs.exists("/var/run/reboot-required")
        result = ApplyResult(
            txid,
            13 if reboot else 0,
            tuple(completed),
            "All approved batches installed",
            reboot,
            changed,
            _needrestart_services(runner),
        )
        return result
    except PostBootBlocked as exc:
        result = ApplyResult(txid, exc.exit_code, tuple(completed), str(exc), reboot_required=True)
        return result
    except (UptriageError, OSError) as exc:
        code = exc.exit_code if isinstance(exc, UptriageError) else 1
        result = ApplyResult(txid, 21 if attempted_install else code, tuple(completed), str(exc))
        return result
    finally:
        write_record(transaction_dir / "result.json", {**result.to_dict(), "started_at": started})
