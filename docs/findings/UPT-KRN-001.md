# UPT-KRN-001: Installed kernels lack a matching NVIDIA module

[Türkçe](./UPT-KRN-001-tr.md)

Default severity: **WARNING**

## What

Installed kernels have no NVIDIA module, or a module of a different branch than the running driver. The finding is CRITICAL when the default boot kernel is affected.

## Why it matters

Booting such a kernel (from the GRUB menu or after a failed update) leaves the system without a working GPU.

## Evidence example

```text
6.11.0-1014-nvidia: no NVIDIA module
6.17.0-1008-nvidia: NVIDIA 590 module (running branch 595)
```

## What to do

Do not boot these kernels. Remove them, or install the matching `linux-modules-nvidia-<branch>-open-<kernel>` package. Run `uptriage preboot` before every reboot.

## False positives

Without a GRUB configuration the default kernel is estimated as the newest installed one.
