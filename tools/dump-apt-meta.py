#!/usr/bin/python3
"""Write sanitized APT metadata in the uptriage fixture format to stdout."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from fixture_capture import apt_metadata, current_sanitizer, required_query, sanitized_json

from uptriage.backends.apt_meta import PythonAptMetaSource
from uptriage.backends.system import FsRoot
from uptriage.util.proc import DPKG_INVENTORY, RealRunner


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    if os.geteuid() == 0:
        parser.error("metadata capture must run as an unprivileged user")
    sanitizer = current_sanitizer()
    runner = RealRunner()
    try:
        inventory = required_query(runner, DPKG_INVENTORY, timeout=30)
        data = apt_metadata(PythonAptMetaSource(FsRoot(Path("/")), runner), inventory.stdout)
    except (OSError, ValueError, RuntimeError, ImportError) as exc:
        parser.exit(1, f"dump-apt-meta: {sanitizer.text(str(exc))}\n")
    print(sanitized_json(data, sanitizer), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
