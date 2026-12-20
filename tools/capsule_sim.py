#!/usr/bin/python3
"""Rebuild a captured host's APT view inside the disposable capsule container.

This tool replaces the container's package database and APT configuration.
It refuses to run anywhere except the dedicated uptriage capsule image.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Sequence
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "src"), str(REPO)]

from tools.apt_capsule import (  # noqa: E402
    CapsuleError,
    check_capsule,
    load_manifest,
    unpack,
)

IMAGE_MARKER = Path("/etc/uptriage-capsule-image")
OVERRIDE = "etc/apt/apt.conf.d/zz-uptriage-capsule-sim"
SIM_ENV = {
    "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
    "LC_ALL": "C.UTF-8",
    "DEBIAN_FRONTEND": "noninteractive",
    "PYTHONDONTWRITEBYTECODE": "1",
}
APT_DIRECTORIES = (
    "etc/apt/apt.conf.d",
    "etc/apt/preferences.d",
    "etc/apt/sources.list.d",
    "etc/apt/trusted.gpg.d",
    "var/lib/apt/lists/partial",
)
_UPDATE_TIMEOUT = 900
_SCAN_TIMEOUT = 300


def in_capsule_container() -> bool:
    """Require the explicit flag, root, Docker, and the dedicated image marker."""
    return (
        os.environ.get("UPTRIAGE_TEST_SANDBOX") == "1"
        and os.geteuid() == 0
        and Path("/.dockerenv").is_file()
        and IMAGE_MARKER.is_file()
    )


# Debian architecture names are lowercase alphanumerics; anything else in this
# position would be config-file injection, not an architecture.
_ARCH = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
_CONF_FRAGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


def validated_arch(value: object, what: str) -> str:
    """Return a strictly validated architecture name or raise CapsuleError."""
    if not isinstance(value, str) or not _ARCH.fullmatch(value):
        raise CapsuleError(f"invalid {what} architecture in capsule or arguments: {value!r}")
    return value


def apt_override(arch: str, foreign: Sequence[str] = ()) -> str:
    """APT settings that make the container resolve packages for the captured arch."""
    arches = " ".join(f'"{name}";' for name in (arch, *foreign))
    return (
        "// Written by tools/capsule_sim.py inside the capsule container.\n"
        "// Capsule fragments are renamed to sort before this file, so these\n"
        "// directives always win; see place().\n"
        f'APT::Architecture "{arch}";\n'
        f"APT::Architectures {{ {arches} }};\n"
        "#clear APT::Update::Pre-Invoke;\n"
        "#clear APT::Update::Post-Invoke;\n"
        "#clear APT::Update::Post-Invoke-Success;\n"
        "#clear APT::Periodic;\n"
        "#clear DPkg::Pre-Invoke;\n"
        "#clear DPkg::Post-Invoke;\n"
        "#clear DPkg::Pre-Install-Pkgs;\n"
        'Acquire::Languages "none";\n'
    )


def _copy_tree(source: Path, target: Path) -> None:
    parts = Path("etc/apt/apt.conf.d")
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if parts in relative.parents or relative == parts:
            continue  # capsule config fragments are placed separately; see place()
        destination = target / relative
        if path.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.is_symlink() or destination.is_file():
            destination.unlink()
        shutil.copyfile(path, destination)
        destination.chmod(0o644)


def _place_conf_fragments(source: Path, target: Path) -> None:
    """Copy the capsule's apt.conf.d fragments so the simulator's override stays last.

    APT reads the parts directory in lexical order, so a capsule fragment named
    zzz-* would otherwise override the hook-clearing directives and could execute
    commands inside the container. Every fragment is renamed with an ordering
    prefix that sorts before the override; the original lexical order is kept.
    Names APT would ignore on the host are dropped here too.
    """
    fragments = source / "etc/apt/apt.conf.d"
    if not fragments.is_dir():
        return
    names = sorted(path.name for path in fragments.iterdir() if path.is_file())
    index = 0
    for name in names:
        if not _CONF_FRAGMENT.fullmatch(name):
            continue
        destination = target / "etc/apt/apt.conf.d" / f"00-cap{index:02d}-{name[:40]}"
        index += 1
        if destination.exists():
            destination.unlink()
        shutil.copyfile(fragments / name, destination)
        destination.chmod(0o644)


def place(capsule: Path, target: Path, *, arch: str, foreign: Sequence[str] = ()) -> None:
    """Replace APT state under ``target`` with the capsule's files."""
    arch = validated_arch(arch, "native")
    foreign = [validated_arch(name, "foreign") for name in foreign]
    source = capsule / "root"
    apt = target / "etc/apt"
    if apt.is_dir():
        shutil.rmtree(apt)
    lists = target / "var/lib/apt/lists"
    if lists.is_dir():
        for path in lists.iterdir():
            if path.is_file() and path.name != "lock":
                path.unlink()
    for directory in APT_DIRECTORIES:
        (target / directory).mkdir(parents=True, exist_ok=True)
    _copy_tree(source, target)
    _place_conf_fragments(source, target)
    (target / OVERRIDE).write_text(apt_override(arch, foreign), encoding="utf-8")


