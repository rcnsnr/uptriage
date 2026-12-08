"""Browse updates and review the same guarded plan used by the CLI."""

from __future__ import annotations

import argparse
import asyncio
import os
from collections.abc import Iterable
from contextlib import suppress
from typing import ClassVar

from rich.filesize import decimal
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import (
    Button,
    DataTable,
    Footer,
    Header,
    Input,
    LoadingIndicator,
    Select,
    Static,
)

from uptriage.apply.workflow import make_plan, perform_apply, render_plan
from uptriage.commands import ScanSnapshot
from uptriage.errors import UptriageError
from uptriage.model import (
    TIER_SHORT,
    Action,
    Classification,
    Impact,
    PackageUpdate,
    Plan,
    Plane,
    Tier,
)
from uptriage.policy.batches import PlanSelection, package_key
from uptriage.policy.classify import classify
from uptriage.profiles import Profile, load_builtin_profiles

_SELECTABLE_TIERS = frozenset({Tier.T2_SECURITY, Tier.T3_UPDATES, Tier.T4_THIRD_PARTY, Tier.T5_PPA})
_TIER_LABELS = {
    Tier.T0_PLATFORM: "Platform",
    Tier.T1_VENDOR: "Vendor",
    Tier.T2_SECURITY: "Security",
    Tier.T3_UPDATES: "Updates",
    Tier.T4_THIRD_PARTY: "Third-party",
    Tier.T5_PPA: "PPA and proposed",
    Tier.FW: "Firmware",
}
_TIER_POSITION = {tier: index for index, tier in enumerate(Tier)}
_CONFIRMATION = "APPLY"
_DEFERRED = {
    "held": "Held by APT. Review the hold separately before planning this update.",
    "phased": "APT is rolling out this update in stages. Wait and scan again later.",
    "kept_back": "APT kept this update back. Inspect its dependencies before reconsidering it.",
}
_TIER_GUIDANCE = {
    Tier.T0_PLATFORM: (
        "Review kernel or GPU driver changes with the system vendor. On DGX OS, use DGX Dashboard."
    ),
    Tier.T1_VENDOR: "Use the system vendor's update tool to review this component.",
    Tier.T4_THIRD_PARTY: "Check the publisher and release notes before marking this package.",
    Tier.T5_PPA: "PPA and proposed packages require extra review. Confirm the source and need.",
    Tier.FW: "Follow the device maker's firmware instructions during a maintenance window.",
}


def _selectable(item: Classification) -> bool:
    return (
        item.tier in _SELECTABLE_TIERS
        and item.update.plane is Plane.APT
        and item.update.action is Action.UPGRADE
        and not _DEFERRED.keys() & item.flags
    )


def _impact_names(impacts: frozenset[Impact]) -> str:
    return ", ".join(
        sorted(impact.value.lower().replace("_", " ") for impact in impacts - {Impact.NONE})
    )


def _nvidia_package(update: PackageUpdate, profile: Profile) -> bool:
    if any("nvidia" in name for name in (update.name, update.source_name or "")):
        return True
    tier, _, _, flags = classify(update, profile)
    return tier is Tier.T1_VENDOR or "from_cuda_repo" in flags


def _format_download_size(sizes: Iterable[int | None]) -> str:
    total = missing = 0
    for size in sizes:
        if size is None:
            missing += 1
        else:
            total += size
    if not missing:
        return decimal(total)
    known = f"{decimal(total)} known" if total else "Unknown"
    return f"{known} ({missing} unavailable)"


def _explain(item: Classification) -> str:
    update = item.update
    lines = [
        f"{update.name}  •  {TIER_SHORT[item.tier]} {_TIER_LABELS[item.tier]}"
        f"  •  {update.action.value}",
        item.rule_id,
        *item.reasons,
    ]
    if guidance := _TIER_GUIDANCE.get(item.tier):
        lines.append(guidance)
    lines.extend(message for flag, message in _DEFERRED.items() if flag in item.flags)
    if effects := _impact_names(item.impacts):
        lines.append(f"Possible effects: {effects}")
    if item.flags:
        lines.append("Flags: " + ", ".join(sorted(item.flags)))
    for origin in update.origins:
        details = " · ".join(value for value in (origin.label, origin.site, origin.suite) if value)
        if details:
            lines.append(f"Source: {details}")
    if not _selectable(item):
        lines.append("This update is shown for review. It cannot be selected here.")
    return "\n".join(lines)


