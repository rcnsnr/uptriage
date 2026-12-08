#!/usr/bin/python3
"""Remove device and contributor identifiers from text fixtures."""

from __future__ import annotations

import argparse
import ipaddress
import json
import re
import sys
from pathlib import Path

HOSTNAME = "uptriage-host"
EMAIL = "user@example.com"
MAC = "00:00:00:00:00:00"
UUID = "00000000-0000-0000-0000-000000000000"
DEVICE_ID = "0" * 40
REDACTED = "REDACTED"
_SERIAL_KEY = re.compile(r"(?:^|[\W_])serial(?:[\W_]*(?:number|num|no))?$", re.I)
_SERIAL_FILES = frozenset({"board_serial", "chassis_serial", "product_serial", "product_uuid"})
_SERIAL_LINE = re.compile(
    r"""(?im)^[ \t]*["']?(?:[\w-]*[_-])?serial(?:[ _-]+(?:number|num|no))?["']?"""
    r"[ \t]*[:=][^\r\n]*(?:\r?\n|$)"
)
_USER_PATH = re.compile(r"(/(?:home|Users)/)[^/\s\"'<>]+")
_USER_AT_HOST = re.compile(r"(?<![\w.+-])[\w.+-]+@[a-z0-9][a-z0-9.-]*[a-z0-9]", re.I)
_REQUESTED_BY = re.compile(r"(?im)^(?P<key>\s*Requested-By[ \t]*:[ \t]*)[^\r\n]*")
_HOST_FIELD = re.compile(
    r"""(?im)^([ \t]*["']?(?:host[-_]?name|computer[-_]?name)["']?[ \t]*[:=][ \t]*["']?)"""
    r"""[^"' \t\r\n,]+"""
)
_UNAME_HOST = re.compile(r"(?m)^(Linux +)\S+(?= +\d+\.\d+\.\d+\S*)")
_URL_CREDENTIALS = re.compile(r"(?i)([a-z][a-z0-9+.-]*://)[^/\s\"'<>@]+@")
_SECRET_FIELD = re.compile(
    r"""(?i)(\b(?:password|passphrase|access[_-]?token|api[_-]?key|secret)"""
    r"""["']?[ \t]*[:=][ \t]*["']?)[^"'&\s,}]+"""
)
_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
    re.S,
)
_UUID = re.compile(r"(?i)\b(gpu-)?[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b")
_MAC = re.compile(r"(?i)(?<![\w:])(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}(?![\w:])")
_DEVICE_ID = re.compile(r"(?i)\b[0-9a-f]{40}\b")
_HEX_SECRET = re.compile(r"(?i)\b[0-9a-f]{32,}\b")
_BASE64 = re.compile(r"(?<![\w+/])([A-Za-z0-9+/]{32,}={0,2})(?![\w+/])")
_NUMERIC_SERIAL = re.compile(r"(?<![\w.])\d{13,}(?![\w.])")
_IPV4 = re.compile(r"(?<![\w.])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![\w.])")
_IPV6 = re.compile(r"(?i)(?<![\w:])(?:[0-9a-f]*:){2,}[0-9a-f]*(?:\.[0-9]{1,3}){0,3}(?![\w:.])")


def _redact_ip(match: re.Match[str]) -> str:
    try:
        address = ipaddress.ip_address(match.group())
    except ValueError:
        return match.group()
    return "192.0.2.1" if isinstance(address, ipaddress.IPv4Address) else "2001:db8::1"


def _redact_base64(match: re.Match[str]) -> str:
    value = match.group()
    if (
        any(char.islower() for char in value)
        and any(char.isupper() for char in value)
        and any(char.isdigit() for char in value)
    ):
        return REDACTED
    return value


