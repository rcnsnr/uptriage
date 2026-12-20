"""Notifications for headless use (plan 05 T4.2)."""

from __future__ import annotations

from typing import Any

from uptriage.errors import ConfigError
from uptriage.notify.base import Channel, Event, NotifySettings, dispatch
from uptriage.notify.email import Email
from uptriage.notify.ntfy import Ntfy
from uptriage.notify.webhook import Webhook

__all__ = ["Channel", "Event", "NotifySettings", "build_channels", "dispatch"]


def build_channels(settings: NotifySettings) -> list[Channel]:
    """Channels with enough configuration to deliver; incomplete ones are skipped."""
    channels: list[Channel] = []
    table: dict[str, dict[str, Any]] = settings.channels
    if url := table.get("webhook", {}).get("url"):
        channels.append(Webhook(str(url), str(table["webhook"].get("headers_file", ""))))
    ntfy = table.get("ntfy", {})
    if ntfy.get("topic"):
        channels.append(
            Ntfy(
                str(ntfy.get("server", "https://ntfy.sh")),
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
