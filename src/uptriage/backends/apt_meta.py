"""apt metadata backend via python-apt (plan 03 section 5.2).

Read-only: the cache is opened once, never committed, never updated.
All access is behind the AptMetaSource protocol so tests can substitute
FixtureAptMetaSource backed by JSON captured with tools/dump-apt-meta.py.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import unquote, urlsplit

from uptriage.backends.system import FsRoot
from uptriage.errors import EnvironmentUnsupported
from uptriage.model import Action, Origin, PackageUpdate, Plane
from uptriage.util.log import get
from uptriage.util.proc import Runner

log = get("backends.apt_meta")

SECURITY_ORIGINS = frozenset({"Ubuntu", "UbuntuESM", "UbuntuESMApps"})


@dataclass(frozen=True, slots=True)
class SourceEntry:
    """One apt repository definition from sources.list(.d)."""

    file: str
    uris: tuple[str, ...]
    suites: tuple[str, ...]
    components: tuple[str, ...]
    owner: str | None  # dpkg -S owning package, if any


class AptMetaSource(Protocol):
    def upgradable(self) -> list[PackageUpdate]: ...

    def installed(self, name: str) -> str | None: ...

    def installed_source(self, name: str) -> str | None: ...

    def holds(self) -> set[str]: ...

    def sources(self) -> list[SourceEntry]: ...


def _public_uri(candidate: Any) -> str | None:
    """The candidate's package file URI without credentials, or None."""
    try:
        uri = str(candidate.uri)
        parsed = urlsplit(uri)
    except (AttributeError, ValueError, StopIteration):
        return None
    if (
        parsed.scheme not in {"http", "https"}
        or parsed.username
        or parsed.password
        or not parsed.hostname
    ):
        return None
    # netloc keeps the port and IPv6 brackets; credentials are rejected above.
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"


def _url_key(uri: str) -> tuple[str, str, int | None, str] | None:
    try:
        parsed = urlsplit(uri)
        default_port = {"http": 80, "https": 443}.get(parsed.scheme)
        return (
            parsed.scheme,
            parsed.hostname or "",
            parsed.port or default_port,
            unquote(parsed.path).rstrip("/"),
        )
    except ValueError:
        return None


def parse_source_files(fs: FsRoot) -> list[SourceEntry]:
    """Parse .sources (deb822) and .list files for site/suite matching."""
    entries: list[SourceEntry] = []
    for directory in ("/etc/apt/sources.list.d",):
        base = fs.path(directory)
        if not base.is_dir():
            continue
        for path in sorted(base.iterdir()):
            if path.name.endswith((".save", ".dpkg-dist", ".dpkg-new", ".curtin.orig", "~")):
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if path.suffix == ".sources":
                entries.extend(_parse_deb822(text, str(path)))
            elif path.suffix == ".list":
                entries.extend(_parse_oneline(text, str(path)))
    main = fs.path("/etc/apt/sources.list")
    if main.is_file():
        try:
            entries.extend(
                _parse_oneline(main.read_text(encoding="utf-8", errors="replace"), str(main))
            )
        except OSError:
            pass
    return entries


def _parse_deb822(text: str, source_file: str) -> list[SourceEntry]:
    entries: list[SourceEntry] = []
    for block in re.split(r"\n\s*\n", text):
        fields: dict[str, str] = {}
        current = ""
        for line in block.splitlines():
            if line.startswith((" ", "\t")) and current:
                fields[current] += " " + line.strip()
                continue
            if not line or line.startswith("#") or ":" not in line:
                continue
            key, _, value = line.partition(":")
            current = key.strip().lower()
            fields[current] = value.strip()
        if not fields.get("uris") or "deb" not in fields.get("types", "deb").split():
            continue
        if fields.get("enabled", "yes").lower() in ("no", "false", "0"):
            continue
        entries.append(
            SourceEntry(
                file=source_file,
                uris=tuple(fields["uris"].split()),
                suites=tuple(fields.get("suites", "").split()),
                components=tuple(fields.get("components", "").split()),
                owner=None,
            )
        )
    return entries


def _parse_oneline(text: str, source_file: str) -> list[SourceEntry]:
    entries: list[SourceEntry] = []
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or line.startswith("#") or not line.startswith("deb"):
            continue
        match = re.match(
            r"^deb\s+(?:\[[^\]]*\]\s+)?(?P<uri>\S+)\s+(?P<suite>\S+)(?P<comps>.*)$",
            line,
        )
        if not match:
            continue
        uri, suite = match.group("uri"), match.group("suite")
        rest = [uri, suite, *match.group("comps").split()]
        entries.append(
            SourceEntry(
                file=source_file,
                uris=(uri,),
                suites=(suite,),
                components=tuple(rest[2:]),
                owner=None,
            )
        )
    return entries


