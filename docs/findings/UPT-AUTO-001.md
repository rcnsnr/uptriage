# UPT-AUTO-001: Automatic updates are fully disabled

[Türkçe](./UPT-AUTO-001-tr.md)

Default severity: **INFO**

## What

APT never refreshes its lists automatically and no unattended upgrades run.

## Why it matters

Without refreshed lists, the system does not learn about security updates; DGX OS disables this by default.

## Evidence example

```text
APT::Periodic::Update-Package-Lists "0"
APT::Periodic::Unattended-Upgrade "0"
unattended-upgrades is not installed
```

## What to do

Use the uptriage scan timer (`uptriage timer enable scan`) to be told about pending updates without installing them.

## False positives

Updates run by another scheduler (cron, configuration management) are not detected.
