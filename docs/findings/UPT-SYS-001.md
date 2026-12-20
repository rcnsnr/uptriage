# UPT-SYS-001: This system is headless

[Türkçe](./UPT-SYS-001-tr.md)

Default severity: **INFO**

## What

The default systemd target is not `graphical.target`.

## Why it matters

Headless systems are usually managed over SSH and benefit from scheduled scans and notifications.

## Evidence example

```text
Default target: multi-user.target
```

## What to do

Consider the scan timer, the MOTD summary and notifications (see the headless guide).

## False positives

None; this is informational.