def fill_owners(entries: list[SourceEntry], runner: Runner, fs: FsRoot) -> list[SourceEntry]:
    """Resolve dpkg -S ownership for source files in one batched call."""
    files = sorted({e.file for e in entries})
    if not files:
        return entries
    # map fixture paths back to real-looking paths for dpkg -S display only;
    # ownership resolution is skipped entirely under a non-/ FsRoot
    if fs.root != Path("/"):
        return entries
    try:
        result = runner.run(["/usr/bin/dpkg", "-S", *files], timeout=30)
    except (OSError, ValueError):
        return entries
    owners: dict[str, str] = {}
    for line in result.stdout.splitlines():
        pkg, _, path = line.partition(": ")
        owners[path.strip()] = pkg.strip()
    return [
        SourceEntry(e.file, e.uris, e.suites, e.components, owners.get(e.file)) for e in entries
    ]


def match_source_file(
    entries: list[SourceEntry],
    repository_uri: str | None,
    suite: str | None,
    component: str | None = None,
) -> SourceEntry | None:
    """Resolve the actual index URI, avoiding attribution to a different repository."""
    key = _url_key(repository_uri) if repository_uri else None
    if key is None:
        return None
    matches: dict[str, SourceEntry] = {}
    for entry in entries:
        if key not in {_url_key(uri) for uri in entry.uris}:
            continue
        if suite and entry.suites and suite not in entry.suites:
            continue
        if component and entry.components and component not in entry.components:
            continue
        matches[entry.file] = entry
    return next(iter(matches.values())) if len(matches) == 1 else None


class PythonAptMetaSource:
    """Real backend using python-apt on the live system (read-only)."""

    def __init__(self, fs: FsRoot, runner: Runner) -> None:
        import apt
        import apt_pkg

        apt_pkg.init_config()
        for key in ("Dir::Cache::pkgcache", "Dir::Cache::srcpkgcache"):
            apt_pkg.config.set(key, "")
        apt_pkg.config.set("Dir::Bin::dpkg", "/usr/bin/dpkg")
        apt_pkg.init_system()
        rootdir = str(fs.root) if fs.root != Path("/") else None
        try:
            self._cache = apt.Cache(rootdir=rootdir, memonly=True)
            self._records = apt_pkg.PackageRecords(self._cache._cache)
            self._policy = self._cache._depcache.policy
            self._indexes = self._cache._list
        except (AttributeError, TypeError) as exc:
            raise EnvironmentUnsupported("incompatible system python3-apt bindings") from exc
        self._runner = runner
        self._fs = fs
        self._sources: list[SourceEntry] | None = None

    def upgradable(self) -> list[PackageUpdate]:
        return [
            self._update(pkg, pkg.candidate, Action.UPGRADE)
            for pkg in self._cache
            if pkg.is_upgradable and pkg.candidate is not None
        ]

    def update_for(self, name: str, version: str, action: Action) -> PackageUpdate | None:
        """Resolve a simulator entry against the same cache and candidate identity."""
        try:
            pkg = self._cache[name]
        except KeyError:
            return None
        if pkg.candidate is None or pkg.candidate.version != version:
            return None
        return self._update(pkg, pkg.candidate, action)

    def depends_on(self, target: PackageUpdate, dependency: PackageUpdate) -> bool:
        """Check that the selected version declares the dependency at the selected version."""
        import apt_pkg

        target_name = target.name.split(":", 1)[0]
        if target.arch and target.arch != "all":
            target_name += f":{target.arch}"
        try:
            selected = self._cache[target_name].candidate
        except KeyError:
            return False
        if selected is None or selected.version != target.candidate_version:
            return False
        for group in selected.get_dependencies("Depends", "PreDepends"):
            for member in group.or_dependencies:
                name, _, arch = member.name.partition(":")
                if name != dependency.name.split(":", 1)[0]:
                    continue
                if arch and arch not in ("any", "native", dependency.arch):
                    continue
                if not member.relation or apt_pkg.check_dep(
                    dependency.candidate_version, member.relation, member.version
                ):
                    return True
        return False

    def _origin(self, origin: Any, package_file: Any, offset: int, cand: Any) -> Origin:
        index = self._indexes.find_index(package_file)
        repository_uri = None
        if index is not None and self._records.lookup((package_file, offset)):
            filename = self._records.filename
            if filename:
                repository_uri = index.archive_uri(filename).removesuffix(filename).rstrip("/")
        matched = match_source_file(
            self.sources(), repository_uri, origin.archive or origin.codename, origin.component
        )
        return Origin(
            origin=origin.origin or None,
            label=origin.label or None,
            suite=origin.archive or None,
            codename=origin.codename or None,
            component=origin.component or None,
            site=origin.site or None,
            trusted=bool(origin.trusted),
            priority=int(self._policy.get_priority(package_file)),
            source_file=matched.file if matched else None,
            source_file_owner=matched.owner if matched else None,
            version_priority=int(cand.policy_priority),
        )

    def _update(self, pkg: Any, cand: Any, action: Action) -> PackageUpdate:
        origins = tuple(
            self._origin(origin, package_file, offset, cand)
            for origin, (package_file, offset) in zip(
                cand.origins, cand._cand.file_list, strict=True
            )
        )
        is_security = any(
            o.trusted and o.origin in SECURITY_ORIGINS and (o.suite or "").endswith("-security")
            for o in origins
        )
        extra = {
            "summary": (cand.summary or "")[:200],
            "description": (cand.description or "")[:2000],
        }
        dependencies = cand.get_dependencies("Depends", "PreDepends")
        if len(dependencies) == 1 and len(dependencies[0].or_dependencies) == 1:
            extra["sole_dependency"] = dependencies[0].or_dependencies[0].name
        if uri := _public_uri(cand):
            extra["pool_uri"] = uri
        return PackageUpdate(
            plane=Plane.APT,
            name=pkg.name,
            source_name=cand.source_name or pkg.name,
            arch=cand.architecture or None,
            installed_version=pkg.installed.version if pkg.installed else None,
            candidate_version=cand.version,
            action=action,
            origins=origins,
            is_security=is_security,
            section=cand.section or None,
            priority_field=cand.priority or None,
            is_auto_installed=bool(pkg.is_auto_installed),
            download_size=int(cand.size) if cand.size else None,
            extra=tuple(extra.items()),
        )

    def installed(self, name: str) -> str | None:
        try:
            pkg = self._cache[name]
        except KeyError:
            return None
        return pkg.installed.version if pkg.installed else None

    def installed_source(self, name: str) -> str | None:
        try:
            pkg = self._cache[name]
        except KeyError:
            return None
        if pkg.installed is None:
            return None
        return pkg.installed.source_name or name

    def holds(self) -> set[str]:
        # python-apt does not expose holds directly; read from apt-mark would need
        # a subprocess. Use dpkg selections through python-apt's cache state instead.
        import apt_pkg

        held: set[str] = set()
        for pkg in self._cache:
            state = pkg._pkg.selected_state  # pylint: disable=protected-access
            if state == apt_pkg.SELSTATE_HOLD:
                held.add(pkg.name)
        return held

    def sources(self) -> list[SourceEntry]:
        if self._sources is None:
            entries = parse_source_files(self._fs)
            self._sources = fill_owners(entries, self._runner, self._fs)
        return list(self._sources)


