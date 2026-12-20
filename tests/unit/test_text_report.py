"""Human-readable scan report rendering."""

from __future__ import annotations

import pytest

from uptriage.model import (
    Action,
    Classification,
    HostSummary,
    Impact,
    PackageUpdate,
    Plane,
    ScanReport,
    Tier,
    TrackState,
)
from uptriage.report import text


def _item(
    name: str,
    tier: Tier,
    *,
    impacts: frozenset[Impact] = frozenset(),
    flags: frozenset[str] = frozenset(),
    reasons: tuple[str, ...] = ("reason",),
    installed: str | None = "1.0",
) -> Classification:
    update = PackageUpdate(
        Plane.APT, name, "2.0", installed_version=installed, action=Action.UPGRADE
    )
    return Classification(update, tier, "TIER.TEST", impacts, reasons, flags)


def _report(**host: object) -> ScanReport:
    summary = HostSummary(
        "gb10-dgxos",
        "gb10",
        "ubuntu",
        "noble",
        "7.0.0-1025-nvidia",
        **host,  # type: ignore[arg-type]
    )
    return ScanReport(
        "test",
        "2026-12-20T00:00:00Z",
        summary,
        updates=(
            _item("zz-ordinary", Tier.T3_UPDATES, reasons=()),
            _item(
                "linux-image-nvidia",
                Tier.T0_PLATFORM,
                impacts=frozenset({Impact.REBOOT, Impact.NONE}),
                flags=frozenset({"driver_branch_change", "not-shown"}),
            ),
            _item("vendor-tool", Tier.T1_VENDOR, flags=frozenset({"from_cuda_repo"})),
            _item("aa-ordinary", Tier.T3_UPDATES, installed=None),
        ),
        simulation_notes=("Full APT simulation includes 1 removal(s).",),
    )


def test_render_groups_tiers_with_impacts_flags_and_reasons() -> None:
    report = _report(
        product="GX10",
        driver_version="595.10",
        driver_branch=595,
        driver_source="ubuntu-restricted",
        vendor_track=TrackState.AHEAD,
        vendor_track_detail="ahead of OTA2610",
        headless=True,
        dashboard_present=True,
        dashboard_active=False,
    )
    lines = text.render(report, color="never").splitlines()
    assert lines[:4] == [
        "uptriage scan — GX10 (gb10-dgxos)",
        "  kernel 7.0.0-1025-nvidia · driver 595.10 (branch 595, ubuntu-restricted)"
        " · vendor track AHEAD — ahead of OTA2610 · headless",
        "  dashboard inactive",
        "",
    ]
    platform = lines.index("T0 Platform (kernel/driver — never automatic) (1)")
    assert lines[platform + 1].split() == [
        "linux-image-nvidia",
        "1.0",
        "->",
        "2.0",
        "[REBOOT]",
        "(driver_branch_change)",
        "—",
        "reason",
    ]
    assert lines.index("T1 Vendor (NVIDIA repos — deferred to Dashboard) (1)") > platform
    updates = lines.index("T3 Updates (Ubuntu) (2)")
    assert lines[updates + 1].split() == ["aa-ordinary", "-", "->", "2.0", "—", "reason"]
    assert lines[updates + 2].split() == ["zz-ordinary", "1.0", "->", "2.0"]
    assert lines[-3] == (
        "total 4 update(s) — flags: off_vendor_track, platform_pending, updates_pending,"
        " vendor_pending"
    )
    assert lines[-2] == "  Full APT simulation includes 1 removal(s)."
    assert lines[-1].startswith("next: uptriage explain <package> for details; uptriage plan")


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        (
            {},
            "  kernel 7.0.0-1025-nvidia · driver — (no loaded NVIDIA module reported)"
            " · vendor track — (vendor OTA recipes were not evaluated)"
            " · session — (default systemd target unreadable)",
        ),
        (
            {"headless": False, "vendor_track": TrackState.NOT_APPLICABLE},
            "  kernel 7.0.0-1025-nvidia · driver — (no loaded NVIDIA module reported)"
            " · vendor track NOT_APPLICABLE",
        ),
    ],
)
def test_render_marks_unknown_driver_and_session(host: dict[str, object], expected: str) -> None:
    lines = text.render(_report(**host), color="never").splitlines()
    assert lines[0] == "uptriage scan — gb10 (gb10-dgxos)"
    assert lines[1] == expected
    assert lines[2] == ""


@pytest.mark.parametrize(
    ("active", "state"), [(True, "active"), (None, "— (service state unreadable)")]
)
def test_render_dashboard_state(active: bool | None, state: str) -> None:
    rendered = text.render(_report(dashboard_present=True, dashboard_active=active), color="never")
    assert f"  dashboard {state}\n" in rendered


def test_render_filters_tiers_and_reports_nothing_pending() -> None:
    filtered = text.render(_report(), color="never", tier_filter={"T1"})
    assert "T1 Vendor" in filtered and "T3 Updates" not in filtered
    empty = ScanReport("test", "now", HostSummary("generic", "generic", "ubuntu", "noble", "6.8"))
    lines = text.render(empty, color="never").splitlines()
    assert lines[-1] == "total 0 update(s) — nothing pending"


def test_color_modes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NO_COLOR", raising=False)
    colored = text.render(_report(), color="always")
    assert "\033[31m\033[1mT0 Platform" in colored
    assert "\033[33m\033[1mT1 Vendor" in colored
    assert "\033[32m\033[1mT3 Updates" in colored
    monkeypatch.setattr(text.sys.stdout, "isatty", lambda: False)
    assert "\033[" not in text.render(_report(), color="auto")
    monkeypatch.setenv("NO_COLOR", "")
    assert "\033[" not in text.render(_report(), color="always")


def test_unreadable_host_values_always_carry_a_reason() -> None:
    lines = text.render(_report(dashboard_present=True), color="never").splitlines()[1:3]
    assert "?" not in "".join(lines)
    for line in lines:
        for part in line.split("—")[1:]:
            assert part.startswith(" ("), line
