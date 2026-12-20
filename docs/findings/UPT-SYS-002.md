# UPT-SYS-002: A reboot has been pending for a long time

[Türkçe](./UPT-SYS-002-tr.md)

Default severity: **WARNING**

## What

`/run/reboot-required` has existed for more than seven days.

## Why it matters

Updated kernels, drivers or libraries are not active until a reboot.

## Evidence example

```text
/run/reboot-required since 2026-11-18 (9 days)
```

## What to do

Plan a reboot; run `uptriage preboot` first.

## False positives

The file's modification time is used; tools that touch it again reset the age.