class FixtureAptMetaSource:
    """Fixture backend reading JSON produced by tools/dump-apt-meta.py."""

    def __init__(self, fixture_path: Path | str) -> None:
        data = json.loads(Path(fixture_path).read_text(encoding="utf-8"))
        self._updates = [self._decode_update(u) for u in data.get("upgradable", [])]
        self._installed = dict(data.get("installed", {}))
        self._installed_sources = dict(data.get("installed_sources", {}))
        self._holds = set(data.get("holds", []))
        self._sources = [
            SourceEntry(
                file=s["file"],
                uris=tuple(s.get("uris", [])),
                suites=tuple(s.get("suites", [])),
                components=tuple(s.get("components", [])),
                owner=s.get("owner"),
            )
            for s in data.get("sources", [])
        ]

    @staticmethod
    def _decode_update(u: dict[str, Any]) -> PackageUpdate:
        return PackageUpdate(
            plane=Plane(u.get("plane", "apt")),
            name=u["name"],
            source_name=u.get("source_name"),
            arch=u.get("arch"),
            installed_version=u.get("installed_version"),
            candidate_version=u["candidate_version"],
            action=Action(u.get("action", "UPGRADE")),
            origins=tuple(
                Origin(
                    origin=o.get("origin"),
                    label=o.get("label"),
                    suite=o.get("suite"),
                    codename=o.get("codename"),
                    component=o.get("component"),
                    site=o.get("site"),
                    trusted=bool(o.get("trusted", True)),
                    priority=int(o.get("priority", 500)),
                    source_file=o.get("source_file"),
                    source_file_owner=o.get("source_file_owner"),
                    version_priority=o.get("version_priority"),
                )
                for o in u.get("origins", [])
            ),
            is_security=bool(u.get("is_security", False)),
            section=u.get("section"),
            priority_field=u.get("priority_field"),
            is_auto_installed=u.get("is_auto_installed"),
            download_size=u.get("download_size"),
            extra=tuple((k, v) for k, v in u.get("extra", {}).items()),
        )

    def upgradable(self) -> list[PackageUpdate]:
        return list(self._updates)

    def installed(self, name: str) -> str | None:
        return self._installed.get(name)

    def installed_source(self, name: str) -> str | None:
        result: str | None = self._installed_sources.get(
            name, name if name in self._installed else None
        )
        return result

    def holds(self) -> set[str]:
        return set(self._holds)

    def sources(self) -> list[SourceEntry]:
        return list(self._sources)
