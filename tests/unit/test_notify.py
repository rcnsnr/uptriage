"""Notification events, suppression and channels (T4.2); no real network anywhere."""

from __future__ import annotations

import json
import logging
import smtplib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from uptriage import notify
from uptriage.errors import ConfigError
from uptriage.model import (
    Classification,
    GateResult,
    HostSummary,
    PackageUpdate,
    Plane,
    ScanReport,
    Severity,
    Tier,
    TrackState,
)
from uptriage.notify import http
from uptriage.notify.base import DEFAULT_EVENTS, NotifySettings, detect_events, dispatch
from uptriage.notify.email import Email
from uptriage.notify.ntfy import Ntfy
from uptriage.notify.webhook import Webhook, payload

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


def _report(
    *,
    security: bool = False,
    blocked: bool = False,
    reboot: bool = False,
    track: TrackState = TrackState.ON_TRACK,
) -> ScanReport:
    updates: tuple[Classification, ...] = ()
    if security:
        updates = (
            Classification(
                PackageUpdate(Plane.APT, "test-libssl", "3.0.1", arch="arm64"),
                Tier.T2_SECURITY,
                "RULE.ORIGIN.SECURITY",
                flags=frozenset({"security"}),
            ),
        )
    gates: tuple[GateResult, ...] = ()
    if blocked:
        gates = (GateResult("G-TEST", Severity.CRITICAL, True, ("pkg",), "test gate"),)
    return ScanReport(
        "0.3.0",
        NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
        HostSummary("gb10-dgxos", "gb10", "ubuntu", "noble", "6.11.0", vendor_track=track),
        updates,
        gates,
        reboot_required=reboot,
    )


def _settings(**overrides) -> NotifySettings:
    base = {
        "events": ("security", "blocked", "reboot-required", "verify-failed", "off-track-change"),
        "min_interval_hours": 24,
        "include_hostname": False,
        "reboot_reminder_days": 3,
        "channels": {},
    }
    return NotifySettings(**(base | overrides))


def test_security_and_blocked_events_carry_digests() -> None:
    state: dict = {}
    events = detect_events(_report(security=True, blocked=True), state, _settings(), NOW)
    by_name = {event.name: event for event in events}
    assert set(by_name) == {"security", "blocked"}
    assert "test-libssl" in by_name["security"].message
    assert by_name["security"].priority == "high"
    assert "G-TEST" in by_name["blocked"].message
    assert by_name["security"].digest  # stable content digest, not empty


def test_reboot_events_and_reminder_after_three_days() -> None:
    state: dict = {}
    settings = _settings(events=(*DEFAULT_EVENTS, "reboot-reminder"))
    first = detect_events(_report(reboot=True), state, settings, NOW)
    assert [event.name for event in first] == ["reboot-required"]
    assert state["reboot_since"] == NOW.isoformat()
    later = detect_events(_report(reboot=True), state, settings, NOW + timedelta(days=4))
    assert {event.name for event in later} == {"reboot-required", "reboot-reminder"}
    cleared = detect_events(_report(reboot=False), state, settings, NOW + timedelta(days=5))
    assert cleared == [] and "reboot_since" not in state


def test_off_track_change_only_on_transition() -> None:
    state: dict = {}
    assert detect_events(_report(track=TrackState.ON_TRACK), state, _settings(), NOW) == []
    torn = detect_events(_report(track=TrackState.TORN), state, _settings(), NOW)
    assert [event.name for event in torn] == ["off-track-change"]
    assert "torn" in torn[0].title.lower()
    again = detect_events(_report(track=TrackState.TORN), state, _settings(), NOW)
    assert again == []  # no repeated event while the state does not change again
    back = detect_events(_report(track=TrackState.AHEAD), state, _settings(), NOW)
    assert [event.name for event in back] == ["off-track-change"]


def test_events_filtered_by_configuration() -> None:
    events = detect_events(_report(security=True), {}, _settings(events=("blocked",)), NOW)
    assert events == []


def test_settings_reject_unknown_events() -> None:
    with pytest.raises(ConfigError, match="notify.events"):
        NotifySettings.from_config({"notify": {"events": ["security", "bogus"]}})


def test_settings_parse_channels() -> None:
    settings = NotifySettings.from_config(
        {
            "notify": {
                "events": ["security"],
                "min_interval_hours": 12,
                "webhook": {"url": "https://example.invalid/hook"},
            }
        }
    )
    assert settings.min_interval_hours == 12
    assert settings.channels["webhook"]["url"] == "https://example.invalid/hook"


class _Recorder:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[tuple] = []
        self.fail = fail

    def __call__(self, url: str, body: bytes, headers) -> None:
        if self.fail:
            raise OSError("connection refused")
        self.calls.append((url, body, dict(headers)))


def _channel(name: str, fail: bool = False):
    recorder = _Recorder(fail)
    hook = Webhook("https://example.invalid/hook", post=recorder)
    hook.name = name
    return hook, recorder


