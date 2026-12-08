# Contributing

Thank you for your interest in uptriage!

## Developer Certificate of Origin (DCO)

All contributions require a sign-off certifying the
[Developer Certificate of Origin 1.1](https://developercertificate.org/):

```
Signed-off-by: Your Name <you@example.com>
```

Use `git commit -s` to add it automatically. By signing off you confirm that you wrote
or otherwise have the right to submit the contribution under the project's Apache-2.0 license.

## Development setup

```bash
python3 -m venv --system-site-packages .venv   # system-site-packages: python3-apt access
.venv/bin/pip install -e ".[dev]"
```

Use a virtual environment for development. The core runtime uses the Python standard
library and the distribution's `python3-apt`. The Debian package includes the TUI
dependencies pinned in `packaging/requirements-tui.lock`.

## Verification (run before every commit)

```bash
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/mypy
.venv/bin/python -m pytest
```

## Release

Restrict creation, updates, and deletion of `v*` tags with a GitHub tag ruleset.
Set the GitHub Actions secret `UPTRIAGE_MAINTAINER_EMAIL` to the public address
that should appear in the Debian package metadata.
Create a version tag on the reviewed default branch after its checks pass. The Debian
workflow creates a draft release after AMD64 and ARM64 smoke tests and GitHub artifact
attestation. The repository must support artifact attestations. Review the draft and
its files before publishing.

## Hard rules for development and testing

- **Never mutate the host system from tests or development commands.** No apt-get without
  `-s`, no `apt-get update`, no dpkg/snap/flatpak/fwupdmgr/systemctl state-changing verbs,
  no writes under `/etc`. State-changing behavior is tested exclusively in the container
  sandbox (`tests/sandbox/`, `UPTRIAGE_TEST_SANDBOX=1`).
- All external commands go through `uptriage.util.proc` (absolute path, `shell=False`,
  clean environment, mandatory timeout).
- All classification rules carry a `rule_id` and a user-visible reason.
- Test fixtures must be sanitized: no serial numbers, UUIDs, MAC addresses, hostnames or
  user names. Run `tools/sanitize.py --check tests/fixtures` before committing fixtures.

## Device reports

Own a GB10 device other than the ASUS Ascent GX10? Please open a "Device report" issue
with the output of `tools/capture-fixtures.sh` (read-only, sanitized).

## Language

Code, identifiers, CLI output, documentation and commit messages are written in English.
User documentation is bilingual: the canonical file is English (`usage.md`) and the
Turkish translation lives next to it with a `-tr` suffix (`usage-tr.md`).
