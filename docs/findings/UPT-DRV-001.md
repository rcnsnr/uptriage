# UPT-DRV-001: The installed NVIDIA driver is off the vendor OTA track

[Türkçe](./UPT-DRV-001-tr.md)

Default severity: **WARNING**

## What

The installed NVIDIA driver is not the version in the newest NVIDIA OTA recipe: it is ahead, behind, or the recipe's package set only partly matches (torn).

## Why it matters

The DGX Dashboard compares the system with the same recipes. Off-track systems can be shown as torn, and a Dashboard update may try to move the driver branch.

## Evidence example

```text
Vendor track: AHEAD (OTA driver 580.95.05; 2/2 installed recipe packages match)
```

## What to do

Treat the driver branch as a deliberate choice. Change branches only with explicit confirmation (`uptriage plan --include-platform --allow-branch-change`). Do not downgrade only to silence this finding.

## False positives

uptriage counts only recipe packages that are installed. OEM firmware checks in the recipe are not evaluated.
