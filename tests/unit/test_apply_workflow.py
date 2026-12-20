"""Plan selection, storage, approval and apply orchestration without touching the host."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

from uptriage.apply import workflow
from uptriage.apply.executor import ApplyResult
from uptriage.apply.state import apt_lists_fingerprint, write_record
from uptriage.backends.apt_sim import parse_simulation
from uptriage.backends.system import FsRoot, KernelInfo, OsRelease, SystemInfo
from uptriage.commands import ScanSnapshot
from uptriage.context import Config, RunContext
from uptriage.errors import GateBlocked, LockBusy, PermissionRequired, PostBootBlocked
from uptriage.model import (
    Action,
    Batch,
    Classification,
    GateResult,
    HostSummary,
    Impact,
    Origin,
    PackageUpdate,
    Plan,
    Plane,
    ScanReport,
    Severity,
    Tier,
)
from uptriage.policy.batches import PlanSelection
from uptriage.profiles import load_builtin_profiles
from uptriage.verify.kernel import BootCheck

PLAN_ID = "plan-0001-test"


SECURITY = Origin(
    "Ubuntu", "Ubuntu", "noble-security", "noble", "main", "ports.ubuntu.com", True, 500
)


def _update(name: str, *, size: int | None = None) -> PackageUpdate:
    return PackageUpdate(
        plane=Plane.APT,
        name=name,
        source_name=name,
        arch="arm64",
        installed_version="1.0",
        candidate_version="2.0",
        action=Action.UPGRADE,
        download_size=size,
        origins=(SECURITY,) if name.endswith("-security") else (),
        is_security=name.endswith("-security"),
    )


def _classification(name: str, tier: Tier, *, size: int | None = None) -> Classification:
    return Classification(_update(name, size=size), tier, "TIER.EXAMPLE", reasons=("example",))


def _args(**values: Any) -> argparse.Namespace:
    defaults: dict[str, Any] = {
        "tiers": None,
        "package": None,
        "include_vendor": False,
        "include_platform": False,
        "allow_branch_change": False,
        "save": False,
        "format": "text",
        "plan": None,
        "yes": False,
        "download_only": False,
        "show": None,
        "last": 10,
    }
    return argparse.Namespace(**{**defaults, **values})


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "var/lib/dpkg").mkdir(parents=True)
    (tmp_path / "var/lib/dpkg/status").write_text("Package: dpkg\n")
    (tmp_path / "etc/apt").mkdir(parents=True)
    return tmp_path


@pytest.fixture
def snapshot(root: Path) -> ScanSnapshot:
    report = ScanReport(
        tool_version="test",
        generated_at="2026-12-20T00:00:00Z",
        host=HostSummary("gb10-dgxos", "gb10", "ubuntu", "noble", "7.0", driver_branch=595),
        updates=(
            _classification("example-security", Tier.T2_SECURITY, size=1024),
            _classification("example-update", Tier.T3_UPDATES),
        ),
    )
    kernel = KernelInfo("7.0", True, 595, "open", False, True)
    return ScanSnapshot(
        report=report,
        context=RunContext(is_root=False, config=Config(), root=root),
        system=SystemInfo(
            {}, OsRelease("ubuntu", "24.04", "noble"), {}, "7.0", (kernel,), None, None, None, ""
        ),
        profile=load_builtin_profiles()["gb10-dgxos"],
        meta=Mock(),
        runner=Mock(),
    )


def _plan(
    *,
    batches: tuple[Batch, ...] | None = None,
    gates: tuple[GateResult, ...] = (),
    blocked: bool = False,
    host: HostSummary | None = None,
    fingerprint: str = "same",
) -> Plan:
    return Plan(
        plan_id=PLAN_ID,
        created_at=datetime.now(UTC).isoformat(),
        host=host or HostSummary("gb10-dgxos", "gb10", "ubuntu", "noble", "7.0"),
        apt_lists_fingerprint=fingerprint,
        batches=(
            batches
            if batches is not None
            else (Batch("B1-security", Tier.T2_SECURITY, (("example-security:arm64", "2.0"),)),)
        ),
        gates=gates,
        blocked=blocked,
    )


def test_selection_uses_config_tiers_and_validates_combinations(snapshot: ScanSnapshot) -> None:
    selection = workflow.selection_from_args(_args(), snapshot)
    assert selection.tiers == {Tier.T2_SECURITY, Tier.T3_UPDATES, Tier.T4_THIRD_PARTY}
    assert selection.packages is None and selection.defer_dashboard
    chosen = workflow.selection_from_args(
        _args(tiers="security, ppa", package=["a"], include_platform=True), snapshot
    )
    assert chosen.tiers == {Tier.T2_SECURITY, Tier.T5_PPA}
    assert chosen.packages == {"a"} and chosen.include_platform
    with pytest.raises(GateBlocked, match="requires --include-platform"):
        workflow.selection_from_args(_args(allow_branch_change=True), snapshot)
    with pytest.raises(GateBlocked, match="available tiers"):
        workflow.selection_from_args(_args(tiers="unknown"), snapshot)


def test_selection_record_round_trips() -> None:
    selection = PlanSelection(
        tiers=frozenset({Tier.T2_SECURITY}), packages=frozenset({"b", "a"}), include_vendor=True
    )
    record = workflow._selection_record(selection)
    assert record["packages"] == ["a", "b"]
    assert workflow._stored_selection(json.loads(json.dumps(record))) == selection
    assert workflow._stored_selection({**record, "packages": None}).packages is None


@pytest.mark.parametrize(
    "change",
    [
        {"tiers": "T2"},
        {"packages": [1]},
        {"packages": "a"},
        {"include_vendor": 1},
        {"tiers": ["T9_UNKNOWN"]},
        {"defer_dashboard": None},
    ],
)
def test_stored_selection_rejects_malformed_records(change: dict[str, Any]) -> None:
    record = workflow._selection_record(PlanSelection())
    with pytest.raises(GateBlocked, match="invalid package selection"):
        workflow._stored_selection({**record, **change})
    with pytest.raises(GateBlocked):
        workflow._stored_selection(None)


def test_saved_plan_is_restored_until_inputs_or_age_change(root: Path) -> None:
    fs = FsRoot(root)
    (root / "var/lib/uptriage").mkdir(parents=True, mode=0o700)
    selection = PlanSelection(tiers=frozenset({Tier.T2_SECURITY}))
    plan = _plan(fingerprint=apt_lists_fingerprint(fs))
    path = workflow._store(plan, selection, fs)
    assert path.name == f"{PLAN_ID}.json"
    restored, data = workflow._restore(fs, PLAN_ID)
    assert restored == selection and data["plan_id"] == PLAN_ID

    def rewrite(**fields: Any) -> None:
        write_record(path, {**json.loads(path.read_text()), **fields})

    rewrite(plan_id="other-plan-id")
    with pytest.raises(GateBlocked, match="does not match"):
        workflow._restore(fs, PLAN_ID)
    rewrite(plan_id=PLAN_ID, created_at="not a date")
    with pytest.raises(GateBlocked, match="invalid saved plan timestamp"):
        workflow._restore(fs, PLAN_ID)
    rewrite(created_at=(datetime.now(UTC) - timedelta(hours=25)).isoformat())
    with pytest.raises(GateBlocked, match="expired"):
        workflow._restore(fs, PLAN_ID)
    rewrite(created_at=datetime.now(UTC).isoformat())
    (root / "etc/apt/sources.list").write_text("deb http://example.test noble main\n")
    with pytest.raises(GateBlocked, match="APT inputs changed"):
        workflow._restore(fs, PLAN_ID)


def test_render_plan_lists_batches_gates_and_empty_plans() -> None:
    gate = GateResult("G-TEST", Severity.WARNING, False, ("a", "b"), "reason")
    text = workflow.render_plan(_plan(gates=(gate,)))
    assert text.splitlines() == [
        f"Plan {PLAN_ID} for gb10-dgxos",
        "  B1-security (1 packages)",
        "    example-security:arm64=2.0",
        "  WARNING G-TEST: reason [a, b]",
    ]
    assert workflow.render_plan(_plan(batches=())).endswith("  No eligible updates.")


def test_make_plan_simulates_selected_batches(
    snapshot: ScanSnapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    simulate = Mock(
        return_value=parse_simulation(
            "Inst example-security [1.0] (2.0 Ubuntu:24.04/noble-security [arm64])\n", "", 0
        )
    )
    monkeypatch.setattr(workflow, "simulate_install_list", simulate)
    snapshot.meta.installed.return_value = "1.0"
    snapshot.meta.update_for.return_value = None
    snapshot.meta.depends_on.return_value = False
    plan = workflow.make_plan(snapshot, PlanSelection(tiers=frozenset({Tier.T2_SECURITY})))
    assert [batch.packages for batch in plan.batches] == [(("example-security:arm64", "2.0"),)]
    assert simulate.call_args.args[1] == [("example-security:arm64", "2.0")]

    def changing(fs: FsRoot, values: list[str] = ["first", "second"]) -> str:  # noqa: B006
        return values.pop(0)

    monkeypatch.setattr(workflow, "apt_lists_fingerprint", changing)
    with pytest.raises(GateBlocked, match="changed while planning"):
        workflow.make_plan(snapshot, PlanSelection(tiers=frozenset({Tier.T2_SECURITY})))


def test_make_plan_keeps_vendor_protection_for_other_profiles(
    snapshot: ScanSnapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    generic = replace(snapshot, profile=load_builtin_profiles()["generic"])
    monkeypatch.setattr(workflow, "simulate_install_list", Mock())
    calls: list[str] = []

    def classify(snapshot: ScanSnapshot, update: PackageUpdate, profile: Any) -> Classification:
        calls.append(profile.id)
        tier = Tier.T1_VENDOR if profile.id == "gb10-dgxos" else Tier.T2_SECURITY
        return Classification(update, tier, f"TIER.{profile.id}", frozenset({Impact.NONE}))

    monkeypatch.setattr(workflow, "_classify", classify)
    plan = workflow.make_plan(generic, PlanSelection(tiers=frozenset({Tier.T2_SECURITY})))
    assert not plan.batches
    assert {"generic", "gb10-dgxos"} <= set(calls)
    assert {item.update.name for item in plan.excluded} == {"example-security", "example-update"}


def test_cmd_plan_prints_text_or_json_and_saves_only_as_root(
    snapshot: ScanSnapshot,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(workflow, "gather_snapshot", Mock(return_value=snapshot))
    monkeypatch.setattr(workflow, "make_plan", Mock(return_value=_plan()))
    monkeypatch.setattr(workflow, "os", SimpleNamespace(geteuid=lambda: 1000))
    assert workflow.cmd_plan(_args()) == 0
    assert capsys.readouterr().out.startswith(f"Plan {PLAN_ID}")
    with pytest.raises(PermissionRequired):
        workflow.cmd_plan(_args(save=True))
    store = Mock()
    monkeypatch.setattr(workflow, "_store", store)
    monkeypatch.setattr(workflow, "os", SimpleNamespace(geteuid=lambda: 0))
    monkeypatch.setattr(workflow, "make_plan", Mock(return_value=_plan(blocked=True)))
    assert workflow.cmd_plan(_args(save=True, format="json")) == 20
    assert json.loads(capsys.readouterr().out)["plan_id"] == PLAN_ID
    store.assert_called_once()


def _platform_plan(**host: Any) -> Plan:
    summary = HostSummary("gb10-dgxos", "gb10", "ubuntu", "noble", "7.0", **host)
    return _plan(batches=(Batch("B0-platform", Tier.T0_PLATFORM, (("linux", "2"),)),), host=summary)


def test_platform_safety_requires_branch_dashboard_and_boot_kernel(
    snapshot: ScanSnapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    fs = FsRoot(snapshot.context.root)
    workflow._platform_safety(snapshot, _plan(), fs)
    with pytest.raises(GateBlocked, match="G-KMOD: cannot verify the active"):
        workflow._platform_safety(snapshot, _platform_plan(dashboard_present=False), fs)
    with pytest.raises(GateBlocked, match="G-PLATFORM-DEFER"):
        workflow._platform_safety(snapshot, _platform_plan(driver_branch=595), fs)
    ready = _platform_plan(driver_branch=595, dashboard_present=False)
    monkeypatch.setattr(workflow, "check_boot", Mock(return_value=BootCheck("7.0", True, True, "")))
    with pytest.raises(GateBlocked, match="working boot kernel"):
        workflow._platform_safety(snapshot, ready, fs)
    monkeypatch.setattr(
        workflow, "check_boot", Mock(return_value=BootCheck("7.0", False, True, ""))
    )
    workflow._platform_safety(snapshot, ready, fs)


@pytest.mark.parametrize(("activity", "blocked"), [(False, False), (True, True), (None, True)])
def test_gpu_safety_only_checks_sensitive_batches(
    monkeypatch: pytest.MonkeyPatch, activity: bool | None, blocked: bool
) -> None:
    monkeypatch.setattr(workflow, "compute_apps_running", Mock(return_value=activity))
    fs = FsRoot(Path("/nonexistent"))
    workflow._check_gpu_safety(fs, (Batch("B1", Tier.T2_SECURITY, ()),))
    sensitive = (Batch("B1", Tier.T2_SECURITY, (), impacts=frozenset({Impact.REBOOT})),)
    if blocked:
        with pytest.raises(LockBusy, match="G-GPUBUSY"):
            workflow._check_gpu_safety(fs, sensitive)
    else:
        workflow._check_gpu_safety(fs, sensitive)


def test_approved_plan_must_match_saved_record_and_preview() -> None:
    plan = _plan()
    saved = plan.to_dict()
    workflow._check_approved_plan(plan, saved, plan)
    for record in ({**saved, "batches": []}, {**saved, "host": None}, {**saved, "host": {}}):
        with pytest.raises(GateBlocked, match="approved batches changed"):
            workflow._check_approved_plan(plan, record, None)
    with pytest.raises(GateBlocked, match="preview changed"):
        workflow._check_approved_plan(plan, None, _plan(fingerprint="other"))
    with pytest.raises(GateBlocked, match="preview changed"):
        workflow._check_approved_plan(plan, None, _plan(batches=()))


class ApplyHarness:
    """Route perform_apply to a temporary root and record executor callbacks."""

    def __init__(
        self, monkeypatch: pytest.MonkeyPatch, root: Path, snapshot: ScanSnapshot, plan: Plan
    ) -> None:
        self.root, self.plan = root, plan
        (root / "var/lib").mkdir(parents=True, exist_ok=True)
        self.check_host = Mock()
        self.execute = Mock(side_effect=self._execute)
        self.callbacks: Callable[[dict[str, Any]], None] = lambda kwargs: None
        monkeypatch.setattr(workflow, "os", SimpleNamespace(geteuid=lambda: 0))
        monkeypatch.setattr(workflow, "FsRoot", lambda _path: FsRoot(root))
        monkeypatch.setattr(workflow, "gather_snapshot", Mock(return_value=snapshot))
        monkeypatch.setattr(workflow, "make_plan", Mock(side_effect=lambda *_: self.plan))
        monkeypatch.setattr(workflow, "check_host", self.check_host)
        monkeypatch.setattr(workflow, "compute_apps_running", Mock(return_value=False))
        monkeypatch.setattr(workflow, "execute_plan", self.execute)
        monkeypatch.setattr(workflow, "PythonAptMetaSource", Mock())
        monkeypatch.setattr(workflow, "collect", Mock(return_value=snapshot.system))

    def _execute(self, plan: Plan, *args: Any, **kwargs: Any) -> ApplyResult:
        self.callbacks(kwargs)
        return ApplyResult("tx-1", 0, tuple(batch.batch_id for batch in plan.batches), "done")


def test_perform_apply_requires_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(workflow, "os", SimpleNamespace(geteuid=lambda: 1000))
    with pytest.raises(PermissionRequired):
        workflow.perform_apply(_args(), lambda plan: True)


def test_perform_apply_checks_host_then_executes_approved_plan(
    monkeypatch: pytest.MonkeyPatch, root: Path, snapshot: ScanSnapshot
) -> None:
    harness = ApplyHarness(monkeypatch, root, snapshot, _plan())
    seen: list[str] = []

    def callbacks(kwargs: dict[str, Any]) -> None:
        kwargs["refresh_metadata"]()
        kwargs["before_install"](harness.plan.batches[0])
        seen.append(str(kwargs["installed"]("example-security")))
        assert kwargs["archive"] is True and kwargs["download_only"] is False

    harness.callbacks = callbacks
    result = workflow.perform_apply(_args(), lambda plan: True)
    assert result is not None and result.completed_batches == ("B1-security",)
    assert harness.check_host.call_args.kwargs == {"min_free_mb": 2048, "download_size": 1024}
    assert (root / "var/lib/uptriage/transactions").is_dir()
    assert len(seen) == 1


def test_perform_apply_stops_on_cancel_empty_or_blocked_plans(
    monkeypatch: pytest.MonkeyPatch, root: Path, snapshot: ScanSnapshot
) -> None:
    harness = ApplyHarness(monkeypatch, root, snapshot, _plan())
    cancelled = workflow.perform_apply(_args(), lambda plan: False)
    assert cancelled is not None and cancelled.exit_code == 22
    harness.execute.assert_not_called()
    harness.plan = _plan(batches=())
    assert workflow.perform_apply(_args(), lambda plan: True) is None
    gate = GateResult("G-TEST", Severity.CRITICAL, True, (), "blocked for test")
    harness.plan = _plan(gates=(gate,), blocked=True)
    with pytest.raises(GateBlocked, match="blocked for test"):
        workflow.perform_apply(_args(), lambda plan: True)
    harness.plan = _plan(blocked=True)
    with pytest.raises(GateBlocked, match="blocking safety checks"):
        workflow.perform_apply(_args(), lambda plan: True)


def test_perform_apply_rejects_state_changes(
    monkeypatch: pytest.MonkeyPatch, root: Path, snapshot: ScanSnapshot
) -> None:
    status = root / "var/lib/dpkg/status"
    harness = ApplyHarness(monkeypatch, root, snapshot, _plan())

    def changed_during_approval(plan: Plan) -> bool:
        status.write_text("Package: changed\n")
        return True

    with pytest.raises(GateBlocked, match="while waiting for approval"):
        workflow.perform_apply(_args(), changed_during_approval)

    def changed_before_install(kwargs: dict[str, Any]) -> None:
        status.write_text("Package: changed again\n")
        kwargs["before_install"](harness.plan.batches[0])

    harness.callbacks = changed_before_install
    with pytest.raises(GateBlocked, match="before installation"):
        workflow.perform_apply(_args(), lambda plan: True)

    def changed_during_discovery(*_: Any, **__: Any) -> ScanSnapshot:
        status.write_text("Package: discovered\n")
        return snapshot

    monkeypatch.setattr(workflow, "gather_snapshot", changed_during_discovery)
    with pytest.raises(GateBlocked, match="during discovery"):
        workflow.perform_apply(_args(), lambda plan: True)


def test_perform_apply_restores_saved_plan(
    monkeypatch: pytest.MonkeyPatch, root: Path, snapshot: ScanSnapshot
) -> None:
    plan = _plan()
    ApplyHarness(monkeypatch, root, snapshot, plan)
    selection = PlanSelection(tiers=frozenset({Tier.T2_SECURITY}))
    restore = Mock(return_value=(selection, plan.to_dict()))
    monkeypatch.setattr(workflow, "_restore", restore)
    result = workflow.perform_apply(_args(plan=PLAN_ID), lambda plan: True)
    assert result is not None and result.exit_code == 0
    assert restore.call_args.args[1] == PLAN_ID
    assert workflow.make_plan.call_args.args[1] == selection  # type: ignore[attr-defined]


def test_platform_verification_blocks_reboot_without_module(
    monkeypatch: pytest.MonkeyPatch, root: Path, snapshot: ScanSnapshot
) -> None:
    platform = Batch("B0-platform", Tier.T0_PLATFORM, (("linux", "2"),), target_driver_branch=600)
    host = HostSummary(
        "gb10-dgxos", "gb10", "ubuntu", "noble", "7.0", driver_branch=595, dashboard_present=False
    )
    harness = ApplyHarness(monkeypatch, root, snapshot, _plan(batches=(platform,), host=host))
    checks = iter(
        [
            BootCheck("7.0", False, True, "ok"),
            BootCheck("7.0", False, False, "no module"),
            BootCheck("7.0", False, True, "ok"),
            BootCheck("7.0", True, True, "ok"),
        ]
    )
    boot = Mock(side_effect=lambda *_, **__: next(checks))
    monkeypatch.setattr(workflow, "check_boot", boot)
    harness.callbacks = lambda kwargs: kwargs["verify_platform"]()
    with pytest.raises(PostBootBlocked, match="DO NOT REBOOT: no module"):
        workflow.perform_apply(_args(), lambda plan: True)
    assert boot.call_args.kwargs["branch"] == 600
    with pytest.raises(PostBootBlocked, match="default boot entry"):
        workflow.perform_apply(_args(), lambda plan: True)


def test_cmd_apply_rejects_mixed_selection_and_saved_plan() -> None:
    with pytest.raises(GateBlocked, match="either a saved plan"):
        workflow.cmd_apply(_args(plan=PLAN_ID, tiers="security"))


def _run_apply(
    monkeypatch: pytest.MonkeyPatch,
    args: argparse.Namespace,
    plan: Plan,
    *,
    tty: bool = True,
    answers: tuple[str, ...] = (),
    result: ApplyResult | None = None,
) -> tuple[int, list[bool]]:
    decisions: list[bool] = []

    def perform(args: argparse.Namespace, approve: Callable[[Plan], bool]) -> ApplyResult | None:
        decisions.append(approve(plan))
        return result

    replies = iter(answers)
    monkeypatch.setattr(workflow, "perform_apply", perform)
    monkeypatch.setattr(workflow.sys, "stdin", SimpleNamespace(isatty=lambda: tty))
    monkeypatch.setattr(workflow.sys, "stderr", SimpleNamespace(isatty=lambda: tty, write=len))
    monkeypatch.setattr("builtins.input", lambda prompt: next(replies))
    return workflow.cmd_apply(args), decisions


def test_cmd_apply_approval_rules(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ordinary = _plan()
    platform = _platform_plan()
    branch = replace(
        platform, gates=(GateResult("G-BRANCH", Severity.WARNING, False, (), "branch"),)
    )
    assert _run_apply(monkeypatch, _args(yes=True, tiers="security"), ordinary, tty=False) == (
        0,
        [True],
    )
    assert "No eligible updates" in capsys.readouterr().out
    with pytest.raises(GateBlocked, match="terminal is required"):
        _run_apply(monkeypatch, _args(yes=True), ordinary, tty=False)
    assert _run_apply(monkeypatch, _args(), ordinary, answers=("y",))[1] == [True]
    assert _run_apply(monkeypatch, _args(), ordinary, answers=("",))[1] == [False]
    assert _run_apply(monkeypatch, _args(yes=True), platform, answers=("APPLY PLATFORM",))[1] == [
        True
    ]
    assert _run_apply(monkeypatch, _args(), platform, answers=("yes",))[1] == [False]
    assert _run_apply(
        monkeypatch, _args(), branch, answers=("APPLY PLATFORM", "CHANGE DRIVER BRANCH")
    )[1] == [True]
    assert _run_apply(monkeypatch, _args(), branch, answers=("APPLY PLATFORM", "no"))[1] == [False]


def test_cmd_apply_reports_result_as_text_or_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    result = ApplyResult("tx-1", 0, ("B1-security",), "Applied 1 batch", reboot_required=True)
    args = _args(yes=True, tiers="security")
    assert _run_apply(monkeypatch, args, _plan(), result=result)[0] == 0
    assert capsys.readouterr().out.splitlines() == [
        "Applied 1 batch",
        "Transaction: tx-1",
        "Reboot required.",
    ]
    _run_apply(
        monkeypatch, _args(yes=True, tiers="security", format="json"), _plan(), result=result
    )
    assert json.loads(capsys.readouterr().out)["transaction"] == "tx-1"


def _history_root(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, uid: int = 0) -> Path:
    state = tmp_path / "state"
    monkeypatch.setattr(workflow, "STATE_DIRECTORY", str(state))
    monkeypatch.setattr(workflow, "os", SimpleNamespace(geteuid=lambda: uid))
    return state


def test_history_requires_root_and_a_valid_limit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _history_root(monkeypatch, tmp_path, uid=1000)
    with pytest.raises(PermissionRequired):
        workflow.cmd_history(_args())
    _history_root(monkeypatch, tmp_path)
    with pytest.raises(GateBlocked, match="nonnegative"):
        workflow.cmd_history(_args(last=-1))


def test_history_without_records(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _history_root(monkeypatch, tmp_path)
    assert workflow.cmd_history(_args()) == 0
    assert capsys.readouterr().out == "No recorded package transactions.\n"
    with pytest.raises(GateBlocked, match="no matching transaction"):
        workflow.cmd_history(_args(show="tx-00000001"))


def test_history_lists_recent_records_and_shows_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state = _history_root(monkeypatch, tmp_path)
    transactions = state / "transactions"
    transactions.mkdir(parents=True, mode=0o700)
    state.chmod(0o700)
    for index in (1, 2):
        directory = transactions / f"tx-0000000{index}"
        directory.mkdir(mode=0o700)
        write_record(
            directory / "result.json",
            {"transaction": directory.name, "started_at": f"t{index}", "detail": f"d{index}"},
        )
    assert workflow.cmd_history(_args(last=1)) == 0
    assert len(capsys.readouterr().out.splitlines()) == 1
    assert workflow.cmd_history(_args(show="tx-00000001", format="json")) == 0
    assert json.loads(capsys.readouterr().out) == [
        {"transaction": "tx-00000001", "started_at": "t1", "detail": "d1"}
    ]
    assert workflow.cmd_history(_args(last=0)) == 0
    assert capsys.readouterr().out == "No recorded package transactions.\n"


def test_history_show_lists_the_rollback_archive(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state = _history_root(monkeypatch, tmp_path)
    directory = state / "transactions" / "tx-00000009"
    directory.mkdir(parents=True, mode=0o700)
    state.chmod(0o700)
    (state / "transactions").chmod(0o700)
    write_record(
        directory / "result.json",
        {"transaction": directory.name, "started_at": "t9", "detail": "Applied 1 batch"},
    )
    write_record(
        directory / "rollback.json",
        {
            "libexample:arm64": {
                "version": "1.0",
                "file": "libexample_1.0_arm64.deb",
                "sha256": "0" * 64,
            },
            "other": {"version": "2:3.1", "status": "not_cached"},
            "broken": {"version": "4", "status": "copy_failed"},
            "odd": "not a table",
        },
    )
    assert workflow.cmd_history(_args(show=directory.name)) == 0
    assert capsys.readouterr().out.splitlines() == [
        "tx-00000009  t9  Applied 1 batch",
        "  Rollback archive:",
        "    broken 4  — (copying from the APT cache failed)",
        "    libexample:arm64 1.0  libexample_1.0_arm64.deb",
        "    odd — (version not recorded)  — (not archived)",
        "    other 2:3.1  — (not in the APT cache when the transaction started)",
    ]
    assert workflow.cmd_history(_args(show=directory.name, format="json")) == 0
    record = json.loads(capsys.readouterr().out)[0]
    assert record["rollback"]["libexample:arm64"]["file"] == "libexample_1.0_arm64.deb"
    write_record(directory / "rollback.json", {})
    workflow.cmd_history(_args(show=directory.name))
    assert capsys.readouterr().out.splitlines()[-1] == (
        "  Rollback archive: no packages were recorded"
    )
