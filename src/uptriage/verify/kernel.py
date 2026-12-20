"""Check the NVIDIA module for a selected or default boot kernel."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cmp_to_key

from uptriage.backends.system import FsRoot, KernelInfo, parse_key_value_file
from uptriage.util.debver import compare

_BOOT_IMAGE = re.compile(r"^\s*linux(?:efi)?\s+(?:\S*/)?vmlinuz-(\S+)", re.MULTILINE)
_MENU = re.compile(r"^\s*menuentry\s+", re.MULTILINE)


@dataclass(frozen=True, slots=True)
class BootCheck:
    kernel: str | None
    estimated: bool
    ok: bool
    reason: str


def default_kernel(fs: FsRoot, kernels: tuple[KernelInfo, ...]) -> tuple[str | None, bool]:
    settings = parse_key_value_file(fs.read_text("/etc/default/grub") or "")
    default = settings.get("GRUB_DEFAULT", "0")
    if default == "saved":
        settings = parse_key_value_file(fs.read_text("/boot/grub/grubenv") or "")
        default = settings.get("next_entry", settings.get("saved_entry", ""))
    config = fs.read_text("/boot/grub/grub.cfg") or ""
    entries = _MENU.split(config)[1:]
    if entries:
        if default == "0":
            selected = entries[0]
        else:
            identifier = default.rsplit(">", 1)[-1]
            selected = next(
                (entry for entry in entries if identifier and identifier in entry.splitlines()[0]),
                "",
            )
        if match := _BOOT_IMAGE.search(selected):
            return match.group(1), False
    installed = sorted(
        (kernel.version for kernel in kernels if kernel.has_image), key=cmp_to_key(compare)
    )
    return (installed[-1] if installed else None), True


def check_boot(
    fs: FsRoot,
    kernels: tuple[KernelInfo, ...],
    *,
    branch: int | None,
    require_nvidia: bool,
    selected: str | None = None,
) -> BootCheck:
    target, estimated = (selected, False) if selected else default_kernel(fs, kernels)
    kernel = next((item for item in kernels if item.version == target), None)
    if kernel is None or not kernel.has_image:
        return BootCheck(target, estimated, False, "Boot kernel image could not be verified")
    if require_nvidia and (branch is None or kernel.nvidia_module_branch != branch):
        reason = (
            f"No verified NVIDIA branch {branch} module"
            if branch
            else "No verified NVIDIA module: the running driver branch could not be read"
        )
        return BootCheck(target, estimated, False, reason)
    return BootCheck(target, estimated, True, "Kernel and required module are available")
