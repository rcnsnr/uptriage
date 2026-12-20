# Headless use

[Türkçe](./headless-tr.md)

uptriage can keep a summary of the last scan on disk so SSH logins, scripts and
monitoring read it without running APT. Nothing here installs or removes packages.

## Store the scan state

Run as root:

```bash
sudo uptriage scan --write-state
```

The scan also runs the doctor checks and writes, atomically:

| File | Content |
| --- | --- |
| `/var/lib/uptriage/state.json` | Scan report, JSON schema `uptriage.report/v1`, including doctor findings |
| `/var/lib/uptriage/doctor.json` | Doctor findings, JSON schema `uptriage.doctor/v1` |
| `/var/lib/uptriage/motd.txt` | Login summary, at most six plain lines |
| `[report] prometheus_textfile` | Prometheus metrics, only when configured |

The state directory is mode 0755 and the files are 0644, so any user can read
the summary. Configure the paths in `/etc/uptriage/config.toml`:

```toml
[report]
state_dir = "/var/lib/uptriage"
motd = true
prometheus_textfile = "/var/lib/prometheus/node-exporter/uptriage.prom"
```

## Read the stored state

These commands never scan; any user can run them.

```bash
uptriage status                    # one line; exit code follows the scan contract
uptriage report --format motd
uptriage report --format oneline
uptriage report --format prometheus
uptriage report --format json
```

`uptriage status` adds `stale: scanned ...` when the state is older than 24 hours.

## Login message

The Debian package installs `/etc/update-motd.d/88-uptriage`. It only prints
`motd.txt`, stays silent when no state exists, and says when the state is older
than 24 hours. It never runs APT.

## Prometheus metrics

The textfile is written atomically, so node_exporter never reads half a file.
Metric names are stable:

| Metric | Labels | Meaning |
| --- | --- | --- |
| `uptriage_updates_pending` | `tier` (T0–T5, FW) | Pending updates per risk tier |
| `uptriage_security_updates_pending` | — | Pending security updates |
| `uptriage_gate_blocked` | — | 1 when a blocking safety gate was reported |
| `uptriage_reboot_required` | — | 1 when the system requires a reboot |
| `uptriage_vendor_track` | `state` | 1 for the current vendor OTA track state |
| `uptriage_driver_branch` | — | Running NVIDIA driver branch, `NaN` if unknown |
| `uptriage_findings` | `severity` | Doctor findings per severity |
| `uptriage_last_scan_timestamp_seconds` | — | Time of the last scan |
| `uptriage_scan_success` | — | 1 when the APT plane was scanned successfully |
