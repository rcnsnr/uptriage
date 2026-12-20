# UPT-REPO-007: The -proposed pocket is enabled

[Türkçe](./UPT-REPO-007-tr.md)

Default severity: **WARNING**

## What

A `-proposed` suite is enabled in an APT source.

## Why it matters

`-proposed` carries updates before Ubuntu releases them; they can be broken.

## Evidence example

```text
/etc/apt/sources.list.d/ubuntu.sources: noble-proposed
```

## What to do

Disable the suite unless you are testing pre-release updates.

## False positives

None.
