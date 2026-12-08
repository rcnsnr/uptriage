"""Optional Textual frontend, including terminal approval behavior."""

from __future__ import annotations

import argparse
import asyncio
import builtins
from dataclasses import replace
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest

from uptriage.backends.system import OsRelease, SystemInfo
from uptriage.cli import main
from uptriage.commands import ScanSnapshot
from uptriage.context import Config, RunContext
from uptriage.errors import ConfigError, EnvironmentUnsupported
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
from uptriage.profiles import load_builtin_profiles
from uptriage.tui import cmd_tui

if TYPE_CHECKING:
    from collections.abc import Sequence


@pytest.mark.parametrize("argv", [[], ["--profile", "generic"], ["tui"]])
def test_cli_opens_tui_by_default(argv: Sequence[str], monkeypatch: pytest.MonkeyPatch) -> None:
    launch = Mock(return_value=0)
    monkeypatch.setattr("uptriage.tui.cmd_tui", launch)

    assert main(argv) == 0
    launch.assert_called_once()
    args = launch.call_args.args[0]
    assert args.command == "tui"
    assert args.profile == ("generic" if "--profile" in argv else None)


@pytest.mark.parametrize(
    ("argv", "output"),
    [
        (["--no-tui"], "text"),
        (["--no-tui", "--format", "json"], "json"),
        (["--format", "json"], "json"),
    ],
)
def test_cli_can_scan_without_opening_tui(
    argv: Sequence[str], output: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    launch = Mock()
    scan = Mock(return_value=12)
    monkeypatch.setattr("uptriage.tui.cmd_tui", launch)
    monkeypatch.setattr("uptriage.commands.cmd_scan", scan)

    assert main(argv) == 12
    launch.assert_not_called()
    scan.assert_called_once()
    args = scan.call_args.args[0]
    assert args.command == "scan"
    assert args.format == output
    assert args.tier is None


def test_missing_optional_dependency_has_install_guidance(monkeypatch: pytest.MonkeyPatch) -> None:
    actual_import = builtins.__import__

    def missing_textual(name, *args, **kwargs):
        if name == "uptriage.tui.app":
            raise ModuleNotFoundError("No module named 'textual'", name="textual")
        return actual_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing_textual)
    with pytest.raises(EnvironmentUnsupported, match=r"pip install '\.\[tui\]'"):
        cmd_tui(argparse.Namespace(profile=None, config=None))


