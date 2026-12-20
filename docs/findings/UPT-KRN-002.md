# UPT-KRN-002: The default boot kernel differs from the running kernel

[Türkçe](./UPT-KRN-002-tr.md)

Default severity: **INFO**

## What

The kernel GRUB boots by default is not the running kernel.

## Why it matters

A reboot will change the kernel; the new kernel needs its NVIDIA module.

## Evidence example

```text
Running kernel: 7.0.0-1024-nvidia
Default boot kernel: 7.0.0-1025-nvidia
```

## What to do

Run `uptriage preboot` and reboot when it passes.

## False positives

Reported only when the default entry can be read from the GRUB configuration.
