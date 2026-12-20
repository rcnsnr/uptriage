# UPT-SYS-003: Free disk space is low

[Türkçe](./UPT-SYS-003-tr.md)

Default severity: **WARNING**

## What

Free space on `/` or `/boot` is below `gates.min_free_mb` (2048 MiB by default).

## Why it matters

Package downloads and initramfs generation can fail on a full disk and leave packages half-configured.

## Evidence example

```text
/boot: 180 MiB free (minimum 2048 MiB)
```

## What to do

Free space before installing updates, for example by removing unused kernels with care.

## False positives

A small separate `/boot` partition may never reach the default minimum; lower `gates.min_free_mb` if that is expected.
