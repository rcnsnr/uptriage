"""Known-bad firmware records (plan 10 B4): data, not code."""

from __future__ import annotations

import fnmatch
import tomllib
from dataclasses import dataclass
from functools import cache
from importlib import resources

from uptriage.errors import ConfigError


@dataclass(frozen=True, slots=True)
class KnownBadFirmware:
    record_id: str
    package: str
    versions: tuple[str, ...]
    gpu_vendor: str | None
    component: str
    summary: str
    sysfs: tuple[tuple[str, str], ...]
    sources: tuple[str, ...]

    def matches_package(self, name: str, version: str, vendor: str) -> bool:
        return (
            name.split(":", 1)[0] == self.package
            and (self.gpu_vendor is None or self.gpu_vendor == vendor)
            and any(fnmatch.fnmatchcase(version, glob) for glob in self.versions)
        )


def parse_records(text: str) -> tuple[KnownBadFirmware, ...]:
    try:
        data = tomllib.loads(text)
        records = tuple(
            KnownBadFirmware(
                record_id=str(entry["id"]),
                package=str(entry["package"]),
                versions=tuple(str(glob) for glob in entry["versions"]),
                gpu_vendor=entry.get("gpu_vendor"),
                component=str(entry["component"]),
                summary=str(entry["summary"]),
                sysfs=tuple(sorted((str(k), str(v)) for k, v in entry.get("sysfs", {}).items())),
                sources=tuple(str(url) for url in entry["sources"]),
            )
            for entry in data.get("firmware", [])
        )
    except (tomllib.TOMLDecodeError, KeyError, TypeError, AttributeError) as exc:
        raise ConfigError(f"invalid known-bad firmware data: {exc}") from exc
    if any(not record.sources or not record.versions for record in records):
        raise ConfigError("every known-bad firmware record needs versions and a public source")
    return records


@cache
def known_bad_firmware() -> tuple[KnownBadFirmware, ...]:
    text = resources.files("uptriage.policy").joinpath("known_bad_firmware.toml").read_text()
    return parse_records(text)
