"""E-mail channel: SMTP with STARTTLS required by default."""

from __future__ import annotations

import smtplib
import ssl
from collections.abc import Callable
from dataclasses import dataclass, field
from email.message import EmailMessage

from uptriage.model import ScanReport
from uptriage.notify import http
from uptriage.notify.base import Event


@dataclass
class Email:
    to: str
    sender: str
    host: str
    port: int = 587
    starttls: bool = True
    username: str = ""
    password_file: str = ""
    factory: Callable[[str, int], smtplib.SMTP] = field(
        default=lambda host, port: smtplib.SMTP(host, port, timeout=10)
    )
    name: str = "email"

    def send(self, event: Event, report: ScanReport, *, hostname: str | None) -> None:
        message = EmailMessage()
        message["To"], message["From"] = self.to, self.sender
        message["Subject"] = "[uptriage] " + event.title + (f" ({hostname})" if hostname else "")
        message.set_content(event.message + "\n")
        last: OSError | None = None
        for _ in range(2):
            try:
                with self.factory(self.host, self.port) as smtp:
                    if self.starttls:
                        smtp.starttls(context=ssl.create_default_context())
                    if self.username:
                        smtp.login(self.username, http.read_secret(self.password_file))
                    smtp.send_message(message)
                return
            except smtplib.SMTPException as exc:
                last = OSError(f"SMTP error: {exc.__class__.__name__}")
            except OSError as exc:
                last = exc
        raise OSError(str(last))
