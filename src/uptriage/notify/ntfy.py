"""ntfy channel: plain-text POST with title and priority headers."""

from __future__ import annotations

from dataclasses import dataclass, field

from uptriage.model import ScanReport
from uptriage.notify import http
from uptriage.notify.base import Event

PRIORITIES = {"default": "3", "high": "4"}


@dataclass
class Ntfy:
    server: str
    topic: str
    token_file: str = ""
    post: http.Post = field(default=http.post)
    name: str = "ntfy"

    def send(self, event: Event, report: ScanReport, *, hostname: str | None) -> None:
        headers = {
            "Title": event.title + (f" ({hostname})" if hostname else ""),
            "Priority": PRIORITIES.get(event.priority, "3"),
            "Tags": f"uptriage,{event.name}",
        }
        if self.token_file:
            headers["Authorization"] = f"Bearer {http.read_secret(self.token_file)}"
        self.post(f"{self.server.rstrip('/')}/{self.topic}", event.message.encode(), headers)
