"""Build a synthetic arm64 GX10 host tree for APT capsule tests."""

from __future__ import annotations

import hashlib
import shutil
from datetime import UTC, datetime
from email.utils import format_datetime
from pathlib import Path

GX10_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "gx10-2026-11-27" / "root"
APP = "uptriage-cs-app"
# Old-format OpenPGP public-key packet header (tag 6) followed by filler bytes.
PUBLIC_KEY = bytes((0x99, 0x00, 0x05)) + b"\x04test"  # old-format packet, 5-byte body

STATUS = f"""\
Package: dpkg
Status: install ok installed
Priority: required
Architecture: arm64
Version: 1.22.6ubuntu6
Maintainer: Package Maintainer <maintainer@build.example.test>
Description: Debian package management system

Package: {APP}
Status: install ok installed
Architecture: arm64
Version: 1.0
Maintainer: Package Maintainer <maintainer@build.example.test>
Conffiles:
 /etc/{APP}.conf 0123456789abcdef0123456789abcdef
Description: synthetic capsule package
"""


def _write(path: Path, data: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data, encoding="utf-8")


def build_repo(directory: Path, version: str = "2.0") -> None:
    """Write a flat, trusted file: repository with one arm64 package index."""
    packages = (
        f"Package: {APP}\nArchitecture: arm64\nVersion: {version}\n"
        f"Filename: {APP}_{version}_arm64.deb\nSize: 100\n"
        f"SHA256: {'0' * 64}\nDescription: synthetic capsule package\n"
    )
    _write(directory / "Packages", packages)
    digest = hashlib.sha256(packages.encode()).hexdigest()
    _write(
        directory / "Release",
        "Origin: uptriage-capsule\nLabel: uptriage-capsule\nSuite: capsule\n"
        f"Codename: capsule\nArchitectures: arm64\n"
        f"Date: {format_datetime(datetime.now(UTC), usegmt=True)}\n"
        f"SHA256:\n {digest} {len(packages.encode())} Packages\n",
    )


def build_host(root: Path, *, repo_uri: str = "https://ports.example.test/ubuntu-ports") -> Path:
    """Create a host tree under ``root`` and return it."""
    shutil.copytree(GX10_ROOT, root, dirs_exist_ok=True)
    for name in ("etc/apt", "var", "opt"):
        shutil.rmtree(root / name, ignore_errors=True)
    _write(root / "etc/dgx-release", 'DGX_NAME="DGX Spark"\nDGX_SERIAL_NUMBER="ABCD1234"\n')
    _write(root / "var/lib/dpkg/status", STATUS)
    _write(root / "var/lib/dpkg/arch", "arm64\n")
    _write(
        root / "var/lib/apt/extended_states",
        f"Package: {APP}\nArchitecture: arm64\nAuto-Installed: 0\n",
    )
    trusted = "[trusted=yes] " if repo_uri.startswith("file:") else ""
    suite = "./" if repo_uri.startswith("file:") else "noble main"
    _write(
        root / "etc/apt/sources.list.d/capsule.list",
        f"deb {trusted}{repo_uri} {suite}\n",
    )
    _write(
        root / "etc/apt/sources.list.d/ubuntu.sources",
        "Types: deb\nURIs: https://mirror-user:mirror-pass@ports.example.test/ubuntu-ports\n"
        "Suites: noble\nComponents: main\nEnabled: no\n"
        "Signed-By: /usr/share/keyrings/capsule-archive.gpg\n",
    )
    _write(root / "etc/apt/auth.conf.d/private.conf", "machine x login y password z\n")
    _write(
        root / "etc/apt/apt.conf.d/90proxy",
        'Acquire::http::Proxy "http://proxy-user:proxy-pass@proxy.example.test:3128";\n',
    )
    _write(root / "usr/share/keyrings/capsule-archive.gpg", PUBLIC_KEY)
    _write(root / "usr/share/keyrings/unreferenced.gpg", PUBLIC_KEY)
    _write(
        root / "etc/apt/trusted.gpg.d/secret.asc",
        "-----BEGIN PGP PRIVATE KEY BLOCK-----\nx\n-----END PGP PRIVATE KEY BLOCK-----\n",
    )
    _write(root / "var/lib/apt/lists/ports.example.test_dists_noble_Release", "Origin: x\n")
    _write(root / "var/lib/apt/lists/lock", "")
    _write(
        root / "opt/nvidia/spark-ota-check/metadata/spark-ota-test.json",
        '{"metadata": {"name": "test", "owner": "builder@build.example.test"}}',
    )
    return root
