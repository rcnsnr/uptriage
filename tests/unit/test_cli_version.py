"""T0.2: --version works and exits 0."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from uptriage import __version__, require_supported_python
from uptriage.cli import main

ROOT = Path(__file__).resolve().parent.parent.parent


def test_main_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    captured = capsys.readouterr()
    assert captured.out.splitlines() == [
        f"uptriage {project['version']}",
        f"Maintainer: {project['authors'][0]['name']}",
        f"License: {project['license']}",
        f"Source: {project['urls']['Repository']}",
        f"Issues: {project['urls']['Issues']}",
    ]
    assert not captured.err


def test_bin_wrapper_version() -> None:
    proc = subprocess.run(  # noqa: S603 - invoke this checkout's fixed version query
        [sys.executable, str(ROOT / "bin" / "uptriage"), "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert __version__ in proc.stdout


def test_old_python_reports_unsupported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with monkeypatch.context() as patch, pytest.raises(SystemExit) as exc:
        patch.setattr(sys, "version_info", (3, 10))
        require_supported_python()
    assert exc.value.code == 3
    assert "Python 3.12 or newer is required" in capsys.readouterr().err


def test_module_version() -> None:
    proc = subprocess.run(  # noqa: S603 - invoke this interpreter's fixed module version query
        [sys.executable, "-m", "uptriage", "--version"],
        capture_output=True,
        text=True,
        check=False,
        env={"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin"},
    )
    assert proc.returncode == 0
    assert __version__ in proc.stdout
