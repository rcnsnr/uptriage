"""Trusted files used for plans and transaction records."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from uptriage.backends.system import FsRoot
from uptriage.errors import GateBlocked

STATE_DIRECTORY = "/var/lib/uptriage"
_RECORD_ID = re.compile(r"[a-z0-9][a-z0-9-]{7,79}")
_MAX_RECORD_SIZE = 4 * 1024 * 1024


def apt_lists_fingerprint(fs: FsRoot) -> str:
    """Bind a plan to the current APT lists and configuration."""
    digest = hashlib.sha256()
    files = {
        *fs.glob("/var/lib/apt/lists/*_InRelease"),
        *fs.glob("/var/lib/apt/lists/*_Release"),
        *fs.glob("/var/lib/apt/lists/*_Packages*"),
    }
    for path in sorted(files):
        try:
            info = path.stat()
        except FileNotFoundError:
            continue
        digest.update(f"{path.name}\0{info.st_size}\0{info.st_mtime_ns}\n".encode())
    for pattern in (
        "/etc/apt/apt.conf",
        "/etc/apt/apt.conf.d/*",
        "/etc/apt/preferences",
        "/etc/apt/preferences.d/*",
        "/etc/apt/sources.list",
        "/etc/apt/sources.list.d/*.list",
        "/etc/apt/sources.list.d/*.sources",
    ):
        for path in fs.glob(pattern):
            if path.is_file():
                digest.update(str(path.relative_to(fs.root)).encode())
                digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def package_state_fingerprint(fs: FsRoot) -> str:
    """Detect changes to installed versions, package holds, and automatic marks."""
    digest = hashlib.sha256(fs.path("/var/lib/dpkg/status").read_bytes())
    with suppress(FileNotFoundError):
        digest.update(fs.path("/var/lib/apt/extended_states").read_bytes())
    return digest.hexdigest()


def trusted_directory(path: Path, *, create: bool = True) -> Path:
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise GateBlocked(f"unsafe state directory {path}")
    return path


def write_text(path: Path, content: str) -> None:
    temporary: str | None = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as handle:
            temporary = handle.name
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary:
            Path(temporary).unlink(missing_ok=True)


def write_record(path: Path, data: dict[str, Any]) -> None:
    write_text(path, json.dumps(data, indent=2) + "\n")


def record_path(directory: Path, record_id: str, suffix: str = ".json") -> Path:
    if not _RECORD_ID.fullmatch(record_id):
        raise GateBlocked("invalid plan or transaction ID")
    return directory / (record_id + suffix)


def read_record(path: Path) -> dict[str, Any]:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(handle.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.geteuid()
                or info.st_mode & 0o022
                or info.st_size > _MAX_RECORD_SIZE
            ):
                raise GateBlocked(f"unsafe plan or transaction record {path}")
            data = json.loads(handle.read(_MAX_RECORD_SIZE + 1))
    except (OSError, ValueError) as exc:
        raise GateBlocked(f"cannot read plan or transaction record {path}") from exc
    if not isinstance(data, dict):
        raise GateBlocked(f"invalid plan or transaction record {path}")
    return data
