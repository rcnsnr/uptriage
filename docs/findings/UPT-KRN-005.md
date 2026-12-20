# UPT-KRN-005: Leftover module directories without a kernel image

[Türkçe](./UPT-KRN-005-tr.md)

Default severity: **INFO**

## What

Directories under `/lib/modules` belong to kernels whose image is no longer installed.

## Why it matters

They are not bootable kernels; they usually remain after a kernel was removed with leftover module files.

## Evidence example

```text
/lib/modules/6.17.0-1014-nvidia
```

## What to do

Nothing is required. Remove them manually if you want the space back.

## False positives

Kernels built outside the package manager can keep their image elsewhere.
