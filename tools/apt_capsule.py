#!/usr/bin/python3
"""Capture or check an APT state capsule for device-free policy simulation.

A capsule holds the package database and APT configuration of one host, so a
disposable container can rebuild the same APT view without the device. The
capture reads files only and never runs APT or dpkg.
"""

from __future__ import annotations

import argparse
import base64
import fnmatch
import getpass
import json
import os
import platform
import re
import sys
import tarfile
import tempfile
import tomllib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "src"), str(REPO)]

from tools.sanitize import Sanitizer  # noqa: E402

from uptriage import __version__  # noqa: E402
from uptriage.backends import gpu as gpu_backend  # noqa: E402
from uptriage.backends import system as system_backend  # noqa: E402
from uptriage.backends.system import FsRoot  # noqa: E402
from uptriage.profiles import detect_profile, load_builtin_profiles  # noqa: E402

FORMAT = 1
MANIFEST = "capsule.toml"
DEFAULT_OUTPUT = Path.home() / "uptriage-capsules"
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
MACHINES = {"arm64": "aarch64", "amd64": "x86_64"}
MAX_TEXT_BYTES = 64 * 1024 * 1024
MAX_KEYRING_BYTES = 1024 * 1024
# Extraction resource caps; legitimate capsules stay far below these even
# with --with-lists because APT indexes compress well.
MAX_MEMBERS = 20_000
MAX_MEMBER_BYTES = 512 * 1024 * 1024
MAX_TOTAL_BYTES = 1024 * 1024 * 1024
MAX_RECIPE_BYTES = 1024 * 1024

# Text state copied after sanitization. Credentials in auth.conf(.d) are never read.
TEXT_FILES = (
    "/var/lib/dpkg/status",
    "/var/lib/apt/extended_states",
    "/etc/os-release",
    "/etc/dgx-release",
    "/etc/apt/sources.list",
    "/etc/apt/preferences",
    "/etc/apt/apt.conf",
)
TEXT_PATTERNS = (
    "/etc/apt/sources.list.d/*",
    "/etc/apt/preferences.d/*",
    "/etc/apt/apt.conf.d/*",
)
RECIPE_PATTERN = "/opt/nvidia/spark-ota-check/metadata/*.json"
# Public key material copied byte for byte after an OpenPGP public-key check.
KEYRING_PATTERNS = (
    "/etc/apt/trusted.gpg",
    "/etc/apt/trusted.gpg.d/*",
    "/etc/apt/keyrings/*",
)
KEYRING_DIRECTORIES = ("/usr/share/keyrings/", "/etc/apt/keyrings/", "/etc/apt/trusted.gpg.d/")
LISTS = "/var/lib/apt/lists"
EXCLUDED = ("etc/apt/auth.conf", "etc/apt/auth.conf.d")

# Path classes inside a capsule's root/ directory.
SANITIZED_PATHS = (
    *(name.lstrip("/") for name in TEXT_FILES),
    *(pattern.lstrip("/") for pattern in TEXT_PATTERNS),
    RECIPE_PATTERN.lstrip("/"),
)
KEYRING_PATHS = ("usr/share/keyrings/*", *(pattern.lstrip("/") for pattern in KEYRING_PATTERNS))
LIST_PATHS = ("var/lib/apt/lists/*",)
MARKER_PATHS = (
    "boot/vmlinuz-*",
    "lib/modules/*/kernel/nvidia-*/nvidia.ko*",
    "lib/modules/*/updates/dkms/nvidia.ko*",
)
MARKER_DIRECTORIES = ("lib/modules/*",)
# Package identity fields must survive sanitization unchanged.
IDENTITY_FIELDS = frozenset(
    {"package", "version", "architecture", "status", "source", "auto-installed"}
)

_SIGNED_BY_ONELINE = re.compile(r"signed-by=([^\s\]]+)", re.I)
_SIGNED_BY_DEB822 = re.compile(r"(?im)^signed-by:[ \t]*(\S[^\n]*)[ \t]*$")
_DEB822_FIELD = re.compile(r"([A-Za-z0-9][A-Za-z0-9-]*):")
_ARMORED_PUBLIC = b"-----BEGIN PGP PUBLIC KEY BLOCK-----"
_PRIVATE_MARKER = re.compile(rb"PRIVATE KEY|SECRET KEY")


