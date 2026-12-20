"""Rebuild a synthetic arm64 capsule in the amd64 capsule image and scan it."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from tests.sandbox.capsule_host import APP, build_host, build_repo
from tools.apt_capsule import capture
from tools.capsule_sim import in_capsule_container
from tools.sanitize import Sanitizer

from uptriage.backends.system import FsRoot

pytestmark = pytest.mark.sandbox
GOLDEN = Path(__file__).resolve().parents[1] / "golden" / "capsule-scan-synthetic.json"
SIMULATOR = Path(__file__).resolve().parents[2] / "tools" / "capsule_sim.py"


@pytest.fixture
def work(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if not in_capsule_container():
        pytest.skip("requires UPTRIAGE_TEST_SANDBOX=1 in the uptriage capsule image")
    if {name for _, name in socket.if_nameindex()} != {"lo"}:
        pytest.skip("run the capsule smoke test with --network none")
    path = tmp_path_factory.mktemp("capsule")
    path.chmod(0o755)
    return path


def test_synthetic_arm64_capsule_scans_without_emulation(work: Path) -> None:
    repo = work / "repo"
    build_repo(repo)
    host = build_host(work / "host", repo_uri=f"file:{repo}")
    archive = capture(
        "synthetic", work / "capsules", with_lists=False, fs=FsRoot(host), sanitizer=Sanitizer()
    )
    output = work / "scan.json"
    result = subprocess.run(  # noqa: S603 - fixed argv inside the dedicated capsule image
        [sys.executable, "-B", str(SIMULATOR), str(archive), "--update", "--output", str(output)],
        check=False,
        capture_output=True,
        text=True,
        timeout=600,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(output.read_text())
    summary = {
        "profile_id": report["host"]["profile_id"],
        "planes": report["planes"],
        "updates": [
            {key: update[key] for key in ("name", "arch", "installed_version", "candidate_version")}
            | {"tier": update["tier"], "rule_id": update["rule_id"]}
            for update in report["updates"]
        ],
    }
    assert APP == "uptriage-cs-app"
    assert summary == json.loads(GOLDEN.read_text())
