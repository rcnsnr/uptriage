"""pytest configuration.

Golden rule (plan 06 section 1): no test may mutate host system state.
The RealRunner already refuses state-changing argv under pytest unless
UPTRIAGE_TEST_SANDBOX=1; this file additionally marks sandbox tests as
skipped when that variable is absent.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if os.environ.get("UPTRIAGE_TEST_SANDBOX") == "1":
        return
    skip = pytest.mark.skip(reason="requires UPTRIAGE_TEST_SANDBOX=1 (container sandbox)")
    for item in items:
        if "sandbox" in item.keywords:
            item.add_marker(skip)


@pytest.fixture()
def fixtures_dir() -> Path:
    return FIXTURES