class CapsuleError(Exception):
    """The capsule cannot be written or used safely."""


@dataclass
class Capsule:
    """Files collected from one host, keyed by absolute host path."""

    text: dict[str, str] = field(default_factory=dict)
    binary: dict[str, bytes] = field(default_factory=dict)
    markers: set[str] = field(default_factory=set)
    marker_directories: set[str] = field(default_factory=set)
    host: dict[str, str] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)


def strip_fields(text: str, names: Iterable[str]) -> str:
    """Drop deb822 fields, including their continuation lines."""
    drop = {name.casefold() for name in names}
    output: list[str] = []
    skipping = False
    for line in text.splitlines(keepends=True):
        if line[:1] in {" ", "\t"} and line.strip():
            if not skipping:
                output.append(line)
            continue
        match = _DEB822_FIELD.match(line)
        skipping = bool(match and match.group(1).casefold() in drop)
        if not skipping:
            output.append(line)
    return "".join(output)


def _identity(text: str) -> list[tuple[str, str]]:
    fields: list[tuple[str, str]] = []
    for line in text.splitlines():
        match = _DEB822_FIELD.match(line)
        if match and match.group(1).casefold() in IDENTITY_FIELDS:
            fields.append((match.group(1).casefold(), line))
    return fields


def sanitize_package_state(name: str, text: str, sanitizer: Sanitizer) -> str:
    """Sanitize a dpkg or APT state file, refusing to alter package identities."""
    cleaned = sanitizer.text(text)
    before, after = _identity(text), _identity(cleaned)
    if before != after:
        changed = next(
            (old for old, new in zip(before, after, strict=False) if old != new), before[-1]
        )
        raise CapsuleError(
            f"{name}: sanitization would change a package identity field ({changed[0]}); "
            "capsule not written"
        )
    return cleaned


def _read_bytes(fs: FsRoot, name: str, limit: int) -> bytes | None:
    path = fs.path(name)
    try:
        if not path.is_file():
            return None
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
    except OSError:
        return None
    if len(data) > limit:
        raise CapsuleError(f"{name}: larger than {limit} bytes")
    return data


# Symlinked capture paths are followed only when the chain ends inside these
# trees. The common cases are keyrings linked into /usr/share/keyrings and
# /etc/os-release, which Ubuntu links to /usr/lib/os-release. Anything else
# (for example a sources file pointing at /etc/shadow) is skipped, because the
# sanitizer only redacts known patterns, not arbitrary file content.
SYMLINK_TARGET_PREFIXES = (
    "/etc/apt/",
    "/usr/share/keyrings/",
    "/opt/nvidia/",
    "/var/lib/apt/",
    "/var/lib/dpkg/",
)
SYMLINK_TARGET_FILES = ("/usr/lib/os-release",)


def _resolve_canonical(fs: FsRoot, name: str, *, limit: int = 16) -> str | None:
    """Resolve every symlink component of a host-logical path inside ``fs``.

    Intermediate directories are examined as well as the leaf: a symlinked
    directory must not smuggle the target outside the captured trees. Returns
    the canonical host-logical path, or None on loops or read errors.
    """
    current = os.path.normpath(name)
    for _ in range(limit):
        parts = [part for part in current.split("/") if part]
        prefix = ""
        rewritten = False
        for index, part in enumerate(parts):
            prefix = f"{prefix}/{part}"
            if not fs.path(prefix).is_symlink():
                continue
            try:
                raw = os.readlink(fs.path(prefix))
            except OSError:
                return None
            rest = "/".join(parts[index + 1 :])
            base = raw if raw.startswith("/") else os.path.join(os.path.dirname(prefix), raw)
            current = os.path.normpath(os.path.join(base, rest))
            rewritten = True
            break
        if not rewritten:
            return current
    return None


def _is_auth_path(name: str) -> bool:
    normalized = os.path.normpath(name)
    return normalized == "/etc/apt/auth.conf" or normalized.startswith("/etc/apt/auth.conf.d/")


