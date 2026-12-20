"""Notifications for headless use (plan 05 T4.2)."""

from __future__ import annotations

import ipaddress
from typing import Any
from urllib.parse import urlsplit

from uptriage.errors import ConfigError
from uptriage.notify.base import Channel, Event, NotifySettings, dispatch
from uptriage.notify.email import Email
from uptriage.notify.ntfy import Ntfy
from uptriage.notify.webhook import Webhook
from uptriage.util import log as log_util

log = log_util.get("notify")

__all__ = ["Channel", "Event", "NotifySettings", "build_channels", "dispatch"]


def _is_loopback(hostname: str | None) -> bool:
    if hostname in {"localhost", "localhost."}:
        return True
    try:
        return ipaddress.ip_address(hostname or "").is_loopback
    except ValueError:
        return False


def _warn_plain_http(kind: str, url: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme == "http" and not _is_loopback(parsed.hostname):
        log.warning(
            "%s URL uses plain http; tokens and notification content travel unencrypted", kind
        )


def build_channels(settings: NotifySettings) -> list[Channel]:
    """Channels with enough configuration to deliver; incomplete ones are skipped."""
    channels: list[Channel] = []
    table: dict[str, dict[str, Any]] = settings.channels
    if url := table.get("webhook", {}).get("url"):
        _warn_plain_http("webhook", str(url))
        channels.append(Webhook(str(url), str(table["webhook"].get("headers_file", ""))))
    ntfy = table.get("ntfy", {})
    if ntfy.get("topic"):
        server = str(ntfy.get("server", "https://ntfy.sh"))
        _warn_plain_http("ntfy", server)
        channels.append(
            Ntfy(
                server,
                str(ntfy["topic"]),
                str(ntfy.get("token_file", "")),
            )
        )
    email = table.get("email", {})
    if email.get("to"):
        if email.get("method", "smtp") != "smtp" or not email.get("smtp_host"):
            raise ConfigError('notify.email requires method = "smtp" and smtp_host')
        channels.append(
            Email(
                str(email["to"]),
                str(email.get("from", "uptriage@localhost")),
                str(email["smtp_host"]),
                int(email.get("smtp_port", 587)),
                email.get("starttls", True) is True,
                str(email.get("username", "")),
                str(email.get("password_file", "")),
            )
        )
    return channels
