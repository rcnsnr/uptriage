"""Build local APT repositories for disposable-container integration tests."""

from __future__ import annotations

import errno
import hashlib
import os
import socket
import subprocess
import tempfile
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import format_datetime
from pathlib import Path

WORK = Path("/work")
SOURCE_FILE = Path("/etc/apt/sources.list.d/uptriage-sandbox.sources")
SCENARIOS = Path(__file__).parent / "scenarios"
TEST_ENVIRONMENT = {
    "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
    "HOME": "/root",
    "LC_ALL": "C.UTF-8",
    "DEBIAN_FRONTEND": "noninteractive",
    "PYTHONDONTWRITEBYTECODE": "1",
    "UPTRIAGE_TEST_SANDBOX": "1",
}


def isolated() -> bool:
    """Require the explicit test flag, dedicated Docker image, and loopback only."""
    return (
        os.environ.get("UPTRIAGE_TEST_SANDBOX") == "1"
        and os.geteuid() == 0
        and Path("/.dockerenv").is_file()
        and Path("/etc/uptriage-test-image").is_file()
        and {name for _, name in socket.if_nameindex()} == {"lo"}
    )


def run(
    argv: Sequence[str | Path], *, input_text: str | None = None, check: bool = True
) -> subprocess.CompletedProcess[str]:
    if not isolated():
        raise RuntimeError("package tests require the network-isolated uptriage Docker image")
    return subprocess.run(  # noqa: S603 - test commands are restricted to the disposable image
        [str(value) for value in argv],
        shell=False,
        check=check,
        input=input_text,
        capture_output=True,
        text=True,
        timeout=90,
        env=TEST_ENVIRONMENT,
    )


def run_terminal(argv: Sequence[str | Path], answer: str) -> subprocess.CompletedProcess[str]:
    if not isolated():
        raise RuntimeError("package tests require the network-isolated uptriage Docker image")
    master, slave = os.openpty()
    try:
        try:
            os.write(master, (answer + "\n").encode())
            result = subprocess.run(  # noqa: S603 - execute the fixture command in a disposable PTY
                [str(value) for value in argv],
                shell=False,
                check=False,
                stdin=slave,
                stdout=subprocess.PIPE,
                stderr=slave,
                text=True,
                timeout=90,
                env=TEST_ENVIRONMENT,
            )
        finally:
            os.close(slave)
        output = bytearray()
        while True:
            try:
                chunk = os.read(master, 4096)
            except OSError as exc:
                if exc.errno != errno.EIO:
                    raise
                break
            if not chunk:
                break
            output.extend(chunk)
        return subprocess.CompletedProcess(
            result.args, result.returncode, result.stdout, output.decode(errors="replace")
        )
    finally:
        os.close(master)


@dataclass(frozen=True)
class Package:
    name: str
    version: str = "1.0"
    depends: str | None = None
    conflicts: str | None = None
    provides: str | None = None
    source: str | None = None
    configuration: str | None = None
    failing_postinst: bool = False
    boot_release: str | None = None

    @property
    def conffile(self) -> Path:
        return Path("/etc") / f"{self.name}.conf"

    def control(self) -> str:
        fields = {
            "Package": self.name,
            "Version": self.version,
            "Architecture": "all",
            "Maintainer": "uptriage sandbox <user@example.com>",
            "Depends": self.depends,
            "Conflicts": self.conflicts,
            "Provides": self.provides,
            "Source": self.source,
            "Description": "Synthetic package for uptriage integration testing",
        }
        return "".join(f"{key}: {value}\n" for key, value in fields.items() if value is not None)

    def make(self, pool: Path) -> Path:
        if not isolated():
            raise RuntimeError("building synthetic packages requires the test image")
        pool.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=WORK) as build:
            root = Path(build)
            debian = root / "DEBIAN"
            debian.mkdir()
            (debian / "control").write_text(self.control(), encoding="utf-8")
            if self.configuration is not None:
                conffile = root / self.conffile.relative_to("/")
                conffile.parent.mkdir(parents=True, exist_ok=True)
                conffile.write_text(self.configuration, encoding="utf-8")
                (debian / "conffiles").write_text(f"{self.conffile}\n", encoding="utf-8")
            if self.failing_postinst:
                postinst = debian / "postinst"
                postinst.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
                postinst.chmod(0o755)
            if self.boot_release is not None:
                boot = root / "boot"
                boot.mkdir()
                (boot / f"vmlinuz-{self.boot_release}").write_text(
                    self.version + "\n", encoding="utf-8"
                )
            destination = pool / f"{self.name}_{self.version}_all.deb"
            run(("/usr/bin/dpkg-deb", "--build", "--root-owner-group", root, destination))
        return destination


