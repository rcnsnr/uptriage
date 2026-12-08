# Security Policy

## Reporting a Vulnerability

Please report security vulnerabilities through GitHub's private vulnerability reporting
("Report a vulnerability" on the repository's Security tab). Do **not** open a public issue.

uptriage is a system administration tool that (in later versions) executes package manager
operations as root. Its threat model and hardening rules are documented in
`docs/plan/06-testing-quality-security.md`.

## Scope

Particularly security-relevant areas:

- Command construction passed to `apt-get` (see `uptriage.util.validate` / `util.proc`)
- Parsing of external data (apt output, vendor OTA recipe JSON, TOML profiles)
- The managed fix mechanism (files written under `/etc/apt/preferences.d/`)
- systemd unit integration and the kernel postinst hook

## Supported Versions

uptriage is pre-alpha (`0.x`). Only the latest release receives security fixes.
