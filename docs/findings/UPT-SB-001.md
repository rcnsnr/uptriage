# UPT-SB-001: Secure Boot may reject the DKMS-built NVIDIA module

[Türkçe](./UPT-SB-001-tr.md)

Default severity: **WARNING**

## What

Secure Boot is enabled, a kernel has a DKMS-built NVIDIA module, and uptriage cannot confirm that the DKMS signing key (`/var/lib/shim-signed/mok/MOK.der`) is enrolled as a Machine Owner Key.

## Why it matters

With Secure Boot, the kernel loads only modules signed by a trusted key. If the DKMS key is not enrolled, the NVIDIA module fails to load after a reboot and the GPU is unavailable.

## Evidence example

```text
Secure Boot: enabled
DKMS NVIDIA module for: 6.8.0-51-generic
/var/lib/shim-signed/mok/MOK.der is not in the enrolled MOK list (MokListRT)
```

## What to do

Enroll the key with your distribution's MOK procedure and confirm it at the next boot, or switch to Ubuntu's signed, prebuilt `linux-modules-nvidia-*` packages, which need no MOK. uptriage reads EFI variables only; it never runs `mokutil` or changes keys.

## False positives

Modules signed with a different enrolled key, or firmware that hides the MOK list from the running system, are reported until the key can be matched.
