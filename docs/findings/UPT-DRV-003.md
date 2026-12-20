# UPT-DRV-003: Transitional NVIDIA driver packages are installed

[Türkçe](./UPT-DRV-003-tr.md)

Default severity: **INFO**

## What

Driver packages of an older branch are installed and dpkg describes them as transitional.

## Why it matters

Ubuntu moves systems between driver branches through these packages, and the Dashboard updates some of them by name.

## Evidence example

```text
linux-modules-nvidia-590-open-nvidia-hwe-24.04
nvidia-driver-590-open
```

## What to do

Keep them. Removing them saves almost nothing and can break the package set the Dashboard expects.

## False positives

Detection relies on the word "transitional" in the package description.
