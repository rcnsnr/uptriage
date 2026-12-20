# uptriage

GPU-aware APT update triage for Ubuntu and Debian systems with NVIDIA or AMD
GPUs. uptriage groups APT candidates by risk and previews the exact package
changes before anything touches the GPU stack — first-class on
**NVIDIA DGX Spark, ASUS Ascent GX10, and other NVIDIA GB10 systems** running
DGX OS or Ubuntu.

[Türkçe](README-tr.md) · [Quick start](#quick-start) ·
[Device support](#supported-devices) · [Sponsor](#sponsor)

[![CI](https://github.com/rcnsnr/uptriage/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rcnsnr/uptriage/actions/workflows/ci.yml)
[![Apache-2.0 license](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

![uptriage on a simulated GX10, showing platform, vendor, security and routine APT packages with a read-only status](docs/images/tui-overview.png)

**Inspect pending updates.** Compare installed and candidate versions, and see
why a package belongs to a risk tier. Platform and vendor rows can be inspected
in the TUI. Both screenshots use synthetic package data.

## Quick start

Try **v0.3.0** on Ubuntu 24.04 or DGX OS with Python 3.12+ and system
`python3-apt`. This scan reads the local APT indexes and needs no root
privileges.

```bash
git clone https://github.com/rcnsnr/uptriage.git
cd uptriage
./bin/uptriage --no-tui
```

[Open the terminal interface](#source-checkout-read-only-no-root-needed) or
[verify and install a published package](#install-a-release).

## Preview an update plan

![uptriage plan preview listing three ARM64 security packages, download size, restart effects and a disabled Apply button](docs/images/tui-plan.png)

**Review before approving.** Select **Security only** or mark individual
packages, then choose **Preview plan**. Check the download size, expected
effects and exact versions. Apply is disabled in the read-only session shown
here.

## Why uptriage exists

On GB10 systems, a broad APT upgrade can install a kernel without a matching
NVIDIA module or pull driver packages from the wrong repository. Either can
leave the GPU unusable after reboot. The vendor OTA channel and the Ubuntu
archive also move on different schedules. uptriage helps you review those risks
before changing the system. NVIDIA DGX Dashboard is the default channel for
platform and vendor updates. Desktop and server Ubuntu/Debian systems with
other NVIDIA or AMD GPUs face the same class of risk — a kernel without a
matching module, or a driver pulled from the wrong repository — and uptriage
classifies them read-only while hardware validation is pending. Snap, Flatpak
and fwupd support is planned.

## Safe update workflow

1. **Inspect.** `uptriage` opens the terminal interface (TUI) by default. It
   reads the local APT indexes and groups pending updates by risk. It shows the
   overall total and selected counts, with the visible and selectable counts for
   the current filter. The total download estimate on this screen excludes
   NVIDIA packages. Inspect package sources, versions and reasons for
   classification.
2. **Select.** Pick a tier and use **Select tier** or press `a` to mark its
   eligible updates. **Security only** selects T2 security updates.
   **Routine updates** selects T2 and T3 updates with no known impact. Each
   preset replaces the current selection. An em dash in the **Use** column marks
   a row that can only be inspected. This includes platform and vendor updates
   and packages that APT held, phased or kept back. Select the row to see why.
   **Select tier** keeps your selections in other tiers.
3. **Preview.** Choose **Preview plan** to run an APT simulation. Review the
   exact package versions, excluded packages, possible effects and any blocking
   safety checks. The summary shows the estimated download size for the packages
   in the plan, including dependencies, and highlights expected effects and
   whether a reboot is expected from the plan or already pending on the system.
4. **Approve and install.** For eligible packages, start the verified Debian
   installation with `sudo /usr/bin/uptriage`, review the plan and type `APPLY`
   to enable **Apply updates**. Applying requires automatic profile detection.
   uptriage revalidates the approved plan, downloads the approved packages
   before installation and stops if required safety checks fail. The TUI shows
   progress during simulation, download and installation.

The TUI can apply eligible APT updates. The CLI has separate opt-ins for APT
platform and vendor batches. See **Apply a reviewed plan** for their additional
checks.

## Requirements

Ubuntu 24.04 or its DGX OS derivative is the reference environment. uptriage
needs Python 3.12 or later and the matching system `python3-apt`. Ubuntu
22.04's default Python does not meet this requirement. Ubuntu 26.04 has been
exercised in the isolated ARM64 APT sandbox. GB10 hardware validation uses the
Ubuntu 24.04-based DGX OS reference device.

## Install a release

Download the [v0.3.0 `.deb`][v030-deb]. Download
`requirements-tui.lock` and `SHA256SUMS` from the [v0.3.0 release page][v030-release]
into the same directory. Verify the package and its checksum manifest.

[v030-deb]: https://github.com/rcnsnr/uptriage/releases/download/v0.3.0/uptriage_0.3.0_all.deb
[v030-release]: https://github.com/rcnsnr/uptriage/releases/tag/v0.3.0

```bash
gh attestation verify uptriage_0.3.0_all.deb \
  --repo rcnsnr/uptriage --source-ref refs/tags/v0.3.0 \
  --signer-workflow rcnsnr/uptriage/.github/workflows/release.yml &&
  gh attestation verify SHA256SUMS \
    --repo rcnsnr/uptriage --source-ref refs/tags/v0.3.0 \
    --signer-workflow rcnsnr/uptriage/.github/workflows/release.yml &&
  sha256sum --check SHA256SUMS
```

After verification, install the local package. It includes the TUI and uses the
distribution's Python and `python3-apt`.

```bash
sudo apt install ./uptriage_0.3.0_all.deb
uptriage --version
```

`--version` prints the version, maintainer, license, source repository and issue
tracker. To reinstall the same version from the verified file, add `--reinstall`
to `apt install`.

## Source checkout (read-only, no root needed)

From the source checkout, create a virtual environment with the system Python
and install the Textual interface.

```bash
/usr/bin/python3 -m venv --system-site-packages .venv
. .venv/bin/activate
python -m pip install -e '.[tui]'
uptriage
```

## Command-line usage

Use `--no-tui` for a text scan or run an explicit subcommand. The examples use
the source checkout launcher and work with the core dependencies. In a Debian
installation, use `uptriage` in place of `./bin/uptriage`.

```bash
./bin/uptriage --no-tui
./bin/uptriage scan --format json
./bin/uptriage doctor
./bin/uptriage explain libc6
./bin/uptriage profile
./bin/uptriage plan --tiers security
./bin/uptriage preboot
```

`uptriage doctor` reports read-only health and hygiene findings: kernels without a
matching NVIDIA module, unpinned CUDA driver packages, duplicate or untrusted APT
sources and more. Each finding links to a page in [docs/findings](docs/findings/README.md).
It exits with 20 only for a critical finding.

## Apply a reviewed plan

From the verified Debian installation, run
`sudo /usr/bin/uptriage apply --tiers security` in a terminal. Review the exact
package versions and approve the prompt. Use `--download-only` to stop after
downloading the approved packages. Run `uptriage plan --save` as root to save a
plan for later use with `apply --plan ID`. `uptriage history` shows the private
local transaction records and requires root.

The default planning tiers are security, Ubuntu updates and third-party
packages. Use `--tiers security` to limit a plan to Ubuntu/ESM security updates.
`--include-vendor` and `--include-platform` are separate opt-ins. Platform
installation requires a verifiable boot configuration and `APPLY PLATFORM` typed
in an interactive terminal. Driver branch changes also require
`--allow-branch-change` and `CHANGE DRIVER BRANCH` confirmation. After platform
installation, uptriage checks the next boot's kernel and NVIDIA module and warns
you to avoid rebooting if it cannot verify them. Test application in the Docker
sandbox before relying on it for workloads.

## What uptriage never does

- Uses APT `dist-upgrade` only for read-only simulation. Distribution release
  upgrades are managed outside uptriage. It never runs `full-upgrade` or
  `do-release-upgrade`.
- Never uses `apt-mark hold` (it would block driver security patches).
- Never applies platform (kernel/driver) or firmware updates automatically.
- Never reboots automatically.
- Never sends telemetry anywhere.

## Supported devices

| System | Status |
| --- | --- |
| ASUS Ascent GX10 (GB10) | Verified — reference device |
| NVIDIA DGX Spark Founders Edition | Expected — verification wanted |
| Other GB10 OEM systems | Expected — verification wanted |
| Ubuntu/Debian with another NVIDIA GPU | Hardware-unverified |
| Ubuntu/Debian with an AMD GPU | Hardware-unverified |

Automatic detection selects the matching profile — `gb10-dgxos` or
`gb10-ubuntu` on GB10 systems, `ubuntu-nvidia` or `ubuntu-amd` elsewhere — and
`uptriage profile` shows which one applied. Rows marked
**hardware-unverified** are validated only with synthetic package data in the
sandbox, not on real hardware; treat their results as advisory until community
captures confirm them. On AMD systems the GPU packages
themselves are never applied: plans containing them are blocked by the
G-INSPECT-ONLY gate until hardware validation. Applying updates in any case
requires automatic profile detection, and the safety gates revalidate every
plan before installation.

Running uptriage on one of these systems? [Report your hardware and read-only
scan result][hardware-feedback]. Share your device model, OS release, and
uptriage version. Summarize the result and remove identifying details from
excerpts.

[hardware-feedback]: https://github.com/rcnsnr/uptriage/issues/new?template=hardware-feedback.yml

See [the design documents](docs/plan/) for the full design documents, currently
in Turkish. Future English versions will be canonical, with Turkish translations
alongside using the `-tr` suffix.

## Disclaimer

uptriage is an independent community project. It is **not** affiliated with,
endorsed by, or supported by NVIDIA Corporation or any OEM. "DGX", "DGX Spark"
and "NVIDIA" are trademarks of NVIDIA Corporation, used here only to describe
compatibility.

## Sponsor

uptriage is free and open source under the Apache-2.0 license. Optional GitHub
sponsorship supports maintenance, documentation and testing on GB10 hardware.
[Support rcnsnr from $5 USD per month](https://github.com/sponsors/rcnsnr).

## License

[Apache-2.0](LICENSE). Contributions require a DCO sign-off.
See the [contribution guide](CONTRIBUTING.md).
