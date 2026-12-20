"""DKMS module inventory read from /var/lib/dkms without running dkms (plan 10 B4)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from uptriage.backends.system import FsRoot

_BUILD_EXCLUSIVE = re.compile(r'^\s*BUILD_EXCLUSIVE_KERNEL\s*=\s*"?([^"\n]+)"?\s*$', re.MULTILINE)


@dataclass(frozen=True, slots=True)
class DkmsModule:
    name: str
    version: str
    build_exclusive_kernel: str | None  # regex from dkms.conf, if any
    built_for: tuple[str, ...]  # kernel versions with a build directory


def read_dkms_modules(fs: FsRoot) -> tuple[DkmsModule, ...]:
    modules: list[DkmsModule] = []
    for version_dir in fs.glob("/var/lib/dkms/*/*"):
        name = version_dir.parent.name
        if not version_dir.is_dir() or version_dir.name.startswith("kernel-"):
            continue
        if not version_dir.name[:1].isdigit():
            continue
        config = fs.read_text(f"/var/lib/dkms/{name}/{version_dir.name}/source/dkms.conf") or ""
        match = _BUILD_EXCLUSIVE.search(config)
        built = tuple(
            sorted(
                child.name
                for child in version_dir.iterdir()
                if child.is_dir() and child.name[:1].isdigit()
            )
        )
        modules.append(
            DkmsModule(name, version_dir.name, match.group(1).strip() if match else None, built)
        )
    return tuple(modules)


def supports_kernel(module: DkmsModule, kernel: str) -> bool:
    if module.build_exclusive_kernel is None:
        return True
    try:
        return re.search(module.build_exclusive_kernel, kernel) is not None
    except re.error:
        return False