def _read_capture(fs: FsRoot, name: str, limit: int, capsule: Capsule) -> bytes | None:
    """Read one file for the capsule; symlink targets must stay in well-known trees."""
    canonical = _resolve_canonical(fs, name)
    if canonical is None:
        capsule.skipped.append(f"{name}: unresolvable symlink chain")
        return None
    if _is_auth_path(canonical):
        # Enumeration never lists auth.conf(.d), and no symlink may smuggle it
        # in either — the sanitizer does not know how to redact credentials.
        capsule.skipped.append(f"{name}: resolves to APT credential storage")
        return None
    if canonical != os.path.normpath(name):
        allowed = canonical in SYMLINK_TARGET_FILES or canonical.startswith(SYMLINK_TARGET_PREFIXES)
        if not allowed:
            capsule.skipped.append(f"{name}: symlink outside the captured trees")
            return None
    return _read_bytes(fs, canonical, limit)


def _host_names(fs: FsRoot, patterns: Iterable[str]) -> Iterator[str]:
    for pattern in patterns:
        if "*" not in pattern:
            yield pattern
            continue
        for path in fs.glob(pattern):
            yield "/" + path.relative_to(fs.root).as_posix()


class _MalformedPackets(Exception):
    """Internal sentinel: the byte stream is not a well-formed packet chain."""


def _body_length(data: bytes, pos: int, tag_byte: int) -> tuple[int, int]:
    """Decode one OpenPGP packet body length (RFC 4880 section 4.2.2)."""
    size = len(data)
    if tag_byte & 0x40:  # new packet format
        if pos >= size:
            raise _MalformedPackets
        first = data[pos]
        pos += 1
        if first < 192:  # noqa: PLR2004 - one-octet length
            return first, pos
        if first < 224:  # noqa: PLR2004 - two-octet length
            if pos >= size:
                raise _MalformedPackets
            return ((first - 192) << 8) + data[pos] + 192, pos + 1
        if first != 255:  # noqa: PLR2004 - partial body length: streaming, not keyrings
            raise _MalformedPackets
        width = 4
    else:  # old packet format
        kind = tag_byte & 0x03
        if kind == 3:  # noqa: PLR2004 - indeterminate length type
            return size - pos, pos  # indeterminate length extends to the end
        width = (1, 2, 4)[kind]
    if pos + width > size:
        raise _MalformedPackets
    return int.from_bytes(data[pos : pos + width], "big"), pos + width


def _packet_tags(data: bytes) -> list[int] | None:
    """Walk an OpenPGP packet chain (RFC 4880 section 4.2) and return the tags.

    Only the framing is parsed — enough to skip packet bodies safely. Returns
    None for anything malformed, truncated or using partial (streaming) body
    lengths, which keyrings never carry.
    """
    try:
        tags: list[int] = []
        pos = 0
        while pos < len(data):
            tag_byte = data[pos]
            if not tag_byte & 0x80:
                return None
            length, body = _body_length(data, pos + 1, tag_byte)
            if body + length > len(data):
                return None
            tags.append((tag_byte & 0x3F) if tag_byte & 0x40 else (tag_byte >> 2) & 0x0F)
            pos = body + length
        return tags
    except _MalformedPackets:
        return None


def _dearmor(data: bytes) -> bytes | None:
    """Decode ASCII-armored OpenPGP data (RFC 4880 section 6); None if malformed."""
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        return None
    _, _, body = text.partition("\n\n")
    if not body:
        return None
    payload: list[str] = []
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("-----END PGP") or stripped.startswith("="):
            break
        payload.append(stripped)
    try:
        return base64.b64decode("".join(payload), validate=True)
    except ValueError:
        return None


def is_public_keyring(data: bytes) -> bool:
    """Accept armored or binary OpenPGP public keys; reject anything with a secret key.

    Keyrings are walked packet by packet — binary ones directly, armored ones
    after decoding: a secret-key or secret-subkey packet anywhere in the chain
    rejects the file, even hidden behind a valid leading public-key packet or
    inside an armor labelled public. Anything unparseable fails closed.
    """
    if _PRIVATE_MARKER.search(data):
        return False
    if data.lstrip().startswith(_ARMORED_PUBLIC):
        decoded = _dearmor(data.lstrip())
        if decoded is None:
            return False
        data = decoded
    tags = _packet_tags(data)
    if not tags or tags[0] != 6:  # noqa: PLR2004 - keyrings start with a public-key packet
        return False
    return not any(tag in (5, 7) for tag in tags)  # secret key/subkey packets


