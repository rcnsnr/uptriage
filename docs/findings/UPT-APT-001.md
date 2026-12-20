# UPT-APT-001: Packages are held

[Türkçe](./UPT-APT-001-tr.md)

Default severity: **INFO**

## What

Packages are held with dpkg/APT. The finding is a WARNING when a held package has a pending security update.

## Why it matters

Holds stop every update of the package, including security fixes; uptriage never adds holds (ADR-007).

## Evidence example

```text
Held: example-tool
Security updates blocked by holds: example-tool
```

## What to do

Release holds you no longer need (`sudo apt-mark unhold <package>`) and rely on uptriage's gates instead.

## False positives

None.
