# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.3.0]

### Added

- `uptriage doctor` reports read-only health and hygiene findings with evidence,
  recommendations and a documentation page per finding; `scan --with-doctor` adds them
  to the scan report [A3]
- The apply lock check names the process holding a dpkg/APT lock and recognizes a
  running DGX Dashboard update [A3]
- Ubuntu/Debian systems with a non-GB10 NVIDIA GPU are recognized by the new
  `ubuntu-nvidia` profile (hardware-unverified): generic/HWE kernel module checks,
  proprietary and open module flavors, DKMS installs, and the UPT-SB-001 Secure Boot
  finding for DKMS modules whose signing key is not enrolled [B2]
- Read-only AMD support (ADR-025, hardware-unverified): the `ubuntu-amd` profile
  classifies `linux-firmware`, `amdgpu-dkms` and `repo.radeon.com` packages, keeps them
  out of every plan with the G-INSPECT-ONLY gate, and the doctor reports amdgpu firmware
  versions (UPT-AMD-001) [B3]
- New safety gates: G-DKMS-BUILD (kernel headers and DKMS kernel support) and
  G-FW-KNOWNBAD (firmware releases listed with public sources in
  `known_bad_firmware.toml`, first entry `linux-firmware 20251125` / MES 0x83 on gfx1151);
  the AMD doctor finding also flags a currently loaded known-bad MES version [B4]
- `scan --refresh` refreshes the APT lists before scanning (the only scan mode that
  writes anything): the package lock is inspected first, a held lock skips the refresh,
  records it in the report and exits 23; under systemd `[scan] refresh_in_timer`
  controls whether the refresh happens [B7]
- Notifications for headless hosts (plan 05 T4.2): `scan --notify` sends new events
  (security, blocked gates, reboot required/pending reminder, vendor track changes) to
  configured ntfy topics, generic JSON webhooks or e-mail via SMTP/STARTTLS; repeats are
  suppressed per event and content, delivery failures never fail the scan, secrets are
  read from root-owned files, and the hostname only leaves the host when
  `include_hostname = true`; `sudo uptriage notify test` verifies the configuration [B7]
- The package ships a systemd service and daily scan timer, disabled by default
  (ADR-012) and managed with `uptriage timer enable|disable|status scan` (docs/headless.md) [B7]
- Wait signal (ADR-026): scans record when this host first saw each update candidate and
  show it in JSON and `explain`; with `[signals] online = true` (default off) the
  repository publication date and optionally NVIDIA forum topic counts are added, only
  for allowlisted hosts (docs/wait-signal.md) [B6]
- Headless, read-only outputs: `scan --write-state` stores the report, doctor findings,
  a MOTD summary and optional Prometheus metrics atomically; `uptriage report` and
  `uptriage status` read them without scanning; the package installs a silent-by-default
  MOTD script (docs/headless.md) [A5]
- `uptriage history --show ID` lists the package files kept in the transaction's rollback
  archive, with the reason when a previous version could not be kept [A4]
- The doctor reports whether Ubuntu advertises release upgrades (UPT-REL-001); it never
  changes the setting or offers an upgrade [A4]
- Developer tools capture an APT state capsule on a device and rebuild its package view
  in a disposable container without the device [A0]

### Fixed

- The text scan no longer says that applying updates is not implemented [A2]
- Values that cannot be read are shown as "— (reason)" instead of "?"
  or "unknown" [A4]
- The wait signal's publication-date lookup keeps non-default mirror ports instead
  of silently dropping them
- `scan --planes` validates the multi-plane shape honestly: unknown or not yet
  implemented planes fail at parse time instead of being ignored
- `scan --write-state` no longer relaxes a pre-existing state directory an
  administrator deliberately tightened
- The scan service pulls in `network-online.target` instead of only ordering
  after it, so the refresh is not wasted on a network that is not up yet
- Scans evaluate the safety gates over the real pending set under the default
  policy, so the blocked notification, the Prometheus gate metric, the MOTD
  line and exit code 20 reflect real scans instead of only apply-time plans;
  the scan text report shows a Safety gates section [review F4]
- Boot verification accepts DKMS-built modules on DKMS hosts, so `preboot`
  and platform apply no longer refuse the DKMS driver setup that is the
  ubuntu-nvidia desktop default [review F5]
- The ubuntu-nvidia profile models the full ubuntu-restricted flavor matrix
  validated against the noble archive: server and server-open modules, the
  nvidia-<branch>srv module directories, and driver source detection that
  previously never resolved on generic x86 hosts [review F6]
- `timer enable|disable|status` works in production: the systemctl argument
  separator is accepted by the runner allowlist it itself enforces [review F7]

### Security

- Notification delivery never follows redirects, so a redirecting endpoint can
  never receive the Authorization token or the payload, and plain-http channel
  URLs outside loopback are warned about; the wait signal keeps following
  redirects only within the original host
- Secret files are enforced as documented when running as root: owned by root,
  not writable by group or others, not accessible by other users; a violating
  file is refused and the channel fails with a logged reason
- The scan service is hardened for real with `ProtectSystem=strict` — the
  earlier `ReadWritePaths` was inert without it — using `StateDirectory` for the
  state directory; the packaging smoke test proves the sandbox in a container
  running systemd
- Capsule capture no longer follows symlinks outside the allowlisted trees, so
  a linked sources entry or keyring cannot copy unrelated file contents into a
  capsule; keyrings are validated by walking the whole OpenPGP packet chain, so
  secret key material hidden behind a leading public-key packet is rejected
- Capsule capture resolves symlinks canonically rather than lexically, so APT
  credential storage cannot be exfiltrated into a capsule through chained or
  intermediate-directory symlinks, and armored keyrings are decoded and walked
  as an RFC 4880 packet chain so hidden secret key packets are rejected
  [review F2/F3]
- The capsule simulator renames capsule-controlled APT config fragments so its
  hook-clearing override keeps the final word: a capsule can no longer re-add
  update hooks that execute commands inside the simulator container, and
  architecture strings are validated before entering configuration [review F1]

## [0.2.1]

### Fixed

- Parse APT install records containing multiple trailing dependency annotations,
  so the read-only scan can report a complete simulation.

## [0.2.0]

### Added

- Project skeleton: CLI with `--version`, data model, error hierarchy [T0.2]
- Safe subprocess runner with test-time state-change guard, package/version validation,
  Debian version comparison, process lock [T0.3]
- Read-only APT simulations, precise repository attribution, GB10 discovery and
  versioned scan schema [M1]
- Exact-version package planning, safety gates, preboot checks, transactions and
  explicit application [M3, M5]
- Textual interface opens by default. Use `--no-tui` for a command-line scan [M-TUI]
- Bulk tier selection, security and routine update presets, and risk guidance in the TUI [M-TUI]
- Explicit plan review, update counts, and progress through simulation and installation [M-TUI]