def signed_by_paths(text: str) -> set[str]:
    """Return keyring paths referenced by Signed-By in one-line or deb822 sources.

    The option is a list: comma-separated inside one-line brackets,
    whitespace-separated in deb822, and paths can be mixed with fingerprints
    (which never start with "/" and drop out here).
    """
    values: set[str] = set()
    for token in _SIGNED_BY_ONELINE.findall(text):
        values.update(token.split(","))
    for entry in _SIGNED_BY_DEB822.findall(text):
        values.update(entry.split())
    return {
        os.path.normpath(value)
        for value in values
        if value.startswith("/") and os.path.normpath(value).startswith(KEYRING_DIRECTORIES)
    }


def _collect_text(fs: FsRoot, capsule: Capsule, sanitizer: Sanitizer) -> None:
    for name in _host_names(fs, (*TEXT_FILES, *TEXT_PATTERNS)):
        data = _read_capture(fs, name, MAX_TEXT_BYTES, capsule)
        if data is None:
            continue
        text = data.decode("utf-8", errors="replace")
        if name == "/var/lib/dpkg/status":
            text = sanitize_package_state(name, strip_fields(text, {"Conffiles"}), sanitizer)
        elif name == "/var/lib/apt/extended_states":
            text = sanitize_package_state(name, text, sanitizer)
        else:
            text = sanitizer.text(text)
        capsule.text[name] = text
    for name in _host_names(fs, (RECIPE_PATTERN,)):
        data = _read_capture(fs, name, MAX_RECIPE_BYTES, capsule)
        if data is None:
            continue
        try:
            recipe = json.loads(data)
        except ValueError:
            capsule.skipped.append(f"{name}: not JSON")
            continue
        capsule.text[name] = json.dumps(sanitizer.json_data(recipe), indent=2) + "\n"


def _collect_keyrings(fs: FsRoot, capsule: Capsule) -> None:
    referenced: set[str] = set()
    for name, text in capsule.text.items():
        if name.startswith("/etc/apt/sources.list"):
            referenced |= signed_by_paths(text)
    present = set(_host_names(fs, KEYRING_PATTERNS))
    for name in sorted({*present, *referenced}):
        data = _read_capture(fs, name, MAX_KEYRING_BYTES, capsule)
        if data is None:
            # A Signed-By reference that resolves to nothing is an apt failure
            # waiting to happen; make it visible instead of silently skipping it.
            if name in referenced - present and not fs.path(name).exists():
                capsule.skipped.append(f"{name}: referenced by Signed-By but missing")
            continue
        if is_public_keyring(data):
            capsule.binary[name] = data
        else:
            capsule.skipped.append(f"{name}: not an OpenPGP public keyring")


def _collect_lists(fs: FsRoot, capsule: Capsule) -> None:
    directory = fs.path(LISTS)
    if not directory.is_dir():
        return
    for path in sorted(directory.iterdir()):
        if path.name == "lock" or path.is_symlink() or not path.is_file():
            continue
        data = _read_bytes(fs, f"{LISTS}/{path.name}", MAX_TEXT_BYTES * 4)
        if data is not None:
            capsule.binary[f"{LISTS}/{path.name}"] = data


def _collect_markers(fs: FsRoot, capsule: Capsule) -> None:
    for path in fs.glob("/boot/vmlinuz-*"):
        capsule.markers.add(f"/boot/{path.name}")
    for directory in fs.glob("/lib/modules/*"):
        if not directory.is_dir() or not directory.name[:1].isdigit():
            continue
        capsule.marker_directories.add(f"/lib/modules/{directory.name}")
        for pattern in ("kernel/nvidia-*/nvidia.ko*", "updates/dkms/nvidia.ko*"):
            for module in directory.glob(pattern):
                capsule.markers.add("/" + module.relative_to(fs.root).as_posix())


