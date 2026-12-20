"""Wait signal (ADR-026): how long an update candidate has been available.

Offline by default: the first date this host saw a candidate version is kept in the
state directory. The online part is opt-in (`[signals] online = true`) and sends only
the candidate package file URI to an allowlisted repository host (HEAD request) and,
with `forum = true`, a topic search for the package name and version. The signal
informs; it never blocks.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from uptriage.model import Classification
from uptriage.util import log as log_util

log = log_util.get("signals")

FIRST_SEEN_FILE = "first-seen.json"
CACHE_FILE = "signals-cache.json"
CACHE_TTL = timedelta(hours=24)
DEFAULT_HOSTS = (
    "archive.ubuntu.com",
    "security.ubuntu.com",
    "ports.ubuntu.com",
    "repo.download.nvidia.com",
    "developer.download.nvidia.com",
)
FORUM_SEARCH = "https://forums.developer.nvidia.com/search.json?q={query}"
_SAFE_TERM = re.compile(r"[A-Za-z0-9.+:~_-]+")

# fetch(method, url) -> (status, headers lower-cased, body bytes); raises OSError on failure.
Fetch = Callable[[str, str], tuple[int, dict[str, str], bytes]]


def candidate_key(item: Classification) -> str:
    return f"{item.update.name}={item.update.candidate_version}"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: dict[str, Any]) -> None:
    from uptriage.report.state import atomic_write

    atomic_write(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


def load_first_seen(directory: Path) -> dict[str, str]:
    raw = _read_json(directory / FIRST_SEEN_FILE)
    return {str(k): str(v) for k, v in raw.items() if isinstance(v, str)}


def record_first_seen(
    stored: dict[str, str], items: tuple[Classification, ...], today: date
) -> dict[str, str]:
    """Keep the first date for each current candidate; forget candidates that are gone."""
    return {
        key: stored.get(key, today.isoformat()) for key in sorted({candidate_key(i) for i in items})
    }


def age_days(first_seen: str, today: date) -> int | None:
    try:
        return max((today - date.fromisoformat(first_seen)).days, 0)
    except ValueError:
        return None


def with_extra(item: Classification, **values: str) -> Classification:
    extra = dict(item.update.extra)
    extra.update(values)
    return replace(item, update=replace(item.update, extra=tuple(sorted(extra.items()))))


def annotate_first_seen(
    items: tuple[Classification, ...], stored: dict[str, str], today: date
) -> tuple[Classification, ...]:
    result = []
    for item in items:
        seen = stored.get(candidate_key(item))
        days = age_days(seen, today) if seen else None
        result.append(
            with_extra(item, first_seen=seen, first_seen_days=str(days))
            if seen and days is not None
            else item
        )
    return tuple(result)


@dataclass(frozen=True, slots=True)
class OnlineSettings:
    enabled: bool = False
    forum: bool = False
    hosts: tuple[str, ...] = DEFAULT_HOSTS


class Cache:
    def __init__(self, path: Path | None, now: datetime) -> None:
        self._path, self._now = path, now
        self._data = _read_json(path) if path else {}

    def get(self, key: str) -> Any | None:
        entry: Any = self._data.get(key)
        try:
            stored = datetime.fromisoformat(entry["at"])
            if self._now - stored < CACHE_TTL:
                return entry["value"]
        except (KeyError, TypeError, ValueError):
            pass
        return None

    def put(self, key: str, value: Any) -> None:
        self._data[key] = {"at": self._now.isoformat(), "value": value}

    def save(self) -> None:
        if self._path is not None:
            _write_json(self._path, self._data)


def _last_modified(fetch: Fetch, uri: str, hosts: tuple[str, ...]) -> str | None:
    parsed = urlsplit(uri)
    if parsed.scheme != "https" or parsed.username or (parsed.hostname or "") not in hosts:
        return None
    status, headers, _ = fetch("HEAD", f"https://{parsed.hostname}{parsed.path}")
    value = headers.get("last-modified")
    if status != 200 or not value:  # noqa: PLR2004
        return None
    try:
        return parsedate_to_datetime(value).astimezone(UTC).date().isoformat()
    except (TypeError, ValueError):
        return None


def _forum_topics(fetch: Fetch, name: str, version: str) -> int | None:
    term = f"{name} {version}"
    if not all(_SAFE_TERM.fullmatch(part) for part in term.split()):
        return None
    status, _, body = fetch("GET", FORUM_SEARCH.format(query=quote(term)))
    if status != 200:  # noqa: PLR2004
        return None
    try:
        topics = json.loads(body).get("topics", [])
    except (ValueError, AttributeError):
        return None
    return len(topics) if isinstance(topics, list) else None


def annotate_online(
    items: tuple[Classification, ...],
    settings: OnlineSettings,
    fetch: Fetch,
    *,
    cache_path: Path | None,
    now: datetime,
) -> tuple[Classification, ...]:
    """Add publication date and forum topic count. Failures leave the candidate unchanged."""
    if not settings.enabled:
        return items
    cache = Cache(cache_path, now)
    result = []
    for item in items:
        values: dict[str, str] = {}
        uri = dict(item.update.extra).get("pool_uri")
        queries: list[tuple[str, str, Callable[[], str | int | None]]] = []
        if uri:
            queries.append(
                ("published", f"lm:{uri}", partial(_last_modified, fetch, uri, settings.hosts))
            )
        if settings.forum:
            name, version = item.update.name.split(":", 1)[0], item.update.candidate_version
            queries.append(
                (
                    "forum_topics",
                    f"forum:{name}={version}",
                    partial(_forum_topics, fetch, name, version),
                )
            )
        for label, key, run in queries:
            value = cache.get(key)
            if value is None:
                try:
                    value = run()
                except OSError as exc:
                    log.warning("wait signal lookup failed for %s: %s", item.update.name, exc)
                    continue
                if value is None:
                    continue
                cache.put(key, value)
            values[label] = str(value)
        result.append(with_extra(item, **values) if values else item)
    try:
        cache.save()
    except OSError as exc:
        log.warning("wait signal cache not saved: %s", exc)
    return tuple(result)


def describe(item: Classification) -> list[str]:
    """Human-readable wait-signal lines for `uptriage explain`."""
    extra = dict(item.update.extra)
    lines = []
    if "first_seen" in extra:
        lines.append(
            f"first seen on this host {extra['first_seen']} ({extra['first_seen_days']} day(s) ago)"
        )
    if "published" in extra:
        lines.append(f"published in the repository on {extra['published']}")
    if "forum_topics" in extra:
        lines.append(f"{extra['forum_topics']} NVIDIA forum topic(s) mention this version")
    return lines


def urllib_fetch(method: str, url: str) -> tuple[int, dict[str, str], bytes]:
    """HTTPS-only fetch with a 10 second timeout and one retry; no redirects off-host."""
    import urllib.error
    import urllib.request

    class SameHost(urllib.request.HTTPRedirectHandler):
        def redirect_request(  # type: ignore[no-untyped-def]
            self, req, fp, code, msg, headers, newurl
        ):
            if (
                urlsplit(newurl).scheme != "https"
                or urlsplit(newurl).hostname != urlsplit(req.full_url).hostname
            ):
                return None
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    if urlsplit(url).scheme != "https":
        raise OSError("only https lookups are allowed")
    opener = urllib.request.build_opener(SameHost)
    request = urllib.request.Request(  # noqa: S310
        url, method=method, headers={"User-Agent": "uptriage-wait-signal"}
    )
    last: Exception | None = None
    for _ in range(2):
        try:
            with opener.open(request, timeout=10) as response:
                return (
                    response.status,
                    {k.lower(): v for k, v in response.headers.items()},
                    response.read(1 << 20),
                )
        except urllib.error.HTTPError as exc:
            return exc.code, {}, b""
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = exc
    raise OSError(str(last))


def state_paths(directory: Path) -> tuple[Path, Path]:
    return directory / FIRST_SEEN_FILE, directory / CACHE_FILE


def can_write(directory: Path) -> bool:
    return os.geteuid() == 0 and directory.is_dir()
