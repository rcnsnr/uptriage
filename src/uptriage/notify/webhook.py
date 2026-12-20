"""Webhook channel: JSON POST with an event, optional hostname and the scan summary."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from uptriage.model import ScanReport
from uptriage.notify import http
from uptriage.notify.base import Event


def payload(event: Event, report: ScanReport, hostname: str | None) -> dict[str, Any]:
    host: dict[str, Any] = {
        "profile": report.host.profile_id,
        "device_class": report.host.device_class,
    }
    if hostname:
        host["hostname"] = hostname
    return {
        "event": event.name,
        "title": event.title,
        "message": event.message,
        "host": host,
        "summary": report.summary(),
    }


@dataclass
class Webhook:
    url: str
    headers_file: str = ""
    post: http.Post = field(default=http.post)
    name: str = "webhook"

    def send(self, event: Event, report: ScanReport, *, hostname: str | None) -> None:
        headers = {"Content-Type": "application/json"}
        if self.headers_file:
            for line in http.read_secret(self.headers_file).splitlines():
                key, sep, value = line.partition(":")
                if sep and key.strip():
                    headers[key.strip()] = value.strip()
        body = json.dumps(payload(event, report, hostname)).encode()
        self.post(self.url, body, headers)
