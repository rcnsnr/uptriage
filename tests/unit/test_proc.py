"""T0.3: process guard and subprocess behavior."""

from __future__ import annotations

import subprocess
from unittest.mock import Mock

import pytest

from uptriage.errors import PermissionRequired
from uptriage.util.proc import (
    APT_APPLY_PREFIX,
    APT_MEMORY_OPTIONS,
    APT_SIMULATION_PREFIX,
    DPKG_INVENTORY,
    DPKG_SELECTIONS,
    DPKG_VERSIONS,
    apply_apt,
    run,
)


@pytest.fixture
def spawn(monkeypatch: pytest.MonkeyPatch) -> Mock:
    child = Mock(return_value=subprocess.CompletedProcess((), 0, "", ""))
    monkeypatch.setattr("uptriage.util.proc.subprocess.run", child)
    return child


@pytest.mark.parametrize("argv", [[], ["apt-get", "--version"]])
def test_rejects_missing_or_relative_executable(argv: list[str], spawn: Mock) -> None:
    with pytest.raises(ValueError):
        run(argv, timeout=5)
    spawn.assert_not_called()


def test_clean_environment(monkeypatch: pytest.MonkeyPatch, spawn: Mock) -> None:
    monkeypatch.setenv("APT_CONFIG", "/example/config")
    monkeypatch.setenv("LD_PRELOAD", "/example/lib.so")
    result = run(["/usr/bin/uname", "-r"], timeout=5)
    assert result.returncode == 0
    args, kwargs = spawn.call_args
    assert args == (("/usr/bin/uname", "-r"),)
    assert kwargs["shell"] is False
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert kwargs["env"] == {
        "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
        "LC_ALL": "C.UTF-8",
        "LANG": "C.UTF-8",
        "DEBIAN_FRONTEND": "noninteractive",
    }


def test_refuses_environment_override(spawn: Mock) -> None:
    with pytest.raises(PermissionError, match="environment overrides"):
        run(["/usr/bin/uname", "-r"], timeout=5, env_extra={"LC_ALL": "C"})
    spawn.assert_not_called()


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan")])
def test_requires_finite_positive_timeout(timeout: float, spawn: Mock) -> None:
    with pytest.raises(ValueError, match="timeout"):
        run(["/usr/bin/uname", "-r"], timeout=timeout)
    spawn.assert_not_called()


def test_timeout(spawn: Mock) -> None:
    spawn.side_effect = subprocess.TimeoutExpired((), 0.2, output=b"partial", stderr=b"diagnostic")
    result = run(["/usr/bin/uname", "-r"], timeout=0.2)
    assert result.timed_out
    assert result.returncode == 124
    assert result.stdout == "partial"
    assert result.stderr == "diagnostic"


def test_missing_binary(spawn: Mock) -> None:
    spawn.side_effect = FileNotFoundError
    with pytest.raises(FileNotFoundError, match="/usr/bin/uname"):
        run(["/usr/bin/uname", "-r"], timeout=5)


@pytest.mark.parametrize(
    "argv",
    [
        ("/usr/bin/apt-get", "update"),
        ("/usr/bin/apt-get", "install", "sample-package"),
        ("/usr/bin/apt-get", "-s", "dist-upgrade"),
        ("/usr/bin/apt-get", "autoremove"),
        (*APT_SIMULATION_PREFIX, "autoremove", "--purge"),
        (*APT_SIMULATION_PREFIX, "update"),
        (*APT_SIMULATION_PREFIX, "dist-upgrade", "-o", "Example::Option=1"),
        (*APT_SIMULATION_PREFIX, "--only-upgrade", "--no-remove", "install"),
        (*APT_SIMULATION_PREFIX, "--only-upgrade", "--no-remove", "install", "unversioned"),
        ("/usr/bin/apt-cache", "policy"),
        ("/usr/bin/apt-cache", *APT_MEMORY_OPTIONS, "policy", "--bad-option"),
        ("/usr/bin/dpkg", "--configure", "-a"),
        ("/usr/bin/dpkg", "-S", "/etc/apt/sources.list.d/../../passwd"),
        ("/usr/bin/dpkg", "-S", "/etc/apt/sources.list.d/ignore.txt"),
        ("/usr/bin/systemctl", "start", "example.service"),
        ("/usr/bin/systemctl", "is-active", "--invalid.service"),
        ("/usr/bin/systemctl", "is-active", "example.service", "another.service"),
        ("/usr/bin/nvidia-smi", "--query-gpu=name"),
        ("/usr/bin/snap", "refresh"),
        ("/usr/bin/fwupdmgr", "get-updates"),
        ("/usr/bin/true",),
    ],
)
def test_rejects_unlisted_commands_in_and_out_of_container(
    argv: tuple[str, ...], monkeypatch: pytest.MonkeyPatch, spawn: Mock
) -> None:
    monkeypatch.delenv("UPTRIAGE_TEST_SANDBOX", raising=False)
    with pytest.raises(PermissionError, match="read-only"):
        run(argv, timeout=5)
    monkeypatch.setenv("UPTRIAGE_TEST_SANDBOX", "1")
    with pytest.raises(PermissionError, match="read-only"):
        run(argv, timeout=5)
    spawn.assert_not_called()


