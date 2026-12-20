# UPT-REPO-003: Vendor-installed PPAs are enabled

[Türkçe](./UPT-REPO-003-tr.md)

Default severity: **INFO**

## What

Launchpad PPAs are enabled by vendor packages (their source files are owned by a vendor package).

## Why it matters

This is the expected state on DGX OS; the vendor ships hardware enablement through them.

## Evidence example

```text
canonical-nvidia/nvidia-desktop-edge (installed by nvidia-spark-desktop-edge-ppa)
```

## What to do

Leave them in place.

## False positives

None; this is informational.