@dataclass(frozen=True)
class Repository:
    name: str
    suite: str
    packages: tuple[Package, ...]
    origin: str = "Ubuntu"
    label: str = "Ubuntu"
    codename: str = "noble"

    def make(self, directory: Path, architecture: str) -> str:
        location = directory / self.name
        release_root = location / "dists" / self.suite
        relative_index = f"main/binary-{architecture}/Packages"
        index = release_root / relative_index
        index.parent.mkdir(parents=True, exist_ok=True)
        package_records = []
        for package in self.packages:
            path = package.make(location / "pool")
            blob = path.read_bytes()
            package_records.append(
                package.control()
                + f"Filename: {path.relative_to(location)}\n"
                + f"Size: {len(blob)}\n"
                + f"SHA256: {hashlib.sha256(blob).hexdigest()}\n"
            )
        index_bytes = ("\n".join(package_records) + "\n").encode()
        index.write_bytes(index_bytes)
        release = (
            f"Origin: {self.origin}\nLabel: {self.label}\n"
            f"Suite: {self.suite}\nCodename: {self.codename}\n"
            f"Date: {format_datetime(datetime.now(UTC), usegmt=True)}\n"
            f"Architectures: {architecture} all\nComponents: main\n"
            "SHA256:\n"
            f" {hashlib.sha256(index_bytes).hexdigest()} {len(index_bytes)} {relative_index}\n"
        )
        (release_root / "Release").write_text(release, encoding="utf-8")
        return (
            f"Types: deb\nURIs: {location.as_uri()}\nSuites: {self.suite}\nComponents: main\n"
            "Trusted: yes\n"
        )


@dataclass(frozen=True)
class Scenario:
    installed: tuple[Package, ...]
    repositories: tuple[Repository, ...]
    holds: tuple[str, ...] = field(default=())

    def activate(self, directory: Path) -> None:
        if not isolated():
            raise RuntimeError("activating a scenario requires the test image")
        if Path("/etc/apt/sources.list").exists() or any(SOURCE_FILE.parent.iterdir()):
            raise RuntimeError("the image must have no existing APT sources")
        if self.installed:
            baseline = [package.make(directory / "installed") for package in self.installed]
            run(("/usr/bin/dpkg", "--install", *baseline))
        if self.holds:
            selections = "".join(f"{name} hold\n" for name in self.holds)
            run(("/usr/bin/dpkg", "--set-selections"), input_text=selections)
        architecture = run(("/usr/bin/dpkg", "--print-architecture")).stdout.strip()
        profiles = [repo.make(directory, architecture) for repo in self.repositories]
        SOURCE_FILE.write_text("\n".join(profiles), encoding="utf-8")
        updated = run(("/usr/bin/apt-get", "update"), check=False)
        if updated.returncode:
            raise RuntimeError(f"local APT index update failed\n{updated.stdout}\n{updated.stderr}")

    def cleanup(self) -> None:
        if not isolated():
            raise RuntimeError("scenario cleanup requires the test image")
        SOURCE_FILE.unlink(missing_ok=True)
        if self.installed:
            names = [package.name for package in self.installed]
            call = run(
                ("/usr/bin/dpkg", "--purge", "--force-remove-reinstreq", *names), check=False
            )
            if call.returncode:
                raise RuntimeError(f"failed to reset sandbox package state\n{call.stderr}")


def load_scenario(name: str) -> Scenario:
    definition = tomllib.loads((SCENARIOS / "apply.toml").read_text(encoding="utf-8"))[name]
    repositories = []
    for stanza in definition["repository"]:
        repo = dict(stanza)
        packages = tuple(Package(**package) for package in repo.pop("package"))
        repositories.append(Repository(packages=packages, **repo))
    return Scenario(
        tuple(Package(**package) for package in definition["installed"]),
        tuple(repositories),
        tuple(definition.get("holds", ())),
    )
