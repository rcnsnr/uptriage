# UPT-APT-003: Updates are deferred by phasing

[Türkçe](./UPT-APT-003-tr.md)

Default severity: **INFO**

## What

Ubuntu defers some pending updates through phased rollout.

## Why it matters

These updates reach this host later; uptriage does not include them (AQ-13).

## Evidence example

```text
example-package
```

## What to do

Nothing; they become available automatically.

## False positives

None; this is informational.