def _review_details(plan: Plan, requested: frozenset[str]) -> str:
    lines = [f"{sum(len(batch.packages) for batch in plan.batches)} package changes"]
    if any(batch.tier in {Tier.T4_THIRD_PARTY, Tier.T5_PPA} for batch in plan.batches):
        lines.append("This plan includes third-party or PPA updates. Verify their publishers.")
    skipped = [item for item in plan.excluded if package_key(item.update) in requested]
    if skipped:
        lines.append("Selected packages left out:")
        lines.extend(f"  {package_key(item.update)}: {' '.join(item.reasons)}" for item in skipped)
    lines.extend(
        f"{gate.gate_id} next step: {gate.remediation}" for gate in plan.gates if gate.remediation
    )
    lines.extend(("", render_plan(plan)))
    return "\n".join(lines)


class PlanReview(ModalScreen[bool]):
    """Require a typed confirmation for a successful, eligible preview."""

    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "cancel", "Cancel")]
    CSS = """
    PlanReview { align: center middle; }
    #plan-dialog {
        width: 90%; max-width: 105; height: 90%;
        padding: 1 2; background: $surface; border: thick $primary;
    }
    #review-download, #review-effects, #review-reboot { height: auto; text-style: bold; }
    .review-warning { color: $warning; }
    #planned-changes { height: 1fr; margin: 1 0; }
    #confirmation { height: 3; }
    #plan-actions { height: auto; align-horizontal: right; }
    #plan-actions Button { margin-left: 1; }
    """

    def __init__(
        self,
        plan: Plan,
        *,
        can_apply: bool,
        requested: frozenset[str] = frozenset(),
        download_size: str = "Unknown",
        reboot_pending: bool = False,
    ) -> None:
        super().__init__()
        self.plan = plan
        self.requested = requested
        self.download_size = download_size
        self.reboot_pending = reboot_pending
        self.restriction = self._restriction(can_apply)

    def _restriction(self, can_apply: bool) -> str | None:
        if self.plan.blocked:
            return "Resolve the blocking safety checks before applying."
        if not self.plan.batches:
            return "There are no eligible updates in this plan."
        if any(
            batch.tier in {Tier.T0_PLATFORM, Tier.T1_VENDOR, Tier.FW} for batch in self.plan.batches
        ):
            return "Platform, vendor, and firmware batches cannot be applied from this screen."
        if not can_apply:
            return "Applying updates needs a root terminal and automatic profile detection."
        return None

    def compose(self) -> ComposeResult:
        impacts = frozenset(impact for batch in self.plan.batches for impact in batch.impacts)
        effects = _impact_names(impacts)
        reboot_expected = Impact.REBOOT in impacts or any(
            batch.requires_reboot for batch in self.plan.batches
        )
        if reboot_expected:
            reboot = "Expected after installation"
        elif self.reboot_pending:
            reboot = "Already pending on this system"
        else:
            reboot = "Not expected from this plan"
        effect_summary = (
            f"{effects}. Schedule time for any restarts." if effects else "None detected"
        )
        with Vertical(id="plan-dialog"):
            yield Static("Review the exact packages and safety checks", markup=False)
            yield Static(f"Estimated download: {self.download_size}", id="review-download")
            yield Static(
                f"Possible effects: {effect_summary}",
                id="review-effects",
                classes="review-warning" if effects else None,
            )
            yield Static(
                f"Reboot: {reboot}",
                id="review-reboot",
                classes="review-warning" if reboot_expected or self.reboot_pending else None,
            )
            with VerticalScroll(id="planned-changes", can_focus=True):
                yield Static(_review_details(self.plan, self.requested), markup=False)
            if self.restriction:
                yield Static(self.restriction, id="apply-restriction", markup=False)
            else:
                yield Input(placeholder="Type APPLY to enable confirmation", id="confirmation")
            with Horizontal(id="plan-actions"):
                yield Button("Cancel", id="cancel")
                yield Button("Apply updates", id="confirm-apply", variant="warning", disabled=True)

    def on_mount(self) -> None:
        self.query_one("#cancel", Button).focus()

    def action_cancel(self) -> None:
        self.dismiss(False)

    def on_input_changed(self, event: Input.Changed) -> None:
        self.query_one("#confirm-apply", Button).disabled = event.value != _CONFIRMATION

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(False)
        elif (
            event.button.id == "confirm-apply"
            and self.restriction is None
            and self.query_one("#confirmation", Input).value == _CONFIRMATION
        ):
            self.dismiss(True)


