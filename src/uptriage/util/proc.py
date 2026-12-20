"""Read-only subprocess entry points and a separate, constrained APT apply path."""

from __future__ import annotations

import math
import os
import re
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Protocol

from uptriage.errors import PermissionRequired
from uptriage.util.validate import is_valid_package_name, is_valid_version, package_version_pair

BASE_ENV: Mapping[str, str] = MappingProxyType(
    {
        "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
        "LC_ALL": "C.UTF-8",
        "LANG": "C.UTF-8",
        "DEBIAN_FRONTEND": "noninteractive",
    }
)

APT_MEMORY_OPTIONS = ("-o", "Dir::Cache::pkgcache=", "-o", "Dir::Cache::srcpkgcache=")
APT_SIMULATION_PREFIX = (
    "/usr/bin/apt-get",
    "-s",
    "-c",
    "/dev/stdin",
    "-o",
    "Debug::NoLocking=1",
    "-o",
    "APT::Color=0",
    *APT_MEMORY_OPTIONS,
)
DPKG_INVENTORY = (
    "/usr/bin/dpkg-query",
    "-W",
    r"-f=${Package}\t${source:Package}\t${Version}\t${db:Status-Abbrev}\n",
)

DPKG_SELECTIONS = ("/usr/bin/dpkg", "--get-selections")
DPKG_VERSIONS = (
    "/usr/bin/dpkg-query",
    "-W",
    r"-f=${binary:Package}\t${Version}\t${db:Status-Abbrev}\n",
)
NEEDRESTART_BATCH = ("/usr/sbin/needrestart", "-b")

# APT reads this after the system configuration. Its install and upgrade
# commands can invoke hooks even with -s. Supply the override on a pipe.
_APT_SIMULATION_CONFIG = """\
#clear AptCli::Hooks;
#clear APT::Install::Pre-Invoke;
#clear APT::Install::Post-Invoke;
#clear APT::Install::Post-Invoke-Success;
#clear DPkg::Pre-Invoke;
#clear DPkg::Post-Invoke;
#clear DPkg::Pre-Install-Pkgs;
#clear DPkg::Tools;
APT::Update "false";
APT::Solver "internal";
APT::Planner "internal";
Dir::Log::Planner "";
Dir::Log::Solver "";
APT::Get::Always-Include-Phased-Updates "false";
"""
_APT_INSTALL = ("--no-remove", "install")
_APT_UPGRADE_INSTALL = ("--only-upgrade", *_APT_INSTALL)
APT_APPLY_PREFIX = (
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
    "-o",
    "APT::Solver=internal",
    "-o",
    "APT::Planner=internal",
    "-o",
    "APT::Get::Always-Include-Phased-Updates=false",
    "-o",
    "APT::Get::allow-downgrades=false",
    "-o",
    "APT::Get::allow-change-held-packages=false",
    "-o",
    "APT::Get::allow-remove-essential=false",
    "-o",
    "APT::Get::Force-Yes=false",
    "-o",
    "APT::Get::AllowUnauthenticated=false",
    "-o",
    "APT::Get::Fix-Broken=false",
    "-o",
    "APT::Get::ReInstall=false",
)
_APT_APPLY_ENV: Mapping[str, str] = MappingProxyType(
    {
        **BASE_ENV,
        "NEEDRESTART_SUSPEND": "1",
        "APT_LISTCHANGES_FRONTEND": "none",
    }
)
_APT_SIMULATION_COMMANDS = {("dist-upgrade",), ("check",), ("autoremove",)}
_APT_POLICY_PREFIX = ("/usr/bin/apt-cache", *APT_MEMORY_OPTIONS, "policy")
_DPKG_SOURCE_PATH = re.compile(
    r"/etc/apt/(?:sources\.list|sources\.list\.d/[A-Za-z0-9_.-]+\.(?:list|sources))"
)
_SYSTEMCTL_UNIT_QUERIES = {
    ("is-active", "--"),
    ("is-enabled", "--"),
    ("show", "--property=LoadState", "--property=ActiveState", "--"),
}
_SYSTEMD_SERVICE = re.compile(r"[A-Za-z0-9_.@][A-Za-z0-9_.@:-]*\.(?:service|timer)")
UPTRIAGE_TIMERS = {
    "scan": "uptriage-scan.timer",
}
_TIMER_ACTIONS = {"enable": ("enable", "--now"), "disable": ("disable", "--now")}
_EXACT_QUERIES = {
    DPKG_INVENTORY,
    DPKG_SELECTIONS,
    DPKG_VERSIONS,
    NEEDRESTART_BATCH,
    ("/usr/bin/dpkg", "--audit"),
    ("/usr/bin/systemctl", "get-default"),
    ("/usr/bin/uname", "-m"),
    ("/usr/bin/uname", "-r"),
}