def test_dispatch_sends_once_and_suppresses_repeats(tmp_path: Path) -> None:
    channel, recorder = _channel("webhook")
    report = _report(security=True)
    settings = _settings()
    first = dispatch(report, [channel], settings, tmp_path, now=NOW)
    assert first == ["security"] and len(recorder.calls) == 1
    again = dispatch(report, [channel], settings, tmp_path, now=NOW + timedelta(hours=2))
    assert again == [] and len(recorder.calls) == 1  # same digest inside the interval
    later = dispatch(report, [channel], settings, tmp_path, now=NOW + timedelta(hours=25))
    assert later == ["security"] and len(recorder.calls) == 2
    state = json.loads((tmp_path / "notify-state.json").read_text())
    assert state["events"]["security"]["at"]


def test_dispatch_resends_when_content_changes(tmp_path: Path) -> None:
    channel, recorder = _channel("webhook")
    settings = _settings()
    dispatch(_report(security=True), [channel], settings, tmp_path, now=NOW)
    report = _report(security=True, blocked=True)
    sent = dispatch(report, [channel], settings, tmp_path, now=NOW + timedelta(hours=1))
    assert sent == ["blocked"]  # new event, not suppressed; security repeat suppressed


def test_delivery_failure_never_raises_and_does_not_mark_sent(tmp_path: Path) -> None:
    failing, _ = _channel("failing", fail=True)
    working, recorder = _channel("webhook")
    report = _report(security=True)
    sent = dispatch(report, [failing], _settings(), tmp_path, now=NOW)
    assert sent == []  # not delivered anywhere -> retried on the next run
    sent = dispatch(report, [working], _settings(), tmp_path, now=NOW + timedelta(hours=1))
    assert sent == ["security"] and len(recorder.calls) == 1


def test_corrupt_state_file_is_tolerated(tmp_path: Path) -> None:
    (tmp_path / "notify-state.json").write_text("not json", encoding="utf-8")
    channel, recorder = _channel("webhook")
    sent = dispatch(_report(security=True), [channel], _settings(), tmp_path, now=NOW)
    assert sent == ["security"] and len(recorder.calls) == 1


def test_semantically_corrupt_state_degrades_to_empty(tmp_path: Path) -> None:
    # Valid JSON with broken values must behave like absent state, not crash
    # the scan through datetime/enum parsing inside detect_events.
    state = {"reboot_since": "not a date", "vendor_track": "NOT_A_STATE", "events": "x"}
    (tmp_path / "notify-state.json").write_text(json.dumps(state), encoding="utf-8")
    channel, recorder = _channel("webhook")
    sent = dispatch(_report(security=True), [channel], _settings(), tmp_path, now=NOW)
    assert sent == ["security"] and len(recorder.calls) == 1


def test_hostname_is_opt_in(tmp_path: Path) -> None:
    channel, recorder = _channel("webhook")
    settings = _settings(include_hostname=True)
    dispatch(
        _report(security=True),
        [channel],
        settings,
        tmp_path,
        now=NOW,
        hostname=lambda: "test-host",
    )
    body = json.loads(recorder.calls[0][1])
    assert body["host"]["hostname"] == "test-host"
    recorder.calls.clear()
    dispatch(
        _report(security=True, blocked=True),
        [channel],
        _settings(),
        tmp_path,
        now=NOW + timedelta(days=2),
        hostname=lambda: "test-host",
    )
    body = json.loads(recorder.calls[0][1])
    assert "hostname" not in body["host"]  # default: no hostname leaves the host


def test_build_channels_empty_without_configuration() -> None:
    assert notify.build_channels(_settings()) == []
    settings = NotifySettings.from_config(
        {
            "notify": {
                "webhook": {"url": "https://example.invalid/hook"},
                "ntfy": {"topic": "uptriage-test"},
            }
        }
    )
    assert [channel.name for channel in notify.build_channels(settings)] == ["webhook", "ntfy"]


def test_build_channels_rejects_incomplete_email() -> None:
    settings = NotifySettings.from_config({"notify": {"email": {"to": "ops@example.invalid"}}})
    with pytest.raises(ConfigError, match="smtp_host"):
        notify.build_channels(settings)


def test_webhook_payload_and_headers_file(tmp_path: Path) -> None:
    report = _report(security=True)
    event = notify.Event("security", "title", "message", "d")
    body = payload(event, report, None)
    assert body["event"] == "security"
    assert body["host"]["profile"] == "gb10-dgxos"
    assert body["summary"]["total"] == 1
    headers_file = tmp_path / "headers"
    headers_file.write_text("Authorization: Bearer test-token\nX-Broken line\n\n", encoding="utf-8")
    headers_file.chmod(0o600)
    recorder = _Recorder()
    hook = Webhook("https://example.invalid/hook", str(headers_file), post=recorder)
    hook.send(event, report, hostname=None)
    url, raw, headers = recorder.calls[0]
    assert url == "https://example.invalid/hook"
    assert headers["Authorization"] == "Bearer test-token"
    assert headers["Content-Type"] == "application/json"
    assert json.loads(raw)["event"] == "security"


