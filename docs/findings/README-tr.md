# Doctor bulguları

[English](./README.md)

`uptriage doctor` bu salt okunur bulguları raporlar. Her sayfa koşulu, neden önemli olduğunu, bir kanıt örneğini, ne yapılacağını ve bilinen yanlış pozitifleri açıklar.

| ID | Varsayılan önem | Koşul |
| --- | --- | --- |
| [UPT-DRV-001](./UPT-DRV-001-tr.md) | WARNING | Kurulu NVIDIA sürücüsü en yeni NVIDIA OTA reçetesindeki sürüm değil: önde, geride ya da reçetenin paket seti yalnızca kısmen eşleşiyor (torn). |
| [UPT-DRV-002](./UPT-DRV-002-tr.md) | WARNING | NVIDIA CUDA deposu etkin ve hiçbir APT pin'i tarafından 0'ın altına çekilmemiş GPU sürücü paketleri sunuyor (`nvidia-open` gibi sürümsüz adlar veya çalışan dal). |
| [UPT-DRV-003](./UPT-DRV-003-tr.md) | INFO | Eski bir dalın sürücü paketleri kurulu ve dpkg bunları geçiş (transitional) paketi olarak tanımlıyor. |
| [UPT-DRV-004](./UPT-DRV-004-tr.md) | CRITICAL | Yüklü NVIDIA çekirdek modülünün sürümü, kurulu `libnvidia-compute-<dal>` kullanıcı alanı kütüphanesinden farklı. |
| [UPT-DRV-005](./UPT-DRV-005-tr.md) | WARNING | Bir çekirdekte hem `kernel/nvidia-*` altında önceden derlenmiş hem de `updates/dkms` altında DKMS ile derlenmiş NVIDIA modülü var. |
| [UPT-DRV-006](./UPT-DRV-006-tr.md) | INFO | `/proc/driver/nvidia/params` içindeki `CoherentGPUMemoryMode` değerini raporlar. |
| [UPT-DRV-007](./UPT-DRV-007-tr.md) | WARNING | Birden fazla dalın geçiş olmayan `nvidia-driver-<N>` veya `libnvidia-compute-<N>` paketleri kurulu. |
| [UPT-DRV-008](./UPT-DRV-008-tr.md) | CRITICAL | Sistemde NVIDIA sürücüsü çalışmalı (GB10 profili veya NVIDIA PCI aygıtı) ama yüklü NVIDIA modülü yok. |
| [UPT-SB-001](./UPT-SB-001-tr.md) | WARNING | Secure Boot açık ve DKMS imza anahtarının kaydı doğrulanamıyor |
| [UPT-AMD-001](./UPT-AMD-001-tr.md) | INFO | AMD GPU firmware sürümleri (salt okunur destek) |
| [UPT-KRN-001](./UPT-KRN-001-tr.md) | WARNING | Kurulu çekirdeklerde NVIDIA modülü yok ya da çalışan sürücüden farklı bir dalın modülü var. Varsayılan açılış çekirdeği etkileniyorsa bulgu CRITICAL olur. |
| [UPT-KRN-002](./UPT-KRN-002-tr.md) | INFO | GRUB'un varsayılan olarak açtığı çekirdek, çalışan çekirdek değil. |
| [UPT-KRN-003](./UPT-KRN-003-tr.md) | WARNING | Çalışan çekirdek dışında hiçbir kurulu çekirdekte çalışan dalın NVIDIA modülü yok. |
| [UPT-KRN-004](./UPT-KRN-004-tr.md) | WARNING | `apt-get -s autoremove` (simülasyon), eşleşen NVIDIA modülü olan ve yedek olabilecek bir çekirdeği kaldıracak. |
| [UPT-KRN-005](./UPT-KRN-005-tr.md) | INFO | `/lib/modules` altındaki dizinler imajı artık kurulu olmayan çekirdeklere ait. |
| [UPT-KRN-006](./UPT-KRN-006-tr.md) | INFO | Dörtten fazla çekirdek imajı kurulu. |
| [UPT-REPO-001](./UPT-REPO-001-tr.md) | WARNING | Aynı depo URI'si ve suite birden fazla kaynak dosyasında tanımlı. |
| [UPT-REPO-002](./UPT-REPO-002-tr.md) | INFO | Kaynak dosyası bir vendor paketine ait olmayan bir Launchpad PPA'sı etkin. |
| [UPT-REPO-003](./UPT-REPO-003-tr.md) | INFO | Launchpad PPA'ları vendor paketleri tarafından etkinleştirilmiş (kaynak dosyalarının sahibi bir vendor paketi). |
| [UPT-REPO-004](./UPT-REPO-004-tr.md) | WARNING | `/etc/apt/trusted.gpg.d/` altındaki anahtarların sahibi paket yok ya da eski `/etc/apt/trusted.gpg` anahtarlığı var. |
| [UPT-REPO-005](./UPT-REPO-005-tr.md) | INFO | `/etc/apt` altında `.dpkg-dist`, `.dpkg-new` veya `.ucf-dist` uzantılı dosyalar var. |
| [UPT-REPO-006](./UPT-REPO-006-tr.md) | INFO | Bekleyen bir güncelleme birden fazla depo sitesi tarafından sunuluyor. |
| [UPT-REPO-007](./UPT-REPO-007-tr.md) | WARNING | Bir APT kaynağında `-proposed` suite etkin. |
| [UPT-REL-001](./UPT-REL-001-tr.md) | INFO | Ubuntu bu sistemde sürüm yükseltmesi duyuruyor |
| [UPT-APT-001](./UPT-APT-001-tr.md) | INFO | dpkg/APT ile tutulan (hold) paketler var. Tutulan bir paketin bekleyen güvenlik güncellemesi varsa bulgu WARNING olur. |
| [UPT-APT-002](./UPT-APT-002-tr.md) | CRITICAL | `dpkg --audit` tamamlanmamış paket bildiriyor veya `apt-get check` (simülasyon) karşılanmamış bağımlılık bildiriyor. |
| [UPT-APT-003](./UPT-APT-003-tr.md) | INFO | Ubuntu bazı bekleyen güncellemeleri kademeli dağıtımla (phasing) erteliyor. |
| [UPT-APT-004](./UPT-APT-004-tr.md) | WARNING | En yeni APT `Release`/`InRelease` dosyası üç günden eski. |
| [UPT-AUTO-001](./UPT-AUTO-001-tr.md) | INFO | APT listelerini hiç otomatik yenilemiyor ve otomatik güncelleme çalışmıyor. |
| [UPT-AUTO-002](./UPT-AUTO-002-tr.md) | INFO | needrestart kurulu ve liste moduna (`$nrconf{restart} = 'l'`) ayarlanmamış. |
| [UPT-DASH-001](./UPT-DASH-001-tr.md) | INFO | NVIDIA DGX Dashboard yönetici servisi kurulu. |
| [UPT-SYS-001](./UPT-SYS-001-tr.md) | INFO | Varsayılan systemd hedefi `graphical.target` değil. |
| [UPT-SYS-002](./UPT-SYS-002-tr.md) | WARNING | `/run/reboot-required` yedi günden uzun süredir var. |
| [UPT-SYS-003](./UPT-SYS-003-tr.md) | WARNING | `/` veya `/boot` üzerindeki boş alan `gates.min_free_mb` değerinin (varsayılan 2048 MiB) altında. |
| [UPT-OEM-001](./UPT-OEM-001-tr.md) | INFO | GB10 cihazı bir NVIDIA Founders Edition değil: DMI üreticisi NVIDIA değil. |
