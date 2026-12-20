"""HTTP delivery shared by the webhook and ntfy channels: 10 second timeout, one retry."""

from __future__ import annotations

import os
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from urllib.parse import urlsplit

from uptriage.util.net import no_redirect_opener

Post = Callable[[str, bytes, Mapping[str, str]], None]


def read_secret(path: str) -> str:
    """Read a secret from a file; the value is never logged.

    When running as root the file must look like the documented secret storage:
    owned by root, not writable by anyone else and with no world access — the
    same posture the configuration loader enforces. Group-readable files stay
    allowed because group sharing is a deliberate administrator design.
    """
    info = os.stat(path)
    problem = _secret_problem(info.st_uid, info.st_mode, os.geteuid())
    if problem:
        raise ValueError(f"{path}: {problem}")
    with open(path, encoding="utf-8") as handle:
        return handle.read().strip()


def _secret_problem(st_uid: int, st_mode: int, euid: int) -> str | None:
    if euid != 0:
        return None
    if st_uid != 0:
        return "not owned by root; refusing to use the secret as root"
    if st_mode & 0o022:
        return "group/world-writable; refusing to use the secret"
    if st_mode & 0o007:
        return "accessible by other users; refusing to use the secret"
    return None


def post(url: str, body: bytes, headers: Mapping[str, str]) -> None:
    if urlsplit(url).scheme not in {"http", "https"}:
        raise ValueError("notification URLs must use http or https")
    # Redirects are never followed: a redirect must never receive the
    # Authorization token or the payload (uptriage.util.net).
    opener = no_redirect_opener()
    request = urllib.request.Request(url, data=body, headers=dict(headers), method="POST")  # noqa: S310
    last: Exception | None = None
    for _ in range(2):
        try:
            with opener.open(request, timeout=10) as response:
                if response.status < 400:  # noqa: PLR2004
                    return
                last = OSError(f"HTTP {response.status}")
        except urllib.error.HTTPError as exc:
            last = OSError(f"HTTP {exc.code}")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = exc
    raise OSError(str(last))
