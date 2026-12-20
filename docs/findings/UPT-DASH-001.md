# UPT-DASH-001: The DGX Dashboard is installed

[Türkçe](./UPT-DASH-001-tr.md)

Default severity: **INFO**

## What

The NVIDIA DGX Dashboard admin service is installed.

## Why it matters

The Dashboard updates kernels, drivers and NVIDIA components itself; running it and uptriage at the same time is unsafe.

## Evidence example

```text
Dashboard admin service: active
Vendor track: AHEAD
```

## What to do

Let the Dashboard handle platform and vendor updates; use uptriage for Ubuntu and third-party updates and never run both at once.

## False positives

None; this is informational.
