# UPT-DRV-002: GPU driver packages from the CUDA repository are not pinned away

[Türkçe](./UPT-DRV-002-tr.md)

Default severity: **WARNING** · managed fix planned

## What

The NVIDIA CUDA repository is enabled and offers GPU driver packages (unversioned names such as `nvidia-open`, or the running branch) that no APT pin keeps below priority 0.

## Why it matters

Installing one of these names, directly or through a dependency, can pull a DKMS driver from the CUDA repository that conflicts with Ubuntu's signed, prebuilt module stack.

## Evidence example

```text
CUDA repository source: /etc/apt/sources.list.d/cuda-compute-repo-lowpri.list
Not pinned below 0: nvidia-open, nvidia-driver-open, nvidia-dkms-open, nvidia-kernel-source-open, libnvidia-compute, nvidia-driver-595-open, libnvidia-compute-595
```

## What to do

Add a preferences file that pins these packages from `l=NVIDIA CUDA` to `-1`. A managed version is planned as `uptriage fix UPT-DRV-002`.

## False positives

uptriage reads only `Pin-Priority` values below 0 that target the CUDA label or site. Pins written with other origin selectors are not recognized.