@dataclass(frozen=True, slots=True)
class ProcResult:
    argv: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False


class Runner(Protocol):
    def run(
        self,
        argv: Sequence[str],
        *,
        timeout: float,
        env_extra: Mapping[str, str] | None = None,
    ) -> ProcResult: ...


def _valid_package_version(argument: str) -> bool:
    name, _, version = argument.partition("=")
    return is_valid_package_name(name) and is_valid_version(version)


def _allowed_simulation(arguments: tuple[str, ...]) -> bool:
    if arguments in _APT_SIMULATION_COMMANDS:
        return True
    for prefix in (_APT_UPGRADE_INSTALL, _APT_INSTALL):
        packages = arguments[len(prefix) :]
        if arguments[: len(prefix)] == prefix:
            return bool(packages) and all(_valid_package_version(arg) for arg in packages)
    return False


def _allowed_read_only(argv: tuple[str, ...]) -> bool:
    if argv in _EXACT_QUERIES:
        return True
    if argv[: len(APT_SIMULATION_PREFIX)] == APT_SIMULATION_PREFIX:
        return _allowed_simulation(argv[len(APT_SIMULATION_PREFIX) :])
    if argv[: len(_APT_POLICY_PREFIX)] == _APT_POLICY_PREFIX:
        return all(is_valid_package_name(arg) for arg in argv[len(_APT_POLICY_PREFIX) :])
    if argv[:2] == ("/usr/bin/dpkg", "-S"):
        return bool(argv[2:]) and all(_DPKG_SOURCE_PATH.fullmatch(path) for path in argv[2:])
    return (
        argv[:1] == ("/usr/bin/systemctl",)
        and argv[1:-1] in _SYSTEMCTL_UNIT_QUERIES
        and _SYSTEMD_SERVICE.fullmatch(argv[-1]) is not None
    )


def _as_text(value: bytes | str | None) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value or ""


def _execute(
    argv: tuple[str, ...],
    *,
    timeout: float,
    input_text: str | None = None,
    env: Mapping[str, str] = BASE_ENV,
) -> ProcResult:
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    try:
        proc = subprocess.run(  # noqa: S603 -- only verified command shapes reach this call
            argv,
            shell=False,
            stdin=subprocess.DEVNULL if input_text is None else None,
            input=input_text,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=dict(env),
            check=False,
        )
        return ProcResult(argv, proc.returncode, proc.stdout, proc.stderr)
    except subprocess.TimeoutExpired as exc:
        return ProcResult(argv, 124, _as_text(exc.stdout), _as_text(exc.stderr), timed_out=True)
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"command not found: {argv[0]}") from exc


class RealRunner:
    """Run only allowlisted system queries, including bounded APT simulations."""

    def run(
        self,
        argv: Sequence[str],
        *,
        timeout: float,
        env_extra: Mapping[str, str] | None = None,
    ) -> ProcResult:
        argv = tuple(argv)
        if not argv:
            raise ValueError("empty argv")
        if not os.path.isabs(argv[0]):
            raise ValueError(f"argv[0] must be an absolute path, got: {argv[0]!r}")
        if env_extra:
            raise PermissionError("read-only commands do not accept environment overrides")
        if not _allowed_read_only(argv):
            raise PermissionError("command is not allowed by the read-only runner")
        config = _APT_SIMULATION_CONFIG if argv[0] == "/usr/bin/apt-get" else None
        env = {**BASE_ENV, "NEEDRESTART_MODE": "l"} if argv == NEEDRESTART_BATCH else BASE_ENV
        return _execute(argv, timeout=timeout, input_text=config, env=env)


