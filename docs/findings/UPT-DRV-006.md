# UPT-DRV-006: GPU memory mode

[Türkçe](./UPT-DRV-006-tr.md)

Default severity: **INFO**

## What

Reports the `CoherentGPUMemoryMode` value from `/proc/driver/nvidia/params`.

## Why it matters

The mode can change when the driver branch changes and affects how GPU memory is managed.

## Evidence example

```text
CoherentGPUMemoryMode: (empty)
```

## What to do

Nothing; note the value before a branch change.

## False positives

None; this is informational.
