"""Run APT simulations and parse their English-language output."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from uptriage.errors import RemovalRequired
from uptriage.util.debver import compare
from uptriage.util.proc import Runner
from uptriage.util.validate import package_version_pair

SimAction = Literal["UPGRADE", "NEW_INSTALL", "REMOVE", "DOWNGRADE"]

# APT may append multiple bracketed dependency groups after the candidate.
_INST_RE = re.compile(
    r"^Inst (?P<pkg>\S+?)"
    r"(?: \[(?P<old>[^\]]+)\])?"
    r" \((?P<new>[^\s()]+)(?P<origins>[^)]*)\)"
    r"(?: \[[^\[\]\r\n]*\])*\s*$"
)
_REMV_RE = re.compile(r"^(?:Remv|Purg) (?P<pkg>\S+?)(?: \[(?P<ver>[^\]]+)\])?(?: \[[^\]]*\])?\s*$")
_ARCH_RE = re.compile(r"\[(?P<arch>[a-z0-9-]+)\]\s*$")

SECTION_KEPT_BACK = "The following packages have been kept back:"
SECTION_PHASED = "The following upgrades have been deferred due to phasing:"
SECTION_HELD_CHANGED = "The following held packages will be changed:"
SECTION_DOWNGRADED = "The following packages will be DOWNGRADED:"
REMOVAL_DISABLED = "remove is disabled"

_SECTION_HEADERS = (SECTION_KEPT_BACK, SECTION_PHASED, SECTION_HELD_CHANGED, SECTION_DOWNGRADED)


@dataclass(frozen=True, slots=True)
class SimEntry:
    name: str
    action: SimAction
    old_version: str | None
    new_version: str | None
    arch: str | None = None


@dataclass(frozen=True, slots=True)
class SimulationResult:
    entries: tuple[SimEntry, ...]
    kept_back: tuple[str, ...]
    phased: tuple[str, ...]
    held_changed: tuple[str, ...]
    downgraded_section: tuple[str, ...]
    removal_required: bool
    exit_code: int
    unparsed_lines: tuple[str, ...] = field(default=())

    def upgrades(self) -> tuple[SimEntry, ...]:
        return tuple(e for e in self.entries if e.action == "UPGRADE")

    def new_installs(self) -> tuple[SimEntry, ...]:
        return tuple(e for e in self.entries if e.action == "NEW_INSTALL")

    def removals(self) -> tuple[SimEntry, ...]:
        return tuple(e for e in self.entries if e.action == "REMOVE")

    def downgrades(self) -> tuple[SimEntry, ...]:
        return tuple(e for e in self.entries if e.action == "DOWNGRADE")


def _parse_section_list(lines: list[str], start: int) -> tuple[list[str], int]:
    """Parse indented package names after a section header. Returns (names, next_index)."""
    names: list[str] = []
    i = start
    while i < len(lines):
        line = lines[i]
        if line.startswith((" ", "\t")) and line.strip():
            names.extend(line.split())
            i += 1
            continue
        if not line.strip():  # blank line ends the section
            i += 1
        break
    return names, i


def _install_action(old: str | None, new: str) -> SimAction:
    if old is None:
        return "NEW_INSTALL"
    return "DOWNGRADE" if compare(new, old) < 0 else "UPGRADE"


def parse_simulation(stdout: str, stderr: str, exit_code: int) -> SimulationResult:
    """Pure parser for `apt-get -s` output."""
    entries: list[SimEntry] = []
    kept_back: list[str] = []
    phased: list[str] = []
    held_changed: list[str] = []
    downgraded: list[str] = []
    unparsed: list[str] = []
    removal_required = REMOVAL_DISABLED in stdout or REMOVAL_DISABLED in stderr

    lines = stdout.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if any(stripped.startswith(h) for h in _SECTION_HEADERS):
            names, i = _parse_section_list(lines, i + 1)
            if stripped.startswith(SECTION_KEPT_BACK):
                kept_back.extend(names)
            elif stripped.startswith(SECTION_PHASED):
                phased.extend(names)
            elif stripped.startswith(SECTION_HELD_CHANGED):
                held_changed.extend(names)
            else:
                downgraded.extend(names)
            continue

        if line.startswith("Inst "):
            match = _INST_RE.match(line)
            if match:
                origins = match.group("origins") or ""
                arch = None
                arch_match = _ARCH_RE.search(origins)
                if arch_match:
                    arch = arch_match.group("arch")
                entries.append(
                    SimEntry(
                        name=match.group("pkg"),
                        action=_install_action(match.group("old"), match.group("new")),
                        old_version=match.group("old"),
                        new_version=match.group("new"),
                        arch=arch,
                    )
                )
            else:
                unparsed.append(line)
            i += 1
            continue

        if line.startswith(("Remv ", "Purg ")):
            match = _REMV_RE.match(line)
            if match:
                entries.append(
                    SimEntry(
                        name=match.group("pkg"),
                        action="REMOVE",
                        old_version=match.group("ver"),
                        new_version=None,
                        arch=match.group("pkg").partition(":")[2] or None,
                    )
                )
            else:
                unparsed.append(line)
            i += 1
            continue

        i += 1

    return SimulationResult(
        entries=tuple(entries),
        kept_back=tuple(sorted(set(kept_back))),
        phased=tuple(sorted(set(phased))),
        held_changed=tuple(sorted(set(held_changed))),
        downgraded_section=tuple(sorted(set(downgraded))),
        removal_required=removal_required,
        exit_code=exit_code,
        unparsed_lines=tuple(unparsed),
    )


def _simulate(runner: Runner, args: list[str], *, timeout: float) -> SimulationResult:
    from uptriage.util.proc import APT_SIMULATION_PREFIX

    argv = [*APT_SIMULATION_PREFIX, *args]
    result = runner.run(argv, timeout=timeout)
    return parse_simulation(result.stdout, result.stderr, result.returncode)


def simulate_dist_upgrade(runner: Runner, *, timeout: float = 120) -> SimulationResult:
    """Read-only full picture: upgrades, removals, kept-back, phasing."""
    return _simulate(runner, ["dist-upgrade"], timeout=timeout)


def simulate_autoremove(runner: Runner, *, timeout: float = 60) -> SimulationResult:
    """Read-only preview of what ``apt-get autoremove`` would remove."""
    return _simulate(runner, ["autoremove"], timeout=timeout)


def check_dependencies(runner: Runner, *, timeout: float = 30) -> bool:
    return _simulate(runner, ["check"], timeout=timeout).exit_code == 0


def simulate_install_list(
    runner: Runner,
    packages: list[tuple[str, str]],
    *,
    timeout: float = 120,
    allow_new: bool = False,
) -> SimulationResult:
    """Simulate applying an explicit name=version list (the apply technique).

    Raises ValueError if any name/version fails validation — this is the
    injection barrier for everything ever passed to apt-get.
    """
    pairs = [package_version_pair(name, ver) for name, ver in packages]
    if not pairs:
        raise ValueError("no packages to simulate")
    options = [] if allow_new else ["--only-upgrade"]
    result = _simulate(runner, [*options, "--no-remove", "install", *pairs], timeout=timeout)
    if result.removal_required:
        raise RemovalRequired("simulation requires removals but --no-remove is set")
    return result
