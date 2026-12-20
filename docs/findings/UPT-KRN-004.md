# UPT-KRN-004: `apt-get autoremove` would remove a known-good backup kernel

[Türkçe](./UPT-KRN-004-tr.md)

Default severity: **WARNING** · managed fix planned

## What

`apt-get -s autoremove` (a simulation) would remove a kernel that has a matching NVIDIA module and could serve as a fallback.

## Why it matters

After autoremove, a failed kernel update could leave no bootable kernel with a working GPU.

## Evidence example

```text
autoremove would remove linux-image-7.0.0-1019-nvidia
```

## What to do

Do not run `apt autoremove` until another known-good kernel is protected, for example by marking it manually installed. A managed protection is planned as `uptriage kernels --protect-known-good`.

## False positives

The simulation reflects the current automatic-install marks; marking a kernel manual changes the result.
