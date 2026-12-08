# Test fixtures

- `gx10-2026-11-27/` reconstructs the published DMI labels, kernel/module layout and NVIDIA PCI class from the reference GX10. Files under its fixture root are test data. Empty kernel and module files only mark which paths existed.
- `snapshot-2026-11-17/` reconstructs the 77-update example from plan 01 §8 and the counts in plan 03 §9. The package families and vendor version transitions come from the plan. Versions unspecified by the plan are representative values.
- `ota/` holds handwritten metadata for parser tests.

On a supported Ubuntu host, run `tools/capture-fixtures.sh --name <device-label>` as an unprivileged user. Choose a generic device label, such as the product name. The tool writes a fixture and archive here. It uses read-only host queries and an APT simulation with disk caches disabled. It copies kernel paths as empty markers and saves OTA metadata and software summaries. Review both the directory and archive before sharing. Commit the sanitized fixture directory only.

Run `tools/sanitize.py --check tests/fixtures` before committing. For a directory captured on another machine, pass its original device hostname and local account name as `--hostname` and `--username` when running the sanitizer. The check prints paths and keeps the matched values private. A generated archive can be kept outside this directory after review.
