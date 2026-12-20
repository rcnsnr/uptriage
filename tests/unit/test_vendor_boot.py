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


def test_preboot_accepts_dkms_built_modules_on_dkms_hosts(tmp_path: Path) -> None:
    """Review F5: DKMS hosts were refused by every verification path."""
    from uptriage.verify.kernel import host_uses_dkms

    fs = FsRoot(tmp_path)
    grub = fs.path("/boot/grub/grub.cfg")
    grub.parent.mkdir(parents=True)
    grub.write_text(
        "menuentry 'Ubuntu' {\n  linux /boot/vmlinuz-6.17.0-1008-generic root=fixture\n}\n",
        encoding="utf-8",
    )
    kernels = (
        # running kernel: DKMS-built module present, no precompiled package
        KernelInfo("6.17.0-1007-generic", True, None, None, True, True),
        # boot target: DKMS build completed for it as well
        KernelInfo("6.17.0-1008-generic", True, None, None, True, False),
    )
    assert host_uses_dkms(kernels) is True
    check = check_boot(fs, kernels, branch=570, require_nvidia=True, dkms_host=True)
    assert check.ok and "DKMS" in check.reason
    # without the DKMS build for the target kernel the check must fail closed
    missing = (kernels[0], KernelInfo("6.17.0-1008-generic", True, None, None, False, False))
    failed = check_boot(fs, missing, branch=570, require_nvidia=True, dkms_host=True)
    assert not failed.ok and "DKMS" in failed.reason
    # and a precompiled match remains acceptable evidence on any host
    precompiled = (kernels[0], KernelInfo("6.17.0-1008-generic", True, 570, "open", False, False))
    assert check_boot(fs, precompiled, branch=570, require_nvidia=True, dkms_host=True).ok
    # non-DKMS hosts keep the precompiled-only semantics
    assert not check_boot(fs, kernels, branch=570, require_nvidia=True).ok


def test_host_uses_dkms_requires_the_running_kernel(tmp_path: Path) -> None:
    from uptriage.verify.kernel import host_uses_dkms

    running_precompiled = (
        KernelInfo("6.17.0-1007-generic", True, 570, "open", True, True),
        KernelInfo("6.17.0-1008-generic", True, None, None, True, False),
    )
    assert host_uses_dkms(running_precompiled) is True  # running kernel carries the DKMS module
    no_dkms_running = (KernelInfo("6.17.0-1007-generic", True, 570, "open", False, True),)
    assert host_uses_dkms(no_dkms_running) is False
    assert host_uses_dkms(()) is False
