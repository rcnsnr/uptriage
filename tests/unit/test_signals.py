"""Wait signal: offline first-seen by default, opt-in online lookups (ADR-026)."""

from __future__ import annotations

import json
import socket
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest

from uptriage import commands, signals
from uptriage.cli import main
from uptriage.context import Config, RunContext
from uptriage.model import (
    Action,
    Classification,
    HostSummary,
    PackageUpdate,
    Plane,
    ScanReport,
    Tier,
)

NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)
POOL = "https://ports.ubuntu.com/ubuntu-ports/pool/main/e/example/example_2.0_arm64.deb"


def _item(name: str = "example", version: str = "2.0", pool: str | None = POOL) -> Classification:
    extra = (("pool_uri", pool),) if pool else ()
    update = PackageUpdate(
        Plane.APT, name, version, installed_version="1.0", action=Action.UPGRADE, extra=extra
    )
    return Classification(update, Tier.T3_UPDATES, "TIER.TEST")


def _report(*items: Classification) -> ScanReport:
    return ScanReport(
        "test", "2026-12-20T00:00:00Z", HostSummary("generic", "generic", "u", "n", "6"), items
    )


def test_first_seen_is_kept_and_pruned() -> None:
    items = (_item(), _item("other", "3.0"))
    stored = signals.record_first_seen(
        {"example=2.0": "2026-12-10", "gone=1": "2026-01-01"}, items, date(2026, 12, 20)
    )
    assert stored == {"example=2.0": "2026-12-10", "other=3.0": "2026-12-20"}
    annotated = signals.annotate_first_seen(items, stored, date(2026, 12, 20))
    assert signals.describe(annotated[0]) == ["first seen on this host 2026-12-10 (10 day(s) ago)"]
    assert signals.describe(annotated[1])[0].endswith("(0 day(s) ago)")
    assert (
        signals.annotate_first_seen(items, {"example=2.0": "garbage"}, date(2026, 12, 20))[0]
        == items[0]
    )
    assert signals.age_days("2027-01-01", date(2026, 12, 20)) == 0


class Http:
    def __init__(
        self, responses: dict[str, tuple[int, dict[str, str], bytes]] | None = None
    ) -> None:
        self.responses = responses or {}
        self.calls: list[tuple[str, str]] = []

    def __call__(self, method: str, url: str) -> tuple[int, dict[str, str], bytes]:
        self.calls.append((method, url))
        if url not in self.responses:
            raise OSError("offline")
        return self.responses[url]


def test_online_lookup_uses_allowlisted_hosts_cache_and_survives_failures(tmp_path: Path) -> None:
    http = Http(
        {
            POOL: (200, {"last-modified": "Thu, 11 Dec 2025 08:00:00 GMT"}, b""),
            "https://forums.developer.nvidia.com/search.json?q=example%202.0": (
                200,
                {},
                json.dumps({"topics": [{}, {}, {}]}).encode(),
            ),
        }
    )
    settings = signals.OnlineSettings(True, True)
    cache = tmp_path / "cache.json"
    items = (
        _item(),
        _item("private", "1.0", "https://mirror.corp.example/pool/p.deb"),
        _item("nopool", pool=None),
    )
    result = signals.annotate_online(items, settings, http, cache_path=cache, now=NOW)
    extra = dict(result[0].update.extra)
    assert (extra["published"], extra["forum_topics"]) == ("2025-12-11", "3")
    assert "published" not in dict(result[1].update.extra)
    assert all("mirror.corp.example" not in url for _, url in http.calls)
    assert signals.describe(result[0])[-2:] == [
        "published in the repository on 2025-12-11",
        "3 NVIDIA forum topic(s) mention this version",
    ]
    before = len(http.calls)
    again = signals.annotate_online(
        items[:1], settings, http, cache_path=cache, now=NOW + timedelta(hours=1)
    )
    assert len(http.calls) == before and dict(again[0].update.extra)["published"] == "2025-12-11"
    later = signals.annotate_online(
        items[:1], settings, http, cache_path=cache, now=NOW + timedelta(days=2)
    )
    assert len(http.calls) > before and later[0] is not None
    offline = signals.annotate_online((_item(),), settings, Http(), cache_path=None, now=NOW)
    assert offline == (_item(),)


