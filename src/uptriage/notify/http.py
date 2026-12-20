"""HTTP delivery shared by the webhook and ntfy channels: 10 second timeout, one retry."""

from __future__ import annotations

import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from urllib.parse import urlsplit

Post = Callable[[str, bytes, Mapping[str, str]], None]


def read_secret(path: str) -> str:
    """Read a secret from a file; the value is never logged."""
    with open(path, encoding="utf-8") as handle:
        return handle.read().strip()


def post(url: str, body: bytes, headers: Mapping[str, str]) -> None:
    if urlsplit(url).scheme not in {"http", "https"}:
        raise ValueError("notification URLs must use http or https")
    request = urllib.request.Request(url, data=body, headers=dict(headers), method="POST")  # noqa: S310
    last: Exception | None = None
    for _ in range(2):
        try:
            with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
                if response.status < 400:  # noqa: PLR2004
                    return
                last = OSError(f"HTTP {response.status}")
        except urllib.error.HTTPError as exc:
            last = OSError(f"HTTP {exc.code}")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = exc
    raise OSError(str(last))
