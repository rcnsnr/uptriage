"""Read NVIDIA OTA recipes as data and compare them to package metadata."""

from __future__ import annotations

import json
import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from uptriage.model import TrackState
from uptriage.util.debver import compare
from uptriage.util.validate import is_valid_package_name, is_valid_version

_MAX_RECIPE = 1024 * 1024


@dataclass(frozen=True, slots=True)
class Recipe:
    released: datetime
    driver: str
    packages: tuple[tuple[str, str], ...]
    required_match: tuple[str, ...]


def _read_recipe(path: Path, *, root_owned: bool) -> Recipe | None:
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(descriptor, "rb") as stream:
            info = os.fstat(stream.fileno())
            secure = info.st_uid == 0 and not info.st_mode & 0o022
            if not stat.S_ISREG(info.st_mode) or (root_owned and not secure):
                return None
            raw = stream.read(_MAX_RECIPE + 1)
        if len(raw) > _MAX_RECIPE:
            return None
        return parse_recipe(json.loads(raw))
    except (OSError, ValueError, RecursionError):
        return None


def _versions(items: Any) -> dict[str, str]:
    if not isinstance(items, list):
        return {}
    return {
        name: version
        for entry in items
        if isinstance(entry, dict)
        and isinstance(name := entry.get("name"), str)
        and isinstance(version := entry.get("version"), str)
        and is_valid_version(version)
    }


def parse_recipe(data: Any) -> Recipe | None:
    if not isinstance(data, dict) or not isinstance(meta := data.get("metadata"), dict):
        return None
    driver = _versions(data.get("software")).get("driver")
    raw_date = meta.get("releaseDate")
    if not driver or not isinstance(raw_date, str):
        return None
    try:
        released = datetime.fromisoformat(raw_date)
    except ValueError:
        return None
    if released.tzinfo is None:
        return None
    required = meta.get("required_match") or []
    if not isinstance(required, list) or not all(isinstance(name, str) for name in required):
        return None
    packages = tuple(
        (name, version)
        for name, version in _versions(data.get("package")).items()
        if is_valid_package_name(name)
    )
    return Recipe(released, driver, packages, tuple(required))


def detect_track(
    directory: Path,
    driver: str | None,
    installed: Callable[[str], str | None],
    *,
    threshold_pct: int = 70,
    root_owned: bool = True,
) -> tuple[TrackState, str]:
    recipes = (
        _read_recipe(path, root_owned=root_owned) for path in directory.glob("spark-ota-*.json")
    )
    latest = max(
        (recipe for recipe in recipes if recipe is not None),
        key=lambda recipe: (recipe.released, recipe.driver),
        default=None,
    )
    if latest is None:
        return TrackState.UNKNOWN, "No readable OTA recipe"
    if driver is None or not is_valid_version(driver):
        return TrackState.UNKNOWN, "Installed driver version is unavailable"

    installed_packages = {
        name: (current, version)
        for name, version in latest.packages
        if (current := installed(name)) is not None
    }
    matches = sum(current == expected for current, expected in installed_packages.values())
    total = len(installed_packages)
    detail = f"OTA driver {latest.driver}; {matches}/{total} installed recipe packages match"
    if total and matches * 100 < total * threshold_pct:
        return TrackState.TORN, detail
    for name in latest.required_match:
        if name in installed_packages:
            current, expected = installed_packages[name]
            if current != expected:
                return TrackState.TORN, f"{detail}; a required package differs"
        else:
            return TrackState.UNKNOWN, f"{detail}; required firmware or packages are unverified"
    ordering = compare(driver, latest.driver)
    track = (
        TrackState.AHEAD
        if ordering > 0
        else TrackState.BEHIND
        if ordering < 0
        else TrackState.ON_TRACK
    )
    return track, detail