class UpdateTriageApp(App[int]):
    """Interactive frontend for reviewing and applying explicit package selections."""

    TITLE = "uptriage"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("space", "toggle_mark", "Mark or unmark"),
        Binding("a", "toggle_tier", "Select or clear tier"),
        Binding("p", "preview", "Preview plan"),
        Binding("q", "quit", "Quit"),
    ]
    CSS = """
    #toolbar, #presets { height: 3; margin: 0 1; }
    #tier-filter { width: 1fr; }
    #preview, #toggle-tier, #presets Button { margin-left: 1; }
    #updates { height: 1fr; margin: 0 1; }
    #explanation { height: 7; margin: 0 1; border-top: solid $panel; }
    #counts, #total-download { height: auto; margin: 0 1; }
    #progress { display: none; height: 1; margin: 0 1; }
    #status { height: auto; min-height: 1; margin: 0 1; color: $text-muted; }
    #status.read-only { color: $error; text-style: bold; }
    """

    def __init__(self, args: argparse.Namespace, snapshot: ScanSnapshot) -> None:
        super().__init__()
        self.args = argparse.Namespace(**(vars(args) | {"plan": None, "download_only": False}))
        self.snapshot = snapshot
        self.sub_title = snapshot.report.host.product or snapshot.report.host.profile_id
        self.items = {
            package_key(item.update): item
            for item in sorted(
                snapshot.report.updates,
                key=lambda item: (_TIER_POSITION[item.tier], package_key(item.update)),
            )
        }
        self.marked: set[str] = set()
        self._displayed: list[str] = []
        self._visible_tier = "all"
        self._previewing = False
        self._applying = False
        self._last_exit = 0

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        tiers = {item.tier for item in self.items.values()}
        options = [
            ("All updates", "all"),
            *(
                (f"{TIER_SHORT[tier]} · {_TIER_LABELS[tier]}", tier.value)
                for tier in Tier
                if tier in tiers
            ),
        ]
        with Horizontal(id="toolbar"):
            yield Select(options, value="all", allow_blank=False, id="tier-filter")
            yield Button(
                "Select tier",
                id="toggle-tier",
                disabled=True,
                tooltip="Select or clear eligible updates in this tier",
            )
            yield Button("Preview plan", id="preview", variant="primary", disabled=True)
        with Horizontal(id="presets"):
            yield Button(
                "Security only", id="security-preset", tooltip="Select eligible T2 updates"
            )
            yield Button(
                "Routine updates",
                id="routine-preset",
                tooltip="Select eligible T2 and T3 updates with no known impact",
            )
            yield Button("Clear selection", id="clear-selection", disabled=True)
        yield Static(id="counts", markup=False)
        nvidia_profile = load_builtin_profiles()["gb10-dgxos"]
        download_size = _format_download_size(
            item.update.download_size
            for item in self.items.values()
            if not _nvidia_package(item.update, nvidia_profile)
        )
        yield Static(
            f"Total estimated download: {download_size} · NVIDIA packages excluded",
            id="total-download",
            markup=False,
        )
        yield DataTable[Text](id="updates", cursor_type="row", zebra_stripes=True)
        with VerticalScroll(id="explanation", can_focus=True):
            yield Static(id="detail", markup=False)
        yield Static(id="status", markup=False)
        yield LoadingIndicator(id="progress")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#updates", DataTable)
        table.add_column("Use", key="chosen")
        table.add_columns("Tier", "Package", "Arch", "Installed", "Candidate")
        self._show_tier("all")
        table.focus()

    def _show_tier(self, value: str) -> None:
        table = self.query_one("#updates", DataTable)
        self._visible_tier = value
        table.clear()
        self._displayed.clear()
        for key, item in self.items.items():
            if value not in ("all", item.tier.value):
                continue
            update = item.update
            table.add_row(
                Text(self._marker(key)),
                Text(TIER_SHORT[item.tier]),
                Text(update.name),
                Text(update.arch or ""),
                Text(update.installed_version or "—"),
                Text(update.candidate_version or "—"),
                key=key,
            )
            self._displayed.append(key)
        self._inspect(self._displayed[0] if self._displayed else None)
        self._sync_selection()
        if not self._previewing:
            self._set_selection_status()

    def _visible_choices(self) -> set[str]:
        return {key for key in self._displayed if _selectable(self.items[key])}

    def _sync_selection(self) -> None:
        choices = self._visible_choices()
        self.query_one("#counts", Static).update(
            f"{len(self.items)} total updates  ·  "
            f"{len(self._displayed)} shown ({len(choices)} selectable)  ·  "
            f"{len(self.marked)} selected"
        )
        toggle = self.query_one("#toggle-tier", Button)
        toggle.disabled = self._previewing or self._visible_tier == "all" or not choices
        clear_tier = self._visible_tier != "all" and choices and choices <= self.marked
        toggle.label = "Clear tier" if clear_tier else "Select tier"
        for identifier in ("preview", "clear-selection"):
            self.query_one(f"#{identifier}", Button).disabled = self._previewing or not self.marked
        for identifier in ("security-preset", "routine-preset"):
            self.query_one(f"#{identifier}", Button).disabled = self._previewing

    def _mark(self, selection: set[str]) -> None:
        table = self.query_one("#updates", DataTable)
        with self.batch_update():
            changed = self.marked ^ selection
            self.marked = selection
            for key in changed.intersection(self._displayed):
                table.update_cell(key, "chosen", Text(self._marker(key)))
            self._sync_selection()
        self._set_selection_status()

    def action_toggle_tier(self) -> None:
        if self._previewing:
            return
        if self._visible_tier == "all" or not (keys := self._visible_choices()):
            self._set_status("Choose a tier with eligible updates to select or clear it.")
            return
        self._mark(self.marked - keys if keys <= self.marked else self.marked | keys)

    def _use_preset(self, *, routine: bool) -> None:
        if self._previewing:
            return
        tiers = {Tier.T2_SECURITY, Tier.T3_UPDATES} if routine else {Tier.T2_SECURITY}
        choices = {
            key
            for key, item in self.items.items()
            if item.tier in tiers
            and _selectable(item)
            and (not routine or not item.impacts - {Impact.NONE})
        }
        if not choices:
            self._set_status("No updates match this preset. Your selection was kept.")
            return
        self._mark(choices)
        self._set_status("Preset selected. Inspect the packages and preview when ready.")

    def _set_selection_status(self) -> None:
        if self._can_apply():
            self._set_status("Inspect updates, mark packages, then preview the plan.")
        else:
            self._set_status(
                "Read-only session. Apply needs root and automatic profile detection.",
                read_only=True,
            )

    def _can_apply(self) -> bool:
        return (
            os.geteuid() == 0
            and self.args.profile in (None, "auto")
            and self.snapshot.context.config.profile == "auto"
        )

    def _marker(self, key: str) -> str:
        if not _selectable(self.items[key]):
            return "—"
        return "✓" if key in self.marked else "□"

    def _set_status(self, message: str, *, read_only: bool = False) -> None:
        status = self.query_one("#status", Static)
        status.set_class(read_only, "read-only")
        status.update(message)

    def _set_progress(self, message: str) -> None:
        self._set_status(message)
        self.query_one("#progress", LoadingIndicator).display = True

    def _inspect(self, key: str | None) -> None:
        message = _explain(self.items[key]) if key is not None else "No updates in this view."
        self.query_one("#detail", Static).update(message)

    def on_select_changed(self, event: Select.Changed) -> None:
        if isinstance(event.value, str):
            self._show_tier(event.value)
            self.query_one("#updates", DataTable).focus()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        key = event.row_key.value
        if key is not None and key in self._displayed:
            self._inspect(key)

    def action_toggle_mark(self) -> None:
        table = self.query_one("#updates", DataTable)
        if table.has_focus and 0 <= table.cursor_row < len(self._displayed):
            self._toggle_mark(self._displayed[table.cursor_row])

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        if event.row_key.value is not None and event.data_table.cursor_column == 0:
            self._toggle_mark(event.row_key.value)

    def _toggle_mark(self, key: str) -> None:
        if self._previewing or key not in self._displayed:
            return
        if not _selectable(self.items[key]):
            self._set_status("See the package details for why this update is unavailable here.")
            return
        self._mark(self.marked ^ {key})

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "preview":
            self.action_preview()
        elif event.button.id == "toggle-tier":
            self.action_toggle_tier()
        elif event.button.id == "clear-selection" and not self._previewing:
            self._mark(set())
        elif event.button.id in {"security-preset", "routine-preset"}:
            self._use_preset(routine=event.button.id == "routine-preset")

    def action_preview(self) -> None:
        if self._previewing or not self.marked:
            return
        selection = PlanSelection(
            tiers=frozenset(self.items[key].tier for key in self.marked),
            packages=frozenset(self.marked),
            defer_dashboard=self.snapshot.context.config.vendor_dashboard == "defer-platform",
        )
        self._previewing = True
        self._sync_selection()
        self._set_progress("Simulating the selected updates…")
        self.run_worker(self._review(selection), name="review-update-plan")

    async def _review(self, selection: PlanSelection) -> None:
        try:
            plan = await asyncio.to_thread(make_plan, self.snapshot, selection)
            download_size = await asyncio.to_thread(self._plan_download_size, plan)
            self.query_one("#progress", LoadingIndicator).display = False
            review = PlanReview(
                plan,
                can_apply=self._can_apply(),
                requested=selection.packages or frozenset(),
                download_size=download_size,
                reboot_pending=self.snapshot.report.reboot_required,
            )
            if not await self.push_screen_wait(review):
                self._set_status("Plan closed. No updates were applied.")
                return
            self._applying = True
            self._set_progress("Checking the approved plan again before applying…")
            await self._apply(plan, selection)
        except (UptriageError, OSError) as exc:
            self._last_exit = exc.exit_code if isinstance(exc, UptriageError) else 1
            self._set_status(str(exc))
        finally:
            self._applying = False
            self._previewing = False
            if self.is_running:
                self.query_one("#progress", LoadingIndicator).display = False
                self._sync_selection()

    def _plan_download_size(self, plan: Plan) -> str:
        sizes: list[int | None] = []
        for name, version in dict.fromkeys(
            pair for batch in plan.batches for pair in batch.packages
        ):
            item = self.items.get(name)
            update = (
                item.update
                if item is not None and item.update.candidate_version == version
                else self.snapshot.meta.update_for(name, version, Action.UPGRADE)
            )
            sizes.append(update.download_size if update is not None else None)
        return _format_download_size(sizes)

    async def _apply(self, plan: Plan, selection: PlanSelection) -> None:
        loop = asyncio.get_running_loop()

        def progress(message: str) -> None:
            with suppress(RuntimeError):
                loop.call_soon_threadsafe(self._set_progress, message)

        def approved(rebuilt: Plan) -> bool:
            return (
                rebuilt.batches == plan.batches
                and rebuilt.apt_lists_fingerprint == plan.apt_lists_fingerprint
                and rebuilt.host.profile_id == plan.host.profile_id
            )

        result = await asyncio.to_thread(
            perform_apply,
            self.args,
            approved,
            selected=selection,
            preview=plan,
            on_progress=progress,
        )
        self.exit(
            result.exit_code if result else 0,
            message=Text(result.detail if result else "No eligible updates to apply."),
        )

    async def action_quit(self) -> None:
        if self._applying:
            self._set_status("An update is in progress. Wait for the transaction to finish.")
            return
        self.exit(self._last_exit)
