"""Exercise the installed launcher and CLI report as an unprivileged Docker user."""

from __future__ import annotations

import errno
import fcntl
import json
import os
import pty
import select
import signal
import stat
import struct
import subprocess
import sys
import termios
import time
from pathlib import Path

LAUNCHER = "/usr/bin/uptriage"
TIMEOUT = 30
# The isolated interpreter must ignore inherited import path overrides.
STARTUP_ENV = {"PYTHONHOME": "/nonexistent", "PYTHONPATH": "/nonexistent"}


def check_installation() -> None:
    runtime = Path("/usr/lib/uptriage")
    launcher = Path(LAUNCHER)
    for path in (
        Path("/usr"),
        launcher.parent,
        runtime.parent,
        launcher,
        runtime,
        *runtime.rglob("*"),
    ):
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or info.st_uid or info.st_gid or info.st_mode & 0o022:
            raise SystemExit(f"Installed path has unsafe ownership or permissions: {path}")

    with launcher.open(encoding="utf-8") as source:
        if source.readline().rstrip() != "#!/usr/bin/python3 -IB":
            raise SystemExit("Installed launcher must isolate the system Python import path")


def check_cli(version: str) -> None:
    metadata = subprocess.run(  # noqa: S603 - fixed installed launcher and informational flag
        [LAUNCHER, "--version"],
        capture_output=True,
        env=os.environ | STARTUP_ENV,
        text=True,
        timeout=TIMEOUT,
        check=True,
    )
    if metadata.stdout.splitlines() != [
        f"uptriage {version}",
        "Maintainer: uptriage maintainers",
        "License: Apache-2.0",
        "Source: https://github.com/rcnsnr/uptriage",
        "Issues: https://github.com/rcnsnr/uptriage/issues",
    ]:
        raise SystemExit("Installed CLI did not report its version and project metadata")

    result = subprocess.run(  # noqa: S603 - fixed installed launcher and read-only CLI arguments
        [LAUNCHER, "--no-tui", "--format", "json", "--exit-zero"],
        capture_output=True,
        env=os.environ | STARTUP_ENV,
        text=True,
        timeout=TIMEOUT,
        check=True,
    )
    report = json.loads(result.stdout)
    if report["tool_version"] != version or report["planes"]["apt"] != "ok":
        raise SystemExit("Installed CLI did not report its package version and working APT backend")


def check_tui() -> None:
    child, terminal = pty.fork()
    if child == 0:
        os.environ.update(STARTUP_ENV)
        os.environ["TERM"] = "xterm-256color"
        os.environ["TEXTUAL"] = "debug"
        os.execv(LAUNCHER, [LAUNCHER])  # noqa: S606 - fixed installed launcher with no arguments

    status = None
    quit_sent = False
    output = bytearray()
    try:
        fcntl.ioctl(terminal, termios.TIOCSWINSZ, struct.pack("HHHH", 36, 120, 0, 0))
        deadline = time.monotonic() + TIMEOUT
        while time.monotonic() < deadline:
            ready, _, _ = select.select([terminal], [], [], 0.25)
            if ready:
                try:
                    output.extend(os.read(terminal, 65536))
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise
            if not quit_sent and b"Quit" in output and b"uptriage" in output:
                os.write(terminal, b"q")
                quit_sent = True
            exited, wait_status = os.waitpid(child, os.WNOHANG)
            if exited:
                status = wait_status
                break
    finally:
        os.close(terminal)
        if status is None:
            os.kill(child, signal.SIGKILL)
            os.waitpid(child, 0)

    if not quit_sent or status is None or os.waitstatus_to_exitcode(status) != 0:
        raise SystemExit("Installed launcher did not render its default TUI and exit normally")


if __name__ == "__main__":
    if not Path("/.dockerenv").is_file() or os.geteuid() == 0:
        raise SystemExit("Run the installed package smoke as an unprivileged Docker user")
    check_installation()
    check_cli(sys.argv[1])
    check_tui()
    print("Installed CLI and default TUI passed")
