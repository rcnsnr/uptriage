"""Shared HTTP redirect handling that never leaks credentials to another host.

urllib's default redirect handling copies custom headers — including an
Authorization bearer token — to whatever host a redirect points at. Credentials
and payloads must stay with the host they were configured for, so redirects are
followed only within the exact same host.
"""

from __future__ import annotations

import urllib.request
from urllib.parse import urlsplit


class SameHostRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects only within the original host and allowed schemes."""

    def __init__(self, schemes: tuple[str, ...] = ("http", "https")) -> None:
        super().__init__()
        self._schemes = frozenset(schemes)

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        target = urlsplit(newurl)
        if target.scheme not in self._schemes:
            return None
        if target.hostname != urlsplit(req.full_url).hostname:
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def same_host_opener(schemes: tuple[str, ...] = ("http", "https")) -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(SameHostRedirect(schemes))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow redirects.

    POST payloads cannot be re-sent safely: urllib drops the body on 301/302/303
    (leaving a useless GET that still carries the Authorization header) and
    refuses 307/308 outright. For notification endpoints a redirect is therefore
    a delivery failure the user must fix in the configuration, not something to
    follow.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


def no_redirect_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(NoRedirect)
