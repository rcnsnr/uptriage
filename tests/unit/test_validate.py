"""T0.3: package name / version validation, injection attempts."""

from __future__ import annotations

import pytest

from uptriage.util.validate import (
    is_valid_package_name,
    is_valid_version,
    package_name,
    package_version_pair,
    version,
)

VALID_NAMES = [
    "libc6",
    "nvidia-driver-595-open",
    "libnvidia-compute-595",
    "python3.12",
    "linux-modules-nvidia-595-open-7.0.0-1025-nvidia",
    "libc6:arm64",
    "g++",
]
INVALID_NAMES = [
    "",
    "foo;rm -rf /",
    "foo bar",
    "-o",
    "--allow-downgrades",
    "foo`id`",
    "Foo",
    "-foo",
    "foo$(id)",
    "a" * 200,
    "foo\nbar",
    "../etc",
]


@pytest.mark.parametrize("name", VALID_NAMES)
def test_valid_names(name: str) -> None:
    assert package_name(name) == name
    assert is_valid_package_name(name)


@pytest.mark.parametrize("name", INVALID_NAMES)
def test_invalid_names(name: str) -> None:
    with pytest.raises(ValueError):
        package_name(name)
    assert not is_valid_package_name(name)


VALID_VERSIONS = [
    "595.99.02-0ubuntu1",
    "2.39-0ubuntu8.6",
    "1:12.3+dfsg-2ubuntu2",
    "13.0.0~rc1",
    "580.95.05-1ubuntu1.1",
    "1.20.2-1",
]
INVALID_VERSIONS = [
    "",
    "1.0;id",
    "1.0 x",
    "$(id)",
    "1.0`id`",
    "1.0\n",
    "--option",
]


@pytest.mark.parametrize("ver", VALID_VERSIONS)
def test_valid_versions(ver: str) -> None:
    assert version(ver) == ver
    assert is_valid_version(ver)


@pytest.mark.parametrize("ver", INVALID_VERSIONS)
def test_invalid_versions(ver: str) -> None:
    with pytest.raises(ValueError):
        version(ver)
    assert not is_valid_version(ver)


def test_pair() -> None:
    assert package_version_pair("libc6", "2.39-0ubuntu8.6") == "libc6=2.39-0ubuntu8.6"
    with pytest.raises(ValueError):
        package_version_pair("libc6;id", "1.0")
    with pytest.raises(ValueError):
        package_version_pair("libc6", "1.0;id")
