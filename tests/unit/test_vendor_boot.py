"""Fixture-driven tests for the OTA and next-boot checks."""

import json
import os
from pathlib import Path

from uptriage.backends.system import FsRoot, KernelInfo
from uptriage.backends.vendor_ota import detect_track
from uptriage.model import TrackState
from uptriage.verify.kernel import check_boot


def test_ota_track_states_and_unverified_requirements(tmp_path: Path) -> None:
    recipe = {
        "metadata": {"releaseDate": "2026-10-01T00:00:00Z", "required_match": []},
        "software": [{"name": "driver", "version": "580.10.1"}],
        "package": [{"name": "sample-kernel", "version": "1.0"}],
    }
    path = tmp_path / "spark-ota-test.json"
    path.write_text(json.dumps(recipe), encoding="utf-8")
    installed = {"sample-kernel": "1.0"}
    for version, expected in (
        ("595.1.2", TrackState.AHEAD),
        ("580.10.1", TrackState.ON_TRACK),
        ("580.9.1", TrackState.BEHIND),
        (None, TrackState.UNKNOWN),
    ):
        assert detect_track(tmp_path, version, installed.get, root_owned=False)[0] is expected
    installed["sample-kernel"] = "3.0"
    assert detect_track(tmp_path, "595.1.2", installed.get, root_owned=False)[0] is TrackState.TORN
    installed["sample-kernel"] = "1.0"
    recipe["metadata"]["required_match"] = ["Fixture firmware"]
    path.write_text(json.dumps(recipe), encoding="utf-8")
    assert (
        detect_track(tmp_path, "595.1.2", installed.get, root_owned=False)[0] is TrackState.UNKNOWN
    )


def test_preboot_matches_grub_default_and_blocks_missing_module(tmp_path: Path) -> None:
    fs = FsRoot(tmp_path)
    grub = fs.path("/boot/grub/grub.cfg")
    grub.parent.mkdir(parents=True)
    grub.write_text(
        "menuentry 'Ubuntu' {\n  linux /boot/vmlinuz-7.0.0-1025-nvidia root=fixture\n}\n"
        "menuentry 'Other' {\n  linux /vmlinuz-7.0.0-1030-nvidia root=fixture\n}\n",
        encoding="utf-8",
    )
    kernels = (
        KernelInfo("7.0.0-1025-nvidia", True, 595, "open", False, True),
        KernelInfo("7.0.0-1030-nvidia", True, None, None, False, False),
    )
    check = check_boot(fs, kernels, branch=595, require_nvidia=True)
    assert check.ok and not check.estimated
    explicit = check_boot(
        fs, kernels, branch=595, require_nvidia=True, selected="7.0.0-1030-nvidia"
    )
    assert not explicit.ok
    grub.unlink()
    guessed = check_boot(fs, kernels, branch=595, require_nvidia=True)
    assert guessed.estimated and not guessed.ok


def test_unreadable_or_invalid_recipes_give_unknown(tmp_path: Path) -> None:
    valid = {
        "metadata": {"releaseDate": "2026-10-01T00:00:00Z", "required_match": []},
        "software": [{"name": "driver", "version": "580.10.1"}],
        "package": [{"name": "sample-kernel", "version": "1.0"}],
    }
    broken = [
        "not json",
        json.dumps([]),
        json.dumps({"metadata": "x"}),
        json.dumps({**valid, "software": "driver"}),
        json.dumps({**valid, "metadata": {"releaseDate": "yesterday"}}),
        json.dumps({**valid, "metadata": {"releaseDate": "2026-10-01T00:00:00"}}),
        json.dumps({**valid, "metadata": {**valid["metadata"], "required_match": "all"}}),
        json.dumps({**valid, "software": [{"name": "driver", "version": "not a version!"}]}),
        "x" * (1024 * 1024 + 1),
    ]
    for index, text in enumerate(broken):
        (tmp_path / f"spark-ota-{index}.json").write_text(text, encoding="utf-8")
    (tmp_path / "spark-ota-dir.json").mkdir()
    state, detail = detect_track(tmp_path, "595.1.2", {}.get, root_owned=False)
    assert (state, detail) == (TrackState.UNKNOWN, "No readable OTA recipe")
    valid_path = tmp_path / "spark-ota-valid.json"
    valid_path.write_text(json.dumps(valid), encoding="utf-8")
    if os.geteuid() == 0:
        os.chown(valid_path, 65534, 65534)  # nobody: the recipe must stay untrusted
    assert detect_track(tmp_path, "595.1.2", {}.get, root_owned=True)[0] is TrackState.UNKNOWN
    assert detect_track(tmp_path, "595.1.2", {}.get, root_owned=False)[0] is TrackState.AHEAD