class Sanitizer:
    def __init__(self, *, hostname: str = "", username: str = "") -> None:
        self._hostname = self._identity_pattern(hostname, HOSTNAME)
        self._username = self._identity_pattern(username, "user")

    @staticmethod
    def _identity_pattern(value: str, replacement: str) -> re.Pattern[str] | None:
        if not value or value.casefold() == replacement.casefold():
            return None
        return re.compile(rf"(?<![\w.-]){re.escape(value)}(?![\w.-])", re.I)

    def text(self, value: str) -> str:
        value = _SERIAL_LINE.sub("", value)
        value = _REQUESTED_BY.sub(r"\g<key>user (1000)", value)
        value = _HOST_FIELD.sub(r"\g<1>uptriage-host", value)
        value = _UNAME_HOST.sub(r"\g<1>uptriage-host", value)
        value = _USER_PATH.sub(r"\g<1>user", value)
        value = _URL_CREDENTIALS.sub(r"\1", value)
        value = _USER_AT_HOST.sub(EMAIL, value)
        if self._hostname:
            value = self._hostname.sub(HOSTNAME, value)
        if self._username:
            value = self._username.sub("user", value)
        value = _PRIVATE_KEY.sub(REDACTED, value)
        value = _SECRET_FIELD.sub(r"\g<1>REDACTED", value)
        value = _UUID.sub(lambda match: ("GPU-" if match.group(1) else "") + UUID, value)
        value = _DEVICE_ID.sub(DEVICE_ID, value)
        value = _HEX_SECRET.sub(
            lambda match: DEVICE_ID if match.group() == DEVICE_ID else REDACTED, value
        )
        value = _BASE64.sub(_redact_base64, value)
        value = _MAC.sub(MAC, value)
        value = _IPV6.sub(_redact_ip, value)
        value = _IPV4.sub(_redact_ip, value)
        return _NUMERIC_SERIAL.sub(
            lambda match: DEVICE_ID if match.group() == DEVICE_ID else REDACTED, value
        )

    def json_data(self, value: object) -> object:
        if isinstance(value, dict):
            output: dict[str, object] = {}
            for key, item in value.items():
                name = str(key)
                if _SERIAL_KEY.search(name) or name.casefold() == "product_uuid":
                    continue
                output[self.text(name)] = self._json_member(name, item)
            return output
        if isinstance(value, list):
            return [self.json_data(item) for item in value]
        if isinstance(value, tuple):
            return tuple(self.json_data(item) for item in value)
        if isinstance(value, str):
            return self.text(value)
        return value

    def _json_member(self, key: str, value: object) -> object:
        if isinstance(value, str):
            field = key.casefold().replace("-", "_")
            if field in {"hostname", "host_name", "computer_name"}:
                return HOSTNAME
            if field in {"user", "username", "user_name", "requested_by"}:
                return "user"
            if field in {"password", "passphrase", "access_token", "api_key", "secret"}:
                return REDACTED
        return self.json_data(value)


def _sanitize_file(path: Path, sanitizer: Sanitizer) -> bool:
    original = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        data = json.loads(original)
        sanitized = sanitizer.json_data(data)
        if sanitized == data:
            return False
        path.write_text(json.dumps(sanitized, indent=2) + "\n", encoding="utf-8")
        return True
    cleaned = HOSTNAME + "\n" if path.name == "hostname" else sanitizer.text(original)
    if cleaned == original:
        return False
    path.write_text(cleaned, encoding="utf-8")
    return True


def sanitize_tree(root: Path, sanitizer: Sanitizer, *, check: bool) -> list[str]:
    """Check that a fixture can be shared, returning only redacted diagnostics."""
    findings = []
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        safe_name = sanitizer.text(name)
        if path.is_symlink() or name != safe_name:
            findings.append(f"{safe_name}: unsafe fixture path")
        elif path.is_file() and _file_needs_work(path, sanitizer, check=check):
            findings.append(f"{safe_name}: fixture needs sanitization")
    return findings


def _file_needs_work(path: Path, sanitizer: Sanitizer, *, check: bool) -> bool:
    if path.name in _SERIAL_FILES:
        if not check:
            path.unlink()
        return check
    try:
        if not check:
            _sanitize_file(path, sanitizer)
            return False
        original = path.read_text(encoding="utf-8")
        if path.suffix == ".json":
            content = json.loads(original)
            return content != sanitizer.json_data(content)
        if path.name == "hostname":
            return original.strip() != HOSTNAME
        return original != sanitizer.text(original)
    except (ValueError, OSError):
        return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="report issues without modifying files"
    )
    parser.add_argument("--hostname", default="", help="additional device hostname to replace")
    parser.add_argument("--username", default="", help="additional local user name to replace")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    if not args.directory.is_dir() or args.directory.is_symlink():
        parser.error("fixture directory must be a real directory")
    sanitizer = Sanitizer(hostname=args.hostname, username=args.username)
    findings = sanitize_tree(args.directory, sanitizer, check=args.check)
    for finding in findings:
        print(f"sanitize: {finding}", file=sys.stderr)
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
