# UPT-DRV-008: No NVIDIA kernel module is loaded

[Türkçe](./UPT-DRV-008-tr.md)

Default severity: **CRITICAL**

## What

The host should run an NVIDIA driver (GB10 profile or NVIDIA PCI device) but no NVIDIA module is loaded.

## Why it matters

The GPU cannot be used and GPU-related safety checks cannot verify the driver branch.

## Evidence example

```text
/proc/driver/nvidia/version is missing or unreadable
```

## What to do

Check `lsmod | grep nvidia`, `dmesg | grep -i nvidia` and `nvidia-smi`. Confirm that the running kernel has its module package.

## False positives

Containers or chroots without `/proc/driver/nvidia` report this even when the host has a driver.