def test_tui_refuses_noninteractive_output(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("textual")
    monkeypatch.setattr("uptriage.tui.sys.stdout", SimpleNamespace(isatty=lambda: False))
    with pytest.raises(ConfigError, match="needs an interactive terminal"):
        cmd_tui(argparse.Namespace(profile=None, config=None))


def _classification(name: str, tier: Tier, *, size: int | None = None) -> Classification:
    return Classification(
        PackageUpdate(
            plane=Plane.APT,
            name=name,
            source_name=name,
            arch="arm64",
            installed_version="1.0",
            candidate_version="2.0",
            action=Action.UPGRADE,
            download_size=size,
        ),
        tier,
        "TIER.EXAMPLE",
        reasons=("Candidate is in the expected update source.",),
    )


@pytest.fixture
def snapshot(tmp_path: Path) -> ScanSnapshot:
    report = ScanReport(
        tool_version="test",
        generated_at="2026-11-27T00:00:00Z",
        host=HostSummary("gb10-dgxos", "gb10", "ubuntu", "noble", "7.0", product="GX10"),
        updates=(
            _classification("linux-image-example", Tier.T0_PLATFORM),
            _classification("example-security", Tier.T2_SECURITY, size=150_000),
            _classification("example-update", Tier.T3_UPDATES),
        ),
    )
    return ScanSnapshot(
        report=report,
        context=RunContext(is_root=False, config=Config(), root=tmp_path),
        system=SystemInfo(
            dmi={},
            os_release=OsRelease("ubuntu", "24.04", "noble"),
            dgx_release={},
            running_kernel="7.0",
            kernels=(),
            loaded_module_version=None,
            gpu_memory_mode=None,
            default_target=None,
            arch="aarch64",
        ),
        profile=load_builtin_profiles()["gb10-dgxos"],
        meta=Mock(),
        runner=Mock(),
    )


def _plan(snapshot: ScanSnapshot) -> Plan:
    return Plan(
        plan_id="tui-test",
        created_at=snapshot.report.generated_at,
        host=snapshot.report.host,
        apt_lists_fingerprint="same-apt-state",
        batches=(
            Batch(
                "B1-security",
                Tier.T2_SECURITY,
                (("example-security:arm64", "2.0"),),
                simulated_ok=True,
            ),
        ),
    )


def _app(snapshot: ScanSnapshot):
    pytest.importorskip("textual")
    from uptriage.tui.app import UpdateTriageApp

    return UpdateTriageApp(argparse.Namespace(profile=None, config=None), snapshot)


def test_read_only_status_uses_warning_style_until_the_message_changes(
    snapshot: ScanSnapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(snapshot)
    from textual.widgets import Static

    monkeypatch.setattr("uptriage.tui.app.os.geteuid", lambda: 1000)

    async def session() -> None:
        async with app.run_test(size=(84, 26)) as pilot:
            status = app.query_one("#status", Static)
            assert "Read-only session" in str(status.render())
            assert status.has_class("read-only")
            assert status.styles.text_style.bold
            warning_color = status.styles.color
            await pilot.click("#security-preset")
            assert "Preset selected" in str(status.render())
            assert not status.has_class("read-only")
            assert status.styles.color != warning_color

    asyncio.run(session())


def test_tier_selection_preserves_other_tiers_and_skips_deferred(
    snapshot: ScanSnapshot,
) -> None:
    second = _classification("example-security-second", Tier.T2_SECURITY)
    held = replace(_classification("example-held", Tier.T2_SECURITY), flags=frozenset({"held"}))
    phased = replace(
        _classification("example-phased", Tier.T2_SECURITY), flags=frozenset({"phased"})
    )
    kept = _classification("example-kept-back", Tier.T2_SECURITY)
    kept = replace(kept, update=replace(kept.update, action=Action.KEPT_BACK))
    report = replace(
        snapshot.report, updates=(*snapshot.report.updates, second, held, phased, kept)
    )
    app = _app(replace(snapshot, report=report))
    from textual.widgets import Button, DataTable, Select, Static

    async def session() -> None:
        async with app.run_test(size=(84, 28)) as pilot:
            filter_widget = app.query_one("#tier-filter", Select)
            toggle = app.query_one("#toggle-tier", Button)
            assert toggle.disabled
            filter_widget.value = Tier.T3_UPDATES.value
            await pilot.pause()
            await pilot.press("a")
            filter_widget.value = Tier.T2_SECURITY.value
            await pilot.pause()
            await pilot.click(toggle)
            assert app.marked == {
                "example-update:arm64",
                "example-security:arm64",
                "example-security-second:arm64",
            }
            assert str(toggle.label) == "Clear tier"
            counts = app.query_one("#counts", Static)
            assert "7 total updates  ·  5 shown (2 selectable)  ·  3 selected" in str(
                counts.render()
            )
            table = app.query_one("#updates", DataTable)
            assert str(table.get_cell("example-held:arm64", "chosen")) == "—"
            assert str(table.get_cell("example-phased:arm64", "chosen")) == "—"
            assert str(table.get_cell("example-kept-back:arm64", "chosen")) == "—"
            assert str(table.get_cell("example-security:arm64", "chosen")) == "✓"
            await pilot.press("a")
            assert app.marked == {"example-update:arm64"}
            filter_widget.value = Tier.T0_PLATFORM.value
            await pilot.pause()
            assert toggle.disabled
            await pilot.click("#clear-selection")
            assert not app.marked

    asyncio.run(session())


@pytest.mark.parametrize(
    ("button", "chosen"),
    [
        ("security-preset", {"example-security:arm64", "example-restart:arm64"}),
        ("routine-preset", {"example-security:arm64", "example-update:arm64"}),
    ],
)
def test_presets_leave_packages_available_to_inspect_before_preview(
    snapshot: ScanSnapshot, monkeypatch: pytest.MonkeyPatch, button: str, chosen: set[str]
) -> None:
    ppa = _classification("example-ppa", Tier.T5_PPA)
    restart = replace(
        _classification("example-restart", Tier.T2_SECURITY),
        impacts=frozenset({Impact.REBOOT}),
    )
    phased = replace(
        _classification("example-phased", Tier.T2_SECURITY), flags=frozenset({"phased"})
    )
    report = replace(snapshot.report, updates=(*snapshot.report.updates, ppa, restart, phased))
    app = _app(replace(snapshot, report=report))
    from textual.widgets import DataTable, Select, Static

    from uptriage.tui.app import PlanReview

    planner = Mock(return_value=_plan(snapshot))
    apply = Mock()
    monkeypatch.setattr("uptriage.tui.app.make_plan", planner)
    monkeypatch.setattr("uptriage.tui.app.perform_apply", apply)

    async def session() -> None:
        async with app.run_test(size=(84, 28)) as pilot:
            app.query_one("#tier-filter", Select).value = Tier.T5_PPA.value
            await pilot.pause()
            await pilot.press("space")
            assert app.marked == {"example-ppa:arm64"}
            await pilot.click(f"#{button}")
            await pilot.pause()
            assert app.marked == chosen
            assert "6 total updates  ·  1 shown (1 selectable)  ·  2 selected" in str(
                app.query_one("#counts", Static).render()
            )
            await pilot.click("#updates", offset=(15, 1))
            await pilot.click("#updates", offset=(15, 1))
            assert app.query_one("#updates", DataTable).cursor_column > 0
            assert app.marked == chosen
            assert not isinstance(app.screen, PlanReview)
            planner.assert_not_called()
            await pilot.click("#preview")
            await pilot.pause()
            assert isinstance(app.screen, PlanReview)
            await pilot.press("escape")

    asyncio.run(session())
    assert planner.call_args.args[1].packages == chosen
    apply.assert_not_called()


def test_review_shows_risk_and_actionable_gate_remediation(snapshot: ScanSnapshot) -> None:
    _app(snapshot)
    from uptriage.tui.app import _explain, _review_details

    held = replace(
        _classification("example-held", Tier.T2_SECURITY),
        flags=frozenset({"held"}),
        reasons=("APT kept the current version.",),
    )
    plan = _plan(snapshot)
    risky = replace(plan.batches[0], tier=Tier.T5_PPA, impacts=frozenset({Impact.REBOOT}))
    gate = GateResult("G-DEMO", Severity.WARNING, False, (), "Review", "Check the source.")
    details = _review_details(
        replace(plan, batches=(risky,), excluded=(held,), gates=(gate,)),
        frozenset({"example-held:arm64"}),
    )
    assert "Verify their publishers" in details
    assert "example-held:arm64: APT kept the current version." in details
    assert "Check the source." in details
    assert "Held by APT" in _explain(held)
    assert "system vendor" in _explain(snapshot.report.updates[0])


@pytest.mark.parametrize("reboot_pending", [False, True])
def test_terminal_plan_preview_can_be_cancelled(
    snapshot: ScanSnapshot, monkeypatch: pytest.MonkeyPatch, reboot_pending: bool
) -> None:
    snapshot = replace(snapshot, report=replace(snapshot.report, reboot_required=reboot_pending))
    app = _app(snapshot)
    from textual.widgets import DataTable, Static

    from uptriage.tui.app import PlanReview

    plan = _plan(snapshot)
    planner = Mock(return_value=plan)
    apply = Mock()
    monkeypatch.setattr("uptriage.tui.app.os.geteuid", lambda: 0)
    monkeypatch.setattr("uptriage.tui.app.make_plan", planner)
    monkeypatch.setattr("uptriage.tui.app.perform_apply", apply)

    async def session() -> None:
        async with app.run_test(size=(100, 33)) as pilot:
            table = app.query_one("#updates", DataTable)
            assert table.row_count == 3
            await pilot.press("space")
            assert app.marked == set()  # platform rows can be inspected
            await pilot.press("down", "space")
            assert app.marked == {"example-security:arm64"}
            assert "TIER.EXAMPLE" in str(app.query_one("#detail", Static).render())
            await pilot.click("#preview")
            await pilot.pause()
            assert isinstance(app.screen, PlanReview)
            assert app.screen.plan == plan
            assert "150.0 kB" in str(app.screen.query_one("#review-download", Static).render())
            effects = app.screen.query_one("#review-effects", Static)
            assert "None detected" in str(effects.render())
            reboot = app.screen.query_one("#review-reboot", Static)
            expected = "Already pending on this system" if reboot_pending else "Not expected"
            assert expected in str(reboot.render())
            assert reboot.has_class("review-warning") == reboot_pending
            await pilot.press("escape")
            await pilot.pause()
            assert "No updates were applied" in str(app.query_one("#status", Static).render())

    asyncio.run(session())
    assert planner.call_args.args[1].packages == frozenset({"example-security:arm64"})
    apply.assert_not_called()


def test_main_and_preview_download_totals_use_different_packages(
    snapshot: ScanSnapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    nvidia = _classification("nvidia-example", Tier.T4_THIRD_PARTY, size=9_000_000)
    cuda = _classification("example-from-cuda", Tier.T1_VENDOR, size=7_000_000)
    origin = Origin("NVIDIA", "NVIDIA CUDA", None, None, None, None, True, 500)
    cuda = replace(cuda, update=replace(cuda.update, origins=(origin,)))
    deferred = _classification("example-excluded", Tier.T2_SECURITY, size=800_000)
    report = replace(snapshot.report, updates=(*snapshot.report.updates, nvidia, cuda, deferred))
    snapshot = replace(snapshot, report=report)
    app = _app(snapshot)
    from textual.widgets import Static

    from uptriage.tui.app import PlanReview

    plan = _plan(snapshot)
    batch = replace(
        plan.batches[0],
        packages=(*plan.batches[0].packages, ("example-dependency:arm64", "2.0")),
        new_packages=("example-dependency:arm64",),
        impacts=frozenset({Impact.SERVICE_RESTART}),
        requires_reboot=True,
    )
    dependency = _classification("example-dependency", Tier.T2_SECURITY, size=250_000)
    snapshot.meta.update_for.return_value = dependency.update
    plan = replace(plan, batches=(batch,), excluded=(deferred,))
    monkeypatch.setattr("uptriage.tui.app.make_plan", Mock(return_value=plan))

    async def session() -> None:
        async with app.run_test(size=(84, 26)) as pilot:
            total = app.query_one("#total-download", Static)
            assert "950.0 kB known (2 unavailable)" in str(total.render())
            assert "NVIDIA packages excluded" in str(total.render())
            await pilot.click("#security-preset")
            await pilot.click("#preview")
            await pilot.pause()
            assert isinstance(app.screen, PlanReview)
            download = app.screen.query_one("#review-download", Static)
            assert "400.0 kB" in str(download.render())
            effects = app.screen.query_one("#review-effects", Static)
            assert "Possible effects: service restart" in str(effects.render())
            assert effects.has_class("review-warning")
            reboot = app.screen.query_one("#review-reboot", Static)
            assert "Expected after installation" in str(reboot.render())
            assert reboot.has_class("review-warning")
            await pilot.press("escape")

    asyncio.run(session())
    snapshot.meta.update_for.assert_called_once_with(
        "example-dependency:arm64", "2.0", Action.UPGRADE
    )


@pytest.mark.parametrize("root_allowed", [False, True])
def test_only_root_can_confirm_an_eligible_preview(
    snapshot: ScanSnapshot, monkeypatch: pytest.MonkeyPatch, root_allowed: bool
) -> None:
    app = _app(snapshot)
    from textual.widgets import Button, Input, Select

    from uptriage.tui.app import PlanReview

    plan = _plan(snapshot)
    monkeypatch.setattr("uptriage.tui.app.os.geteuid", lambda: 0 if root_allowed else 1000)
    monkeypatch.setattr("uptriage.tui.app.make_plan", Mock(return_value=plan))

    def execute(args, approve, *, selected, preview, on_progress):
        assert args.plan is None and args.download_only is False
        assert selected.packages == frozenset({"example-security:arm64"})
        assert not selected.include_platform
        assert preview == plan
        assert approve(plan)
        assert not approve(replace(plan, apt_lists_fingerprint="different"))
        return SimpleNamespace(exit_code=13, detail="Updates applied. Reboot required.")

    apply = Mock(side_effect=execute)
    monkeypatch.setattr("uptriage.tui.app.perform_apply", apply)

    async def session() -> None:
        async with app.run_test(size=(84, 26)) as pilot:
            tier_filter = app.query_one("#tier-filter", Select)
            tier_filter.value = "T2_SECURITY"
            await pilot.pause()
            await pilot.press("space")
            await pilot.press("p")
            await pilot.pause()
            assert isinstance(app.screen, PlanReview)
            confirm = app.screen.query_one("#confirm-apply", Button)
            assert confirm.disabled
            if not root_allowed:
                assert len(app.screen.query("#confirmation")) == 0
                await pilot.click("#confirm-apply")
                apply.assert_not_called()
                await pilot.press("escape")
                return
            await pilot.click("#confirmation")
            await pilot.press("A", "P", "P", "L")
            assert confirm.disabled
            await pilot.press("Y")
            assert app.screen.query_one("#confirmation", Input).value == "APPLY"
            assert not confirm.disabled
            apply.assert_not_called()
            await pilot.click("#confirm-apply")
            await pilot.pause()

    asyncio.run(session())
    if root_allowed:
        apply.assert_called_once()
        assert app.return_value == 13
    else:
        apply.assert_not_called()


def test_progress_appears_during_simulation_and_installation(
    snapshot: ScanSnapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(snapshot)
    from textual.widgets import LoadingIndicator, Static

    plan = _plan(snapshot)
    simulated = Event()
    installed = Event()
    finish_simulation = Event()
    finish_installation = Event()

    def simulate(*args):
        simulated.set()
        assert finish_simulation.wait(5)
        return plan

    def execute(*args, on_progress, **kwargs):
        on_progress("Installing packages (1/1)…")
        installed.set()
        assert finish_installation.wait(5)
        return SimpleNamespace(exit_code=0, detail="Updates applied.")

    monkeypatch.setattr("uptriage.tui.app.os.geteuid", lambda: 0)
    monkeypatch.setattr("uptriage.tui.app.make_plan", simulate)
    monkeypatch.setattr("uptriage.tui.app.perform_apply", execute)

    async def session() -> None:
        async with app.run_test(size=(100, 33)) as pilot:
            loader = app.query_one("#progress", LoadingIndicator)
            status = app.query_one("#status", Static)
            assert not loader.display
            try:
                await pilot.click("#security-preset")
                await pilot.click("#preview")
                assert await asyncio.to_thread(simulated.wait, 5)
                assert loader.display
                assert "Simulating the selected updates" in str(status.render())
                finish_simulation.set()
                await pilot.pause()
                assert not loader.display
                await pilot.click("#confirmation")
                await pilot.press("A", "P", "P", "L", "Y")
                await pilot.click("#confirm-apply")
                assert await asyncio.to_thread(installed.wait, 5)
                await pilot.pause()
                assert loader.display
                assert "Installing packages (1/1)" in str(status.render())
            finally:
                finish_simulation.set()
                finish_installation.set()
            await pilot.pause()

    asyncio.run(session())
    assert app.return_value == 0


def test_blocked_and_platform_previews_cannot_confirm(snapshot: ScanSnapshot) -> None:
    _app(snapshot)
    from uptriage.tui.app import PlanReview

    plan = _plan(snapshot)
    blocked = PlanReview(replace(plan, blocked=True), can_apply=True)
    platform = PlanReview(
        replace(plan, batches=(replace(plan.batches[0], tier=Tier.T0_PLATFORM),)),
        can_apply=True,
    )
    assert blocked.restriction is not None
    assert platform.restriction is not None
