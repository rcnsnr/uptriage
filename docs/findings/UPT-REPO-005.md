# UPT-REPO-005: Unmerged package configuration files under /etc/apt

[Türkçe](./UPT-REPO-005-tr.md)

Default severity: **INFO**

## What

Files ending in `.dpkg-dist`, `.dpkg-new` or `.ucf-dist` exist under `/etc/apt`.

## Why it matters

A package shipped a new configuration while your modified file was kept; the vendor's change is not applied.

## Evidence example

```text
/etc/apt/sources.list.d/canonical-nvidia-ubuntu-linux-firmware-mbssid-patches-noble.sources.dpkg-dist
```

## What to do

Compare the two files, merge what you need and delete the leftover.

## False positives

None; this is informational.