@pytest.mark.parametrize(
    "argv",
    [
        ("/usr/bin/uname", "-m"),
        ("/usr/bin/dpkg", "--audit"),
        ("/usr/bin/dpkg", "-S", "/etc/apt/sources.list", "/etc/apt/sources.list.d/example.sources"),
        DPKG_INVENTORY,
        DPKG_SELECTIONS,
        DPKG_VERSIONS,
        ("/usr/bin/apt-cache", *APT_MEMORY_OPTIONS, "policy", "libc6:arm64"),
        ("/usr/bin/systemctl", "get-default"),
        ("/usr/bin/systemctl", "is-active", "--", "dgx-dashboard-admin.service"),
        (
            "/usr/bin/systemctl",
            "show",
            "--property=LoadState",
            "--property=ActiveState",
            "--",
            "dgx-dashboard-admin.service",
        ),
    ],
)
def test_accepts_exact_read_only_query_shapes(argv: tuple[str, ...], spawn: Mock) -> None:
    assert run(argv, timeout=5).argv == argv
    assert spawn.call_args.kwargs["input"] is None


@pytest.mark.parametrize(
    "operation",
    [
        ("dist-upgrade",),
        ("check",),
        ("autoremove",),
        ("--only-upgrade", "--no-remove", "install", "libc6:arm64=1:2.39-0ubuntu8"),
        ("--no-remove", "install", "linux-image-example:arm64=1.2.3"),
    ],
)
def test_apt_simulation_uses_fixed_read_only_configuration(
    operation: tuple[str, ...], spawn: Mock
) -> None:
    argv = (*APT_SIMULATION_PREFIX, *operation)
    assert run(argv, timeout=5).argv == argv
    assert spawn.call_args.kwargs["stdin"] is None  # use only the fixed configuration pipe
    config = spawn.call_args.kwargs["input"]
    assert "#clear AptCli::Hooks;" in config
    assert "#clear APT::Install::Pre-Invoke;" in config
    assert 'APT::Update "false";' in config
    assert 'APT::Solver "internal";' in config
    assert 'Dir::Log::Planner "";' in config
    assert 'Dir::Log::Solver "";' in config


@pytest.fixture
def root_apply_test(monkeypatch: pytest.MonkeyPatch, spawn: Mock) -> Mock:
    monkeypatch.setattr("uptriage.util.proc.os.geteuid", lambda: 0)
    monkeypatch.setattr("uptriage.util.proc._has_container_marker", lambda: True)
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "test_apply_apt")
    monkeypatch.setenv("UPTRIAGE_TEST_SANDBOX", "1")
    return spawn


def test_apply_requires_actual_root(monkeypatch: pytest.MonkeyPatch, spawn: Mock) -> None:
    monkeypatch.setattr("uptriage.util.proc.os.geteuid", lambda: 1000)
    with pytest.raises(PermissionRequired, match="requires root"):
        apply_apt([("sample-package", "2.0")])
    spawn.assert_not_called()


def test_apply_refuses_host_pytest(root_apply_test: Mock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("UPTRIAGE_TEST_SANDBOX")
    with pytest.raises(PermissionError, match="in a container"):
        apply_apt([("sample-package", "2.0")])
    monkeypatch.setenv("UPTRIAGE_TEST_SANDBOX", "1")
    monkeypatch.setattr("uptriage.util.proc._has_container_marker", lambda: False)
    with pytest.raises(PermissionError, match="in a container"):
        apply_apt([("sample-package", "2.0")])
    root_apply_test.assert_not_called()


@pytest.mark.parametrize(
    "packages",
    [
        (),
        (("sample-package", "2.0"), ("sample-package", "2.1")),
        (("sample-package", "--option"),),
        (("--option", "2.0"),),
        (("sample-package", "2.0 extra"),),
    ],
)
def test_apply_rejects_invalid_batches(
    packages: tuple[tuple[str, str], ...], root_apply_test: Mock
) -> None:
    with pytest.raises(ValueError):
        apply_apt(packages)
    root_apply_test.assert_not_called()


def test_apply_has_fixed_order_and_isolated_environment(root_apply_test: Mock) -> None:
    result = apply_apt([("package-z", "1:2.0"), ("package-a:arm64", "2.0")], timeout=57)
    assert result.argv == (
        *APT_APPLY_PREFIX,
        "--only-upgrade",
        "--no-remove",
        "install",
        "package-z=1:2.0",
        "package-a:arm64=2.0",
    )
    assert result.argv[:11] == (
        "/usr/bin/apt-get",
        "-y",
        "-q",
        "-o",
        "DPkg::Lock::Timeout=60",
        "-o",
        "Acquire::Retries=3",
        "-o",
        "Dpkg::Options::=--force-confdef",
        "-o",
        "Dpkg::Options::=--force-confold",
    )
    assert "APT::Get::allow-downgrades=false" in result.argv
    assert "APT::Get::allow-change-held-packages=false" in result.argv
    args, kwargs = root_apply_test.call_args
    assert args == (result.argv,)
    assert kwargs["timeout"] == 57
    assert kwargs["env"] == {
        "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
        "LC_ALL": "C.UTF-8",
        "LANG": "C.UTF-8",
        "DEBIAN_FRONTEND": "noninteractive",
        "NEEDRESTART_SUSPEND": "1",
        "APT_LISTCHANGES_FRONTEND": "none",
    }


def test_apply_download_option_and_process_failure(root_apply_test: Mock) -> None:
    root_apply_test.return_value = subprocess.CompletedProcess((), 100, "", "APT failed")
    result = apply_apt([("package-z", "2.0")], download_only=True, allow_new=True)
    assert result.argv[len(APT_APPLY_PREFIX) :] == (
        "--download-only",
        "--no-remove",
        "install",
        "package-z=2.0",
    )
    assert result.returncode == 100
    assert result.stderr == "APT failed"
