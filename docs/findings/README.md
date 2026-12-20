# Doctor findings

[Türkçe](./README-tr.md)

`uptriage doctor` reports these read-only findings. Each page explains the condition, why it matters, an evidence example, what to do and known false positives.

| ID | Default severity | Title |
| --- | --- | --- |
| [UPT-DRV-001](./UPT-DRV-001.md) | WARNING | The installed NVIDIA driver is off the vendor OTA track |
| [UPT-DRV-002](./UPT-DRV-002.md) | WARNING | GPU driver packages from the CUDA repository are not pinned away |
| [UPT-DRV-003](./UPT-DRV-003.md) | INFO | Transitional NVIDIA driver packages are installed |
| [UPT-DRV-004](./UPT-DRV-004.md) | CRITICAL | The loaded NVIDIA module differs from the installed userspace driver |
| [UPT-DRV-005](./UPT-DRV-005.md) | WARNING | Both a prebuilt and a DKMS NVIDIA module are installed for a kernel |
| [UPT-DRV-006](./UPT-DRV-006.md) | INFO | GPU memory mode |
| [UPT-DRV-007](./UPT-DRV-007.md) | WARNING | Driver packages from more than one NVIDIA branch are installed |
| [UPT-DRV-008](./UPT-DRV-008.md) | CRITICAL | No NVIDIA kernel module is loaded |
| [UPT-SB-001](./UPT-SB-001.md) | WARNING | Secure Boot may reject the DKMS-built NVIDIA module |
| [UPT-AMD-001](./UPT-AMD-001.md) | INFO | AMD GPU firmware versions (read-only support) |
| [UPT-KRN-001](./UPT-KRN-001.md) | WARNING | Installed kernels lack a matching NVIDIA module |
| [UPT-KRN-002](./UPT-KRN-002.md) | INFO | The default boot kernel differs from the running kernel |
| [UPT-KRN-003](./UPT-KRN-003.md) | WARNING | No backup kernel has a matching NVIDIA module |
| [UPT-KRN-004](./UPT-KRN-004.md) | WARNING | `apt-get autoremove` would remove a known-good backup kernel |
| [UPT-KRN-005](./UPT-KRN-005.md) | INFO | Leftover module directories without a kernel image |
| [UPT-KRN-006](./UPT-KRN-006.md) | INFO | More than four kernels are installed |
| [UPT-REPO-001](./UPT-REPO-001.md) | WARNING | The same repository is defined in more than one source file |
| [UPT-REPO-002](./UPT-REPO-002.md) | INFO | A PPA not installed by the vendor is enabled |
| [UPT-REPO-003](./UPT-REPO-003.md) | INFO | Vendor-installed PPAs are enabled |
| [UPT-REPO-004](./UPT-REPO-004.md) | WARNING | Globally trusted APT keys without an owning package |
| [UPT-REPO-005](./UPT-REPO-005.md) | INFO | Unmerged package configuration files under /etc/apt |
| [UPT-REPO-006](./UPT-REPO-006.md) | INFO | The same update is offered by more than one repository |
| [UPT-REPO-007](./UPT-REPO-007.md) | WARNING | The -proposed pocket is enabled |
| [UPT-REL-001](./UPT-REL-001.md) | INFO | Ubuntu offers release upgrades on this system |
| [UPT-APT-001](./UPT-APT-001.md) | INFO | Packages are held |
| [UPT-APT-002](./UPT-APT-002.md) | CRITICAL | dpkg or APT reports an inconsistent package state |
| [UPT-APT-003](./UPT-APT-003.md) | INFO | Updates are deferred by phasing |
| [UPT-APT-004](./UPT-APT-004.md) | WARNING | APT package lists are stale |
| [UPT-AUTO-001](./UPT-AUTO-001.md) | INFO | Automatic updates are fully disabled |
| [UPT-AUTO-002](./UPT-AUTO-002.md) | INFO | needrestart may restart services automatically |
| [UPT-DASH-001](./UPT-DASH-001.md) | INFO | The DGX Dashboard is installed |
| [UPT-SYS-001](./UPT-SYS-001.md) | INFO | This system is headless |
| [UPT-SYS-002](./UPT-SYS-002.md) | WARNING | A reboot has been pending for a long time |
| [UPT-SYS-003](./UPT-SYS-003.md) | WARNING | Free disk space is low |
| [UPT-OEM-001](./UPT-OEM-001.md) | INFO | This device is not an NVIDIA Founders Edition |
