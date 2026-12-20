# UPT-REPO-002: A PPA not installed by the vendor is enabled

[Türkçe](./UPT-REPO-002-tr.md)

Default severity: **INFO**

## What

A Launchpad PPA is enabled whose source file is not owned by a vendor package.

## Why it matters

PPA packages can replace Ubuntu packages with versions that Ubuntu does not test or patch.

## Evidence example

```text
pipewire-debian/pipewire-upstream (/etc/apt/sources.list.d/pipewire-debian-ubuntu-pipewire-upstream-noble.sources)
```

## What to do

Confirm that you still need the PPA. If not, remove it and return to Ubuntu's packages with a deliberate downgrade.

## False positives

Vendor packages that are not in the profile's vendor owner list are reported here.
