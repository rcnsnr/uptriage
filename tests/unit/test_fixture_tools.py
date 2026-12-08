from __future__ import annotations

import json
import tarfile
import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path

from tools.fixture_capture import _anonymous_tar_info, collect_fixture
from tools.sanitize import Sanitizer, sanitize_tree

from uptriage.backends.apt_meta import FixtureAptMetaSource
from uptriage.backends.system import FsRoot
from uptriage.util.proc import APT_SIMULATION_PREFIX, DPKG_INVENTORY, ProcResult


def test_sanitize_known_identifiers_and_is_idempotent() -> None:
    sanitizer = Sanitizer(hostname="sample-device", username="test-owner")
    text = (
        'DGX_SERIAL_NUMBER="ABCD1234"\n'
        "Linux sample-device 7.0.0-test\n"
        "Requested-By: test-owner (4521)\n"
        "location=/home/test-owner/data\n"
        "builder@build-machine\n"
        "GPU-aabbccdd-abcd-4321-bcdd-aabbccddeeff\n"
        "8b0e198cfefe4632a22a1d19a3f89999a4f315c5\n"
        "62:ad:f2:3e:9b:08\n"
        "addresses: 10.3.1.2 / fdce:23:1::5\n"
        "network: https://credential:value@mirror.example.test\n"
        "serial-looking: 1234567890123\n"
        "api_key=sensitive-test-value\n"
    )
    expected = (
        "Linux uptriage-host 7.0.0-test\n"
        "Requested-By: user (1000)\n"
        "location=/home/user/data\n"
        "user@example.com\n"
        "GPU-00000000-0000-0000-0000-000000000000\n"
        "0000000000000000000000000000000000000000\n"
        "00:00:00:00:00:00\n"
        "addresses: 192.0.2.1 / 2001:db8::1\n"
        "network: https://mirror.example.test\n"
        "serial-looking: REDACTED\n"
        "api_key=REDACTED\n"
    )
    assert sanitizer.text(text) == expected
    assert sanitizer.text(expected) == expected


def test_check_leaves_fixture_unchanged_then_scrubbing_preserves_json(tmp_path: Path) -> None:
    data = {"info": {"name": "GX10", "hostname": "sample"}, "DGX_SERIAL_NUMBER": "synthetic"}
    package = tmp_path / "host.json"
    package.write_text(json.dumps(data))
    serial = tmp_path / "product_serial"
    serial.write_text("sample")
    sanitizer = Sanitizer()

    assert len(sanitize_tree(tmp_path, sanitizer, check=True)) == 2
    assert json.loads(package.read_text()) == data
    assert serial.is_file()
    assert sanitize_tree(tmp_path, sanitizer, check=False) == []
    assert json.loads(package.read_text()) == {
        "info": {"name": "GX10", "hostname": "uptriage-host"}
    }
    assert not serial.exists()
    assert sanitize_tree(tmp_path, sanitizer, check=True) == []


def test_check_rejects_symlink_without_reading_target(tmp_path: Path) -> None:
    path = tmp_path / "not-local"
    path.symlink_to(tmp_path / "unavailable")
    assert sanitize_tree(tmp_path, Sanitizer(), check=True) == ["not-local: unsafe fixture path"]
    assert not (tmp_path / "unavailable").exists()


def test_archive_header_omits_account_identifiers() -> None:
    item = tarfile.TarInfo("fixture")
    item.uid, item.gid = 1005, 1112
    item.uname, item.gname = ("example-user", "example-group")
    result = _anonymous_tar_info(item)
    assert (result.uid, result.gid, result.uname, result.gname) == (0, 0, "", "")


class CaptureRunner:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    def run(
        self,
        argv: Sequence[str],
        *,
        timeout: float,
        env_extra: Mapping[str, str] | None = None,
    ) -> ProcResult:
        args = tuple(argv)
        self.calls.append(args)
        output = {
            DPKG_INVENTORY: "test-app\ttest-source\t1.0\tii \nremoved\tremoved\t0.1\trc \n",
            ("/usr/bin/uname", "-r"): "7.0.0-test\n",
        }.get(args, "")
        return ProcResult(args, 0, output, "")


def test_capture_round_trips_and_omits_raw_ota_packages(tmp_path: Path) -> None:
    root = tmp_path / "host"
    ota = root / "opt/nvidia/spark-ota-check/metadata"
    ota.mkdir(parents=True)
    (ota / "spark-ota-example.json").write_text(
        json.dumps({"metadata": {"name": "test"}, "software": [], "packages": ["test-app"]})
    )
    etc = root / "etc"
    etc.mkdir()
    (etc / "dgx-release").write_text('DGX_NAME="DGX Spark"\nDGX_SERIAL_NUMBER="ABCD1234"\n')
    fixture = tmp_path / "apt-meta.json"
    fixture.write_text(
        json.dumps(
            {
                "upgradable": [
                    {"name": "test-app", "candidate_version": "2.0", "installed_version": "1.0"}
                ],
                "installed": {"test-app": "1.0"},
                "installed_sources": {"test-app": "test-source"},
                "holds": ["test-app"],
            }
        )
    )
    target = tmp_path / "result"
    runner = CaptureRunner()
    sanitizer = Sanitizer()
    original = FixtureAptMetaSource(fixture)
    collect_fixture(target, FsRoot(root), runner, original, sanitizer)
    loaded = FixtureAptMetaSource(target / "apt-meta.json")
    assert loaded.upgradable() == original.upgradable()
    assert loaded.holds() == {"test-app"}
    assert loaded.installed_source("test-app") == "test-source"
    assert loaded.installed("removed") is None
    assert (*APT_SIMULATION_PREFIX, "dist-upgrade") in runner.calls
    commands = target / "commands"
    assert tomllib.loads((commands / "index.toml").read_text())["command"][0]["returncode"] == 0
    assert json.loads((commands / "ota-recipes-summary.json").read_text()) == [
        {"file": "spark-ota-example.json", "metadata": {"name": "test"}, "software": []}
    ]
    assert (target / "root/etc/dgx-release").read_text() == 'DGX_NAME="DGX Spark"\n'
    assert sanitize_tree(target, sanitizer, check=True) == []