def test_ntfy_headers_priority_and_token(tmp_path: Path) -> None:
    token = tmp_path / "token"
    token.write_text("tk_testsecret\n", encoding="utf-8")
    token.chmod(0o600)
    recorder = _Recorder()
    channel = Ntfy("https://ntfy.example.invalid/", "uptriage-test", str(token), post=recorder)
    event = notify.Event("security", "1 security update", "message", "d", "high")
    channel.send(event, _report(security=True), hostname="test-host")
    url, body, headers = recorder.calls[0]
    assert url == "https://ntfy.example.invalid/uptriage-test"
    assert headers["Priority"] == "4"
    assert headers["Authorization"] == "Bearer tk_testsecret"
    assert "test-host" in headers["Title"]
    assert body == b"message"


class _FakeSMTP:
    def __init__(self, host: str, port: int) -> None:
        self.host, self.port = host, port
        self.steps: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.steps.append("quit")

    def starttls(self, context=None) -> None:
        self.steps.append("starttls")

    def login(self, user: str, password: str) -> None:
        self.steps.append(f"login:{user}:{password}")

    def send_message(self, message) -> None:
        self.steps.append(f"send:{message['Subject']}")


def test_email_starttls_login_and_message(tmp_path: Path) -> None:
    password = tmp_path / "password"
    password.write_text("test-password\n", encoding="utf-8")
    password.chmod(0o600)
    created: list[_FakeSMTP] = []

    def factory(host: str, port: int) -> _FakeSMTP:
        created.append(_FakeSMTP(host, port))
        return created[-1]

    channel = Email(
        "ops@example.invalid",
        "uptriage@example.invalid",
        "smtp.example.invalid",
        username="uptriage",
        password_file=str(password),
        factory=factory,
    )
    event = notify.Event("security", "1 security update", "message", "d")
    channel.send(event, _report(security=True), hostname=None)
    smtp = created[0]
    assert smtp.host == "smtp.example.invalid"
    assert smtp.steps[0] == "starttls"
    assert "login:uptriage:test-password" in smtp.steps
    assert any(step.startswith("send:[uptriage] 1 security update") for step in smtp.steps)


def test_email_smtp_failure_is_oserror_without_secret() -> None:
    class _BrokenSMTP(_FakeSMTP):
        def starttls(self, context=None) -> None:
            raise smtplib.SMTPException("handshake failed")

    channel = Email("ops@x", "from@x", "smtp.x", factory=lambda h, p: _BrokenSMTP(h, p))
    with pytest.raises(OSError, match="SMTP error"):
        channel.send(notify.Event("t", "t", "m", "d"), _report(), hostname=None)


def test_plain_http_channel_urls_warn_except_loopback(caplog: pytest.LogCaptureFixture) -> None:
    settings = NotifySettings(
        channels={
            "webhook": {"url": "http://hooks.example.com/uptriage"},
            "ntfy": {"server": "http://127.0.0.1:8086", "topic": "t"},
        }
    )
    with caplog.at_level(logging.WARNING, logger="uptriage.notify"):
        notify.build_channels(settings)
    messages = [record.getMessage() for record in caplog.records]
    assert any("webhook URL uses plain http" in message for message in messages)
    assert not any("ntfy URL uses plain http" in message for message in messages)


def test_https_channel_urls_do_not_warn(caplog: pytest.LogCaptureFixture) -> None:
    settings = NotifySettings(channels={"ntfy": {"server": "https://ntfy.sh", "topic": "t"}})
    with caplog.at_level(logging.WARNING, logger="uptriage.notify"):
        notify.build_channels(settings)
    assert not caplog.records


def test_secret_permission_policy() -> None:
    secret = http._secret_problem
    assert secret(0, 0o100600, 1000) is None  # unprivileged callers are unchecked
    assert secret(1000, 0o100600, 0) == "not owned by root; refusing to use the secret as root"
    assert secret(0, 0o100620, 0) == "group/world-writable; refusing to use the secret"
    assert secret(0, 0o100604, 0) == "accessible by other users; refusing to use the secret"
    assert secret(0, 0o100600, 0) is None
    assert secret(0, 0o100640, 0) is None  # group sharing is a deliberate design


def test_read_secret_enforces_permissions_only_as_root(tmp_path: Path) -> None:
    target = tmp_path / "token"
    target.write_text("secret-value\n")
    target.chmod(0o600)
    assert http.read_secret(str(target)) == "secret-value"
    # As soon as ownership and permissions match the documented root storage the
    # same file reads fine as root too; the pure policy above covers the failures.