def native_architecture(status: str) -> str:
    """Return the dpkg package's architecture, which is the native one."""
    for paragraph in re.split(r"\n\s*\n", status):
        fields = dict(
            (match.group(1).casefold(), line.partition(":")[2].strip())
            for line in paragraph.splitlines()
            if (match := _DEB822_FIELD.match(line))
        )
        if fields.get("package") == "dpkg" and fields.get("architecture"):
            return fields["architecture"]
    return ""


def _host_summary(fs: FsRoot, capsule: Capsule) -> None:
    native = native_architecture(capsule.text.get("/var/lib/dpkg/status", ""))
    sysinfo = system_backend.collect(fs, None)
    if not sysinfo.arch:
        sysinfo = replace(sysinfo, arch=MACHINES.get(native, ""))
    gpu = gpu_backend.query_gpu(fs)
    detection = detect_profile(load_builtin_profiles(), sysinfo, gpu.name)
    foreign = (fs.read_text("/var/lib/dpkg/arch") or "").split()
    capsule.host = {
        "profile": detection.profile.id,
        "arch": native,
        "foreign_arches": " ".join(arch for arch in foreign if arch != native),
        "machine": sysinfo.arch,
        "os_id": sysinfo.os_release.os_id,
        "version_id": sysinfo.os_release.version_id,
        "codename": sysinfo.os_release.codename,
        "running_kernel": sysinfo.running_kernel,
        "product": sysinfo.dmi.get("product_name", ""),
    }


def collect_capsule(fs: FsRoot, sanitizer: Sanitizer, *, with_lists: bool) -> Capsule:
    """Read one host's APT state through ``fs`` without running any command."""
    capsule = Capsule()
    _collect_text(fs, capsule, sanitizer)
    if "/var/lib/dpkg/status" not in capsule.text:
        raise CapsuleError("/var/lib/dpkg/status is not readable")
    _collect_keyrings(fs, capsule)
    if with_lists:
        _collect_lists(fs, capsule)
    _collect_markers(fs, capsule)
    _host_summary(fs, capsule)
    capsule.host = {key: sanitizer.text(value) for key, value in capsule.host.items()}
    return capsule


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def manifest_text(capsule: Capsule, *, name: str, created: str, with_lists: bool) -> str:
    lines = [
        "[capsule]",
        f"format = {FORMAT}",
        f"name = {_toml_string(name)}",
        f"created = {_toml_string(created)}",
        f"tool_version = {_toml_string(__version__)}",
        f"with_lists = {'true' if with_lists else 'false'}",
        "excluded = [" + ", ".join(_toml_string(path) for path in EXCLUDED) + "]",
        "",
        "[host]",
        *(f"{key} = {_toml_string(value)}" for key, value in sorted(capsule.host.items())),
        "",
        "[files]",
        f"sanitized = {len(capsule.text)}",
        f"keyrings = {sum(1 for key in capsule.binary if not key.startswith(LISTS))}",
        f"lists = {sum(1 for key in capsule.binary if key.startswith(LISTS))}",
        f"markers = {len(capsule.markers)}",
        "skipped = [" + ", ".join(_toml_string(item) for item in capsule.skipped) + "]",
        "",
    ]
    return "\n".join(lines)


def write_capsule(capsule: Capsule, directory: Path, manifest: str) -> None:
    root = directory / "root"
    for name, text in capsule.text.items():
        _write(root / name.lstrip("/"), text.encode("utf-8"))
    for name, data in capsule.binary.items():
        _write(root / name.lstrip("/"), data)
    for name in capsule.marker_directories:
        (root / name.lstrip("/")).mkdir(parents=True, exist_ok=True)
    for name in capsule.markers:
        _write(root / name.lstrip("/"), b"")
    _write(directory / MANIFEST, manifest.encode("utf-8"))


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _part_match(parts: list[str], pattern: list[str]) -> bool:
    return all(fnmatch.fnmatchcase(part, glob) for part, glob in zip(parts, pattern, strict=False))


def _matches(name: str, patterns: Iterable[str]) -> bool:
    """Match path components one by one, so ``*`` never crosses a directory."""
    parts = name.split("/")
    return any(
        len(parts) == len(glob) and _part_match(parts, glob)
        for glob in (pattern.split("/") for pattern in patterns)
    )


