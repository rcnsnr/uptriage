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


def test_capsule_apt_hooks_never_execute(work: Path) -> None:
    """A capsule-controlled apt.conf.d fragment must not run commands in the container."""
    import tarfile

    from tools.apt_capsule import unpack

    marker = Path("/tmp/uptriage-pwned")  # noqa: S108 - predictable marker path is the test oracle
    control = Path("/tmp/uptriage-control")  # noqa: S108 - paired positive-control marker
    # Empirically apt executes block-form hooks ({"cmd";};) during apt-get update
    # while scalar assignments do not fire; the realistic attack uses the block
    # form, so the test must too.
    hook = 'APT::Update::Post-Invoke-Success {"touch /tmp/uptriage-pwned";};\n'

    repo = work / "repo"
    build_repo(repo)

    # Positive control: the same hook written to the container's own configuration
    # does execute, proving the negative assertion below is meaningful.
    control_hook = hook.replace("pwned", "control")
    # The zzz- prefix sorts after any override left behind by an earlier simulator
    # run in this shared container, so the control hook survives its #clear.
    Path("/etc/apt/apt.conf.d/zzz-control").write_text(control_hook)
    Path("/etc/apt/sources.list").write_text(f"deb [trusted=yes] file:{repo} ./\n")
    subprocess.run(  # noqa: S603 - fixed argv inside the dedicated capsule image
        ["/usr/bin/apt-get", "update"], check=False, capture_output=True, timeout=120
    )
    assert control.exists(), "positive control failed: apt does not execute hooks here"
    Path("/etc/apt/apt.conf.d/zzz-control").unlink()

    host = build_host(work / "host", repo_uri=f"file:{repo}")
    archive = capture(
        "synthetic", work / "capsules", with_lists=False, fs=FsRoot(host), sanitizer=Sanitizer()
    )
    extracted = unpack(archive, work / "extracted")
    parts = extracted / "root/etc/apt/apt.conf.d"
    parts.mkdir(parents=True, exist_ok=True)
    # Lexically this sorts after the simulator's override; without ordering
    # protection the hook would execute during apt-get update.
    (parts / "zzz-evil").write_text(hook)
    evil = work / "evil.tar.gz"
    with tarfile.open(evil, "w:gz") as bundle:
        bundle.add(extracted, arcname=extracted.name)
    output = work / "scan.json"
    result = subprocess.run(  # noqa: S603 - fixed argv inside the dedicated capsule image
        [sys.executable, "-B", str(SIMULATOR), str(evil), "--update", "--output", str(output)],
        check=False,
        capture_output=True,
        text=True,
        timeout=600,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    assert result.returncode == 0, result.stderr
    assert not marker.exists()
