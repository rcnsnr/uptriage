"""Verify real dpkg effects using only synthetic packages in a disposable image."""

from __future__ import annotations

import fcntl
import json
import os
import shlex
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path
from subprocess import CompletedProcess

import pytest
from tests.sandbox.make_repo import WORK, isolated, load_scenario, run, run_terminal

pytestmark = pytest.mark.sandbox
BIN = Path(__file__).resolve().parents[2] / "bin" / "uptriage"


@pytest.fixture
def scenario(request: pytest.FixtureRequest) -> Iterator[None]:
    if not isolated():
        pytest.skip("requires UPTRIAGE_TEST_SANDBOX=1 in the offline uptriage Docker image")
    definition = load_scenario(request.param)
    with tempfile.TemporaryDirectory(dir=WORK, prefix="scenario-") as path:
        directory = Path(path)
        directory.chmod(0o755)
        try:
            definition.activate(directory)
            yield
        finally:
            definition.cleanup()


def _cli(*args: str) -> CompletedProcess[str]:
    return run((BIN, *args), check=False)


def _assert_exit(result: CompletedProcess[str], expected: int = 0) -> None:
    assert result.returncode == expected, result.stdout + result.stderr


def _version(package: str) -> str:
    return run(("/usr/bin/dpkg-query", "-W", "-f=${Version}", package)).stdout


@pytest.mark.parametrize("scenario", ["normal"], indirect=True)
def test_download_only_then_apply_changes_only_unheld_security(scenario: None) -> None:
    selection = ("apply", "--tiers", "security", "--yes")
    _assert_exit(_cli("apply", "--yes"), expected=20)
    _assert_exit(_cli(*selection, "--download-only"))
    assert _version("uptriage-sb-security") == "1.0"

    installed = _cli(*selection, "--format", "json")
    _assert_exit(installed)
    assert _version("uptriage-sb-security") == "2.0"
    assert _version("uptriage-sb-ordinary") == "1.0"
    assert _version("uptriage-sb-held") == "1.0"
    assert _version("linux-image-uptriage-sb") == "1.0"
    hold = run(("/usr/bin/dpkg", "--get-selections", "uptriage-sb-held")).stdout
    assert hold.split()[-1] == "hold"
    result = json.loads(installed.stdout)
    transaction = Path("/var/lib/uptriage/transactions") / result["transaction"]
    argv = shlex.split((transaction / "apply-0.log").read_text().splitlines()[0])
    assert argv[:3] == ["/usr/bin/apt-get", "-y", "-q"]
    assert argv[-4:] == ["--only-upgrade", "--no-remove", "install", "uptriage-sb-security=2.0"]
    assert {
        "DPkg::Lock::Timeout=60",
        "Acquire::Retries=3",
        "Dpkg::Options::=--force-confdef",
        "Dpkg::Options::=--force-confold",
    } <= set(argv)
    assert (transaction / "selections.txt").is_file()
    assert (transaction / "versions.txt").is_file()


@pytest.mark.parametrize("scenario", ["removal"], indirect=True)
def test_removal_requires_exclusion_and_preserves_unrelated_upgrade(scenario: None) -> None:
    _assert_exit(_cli("apply", "--tiers", "security", "--yes"))
    assert _version("uptriage-sb-removal-root") == "1.0"
    assert _version("uptriage-sb-removal-anchor") == "1.0"
    assert _version("uptriage-sb-safe-peer") == "2.0"


@pytest.mark.parametrize("scenario", ["normal"], indirect=True)
def test_saved_plan_rejects_changed_apt_index_before_install(scenario: None) -> None:
    output = _cli("plan", "--save", "--format", "json", "--tiers", "security")
    _assert_exit(output)
    plan = json.loads(output.stdout)
    plan_file = Path("/var/lib/uptriage/plans") / f"{plan['plan_id']}.json"
    assert plan_file.is_file()
    apt_index = next(Path("/var/lib/apt/lists").glob("*_Packages*"))
    status = apt_index.stat()
    try:
        try:
            os.utime(apt_index, ns=(status.st_atime_ns, status.st_mtime_ns + 1_000_000_000))
            stale = _cli("apply", "--plan", plan["plan_id"], "--yes", "--format", "json")
            _assert_exit(stale, expected=20)
            assert "G-STALE" in stale.stderr
            assert _version("uptriage-sb-security") == "1.0"
        finally:
            os.utime(apt_index, ns=(status.st_atime_ns, status.st_mtime_ns))
        _assert_exit(_cli("apply", "--plan", plan["plan_id"], "--yes", "--format", "json"))
        assert _version("uptriage-sb-security") == "2.0"
    finally:
        plan_file.unlink()


