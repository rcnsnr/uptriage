"""uptriage — GPU-aware update triage for NVIDIA GB10 systems."""

import sys

__version__ = "0.2.1"


def require_supported_python() -> None:
    if sys.version_info < (3, 12):  # noqa: UP036 - the source launcher can start on older Python
        print("uptriage: Python 3.12 or newer is required", file=sys.stderr)
        raise SystemExit(3)
