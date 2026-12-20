# UPT-DRV-005: Both a prebuilt and a DKMS NVIDIA module are installed for a kernel

[Türkçe](./UPT-DRV-005-tr.md)

Default severity: **WARNING**

## What

A kernel has both a prebuilt NVIDIA module under `kernel/nvidia-*` and a DKMS-built module under `updates/dkms`.

## Why it matters

The kernel loads whichever module wins the search order; the two can come from different driver versions.

## Evidence example

```text
7.0.0-1025-nvidia: prebuilt nvidia-595 and DKMS module
```

## What to do

Decide which stack you want. On Ubuntu and DGX OS the prebuilt, signed modules are the default; consider removing the DKMS package yourself. uptriage does not remove it.

## False positives

A DKMS module left over from an earlier experiment also triggers this finding until it is removed.