@pytest.mark.parametrize(
    "response",
    [(404, {}, b""), (200, {}, b""), (200, {"last-modified": "not a date"}, b"")],
)
def test_unusable_responses_add_nothing(response: tuple[int, dict[str, str], bytes]) -> None:
    http = Http({POOL: response})
    result = signals.annotate_online(
        (_item(),), signals.OnlineSettings(True), http, cache_path=None, now=NOW
    )
    assert result == (_item(),)


def test_forum_query_rejects_unsafe_terms_and_bad_bodies() -> None:
    assert signals._forum_topics(Http(), "bad name;rm", "1") is None
    for body in (b"not json", b'{"topics": 5}', b"[]"):
        http = Http(
            {"https://forums.developer.nvidia.com/search.json?q=example%201": (200, {}, body)}
        )
        assert signals._forum_topics(http, "example", "1") is None
    assert (
        signals._forum_topics(
            Http({"https://forums.developer.nvidia.com/search.json?q=example%201": (500, {}, b"")}),
            "example",
            "1",
        )
        is None
    )


def test_urllib_fetch_rejects_plain_http() -> None:
    with pytest.raises(OSError, match="only https"):
        signals.urllib_fetch("GET", "http://example.test/")


def _context(tmp_path: Path, **signals_config: object) -> RunContext:
    config = Config.from_dict({"report": {"state_dir": "/state"}, "signals": signals_config})
    return RunContext(False, config, tmp_path)


def test_default_config_makes_no_network_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("the wait signal must not use the network by default")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    fetch = Mock(side_effect=refuse)
    for options in ({}, {"online": False, "forum": True}, {"online": "yes"}):
        report = commands._with_signals(
            _report(_item()), _context(tmp_path, **options), record=False, fetch=fetch
        )
        assert report.updates == _report(_item()).updates
    fetch.assert_not_called()


def test_online_config_uses_fetch_and_records_first_seen(tmp_path: Path) -> None:
    state = tmp_path / "state"
    context = _context(tmp_path, online=True)
    http = Http({POOL: (200, {"last-modified": "Thu, 11 Dec 2025 08:00:00 GMT"}, b"")})
    report = commands._with_signals(_report(_item()), context, record=False, fetch=http)
    extra = dict(report.updates[0].update.extra)
    assert extra["published"] == "2025-12-11" and "first_seen" not in extra
    assert not state.exists()
    state.mkdir(mode=0o755)
    report = commands._with_signals(_report(_item()), context, record=True, fetch=Http())
    assert dict(report.updates[0].update.extra)["first_seen_days"] == "0"
    assert list(json.loads((state / "first-seen.json").read_text())) == ["example=2.0"]


def test_scan_json_carries_the_signal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state = tmp_path / "state"
    state.mkdir()
    (state / "first-seen.json").write_text(json.dumps({"example=2.0": "2026-12-01"}))
    snapshot = Mock(report=_report(_item()), context=_context(tmp_path))
    monkeypatch.setattr(commands, "gather_snapshot", Mock(return_value=snapshot))
    assert main(["scan", "--format", "json"]) == 10
    extra = json.loads(capsys.readouterr().out)["updates"][0]["extra"]
    assert extra["first_seen"] == "2026-12-01" and "first_seen_days" in extra
    assert main(["explain", "example"]) == 0
    assert "Wait signal    : first seen on this host 2026-12-01" in capsys.readouterr().out


def test_last_modified_lookup_preserves_a_nondefault_port() -> None:
    uri = "https://ports.ubuntu.com:8443/ubuntu-ports/pool/p.deb"
    http = Http({uri: (200, {"last-modified": "Thu, 11 Dec 2025 08:00:00 GMT"}, b"")})
    assert signals._last_modified(http, uri, ("ports.ubuntu.com",)) == "2025-12-11"
    assert http.calls == [("HEAD", uri)]
