# AGENTS.md — rules for AI agents working in this repository

The full design plan lives in `docs/plan/` (Turkish; the builder task list is
`docs/plan/05-implementation-phases.md`). This file is the short binding summary.

## Hard rules

1. **Never mutate the host system.** Forbidden in development and tests: apt-get/apt
   without `-s`/`--simulate`, `apt-get update`, `dpkg -i/-r/-P/--configure`, `apt-mark`,
   `snap refresh/install/remove`, `flatpak update/install`, `fwupdmgr update/install/
   upgrade/refresh`, `systemctl enable/disable/start/stop/restart/mask`, writing under
   `/etc`, anything with `sudo`, and `nvidia-spark-ota-check is-ota-available`.
   State-changing behavior is tested only in the container sandbox with
   `UPTRIAGE_TEST_SANDBOX=1`.
2. **No runtime dependencies** beyond the Python ≥ 3.12 standard library and the
   `python3-apt` system package. Dev tools (pytest, ruff, mypy) are dev-only.
3. **All external commands through `uptriage.util.proc`**: absolute path, `shell=False`,
   clean environment, mandatory timeout. Never `os.system` or `shell=True`.
4. **ADRs in `docs/plan/08` are final.** Do not re-litigate them; if evidence contradicts
   one, stop and write the question into `docs/plan/08` instead of coding around it.
5. **Every classification carries a `rule_id` and a user-visible reason.** No silent decisions.
6. **Privacy:** no serial numbers, GPU UUIDs, MAC addresses, hostnames or user names in
   fixtures, logs or example outputs. `tools/sanitize.py --check tests/fixtures` must pass.
7. **Language:** code, CLI output, commits and docs in English. User documentation is
   bilingual: canonical English file + Turkish translation with `-tr` suffix.
8. **Never implemented, in any mode:** real `dist-upgrade`/`full-upgrade`,
   `do-release-upgrade` (release upgrades are the user's manual decision — ADR-022),
   `apt-mark hold` (ADR-007), automatic reboot (ADR-020), automatic platform/firmware
   updates (ADR-013), telemetry (ADR-017).
9. Commits: Conventional Commits + DCO `Signed-off-by` + task id (e.g. `[T1.6]`).

## Verification commands

```bash
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/mypy
.venv/bin/python -m pytest          # host-safe tests only (no sandbox)
```
