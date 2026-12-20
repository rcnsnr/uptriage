# UPT-DRV-007: Driver packages from more than one NVIDIA branch are installed

[Türkçe](./UPT-DRV-007-tr.md)

Default severity: **WARNING**

## What

Non-transitional `nvidia-driver-<N>` or `libnvidia-compute-<N>` packages of more than one branch are installed.

## Why it matters

Mixed branches can leave userspace libraries and the kernel module out of step.

## Evidence example

```text
Branch 580: libnvidia-compute-580
Branch 595: libnvidia-compute-595, nvidia-driver-595-open
```

## What to do

Check which branch is in use (`cat /proc/driver/nvidia/version`) and remove the packages of the other branch if nothing needs them.

## False positives

Some workloads install an older `libnvidia-compute-<N>` on purpose for compatibility.
