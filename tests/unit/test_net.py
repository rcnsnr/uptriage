"""Credential-safe redirect handling shared by notifications and wait signals."""

from __future__ import annotations

import os
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

import pytest

from uptriage.notify.http import post, read_secret
from uptriage.util.net import SameHostRedirect, same_host_opener


def _req(url: str) -> urllib.request.Request:
    return urllib.request.Request(url)  # noqa: S310 - test-only, never opened


def test_redirects_stay_on_the_original_host() -> None:
    handler = SameHostRedirect()
    req = _req("https://ntfy.example/topic")
    assert handler.redirect_request(req, None, 302, "", {}, "https://evil.example/x") is None
    assert handler.redirect_request(req, None, 302, "", {}, "javascript:alert(1)") is None
    assert handler.redirect_request(req, None, 302, "", {}, "http://ntfy.example/x") is not None
    same = handler.redirect_request(req, None, 302, "", {}, "https://ntfy.example/other")
    assert same is not None and same.full_url == "https://ntfy.example/other"


def test_scheme_restrictions_are_enforced() -> None:
    handler = SameHostRedirect(schemes=("https",))
    req = _req("https://ports.ubuntu.com/pool/p.deb")
    assert handler.redirect_request(req, None, 302, "", {}, "http://ports.ubuntu.com/x") is None
    target = "https://ports.ubuntu.com/x"
    assert handler.redirect_request(req, None, 302, "", {}, target) is not None


class _Handler(BaseHTTPRequestHandler):
    log_entries: ClassVar[list[tuple[str, str, str | None]]] = []

    def log_message(self, format: str, *args: object) -> None:
        pass

    def _record_and_respond(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        type(self).log_entries.append((self.command, self.path, self.headers.get("Authorization")))
        if self.path == "/away":
            self.send_response(307)
            # "localhost" is a different host than "127.0.0.1" for the guard.
            self.send_header("Location", f"http://localhost:{self.server.server_port}/final")
            self.end_headers()
        elif self.path == "/same":
            self.send_response(307)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/final")
            self.end_headers()
        elif self.path == "/error":
            self.send_response(500)
            self.end_headers()
        else:
            self.send_response(200)
            self.end_headers()

    do_POST = _record_and_respond
    do_GET = _record_and_respond


@pytest.fixture
def server() -> object:
    _Handler.log_entries = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd
    httpd.shutdown()
    thread.join(timeout=5)


def test_post_never_sends_credentials_to_a_redirect_target(server: ThreadingHTTPServer) -> None:
    url = f"http://127.0.0.1:{server.server_port}/away"
    headers = {"Authorization": "Bearer secret-token"}
    with pytest.raises(OSError):
        post(url, b"payload", headers)
    paths = [path for _, path, _ in _Handler.log_entries]
    assert paths == ["/away"] * 2  # one retry; /final is never reached
    # The token legitimately goes to the configured host; the guard's job is that
    # the redirect target never even sees a request.
    assert all(auth == "Bearer secret-token" for _, _, auth in _Handler.log_entries)


def test_post_treats_even_same_host_redirects_as_failures(server: ThreadingHTTPServer) -> None:
    # POST bodies cannot be re-sent safely, so redirects are never followed;
    # the user must fix the endpoint in the configuration.
    url = f"http://127.0.0.1:{server.server_port}/same"
    with pytest.raises(OSError):
        post(url, b"payload", {"Authorization": "Bearer secret-token"})
    assert [path for _, path, _ in _Handler.log_entries] == ["/same", "/same"]


def test_opener_factory_builds_a_working_opener() -> None:
    opener = same_host_opener(schemes=("https",))
    handlers = getattr(opener, "handlers", [])
    assert any(isinstance(handler, SameHostRedirect) for handler in handlers)
    with pytest.raises(urllib.error.URLError):
        opener.open("http://127.0.0.1:1/unreachable", timeout=1)


def test_post_succeeds_on_a_direct_answer(server: ThreadingHTTPServer) -> None:
    url = f"http://127.0.0.1:{server.server_port}/final"
    post(url, b"payload", {})
    assert [path for _, path, _ in _Handler.log_entries] == ["/final"]


def test_post_retries_and_raises_on_http_errors(server: ThreadingHTTPServer) -> None:
    url = f"http://127.0.0.1:{server.server_port}/error"
    with pytest.raises(OSError, match="HTTP 500"):
        post(url, b"payload", {})
    assert [path for _, path, _ in _Handler.log_entries] == ["/error", "/error"]


def test_post_rejects_non_http_urls() -> None:
    with pytest.raises(ValueError, match="http or https"):
        post("file:///etc/passwd", b"payload", {})


def test_post_raises_after_retries_on_connection_failure() -> None:
    with pytest.raises(OSError):
        post("http://127.0.0.1:1/unreachable", b"payload", {})


def test_read_secret_refuses_an_unsafe_file_as_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "token"
    target.write_text("secret")
    if os.geteuid() == 0:
        os.chown(target, 65534, 65534)  # nobody: the file must not be root-owned
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    with pytest.raises(ValueError, match="not owned by root"):
        read_secret(str(target))
