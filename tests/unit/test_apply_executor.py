"""Safety tests for the shared APT executor. No real package operation runs."""

from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest

from uptriage.apply import executor
from uptriage.apply.preflight import check_package_locks
from uptriage.apply.state import apt_lists_fingerprint, read_record, trusted_directory
from uptriage.backends.apt_sim import SimulationResult, parse_simulation
from uptriage.backends.system import FsRoot
from uptriage.errors import GateBlocked, LockBusy
from uptriage.model import Batch, HostSummary, Plan, Tier
from uptriage.util.lock import ProcessLock
from uptriage.util.proc import ProcResult


def _batch(name: str, tier: Tier = Tier.T2_SECURITY) -> Batch:
    return Batch(name, tier, ((f"sample-{name}:amd64", "2.0"),), simulated_ok=True)


def _simulation(name: str) -> SimulationResult:
    return parse_simulation(f"Inst sample-{name} [1.0] (2.0 Test:noble [amd64])\n", "", 0)


def test_revalidation_requires_the_same_exact_package_set(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = Mock()
    monkeypatch.setattr(executor, "simulate_install_list", Mock(return_value=_simulation("other")))
    with pytest.raises(GateBlocked, match="differs"):
        executor._verify_simulation(runner, _batch("first"), lambda _: "1.0")

    empty = parse_simulation("", "", 0)
    monkeypatch.setattr(executor, "simulate_install_list", Mock(return_value=empty))
    executor._verify_simulation(runner, _batch("first"), lambda _: "2.0")
    with pytest.raises(GateBlocked, match="missing"):
        executor._verify_simulation(runner, _batch("first"), lambda _: "1.0")


def test_executor_journals_failure_and_never_reaches_later_batches(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fs = FsRoot(tmp_path)
    runner = Mock()
    runner.run.return_value = ProcResult((), 0, "", "")
    batches = (_batch("first"), _batch("second"), _batch("third"))
    host = HostSummary("generic", "generic", "ubuntu", "noble", "6.8")
    plan = Plan("sample-plan", "2026-01-01T00:00:00Z", host, apt_lists_fingerprint(fs), batches)
    transactions = trusted_directory(tmp_path / "transactions")
    installs: list[str] = []
    downloads: list[str] = []
    progress: list[str] = []

    def run_apt(
        packages: tuple[tuple[str, str], ...],
        *,
        download_only: bool = False,
        allow_new: bool = False,
    ) -> ProcResult:
        assert not allow_new
        name = packages[0][0]
        (downloads if download_only else installs).append(name)
        return ProcResult((), 100 if not download_only and "second" in name else 0, "", "")

    monkeypatch.setattr(executor, "apply_apt", run_apt)
    monkeypatch.setattr(executor, "check_package_locks", Mock())
    monkeypatch.setattr(
        executor,
        "simulate_install_list",
        lambda runner, packages, **_: _simulation(packages[0][0].split(":")[0].split("-")[-1]),
    )

    result = executor.execute_plan(
        plan,
        fs,
        runner,
        transactions,
        installed=lambda name: "2.0" if name in installs else "1.0",
        refresh_metadata=Mock(),
        verify_platform=Mock(),
        archive=False,
        on_progress=progress.append,
    )
    assert result.exit_code == 21
    assert result.completed_batches == ("first",)
    assert len(downloads) == 3
    assert installs == ["sample-first:amd64", "sample-second:amd64"]
    assert progress == [
        "Downloading packages (1/3)…",
        "Downloading packages (2/3)…",
        "Downloading packages (3/3)…",
        "Installing packages (1/3)…",
        "Installing packages (2/3)…",
    ]
    record = read_record(transactions / result.transaction / "result.json")
    assert record["exit_code"] == 21
    assert record["completed_batches"] == ["first"]

    with pytest.raises(GateBlocked, match="no approved"):
        executor.execute_plan(
            replace(plan, blocked=True),
            fs,
            runner,
            transactions,
            installed=Mock(),
            refresh_metadata=Mock(),
            verify_platform=Mock(),
        )


def test_lock_detection_and_own_lock(tmp_path: Path) -> None:
    fs = FsRoot(tmp_path)
    target = fs.path("/var/lib/dpkg/lock-frontend")
    target.parent.mkdir(parents=True)
    target.touch()
    inventory = fs.path("/proc/locks")
    inventory.parent.mkdir()
    info = target.stat()
    import os

    device = f"{os.major(info.st_dev):x}:{os.minor(info.st_dev):x}:{info.st_ino}"
    inventory.write_text(f"1: POSIX ADVISORY WRITE 123 {device} 0 EOF\n", encoding="utf-8")
    with pytest.raises(LockBusy, match="123"):
        check_package_locks(fs)
    inventory.write_text("", encoding="utf-8")
    check_package_locks(fs)

    own = tmp_path / "apply.lock"
    with ProcessLock(own), pytest.raises(LockBusy), ProcessLock(own):
        pass
    with ProcessLock(own):
        assert own.read_text(encoding="utf-8").isdecimal()
