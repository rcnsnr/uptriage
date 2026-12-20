# UPT-OEM-001: This device is not an NVIDIA Founders Edition

[Türkçe](./UPT-OEM-001-tr.md)

Default severity: **INFO**

## What

The GB10 device is not an NVIDIA Founders Edition: its DMI vendor is not NVIDIA.

## Why it matters

NVIDIA's update and firmware guidance targets the Founders Edition; OEM devices can need different firmware steps.

## Evidence example

```text
DMI vendor: ASUSTeK COMPUTER INC.
DMI product: GX10
```

## What to do

Follow your OEM's support guidance for firmware updates.

## False positives

None; this is informational.