def run(
    argv: Sequence[str],
    *,
    timeout: float,
    env_extra: Mapping[str, str] | None = None,
) -> ProcResult:
    """Run a read-only command with a fresh RealRunner."""
    return RealRunner().run(argv, timeout=timeout, env_extra=env_extra)


def _has_container_marker() -> bool:
    return any(
        Path(marker).is_file()
        for marker in ("/.dockerenv", "/run/.containerenv", "/run/systemd/container")
    )


def apply_apt(
    packages: Sequence[tuple[str, str]],
    *,
    download_only: bool = False,
    allow_new: bool = False,
    timeout: float = 1800,
) -> ProcResult:
    """Execute an approved batch of exact package versions after application gates."""
    if os.geteuid() != 0:
        raise PermissionRequired("applying APT updates requires root")
    sandbox = os.environ.get("UPTRIAGE_TEST_SANDBOX") == "1"
    if ("PYTEST_CURRENT_TEST" in os.environ or sandbox) and not (
        sandbox and _has_container_marker()
    ):
        raise PermissionError("testing APT apply requires UPTRIAGE_TEST_SANDBOX=1 in a container")
    if not packages:
        raise ValueError("an APT batch must contain at least one package")
    pairs = tuple(package_version_pair(name, version) for name, version in packages)
    if len({name for name, _ in packages}) != len(packages):
        raise ValueError("an APT batch cannot specify a package more than once")
    download_arg = ("--download-only",) if download_only else ()
    install_args = _APT_INSTALL if allow_new else _APT_UPGRADE_INSTALL
    return _execute(
        (*APT_APPLY_PREFIX, *download_arg, *install_args, *pairs),
        timeout=timeout,
        env=_APT_APPLY_ENV,
    )


APT_UPDATE = (
    "/usr/bin/apt-get",
    "-o",
    "DPkg::Lock::Timeout=60",
    "-o",
    "Acquire::Retries=3",
    "update",
)


def refresh_apt_lists(*, timeout: float = 300) -> ProcResult:
    """Run `apt-get update`; only ever invoked by an explicit `--refresh` (plan 03 section 6.2)."""
    if os.geteuid() != 0:
        raise PermissionRequired("refreshing the APT package lists requires root")
    sandbox = os.environ.get("UPTRIAGE_TEST_SANDBOX") == "1"
    if ("PYTEST_CURRENT_TEST" in os.environ or sandbox) and not (
        sandbox and _has_container_marker()
    ):
        raise PermissionError(
            "testing an APT refresh requires UPTRIAGE_TEST_SANDBOX=1 in a container"
        )
    return _execute(APT_UPDATE, timeout=timeout, env=BASE_ENV)


def change_timer(action: str, timer: str, *, runner: Runner | None = None) -> ProcResult:
    """Enable or disable one of uptriage's own timers; only called for an explicit user request."""
    if os.geteuid() != 0:
        raise PermissionRequired("changing an uptriage timer requires root")
    sandbox = os.environ.get("UPTRIAGE_TEST_SANDBOX") == "1"
    if runner is None and (
        ("PYTEST_CURRENT_TEST" in os.environ or sandbox)
        and not (sandbox and _has_container_marker())
    ):
        raise PermissionError(
            "testing timer changes requires UPTRIAGE_TEST_SANDBOX=1 in a container"
        )
    if action not in _TIMER_ACTIONS or timer not in UPTRIAGE_TIMERS.values():
        raise ValueError("unsupported timer action")
    argv = ("/usr/bin/systemctl", *_TIMER_ACTIONS[action], "--", timer)
    if runner is not None:
        return runner.run(argv, timeout=30)
    return _execute(argv, timeout=30)
