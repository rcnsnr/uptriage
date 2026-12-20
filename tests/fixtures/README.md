# Test fixtures

- `gx10-2026-11-27/` reconstructs the published DMI labels, kernel/module layout and NVIDIA PCI class from the reference GX10. Files under its fixture root are test data. Empty kernel and module files only mark which paths existed. Its APT sources, pins, trusted-key names, periodic settings, the driver-related dpkg entries and one OTA recipe are reconstructed from plan 01 sections 2, 3.2 and 5 for the doctor checks; package versions not given by the plan are representative.
- `snapshot-2026-11-17/` reconstructs the 77-update example from plan 01 §8 and the counts in plan 03 §9. The package families and vendor version transitions come from the plan. Versions unspecified by the plan are representative values.
- `x86-nvidia-synthetic/` is a synthetic x86_64 Ubuntu 24.04 host with a discrete NVIDIA GPU (PCI vendor 0x10de) and Ubuntu's prebuilt open modules for two generic kernels. It is hardware-unverified; see AQ-19 in plan 08.
- `strix-halo-synthetic/` is a synthetic x86_64 Ubuntu 24.04 host with an AMD Strix Halo (gfx1151) GPU (PCI vendor 0x1002), its amdgpu module and sysfs firmware versions. It is hardware-unverified; see AQ-18 in plan 08.
- `ota/` holds handwritten metadata for parser tests.

On a supported Ubuntu host, run `tools/capture-fixtures.sh --name <device-label>` as an unprivileged user. Choose a generic device label, such as the product name. The tool writes a fixture and archive here. It uses read-only host queries and an APT simulation with disk caches disabled. It copies kernel paths as empty markers and saves OTA metadata and software summaries. Review both the directory and archive before sharing. Commit the sanitized fixture directory only.

Run `tools/sanitize.py --check tests/fixtures` before committing. For a directory captured on another machine, pass its original device hostname and local account name as `--hostname` and `--username` when running the sanitizer. The check prints paths and keeps the matched values private. A generated archive can be kept outside this directory after review.

## APT state capsules

A capsule keeps one host's APT view so policy can be simulated after the device is gone. It complements a fixture: the fixture is small, sanitized and committed; the capsule is complete, private and never committed.

On the device, as an unprivileged user:

```sh
/usr/bin/python3 -B tools/apt_capsule.py capture --name gx10 --with-lists
```

The tool reads files only; it runs no APT, dpkg or other command. It writes `~/uptriage-capsules/<name>-<UTC timestamp>.tar.gz` with mode 0600 and refuses any output directory inside the repository. The archive contains `capsule.toml` and a `root/` tree:

| Content | Treatment |
|---|---|
| `/var/lib/dpkg/status` | `Conffiles` fields removed, then sanitized; capture stops if sanitization would change a `Package`, `Version`, `Architecture`, `Status` or `Source` field |
| `/var/lib/apt/extended_states`, `/etc/os-release`, `/etc/dgx-release` | sanitized |
| `/etc/apt` sources, preferences and `apt.conf(.d)` | sanitized; URI and proxy credentials are removed |
| `/etc/apt/auth.conf`, `/etc/apt/auth.conf.d` | never read |
| `trusted.gpg(.d)`, `/etc/apt/keyrings`, `/usr/share/keyrings` files named by `Signed-By` | copied unchanged after an OpenPGP public-key check; anything containing a secret key is skipped |
| NVIDIA OTA recipes | sanitized JSON |
| `/var/lib/apt/lists` (only with `--with-lists`) | copied unchanged: public repository metadata |
| `/boot/vmlinuz-*`, NVIDIA modules under `/lib/modules` | empty path markers |

`capsule.toml` records the native dpkg architecture, the profile detected at capture time, the OS release and the running kernel. Keyrings and index files are public material and are exempt from the sanitizer; every other file must pass it. Check a capsule before keeping or sharing it:

```sh
.venv/bin/python tools/apt_capsule.py check ~/uptriage-capsules/<capsule>.tar.gz
```

Take capsules on at least two different days while the device is available; candidate versions change between days.

### Simulating a capsule without the device

`tools/capsule_sim.py` rebuilds the capsule's APT view inside a disposable amd64 container. It sets `APT::Architecture` to the captured architecture, so arm64 capsules need no emulation. It replaces the container's package database and refuses to run outside the dedicated image. Hardware fields in the scan (kernel, DMI, GPU) describe the container, so the scan uses the profile recorded in the capsule; override it with `--profile`.

```sh
docker build --tag uptriage-capsule:local tools/capsule
docker run --rm --network none --env UPTRIAGE_TEST_SANDBOX=1 \
  --mount "type=bind,src=$PWD,dst=/src,readonly" \
  --mount "type=bind,src=$HOME/uptriage-capsules,dst=/capsules,readonly" \
  uptriage-capsule:local /usr/bin/python3 -B tools/capsule_sim.py /capsules/<capsule>.tar.gz
```

Without `--with-lists`, or to refresh old indexes, drop `--network none` and add `--update`; the container then runs `apt-get update` against the capsule's sources. Repositories that need the device's credentials stay unreachable, and the scan reports what the remaining indexes show.

The smoke test builds a synthetic arm64 capsule and scans it in the image:

```sh
docker run --rm --network none --env UPTRIAGE_TEST_SANDBOX=1 \
  --mount "type=bind,src=$PWD,dst=/src,readonly" \
  uptriage-capsule:local /usr/bin/python3 -m pytest -p no:cacheprovider -m sandbox tests/integration/test_capsule_sim.py
```
