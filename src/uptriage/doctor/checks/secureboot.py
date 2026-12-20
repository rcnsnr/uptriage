"""Secure Boot and DKMS module signing (UPT-SB-001), read from efivars without mokutil."""

from __future__ import annotations

from uptriage.doctor.catalog import finding
from uptriage.doctor.inputs import DoctorInput
from uptriage.model import Finding

SECURE_BOOT = "/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
MOK_LISTS = (
    "/sys/firmware/efi/mok-variables/MokListRT",
    "/sys/firmware/efi/efivars/MokListRT-605dab50-e046-4300-abb6-3dd810dd8b23",
)
MOK_CERTIFICATE = "/var/lib/shim-signed/mok/MOK.der"
_EFIVAR_HEADER = 4  # efivarfs prefixes the value with 4 attribute bytes


def _read(data: DoctorInput, name: str) -> bytes | None:
    try:
        return data.fs.path(name).read_bytes()
    except OSError:
        return None


def secure_boot_enabled(data: DoctorInput) -> bool | None:
    raw = _read(data, SECURE_BOOT)
    if raw is None or len(raw) <= _EFIVAR_HEADER:
        return None
    return raw[_EFIVAR_HEADER] == 1


def check_secure_boot_dkms(data: DoctorInput) -> list[Finding]:
    dkms = [kernel.version for kernel in data.system.kernels if kernel.has_dkms_module]
    if not dkms or secure_boot_enabled(data) is not True:
        return []
    certificate = _read(data, MOK_CERTIFICATE)
    lists = [content for name in MOK_LISTS if (content := _read(data, name)) is not None]
    if certificate and any(certificate in content for content in lists):
        return []
    if not certificate:
        problem = f"{MOK_CERTIFICATE} is missing; the DKMS signing key is unknown"
    elif not lists:
        problem = "The enrolled MOK list (MokListRT) is not readable"
    else:
        problem = f"{MOK_CERTIFICATE} is not in the enrolled MOK list (MokListRT)"
    return [
        finding(
            "UPT-SB-001",
            ["Secure Boot: enabled", f"DKMS NVIDIA module for: {', '.join(dkms)}", problem],
        )
    ]


CHECKS = (check_secure_boot_dkms,)
