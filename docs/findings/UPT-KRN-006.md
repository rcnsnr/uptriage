# UPT-KRN-006: More than four kernels are installed

[Türkçe](./UPT-KRN-006-tr.md)

Default severity: **INFO**

## What

More than four kernel images are installed.

## Why it matters

Old kernels use space in `/boot` and often lack a matching NVIDIA module (see UPT-KRN-001).

## Evidence example

```text
7 kernels: 6.11.0-1014-nvidia, 6.14.0-1015-nvidia, ...
```

## What to do

Keep the running kernel and one known-good fallback; remove the rest with care.

## False positives

None; this is informational.
