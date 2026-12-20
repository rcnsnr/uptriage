"""Notification events, duplicate suppression and delivery (plan 05 T4.2).

Delivery problems are logged and never fail a scan.
"""

from __future__ import annotations

import hashlib
import json
import socket
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from uptriage.model import ScanReport, TrackState
from uptriage.report.summary import security_count
from uptriage.util import log as log_util

log = log_util.get("notify")

STATE_FILE = "notify-state.json"
ALL_EVENTS = (
    "security",
    "blocked",
    "reboot-required",
    "verify-failed",
    "off-track-change",
    "reboot-reminder",
)
DEFAULT_EVENTS = ("security", "blocked", "reboot-required", "verify-failed", "off-track-change")
_OFF_TRACK = (TrackState.AHEAD, TrackState.BEHIND, TrackState.TORN)


@dataclass(frozen=True, slots=True)
class Event:
    name: str
    title: str
    message: str
    digest: str
    priority: str = "default"  # default | high


@dataclass(frozen=True, slots=True)
class NotifySettings:
    events: tuple[str, ...] = DEFAULT_EVENTS
    min_interval_hours: int = 24
    include_hostname: bool = False
    reboot_reminder_days: int = 3
    channels: dict[str, dict[str, Any]] = field(default_factory=dict)

    @staticmethod
    def from_config(raw: dict[str, Any]) -> NotifySettings:
        table = raw.get("notify", {})
        events = table.get("events", list(DEFAULT_EVENTS))
        if not isinstance(events, list) or any(e not in ALL_EVENTS for e in events):
            from uptriage.errors import ConfigError

            raise ConfigError(f"notify.events must be a list of: {', '.join(ALL_EVENTS)}")
        channels = {
            name: dict(table[name])
            for name in ("webhook", "ntfy", "email")
            if isinstance(table.get(name), dict)
        }
        return NotifySettings(
            events=tuple(events),
            min_interval_hours=int(table.get("min_interval_hours", 24)),
            include_hostname=table.get("include_hostname", False) is True,
            reboot_reminder_days=int(table.get("reboot_reminder_days", 3)),
            channels=channels,
        )


class Channel(Protocol):
    name: str

    def send(self, event: Event, report: ScanReport, *, hostname: str | None) -> None: ...


def _digest(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:16]


def detect_events(
    report: ScanReport,
    state: dict[str, Any],
    settings: NotifySettings,
    now: datetime,
) -> list[Event]:
    """Events for this report; `state` is updated with the tracking values for the next run."""
    events: list[Event] = []
    if security := security_count(report):
        names = sorted(
            i.update.name
            for i in report.updates
            if "security" in i.flags or i.tier.value == "T2_SECURITY"
        )
        events.append(
            Event(
                "security",
                f"{security} security update(s) pending",
                "Pending: " + ", ".join(names[:10]) + (" ..." if len(names) > 10 else ""),  # noqa: PLR2004
                _digest(*names),
                "high",
            )
        )
    if blocked := sorted(g.gate_id for g in report.gates if g.blocking):
        events.append(
            Event(
                "blocked",
                "A safety gate blocks the update plan",
                "Blocking gates: " + ", ".join(blocked),
                _digest(*blocked),
                "high",
            )
        )
    if report.reboot_required:
        events.append(
            Event("reboot-required", "A reboot is required", "Run `uptriage preboot` first.", "r")
        )
        since = state.get("reboot_since") or now.isoformat()
        state["reboot_since"] = since
        if now - datetime.fromisoformat(since) >= timedelta(days=settings.reboot_reminder_days):
            events.append(
                Event(
                    "reboot-reminder",
                    "A reboot has been pending for days",
                    f"Pending since {since[:10]}. Run `uptriage preboot` first.",
                    "reminder",
                )
            )
    else:
        state.pop("reboot_since", None)
    track = report.host.vendor_track
    previous = state.get("vendor_track")
    if (
        previous is not None
        and previous != track.value
        and (track in _OFF_TRACK or TrackState(previous) in _OFF_TRACK)
    ):
        events.append(
            Event(
                "off-track-change",
                f"Vendor track changed to {track.value}",
                f"It was {previous}. {report.host.vendor_track_detail or ''}".strip(),
                _digest(previous, track.value),
            )
        )
    state["vendor_track"] = track.value
    return [event for event in events if event.name in settings.events]


def _load(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    # Valid JSON can still be semantically broken; treat such values as absent
    # rather than letting them crash the scan in detect_events.
    if (since := data.get("reboot_since")) is not None:
        try:
            datetime.fromisoformat(str(since))
        except ValueError:
            data.pop("reboot_since", None)
    if (track := data.get("vendor_track")) is not None:
        try:
            TrackState(str(track))
        except ValueError:
            data.pop("vendor_track", None)
    if not isinstance(data.get("events"), dict):
        data.pop("events", None)
    return data


def dispatch(
    report: ScanReport,
    channels: list[Channel],
    settings: NotifySettings,
    state_dir: Path,
    *,
    now: datetime | None = None,
    hostname: Callable[[], str] = socket.gethostname,
) -> list[str]:
    """Send new events to every channel and return the names that were sent."""
    from uptriage.report.state import atomic_write

    now = now or datetime.now(UTC)
    path = state_dir / STATE_FILE
    state = _load(path)
    sent_log: dict[str, Any] = state.setdefault("events", {})
    events = detect_events(report, state, settings, now)
    sent: list[str] = []
    interval = timedelta(hours=settings.min_interval_hours)
    for event in events:
        previous = sent_log.get(event.name, {})
        try:
            recent = now - datetime.fromisoformat(previous["at"]) < interval
        except (KeyError, TypeError, ValueError):
            recent = False
        if recent and previous.get("digest") == event.digest:
            continue
        delivered = False
        for channel in channels:
            try:
                channel.send(
                    event, report, hostname=hostname() if settings.include_hostname else None
                )
                delivered = True
            except (OSError, ValueError) as exc:
                log.warning("%s notification for %s failed: %s", channel.name, event.name, exc)
        if delivered:
            sent_log[event.name] = {"digest": event.digest, "at": now.isoformat()}
            sent.append(event.name)
    try:
        atomic_write(path, json.dumps(state, indent=2, sort_keys=True) + "\n")
    except OSError as exc:
        log.warning("notification state not saved: %s", exc)
    return sent
