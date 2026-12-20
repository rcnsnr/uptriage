# UPT-APT-004: APT package lists are stale

[Türkçe](./UPT-APT-004-tr.md)

Default severity: **WARNING**

## What

The newest APT `Release`/`InRelease` file is older than three days.

## Why it matters

Scans and plans work with stale indexes and can miss security updates.

## Evidence example

```text
Newest Release file: 2026-11-17 (10 days)
```

## What to do

Refresh the indexes with `sudo apt-get update`, or enable the uptriage scan timer.

## False positives

Not reported when no index file exists, because freshness cannot be judged.
