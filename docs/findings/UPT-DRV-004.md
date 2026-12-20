# UPT-DRV-004: The loaded NVIDIA module differs from the installed userspace driver

[Türkçe](./UPT-DRV-004-tr.md)

Default severity: **CRITICAL**

## What

The NVIDIA kernel module that is loaded has a different version from the installed `libnvidia-compute-<branch>` userspace library.

## Why it matters

Until a reboot, NVML and CUDA fail with "Driver/library version mismatch"; GPU workloads and `nvidia-smi` stop working.

## Evidence example

```text
Loaded module: 595.99.02
libnvidia-compute-595: 595.100.01-0ubuntu0.24.04.1
```

## What to do

Run `uptriage preboot`, then reboot in a maintenance window.

## False positives

None known: both versions are read directly from `/proc/driver/nvidia/version` and the dpkg database.
