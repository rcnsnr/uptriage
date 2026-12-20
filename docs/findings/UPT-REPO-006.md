# UPT-REPO-006: The same update is offered by more than one repository

[Türkçe](./UPT-REPO-006-tr.md)

Default severity: **INFO**

## What

A pending update is offered by more than one repository site.

## Why it matters

Which repository supplies the package depends on pinning and priority, so the source can change silently.

## Evidence example

```text
nvidia-container-toolkit 1.17.8-1: developer.download.nvidia.com, nvidia.github.io
```

## What to do

Keep one repository for the package, or pin it to the one you trust.

## False positives

Mirrors of the same archive are reported too.
