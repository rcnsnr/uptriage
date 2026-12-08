"""Collect a shareable snapshot using the read-only APT and host interfaces."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import platform
import re
import sys
import tarfile
import tempfile
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "src"), str(REPO)]

from tools.sanitize import Sanitizer, sanitize_tree  # noqa: E402

from uptriage.backends.apt_meta import AptMetaSource, PythonAptMetaSource  # noqa: E402
from uptriage.backends.system import DMI_FIELDS, FsRoot  # noqa: E402
from uptriage.util.proc import (  # noqa: E402
    APT_MEMORY_OPTIONS,
    APT_SIMULATION_PREFIX,
    DPKG_INVENTORY,
    ProcResult,
    RealRunner,
    Runner,
)

FIXTURES = REPO / "tests" / "fixtures"
MAX_OTA_BYTES = 1024 * 1024
DRIVER_CHECK_PACKAGES = (
    "nvidia-open",
    "nvidia-modprobe",
    "nvidia-settings",
    "libnvidia-container1",
    "nvidia-container-toolkit",
)
HOST_TEXT_FILES = (
    "/etc/os-release",
    "/etc/dgx-release",
    "/etc/apt/sources.list",
    "/etc/apt/apt.conf.d/10periodic",
    "/etc/apt/apt.conf.d/99needrestart",
    "/proc/driver/nvidia/version",
    "/proc/driver/nvidia/params",
    *(f"/sys/class/dmi/id/{field}" for field in DMI_FIELDS),
)
APT_TEXT_PATTERNS = (
    "/etc/apt/sources.list.d/*.list",
    "/etc/apt/sources.list.d/*.sources",
    "/etc/apt/sources.list.d/*.save",
    "/etc/apt/sources.list.d/*.dpkg-dist",
    "/etc/apt/preferences.d/*",
)
FIXTURE_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
PCI_ADDRESS = re.compile(r"[0-9a-f]{4,8}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]")


def current_sanitizer() -> Sanitizer:
    return Sanitizer(hostname=platform.node(), username=getpass.getuser())


def required_query(runner: Runner, argv: Sequence[str], *, timeout: float) -> ProcResult:
    result = runner.run(argv, timeout=timeout)
    if result.returncode != 0 or result.timed_out:
        raise RuntimeError(f"{Path(argv[0]).name} query failed ({result.returncode})")
    return result


def _decode_inventory(text: str) -> tuple[dict[str, str], dict[str, str]]:
    installed: dict[str, str] = {}
    sources: dict[str, str] = {}
    for line in text.splitlines():
        fields = line.split("\t", maxsplit=3)
        if len(fields) != 4:  # noqa: PLR2004 - fixed dpkg-query format
            continue
        package, source, version, status = fields
        if len(status) >= 2 and status[1] == "i":  # noqa: PLR2004 - dpkg current state
            installed[package] = version
            sources[package] = source or package
    return installed, sources


def apt_metadata(meta: AptMetaSource, inventory: str) -> dict[str, object]:
    installed, sources = _decode_inventory(inventory)
    updates = meta.upgradable()
    holds = meta.holds()
    for name in {update.name for update in updates} | holds:
        if version := meta.installed(name):
            installed[name] = version
            sources[name] = meta.installed_source(name) or name
    return {
        "upgradable": [update.to_dict() for update in updates],
        "installed": dict(sorted(installed.items())),
        "installed_sources": dict(sorted(sources.items())),
        "holds": sorted(holds),
        "sources": [asdict(entry) for entry in meta.sources()],
    }


def sanitized_json(data: object, sanitizer: Sanitizer) -> str:
    return json.dumps(sanitizer.json_data(data), indent=2, ensure_ascii=False) + "\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _capture_kernels(fs: FsRoot, root: Path, sanitizer: Sanitizer) -> None:
    for path in fs.glob("/boot/vmlinuz-*"):
        _write(root / "boot" / sanitizer.text(path.name), "")
    for directory in fs.glob("/lib/modules/*"):
        if not directory.is_dir() or not directory.name[0].isdigit():
            continue
        name = directory.relative_to(fs.root).as_posix()
        fixture_directory = root / sanitizer.text(name)
        fixture_directory.mkdir(parents=True, exist_ok=True)
        for pattern in ("kernel/nvidia-*/nvidia.ko*", "updates/dkms/nvidia.ko*"):
            for module in directory.glob(pattern):
                name = module.relative_to(fs.root).as_posix()
                _write(root / sanitizer.text(name), "")


def _capture_nvidia_pci(fs: FsRoot, root: Path, sanitizer: Sanitizer) -> None:
    for pci in fs.glob("/sys/bus/pci/devices/*"):
        if not PCI_ADDRESS.fullmatch(pci.name):
            continue
        device = "/" + pci.relative_to(fs.root).as_posix()
        if (fs.read_text(f"{device}/vendor") or "").strip() != "0x10de":
            continue
        for field in ("class", "device", "vendor"):
            if (contents := fs.read_text(f"{device}/{field}")) is not None:
                _write(root / device.lstrip("/") / field, sanitizer.text(contents))


def _capture_system_files(fs: FsRoot, root: Path, sanitizer: Sanitizer) -> None:
    paths = [
        "/" + path.relative_to(fs.root).as_posix()
        for pattern in APT_TEXT_PATTERNS
        for path in fs.glob(pattern)
        if path.is_file() and not path.is_symlink()
    ]
    for name in (*HOST_TEXT_FILES, *paths):
        if (contents := fs.read_text(name)) is not None:
            _write(root / sanitizer.text(name.lstrip("/")), sanitizer.text(contents))
    _capture_kernels(fs, root, sanitizer)
    _capture_nvidia_pci(fs, root, sanitizer)


def _capture_ota(fs: FsRoot) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for path in fs.glob("/opt/nvidia/spark-ota-check/metadata/spark-ota-*.json"):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            with path.open("rb") as stream:
                contents = stream.read(MAX_OTA_BYTES + 1)
            if len(contents) > MAX_OTA_BYTES:
                continue
            recipe = json.loads(contents)
        except (OSError, ValueError):
            continue
        if isinstance(recipe, dict):
            records.append(
                {
                    "file": path.name,
                    "metadata": recipe.get("metadata", {}),
                    "software": recipe.get("software", []),
                }
            )
    return records


def _save_queries(
    target: Path,
    queries: Sequence[tuple[str, ProcResult]],
    sanitizer: Sanitizer,
) -> None:
    commands = target / "commands"
    index: list[str] = []
    for name, result in queries:
        stdout_file = f"{name}.tsv" if name == "dpkg-query-W" else f"{name}.txt"
        stderr_file = f"{name}.stderr"
        _write(commands / stdout_file, sanitizer.text(result.stdout))
        _write(commands / stderr_file, sanitizer.text(result.stderr))
        index.extend(
            (
                "[[command]]",
                f"argv = {sanitized_json(result.argv, sanitizer).strip()}",
                f"returncode = {result.returncode}",
                f"timed_out = {str(result.timed_out).lower()}",
                f'stdout = "{stdout_file}"',
                f'stderr = "{stderr_file}"',
                "",
            )
        )
    _write(commands / "index.toml", "\n".join(index))


def collect_fixture(
    target: Path, fs: FsRoot, runner: Runner, meta: AptMetaSource, sanitizer: Sanitizer
) -> None:
    inventory = required_query(runner, DPKG_INVENTORY, timeout=30)
    data = apt_metadata(meta, inventory.stdout)
    _write(target / "apt-meta.json", sanitized_json(data, sanitizer))
    _capture_system_files(fs, target / "root", sanitizer)
    commands = target / "commands"
    _write(commands / "ota-recipes-summary.json", sanitized_json(_capture_ota(fs), sanitizer))
    trusted_key_names = [path.name for path in fs.glob("/etc/apt/trusted.gpg.d/*")]
    _write(commands / "trusted-gpg-d.txt", sanitizer.text("\n".join(trusted_key_names) + "\n"))
    # The metadata backend resolves all source owners in one dpkg query.
    # Save that map and the current holds without calling apt-mark.
    sources = meta.sources()
    owners = sorted({f"{entry.owner}: {entry.file}" for entry in sources if entry.owner})
    _write(commands / "dpkg-S-sources.txt", sanitizer.text("\n".join(owners) + "\n"))
    _write(commands / "holds.txt", sanitizer.text("\n".join(sorted(meta.holds())) + "\n"))
    package_names = {update.name for update in meta.upgradable()} | set(DRIVER_CHECK_PACKAGES)
    query_args = [
        ("uname-r", ("/usr/bin/uname", "-r"), 5),
        ("uname-m", ("/usr/bin/uname", "-m"), 5),
        ("systemctl-get-default", ("/usr/bin/systemctl", "get-default"), 5),
        (
            "systemctl-dashboard-active",
            ("/usr/bin/systemctl", "is-active", "dgx-dashboard-admin.service"),
            5,
        ),
        ("apt-get-s-dist-upgrade", (*APT_SIMULATION_PREFIX, "dist-upgrade"), 120),
        (
            "apt-cache-policy",
            ("/usr/bin/apt-cache", *APT_MEMORY_OPTIONS, "policy", *sorted(package_names)),
            30,
        ),
    ]
    queries = [("dpkg-query-W", inventory)]
    queries.extend((name, runner.run(argv, timeout=timeout)) for name, argv, timeout in query_args)
    _save_queries(target, queries, sanitizer)
    now = datetime.now(UTC).date().isoformat()
    _write(target / "meta.toml", f'[capture]\nsource = "real"\ndate = "{now}"\nsanitized = true\n')


def _anonymous_tar_info(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default="reference", help="non-identifying device label")
    args = parser.parse_args()
    if not FIXTURE_NAME.fullmatch(args.name):
        parser.error("name must be a lowercase device label using letters, digits or hyphens")
    if os.geteuid() == 0:
        parser.error("fixture capture must run as an unprivileged user")
    sanitizer = current_sanitizer()
    if sanitizer.text(args.name) != args.name:
        parser.error("name must be a non-identifying device label")
    name = f"{args.name}-{datetime.now(UTC).date().isoformat()}"
    target = FIXTURES / name
    archive = FIXTURES / f"{name}.tar.gz"
    if target.exists() or archive.exists():
        parser.error("fixture or archive already exists")
    runner, fs = RealRunner(), FsRoot(Path("/"))
    try:
        with tempfile.TemporaryDirectory(dir=FIXTURES, prefix=".capture-") as directory:
            work = Path(directory)
            staging = work / name
            collect_fixture(staging, fs, runner, PythonAptMetaSource(fs, runner), sanitizer)
            issues = sanitize_tree(staging, sanitizer, check=True)
            if issues:
                raise RuntimeError("\n".join(issues))
            with tarfile.open(work / archive.name, mode="w:gz") as bundle:
                bundle.add(staging, arcname=name, filter=_anonymous_tar_info)
            (work / archive.name).chmod(0o600)
            staging.chmod(0o700)
            staging.rename(target)
            (work / archive.name).rename(archive)
    except (OSError, ValueError, RuntimeError, ImportError) as exc:
        parser.exit(1, f"capture: {sanitizer.text(str(exc))}\n")
    print(f"Captured {target.relative_to(REPO)} and {archive.relative_to(REPO)}.")
    print("Review the archive contents before sharing.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
