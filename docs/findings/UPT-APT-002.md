# UPT-APT-002: dpkg or APT reports an inconsistent package state

[Türkçe](./UPT-APT-002-tr.md)

Default severity: **CRITICAL**

## What

`dpkg --audit` reports unfinished packages or `apt-get check` (simulated) reports unmet dependencies.

## Why it matters

Updates on an inconsistent system can fail half-way; uptriage refuses to apply plans in this state.

## Evidence example

```text
dpkg --audit reports unfinished or broken packages
```

## What to do

Repair the state first, for example with `sudo dpkg --configure -a` and `sudo apt-get -f install`.

## False positives

A package manager running at the same time can cause a transient result; run the doctor again afterwards.