def path_class(name: str) -> str | None:
    """Classify a path relative to a capsule's root/ directory."""
    if _matches(name, SANITIZED_PATHS):
        return "sanitized"
    if _matches(name, KEYRING_PATHS):
        return "keyring"
    if _matches(name, LIST_PATHS):
        return "list"
    if _matches(name, MARKER_PATHS):
        return "marker"
    return None


def _directory_allowed(name: str) -> bool:
    parts = name.split("/")
    return _matches(name, MARKER_DIRECTORIES) or any(
        len(parts) < len(glob) and _part_match(parts, glob)
        for glob in (
            pattern.split("/")
            for pattern in (*SANITIZED_PATHS, *KEYRING_PATHS, *LIST_PATHS, *MARKER_PATHS)
        )
    )


def load_manifest(directory: Path) -> dict[str, object]:
    try:
        data = tomllib.loads((directory / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CapsuleError(f"{MANIFEST}: {exc}") from exc
    capsule = data.get("capsule")
    if not isinstance(capsule, dict) or capsule.get("format") != FORMAT:
        raise CapsuleError(f"{MANIFEST}: unsupported capsule format")
    if not isinstance(data.get("host"), dict):
        raise CapsuleError(f"{MANIFEST}: missing [host] table")
    return data


def check_capsule(directory: Path, sanitizer: Sanitizer | None = None) -> list[str]:
    """Return redacted findings that make a capsule unsafe to share or simulate."""
    sanitizer = sanitizer or Sanitizer()
    findings: list[str] = []
    try:
        load_manifest(directory)
    except CapsuleError as exc:
        findings.append(str(exc))
    manifest = directory / MANIFEST
    if manifest.is_file():
        text = manifest.read_text(encoding="utf-8", errors="replace")
        if text != sanitizer.text(text):
            findings.append(f"{MANIFEST}: needs sanitization")
    for path in sorted(directory.rglob("*")):
        relative = path.relative_to(directory).as_posix()
        if relative in {MANIFEST, "root"} and not path.is_symlink():
            continue
        if (problem := _entry_problem(path, relative, sanitizer)) is not None:
            findings.append(f"{sanitizer.text(relative)}: {problem}")
    return findings


def _entry_problem(path: Path, relative: str, sanitizer: Sanitizer) -> str | None:
    if path.is_symlink() or not (path.is_dir() or path.is_file()):
        return "not a regular file or directory"
    if not relative.startswith("root/"):
        return "outside root/"
    name = relative.removeprefix("root/")
    if _matches(name, EXCLUDED) or any(name.startswith(f"{item}/") for item in EXCLUDED):
        return "credential file"
    if path.is_dir():
        return None if _directory_allowed(name) else "unexpected directory"
    if (kind := path_class(name)) is None:
        return "unexpected path"
    return _file_problem(path, kind, sanitizer)


def _file_problem(path: Path, kind: str, sanitizer: Sanitizer) -> str | None:
    if kind == "list":
        return None  # public repository index files are kept unchanged (and can be large)
    data = path.read_bytes()
    if kind == "marker":
        return None if not data else "marker file is not empty"
    if kind == "keyring":
        return None if is_public_keyring(data) else "not an OpenPGP public keyring"
    text = data.decode("utf-8", errors="replace")
    if path.suffix == ".json":
        try:
            value = json.loads(text)
        except ValueError:
            return "invalid JSON"
        return None if value == sanitizer.json_data(value) else "needs sanitization"
    return None if text == sanitizer.text(text) else "needs sanitization"


def _tar_info(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    info.mode = 0o755 if info.isdir() else 0o644
    info.mtime = 0
    return info


def output_directory(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    if resolved == REPO or REPO in resolved.parents:
        raise CapsuleError("capsules must be written outside the repository")
    return resolved


def capture(name: str, output: Path, *, with_lists: bool, fs: FsRoot, sanitizer: Sanitizer) -> Path:
    """Write ``<output>/<name>-<timestamp>.tar.gz`` (mode 0600) and return its path."""
    target_dir = output_directory(output)
    created = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    stem = f"{name}-{created.replace('-', '').replace(':', '')}"
    archive = target_dir / f"{stem}.tar.gz"
    if archive.exists():
        raise CapsuleError("capsule archive already exists")
    capsule = collect_capsule(fs, sanitizer, with_lists=with_lists)
    target_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    target_dir.chmod(0o700)
    with tempfile.TemporaryDirectory(dir=target_dir, prefix=".capsule-") as work:
        staging = Path(work) / stem
        write_capsule(
            capsule,
            staging,
            manifest_text(capsule, name=stem, created=created, with_lists=with_lists),
        )
        if findings := check_capsule(staging, sanitizer):
            raise CapsuleError("\n".join(findings))
        partial = Path(work) / archive.name
        descriptor = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with (
            os.fdopen(descriptor, "wb") as stream,
            tarfile.open(fileobj=stream, mode="w:gz") as bundle,
        ):
            bundle.add(staging, arcname=stem, filter=_tar_info)
        partial.rename(archive)
    return archive


def unpack(archive: Path, destination: Path) -> Path:
    """Extract a capsule archive safely and return its directory."""
    with tarfile.open(archive, mode="r:gz") as bundle:
        members = bundle.getmembers()
        tops = {Path(member.name).parts[0] for member in members if member.name}
        if len(tops) != 1:
            raise CapsuleError("capsule archive must contain exactly one directory")
        if len(members) > MAX_MEMBERS:
            raise CapsuleError("capsule archive contains too many entries")
        if any(not (member.isfile() or member.isdir()) for member in members):
            raise CapsuleError("capsule archive contains links or special files")
        # tar headers declare member sizes, so decompression bombs are visible
        # before a single byte is written.
        if any(member.size > MAX_MEMBER_BYTES for member in members):
            raise CapsuleError("capsule archive contains an oversized file")
        if sum(member.size for member in members) > MAX_TOTAL_BYTES:
            raise CapsuleError("capsule archive is too large overall")
        bundle.extractall(destination, filter="data")
    return destination / tops.pop()


def _cmd_capture(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    if not NAME.fullmatch(args.name):
        parser.error("name must be a lowercase device label using letters, digits or hyphens")
    if os.geteuid() == 0:
        parser.error("capsule capture must run as an unprivileged user")
    sanitizer = Sanitizer(hostname=platform.node(), username=getpass.getuser())
    if sanitizer.text(args.name) != args.name:
        parser.error("name must be a non-identifying device label")
    try:
        archive = capture(
            args.name,
            Path(args.output),
            with_lists=args.with_lists,
            fs=FsRoot(Path("/")),
            sanitizer=sanitizer,
        )
    except (OSError, CapsuleError) as exc:
        parser.exit(1, f"apt_capsule: {sanitizer.text(str(exc))}\n")
    print(f"Captured {archive}")
    print("Keep the capsule private; it lists every installed package on this host.")
    return 0


def _cmd_check(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    source = Path(args.capsule)
    try:
        with tempfile.TemporaryDirectory(prefix="uptriage-capsule-") as work:
            directory = unpack(source, Path(work)) if source.is_file() else source
            findings = check_capsule(directory)
    except (OSError, CapsuleError, tarfile.TarError) as exc:
        parser.exit(1, f"apt_capsule: {exc}\n")
    for finding in findings:
        print(f"apt_capsule: {finding}", file=sys.stderr)
    if not findings:
        print("Capsule passed the safety checks.")
    return int(bool(findings))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    capture_parser = commands.add_parser("capture", help="capture this host's APT state")
    capture_parser.add_argument("--name", default="reference", help="non-identifying device label")
    capture_parser.add_argument(
        "--output", default=str(DEFAULT_OUTPUT), help="directory outside the repository"
    )
    capture_parser.add_argument(
        "--with-lists", action="store_true", help="also copy the APT package index files"
    )
    check_parser = commands.add_parser("check", help="check a capsule archive or directory")
    check_parser.add_argument("capsule")
    args = parser.parse_args(argv)
    if args.command == "capture":
        return _cmd_capture(args, parser)
    return _cmd_check(args, parser)


if __name__ == "__main__":
    raise SystemExit(main())
