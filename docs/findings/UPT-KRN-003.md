# UPT-KRN-003: No backup kernel has a matching NVIDIA module

[Türkçe](./UPT-KRN-003-tr.md)

Default severity: **WARNING**

## What

Apart from the running kernel, no installed kernel has an NVIDIA module of the running branch.

## Why it matters

If the next kernel fails, there is no known-good kernel to fall back to.

## Evidence example

```text
Only the running kernel 7.0.0-1025-nvidia has a matching module
```

## What to do

Keep the previous kernel and its module package installed as a fallback.

## False positives

A DKMS module counts as matching for its kernel.
