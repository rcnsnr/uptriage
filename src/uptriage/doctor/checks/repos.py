"""APT repository hygiene: duplicates, PPAs, global keys, leftover configuration."""

from __future__ import annotations

from collections import defaultdict
from urllib.parse import urlsplit

from uptriage.backends.apt_meta import SourceEntry
from uptriage.doctor.catalog import finding
from uptriage.doctor.inputs import DoctorInput
from uptriage.model import Finding
from uptriage.profiles import matches_any

_CONFIG_LEFTOVERS = (".dpkg-dist", ".dpkg-new", ".ucf-dist")
_DEFAULT_PPA_SITES = ("ppa.launchpadcontent.net", "ppa.launchpad.net")


def _normalized(uri: str) -> str:
    parsed = urlsplit(uri)
    return f"{parsed.scheme}://{(parsed.hostname or '').casefold()}{parsed.path.rstrip('/')}"


def check_duplicates(data: DoctorInput) -> list[Finding]:
    files: dict[tuple[str, str], set[str]] = defaultdict(set)
    for entry in data.sources:
        for uri in entry.uris:
            for suite in entry.suites:
                files[(_normalized(uri), suite)].add(entry.file)
    evidence = [
        f"{uri} {suite}: {', '.join(sorted(names))}"
        for (uri, suite), names in sorted(files.items())
        if len(names) > 1
    ]
    return [finding("UPT-REPO-001", evidence)] if evidence else []


def _ppa_sites(data: DoctorInput) -> tuple[str, ...]:
    sites = data.profile.tiers.get("T5", {}).get("ppa_sites", _DEFAULT_PPA_SITES)
    return tuple(str(site) for site in sites)


def _ppa_name(entry: SourceEntry, sites: tuple[str, ...]) -> str | None:
    for uri in entry.uris:
        parsed = urlsplit(uri)
        if (parsed.hostname or "") in sites:
            parts = [part for part in parsed.path.split("/") if part]
            return "/".join(parts[:2]) if len(parts) >= 2 else parsed.path  # noqa: PLR2004
    return None


def _vendor_owner(data: DoctorInput, owner: str | None) -> bool:
    globs = data.profile.tiers.get("T1", {}).get("vendor_source_owner_globs", [])
    return owner is not None and matches_any(owner, list(globs)) is not None


def check_ppas(data: DoctorInput) -> list[Finding]:
    sites = _ppa_sites(data)
    vendor: set[str] = set()
    other: set[str] = set()
    for entry in data.sources:
        if (name := _ppa_name(entry, sites)) is None:
            continue
        if _vendor_owner(data, entry.owner):
            vendor.add(f"{name} (installed by {entry.owner})")
        else:
            other.add(f"{name} ({entry.file})")
    findings = []
    if other:
        findings.append(finding("UPT-REPO-002", sorted(other)))
    if vendor:
        findings.append(finding("UPT-REPO-003", sorted(vendor)))
    return findings


def check_global_keys(data: DoctorInput) -> list[Finding]:
    evidence = [
        f"{name}: no owning package"
        for path in data.fs.glob("/etc/apt/trusted.gpg.d/*")
        if path.is_file()
        and (name := "/" + path.relative_to(data.fs.root).as_posix()) not in data.owners
    ]
    if data.fs.path("/etc/apt/trusted.gpg").is_file():
        evidence.append("/etc/apt/trusted.gpg: legacy global keyring")
    return [finding("UPT-REPO-004", evidence)] if evidence else []


def check_config_leftovers(data: DoctorInput) -> list[Finding]:
    leftovers = sorted(
        "/" + path.relative_to(data.fs.root).as_posix()
        for path in data.fs.path("/etc/apt").rglob("*")
        if path.name.endswith(_CONFIG_LEFTOVERS) and path.is_file()
    )
    return [finding("UPT-REPO-005", leftovers)] if leftovers else []


def check_multiple_origins(data: DoctorInput) -> list[Finding]:
    evidence = []
    for item in data.updates:
        sites = sorted({origin.site for origin in item.update.origins if origin.site})
        if len(sites) > 1:
            evidence.append(
                f"{item.update.name} {item.update.candidate_version}: {', '.join(sites)}"
            )
    return [finding("UPT-REPO-006", sorted(evidence))] if evidence else []


def check_proposed(data: DoctorInput) -> list[Finding]:
    evidence = sorted(
        {
            f"{entry.file}: {suite}"
            for entry in data.sources
            for suite in entry.suites
            if suite.endswith("-proposed")
        }
    )
    return [finding("UPT-REPO-007", evidence)] if evidence else []


CHECKS = (
    check_duplicates,
    check_ppas,
    check_global_keys,
    check_config_leftovers,
    check_multiple_origins,
    check_proposed,
)
