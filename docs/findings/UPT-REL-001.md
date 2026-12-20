# UPT-REL-001: Ubuntu offers release upgrades on this system

[Türkçe](./UPT-REL-001-tr.md)

Default severity: **INFO**

## What

`/etc/update-manager/release-upgrades` lets Ubuntu advertise new releases (`Prompt=lts` or `Prompt=normal`, or no setting, which means `lts`).

## Why it matters

The login message and update tools can suggest moving to the next Ubuntu release. On DGX OS the platform follows NVIDIA's OTA schedule; an unsupported release upgrade can leave the GPU stack off the vendor track or broken.

## Evidence example

```text
/etc/update-manager/release-upgrades: Prompt=lts
DGX OS follows NVIDIA's OTA schedule, not Ubuntu's release schedule
```

## What to do

Treat a release upgrade as a separate, deliberate decision. uptriage never runs, schedules or offers one, and it does not change this setting (ADR-022). On DGX OS, wait until NVIDIA supports the new release. If you do not want the advertisement, you can change the setting yourself.

## False positives

None; this is informational. The finding is not reported when the file is missing or the prompt is `never`.
