# UPT-AMD-001: AMD GPU firmware versions (read-only support)

[Türkçe](./UPT-AMD-001-tr.md)

Default severity: **INFO**

## What

Lists the firmware versions that the amdgpu driver exposes under `/sys/class/drm/card*/device/fw_version/`. A value that cannot be read is shown as `—` with the reason.

## Why it matters

AMD GPU stability depends on the firmware loaded from `linux-firmware`; some releases have known regressions (for example, MES firmware on gfx1151). AMD support in uptriage is read-only for now (ADR-025): AMD GPU packages are reported but never applied.

## Evidence example

```text
card1 mes: 0x00000083
card1 smc: — (permission denied; root may be required)
```

## What to do

Compare the versions with your vendor's and the community's guidance before updating `linux-firmware`, and update AMD GPU packages yourself.

## False positives

None; this is informational. Some kernels do not expose these files at all.