@pytest.mark.parametrize("scenario", ["normal"], indirect=True)
def test_package_manager_lock_blocks_application(scenario: None) -> None:
    with Path("/var/lib/dpkg/lock-frontend").open("r+") as lock:
        fcntl.lockf(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _assert_exit(_cli("apply", "--tiers", "security", "--yes"), expected=23)
    assert _version("uptriage-sb-security") == "1.0"


@pytest.mark.parametrize("scenario", ["config"], indirect=True)
def test_conf_policy_retains_local_config_and_reports_vendor_copy(scenario: None) -> None:
    path = Path("/etc/uptriage-sb-conffile.conf")
    path.write_text("local=true\n", encoding="utf-8")
    result = _cli("apply", "--tiers", "security", "--yes", "--format", "json")
    _assert_exit(result)
    assert _version("uptriage-sb-conffile") == "2.0"
    assert path.read_text(encoding="utf-8") == "local=true\n"
    vendor_copy = path.with_suffix(".conf.dpkg-dist")
    assert vendor_copy.read_text(encoding="utf-8") == "vendor=true\n"
    assert vendor_copy.name in result.stdout + result.stderr


@pytest.mark.parametrize("scenario", ["partial"], indirect=True)
def test_failed_postinst_stops_later_batches(scenario: None) -> None:
    result = _cli("apply", "--tiers", "security,updates", "--yes", "--format", "json")
    _assert_exit(result, expected=21)
    record = json.loads(result.stdout)
    assert record["completed_batches"] == []
    assert "incomplete batch" in record["detail"]
    transaction = Path("/var/lib/uptriage/transactions") / record["transaction"]
    assert (transaction / "apply-0.log").is_file()
    assert not (transaction / "apply-1.log").exists()
    assert _version("uptriage-sb-later") == "1.0"
    status = run(("/usr/bin/dpkg-query", "-W", "-f=${db:Status-Abbrev}", "uptriage-sb-broken"))
    assert status.stdout[:2] == "iF"


@pytest.mark.parametrize("scenario", ["platform"], indirect=True)
def test_platform_requires_typed_terminal_confirmation(scenario: None) -> None:
    package = "linux-image-uptriage-platform-sb"
    release = "8.8.0-1-uptriage-sb"
    image = Path("/boot") / f"vmlinuz-{release}"
    default = Path("/etc/default/grub")
    grub = Path("/boot/grub/grub.cfg")
    modules = Path("/lib/modules") / release
    assert not modules.exists()
    scan = _cli("scan", "--format", "json")
    _assert_exit(scan, expected=12)
    host = json.loads(scan.stdout)["host"]
    if host["device_class"] == "gb10":
        branch = host["driver_branch"]
        assert isinstance(branch, int) and branch > 0
        nvidia = modules / "kernel" / f"nvidia-{branch}-open" / "nvidia.ko"
        nvidia.parent.mkdir(parents=True)
        nvidia.touch()
    grub.parent.mkdir(parents=True, exist_ok=True)
    assert not default.exists()
    assert not grub.exists()
    default.write_text("GRUB_DEFAULT=0\n", encoding="utf-8")
    grub.write_text(
        f"menuentry 'Sandbox kernel' {{\n  linux /boot/vmlinuz-{release}\n}}\n",
        encoding="utf-8",
    )
    selection = (
        "apply",
        "--tiers",
        "security",
        "--include-platform",
        "--package",
        package,
    )
    try:
        denied = _cli(*selection, "--yes")
        _assert_exit(denied, expected=20)
        assert "terminal is required" in denied.stderr
        assert _version(package) == "1.0"
        assert image.read_text(encoding="utf-8") == "1.0\n"

        cancelled = run_terminal((BIN, *selection), "yes")
        _assert_exit(cancelled, expected=22)
        assert "Type APPLY PLATFORM" in cancelled.stdout
        assert _version(package) == "1.0"

        confirmed = run_terminal((BIN, *selection), "APPLY PLATFORM")
        _assert_exit(confirmed)
        assert "Type APPLY PLATFORM" in confirmed.stdout
        assert _version(package) == "2.0"
        assert image.read_text(encoding="utf-8") == "2.0\n"
    finally:
        grub.unlink()
        default.unlink()
        if modules.is_dir():
            shutil.rmtree(modules)
