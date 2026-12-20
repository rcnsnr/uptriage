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

Scan-time gates evaluate the whole pending set as one virtual batch under the
default policy (no branch-change authorization). During `plan`/`apply` the
gates are re-evaluated per batch against the exact APT resolution, where
additional gates (G-REMOVE, G-SIMULATION) can only arise there.

## Refresh the package lists

`uptriage scan --refresh` runs `apt-get update` before scanning. It requires
root and is the only scan mode that changes anything on the host (the package
lists under `/var/lib/apt/lists`). Before refreshing, uptriage inspects the
package-manager locks:

- Lock held (for example a DGX Dashboard update in progress): the refresh is
  skipped, the scan proceeds with the existing lists, the report records
  `refresh.status = "skipped-lock"` with the holder, and the exit code is 23.
- `apt-get update` itself fails (a flaky mirror is common): the scan proceeds
  with the existing lists and the report records `refresh.status = "failed"`.

## Daily scan timer

The Debian package ships a systemd service and timer, **disabled by default**
(ADR-012). Enable them explicitly:

```bash
sudo uptriage timer enable scan
sudo uptriage timer status scan
sudo uptriage timer disable scan
```

The timer runs the scan once a day (with up to one hour of random delay) as
`uptriage scan --refresh --write-state --notify --quiet --exit-zero`: refresh
the lists, store the state for the login message and metrics, send configured
notifications. `--exit-zero` keeps the unit from entering the failed state on
informational exit codes such as "updates pending"; scan health is still
visible in the journal and in the `uptriage_scan_success` metric.

Whether the timer's scan refreshes the package lists is configurable:

```toml
[scan]
refresh_in_timer = true   # false: the timer scans the existing lists only
```

The setting only applies inside systemd; an interactive `scan --refresh`
always refreshes. The host's own unattended-upgrades or Dashboard refresh
cadence is untouched either way.

The service runs with `ProtectSystem=strict`: the whole filesystem is read-only
to it except the state directory (systemd creates `/var/lib/uptriage` through
`StateDirectory=uptriage` before the service starts) and the APT paths
`/var/lib/apt/lists` and `/var/cache/apt`. The defaults need nothing
else. If you configure a different
`state_dir` or a `prometheus_textfile` outside those paths, allow it with a
drop-in such as `/etc/systemd/system/uptriage-scan.service.d/paths.conf`:

```ini
[Service]
ReadWritePaths=/var/lib/prometheus/node-exporter
```

With a custom `state_dir` the packaged MOTD script no longer matches reality:
`88-uptriage` reads only the default `/var/lib/uptriage/motd.txt`. Either keep
the default or install your own script reading the custom path.

## Notifications

`scan --notify` (as root) evaluates the notification events after the scan and
delivers the new ones to every configured channel. Delivery problems are
logged and never fail the scan.

| Event | Meaning |
| --- | --- |
| `security` | New security updates are pending |
| `blocked` | A blocking safety gate was reported |
| `reboot-required` | The system requires a reboot |
| `reboot-reminder` | That reboot is still pending after `reboot_reminder_days` |
| `off-track-change` | The vendor OTA track state changed |
| `verify-failed` | Reserved for `uptriage verify` (v0.4) |

Repeats are suppressed: an event is sent again only after
`min_interval_hours`, or immediately when its content changes. Channels are
configured in `/etc/uptriage/config.toml`; secrets live in root-owned files
and are never logged. A 10 second timeout with one retry applies.

Delivery is at-least-one-channel: an event counts as notified as soon as any
one channel accepts it, and a permanently broken channel does not cause
retries of events another channel already delivered — its failures are logged
on every new event instead. When every channel fails the event is not
recorded, so the next scan tries again. As root, secret files must be owned by
root, not writable by group or others, and not accessible by other users; a
file that violates this is refused and the channel fails with a logged reason.
Redirects are never followed, so a redirecting endpoint can never receive the
token or the payload.

```toml
[notify]
events = ["security", "blocked", "reboot-required", "reboot-reminder", "off-track-change"]
min_interval_hours = 24
include_hostname = false        # the hostname leaves the host only when true
reboot_reminder_days = 3

[notify.ntfy]                   # https://ntfy.sh or a self-hosted server
server = "https://ntfy.sh"
topic = "uptriage-my-host"      # pick a long, unguessable topic
token_file = "/etc/uptriage/ntfy-token"        # optional, for protected topics

[notify.webhook]                # generic JSON POST
url = "https://example.invalid/hook"
headers_file = "/etc/uptriage/webhook-headers" # optional, one "Name: value" per line

[notify.email]
method = "smtp"
smtp_host = "smtp.example.invalid"
smtp_port = 587
starttls = true
from = "uptriage@example.invalid"
to = "ops@example.invalid"
username = "uptriage"                            # optional
password_file = "/etc/uptriage/smtp-password"    # required with username
```

Test the configuration (as root, because the secret files are root-owned):

```bash
sudo uptriage notify test
```

The webhook payload carries the event, the host profile and device class, and
the scan summary — never the package list, and the hostname only with
`include_hostname = true`.

## Several devices with Ansible

There is no central fleet server by design. Machine-readable output and stable
exit codes are the integration surface: collect `scan --format json` from each
host and aggregate it yourself. An Ansible ad-hoc pattern that gathers the
stored scan state without scanning again:

```yaml
- hosts: gpu_nodes
  gather_facts: false
  tasks:
    - name: Render the stored uptriage scan as JSON
      ansible.builtin.command: uptriage report --format json
      register: uptriage_report
      changed_when: false

    - name: Collect the reports on the controller
      ansible.builtin.copy:
        content: "{{ uptriage_report.stdout }}"
        dest: "collected/{{ inventory_hostname }}-uptriage.json"
      delegate_to: localhost
```

`uptriage report` re-renders the stored scan without scanning again and needs
no root for reading, so this pattern never triggers work on your fleet — the
systemd timer on each device keeps the state fresh. Hosts that have not scanned
yet fail the first task; add `failed_when: false` and a `when` condition if an
empty collection is acceptable.

## NVIDIA Sync and SSH tunnels

Headless GB10 devices are typically reached over SSH or NVIDIA Sync. uptriage
itself needs no inbound connectivity beyond what you already use: the timer
scans locally, notifications push events out, and the MOTD greets you on login.
NVIDIA DGX Dashboard — the vendor's own update channel — listens on the
device's localhost port 11000 and is reached through NVIDIA Sync or an SSH
tunnel such as `ssh -L 11000:localhost:11000 <user>@<spark-host>`; uptriage
does not replace or proxy it, it only tells you when paying the Dashboard a
visit is worth your time.