def _run(argv: Sequence[str], *, timeout: float) -> subprocess.CompletedProcess[str]:
    env = {**SIM_ENV, "PYTHONPATH": str(REPO / "src")}
    return subprocess.run(  # noqa: S603 - fixed argv inside the dedicated capsule image
        list(argv),
        shell=False,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
    )


def simulate(
    capsule: Path, *, update: bool, profile: str | None, arch: str | None
) -> subprocess.CompletedProcess[str]:
    if findings := check_capsule(capsule):
        raise CapsuleError("\n".join(findings))
    host = load_manifest(capsule)["host"]
    if not isinstance(host, dict):
        raise CapsuleError("the capsule manifest has no [host] table")
    native = str(arch or host.get("arch") or "")
    foreign = str(host.get("foreign_arches") or "").split()
    place(capsule, Path("/"), arch=native, foreign=foreign)
    if update:
        refreshed = _run(("/usr/bin/apt-get", "-q", "update"), timeout=_UPDATE_TIMEOUT)
        if refreshed.returncode:
            print(
                f"capsule_sim: apt-get update exited {refreshed.returncode}; "
                "continuing with the indexes it could read",
                file=sys.stderr,
            )
            print(refreshed.stderr, end="", file=sys.stderr)
    selected = profile or str(host.get("profile") or "auto")
    return _run(
        (
            "/usr/bin/python3",
            "-B",
            "-m",
            "uptriage",
            "scan",
            "--format",
            "json",
            "--exit-zero",
            "--profile",
            selected,
        ),
        timeout=_SCAN_TIMEOUT,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capsule", help="capsule archive (.tar.gz) or extracted directory")
    parser.add_argument("--update", action="store_true", help="run apt-get update in the container")
    parser.add_argument("--profile", help="profile ID (default: the one recorded at capture)")
    parser.add_argument("--arch", help="native dpkg architecture (default: from the capsule)")
    parser.add_argument("--output", help="write the scan JSON here instead of stdout")
    args = parser.parse_args(argv)
    if not in_capsule_container():
        parser.exit(
            2,
            "capsule_sim: refusing to run outside the uptriage capsule container "
            "(needs root, /.dockerenv, the image marker and UPTRIAGE_TEST_SANDBOX=1)\n",
        )
    source = Path(args.capsule)
    try:
        with tempfile.TemporaryDirectory(prefix="uptriage-capsule-") as work:
            directory = unpack(source, Path(work)) if source.is_file() else source
            result = simulate(directory, update=args.update, profile=args.profile, arch=args.arch)
    except (OSError, CapsuleError, tarfile.TarError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"capsule_sim: {exc}\n")
    print(result.stderr, end="", file=sys.stderr)
    if args.output:
        Path(args.output).write_text(result.stdout, encoding="utf-8")
    else:
        print(result.stdout, end="")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
