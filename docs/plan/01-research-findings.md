# 01 — Araştırma Bulguları ve Kanıtlar

> Bu doküman, planlama aşamasında referans cihazda **salt okunur** komutlarla yapılan
> incelemelerin ve web araştırmasının kaydıdır. Plandaki her kural buradaki bir kanıta
> dayanır. Tarih: 2026-11-17. Seri numaraları, UUID'ler ve kullanıcı adları bilinçli olarak
> çıkarılmıştır.

---

## 1. Referans sistem profili

| Alan | Değer | Kaynak |
|---|---|---|
| Donanım | ASUS Ascent **GX10** | `/sys/class/dmi/id/{sys_vendor,product_name}` = `ASUSTeK COMPUTER INC.`, `GX10` |
| Ürün ailesi | `DGX Spark` | `/sys/class/dmi/id/product_family` |
| GPU | `NVIDIA GB10` | `nvidia-smi --query-gpu=name` |
| Mimari | arm64 (NVIDIA repolarında `sbsa`) | `dpkg --print-architecture`, repo URL'leri |
| OS | Ubuntu 24.04.5 LTS (noble) + NVIDIA DGX OS 7 | `/etc/os-release`, `/etc/dgx-release` |
| DGX release dosyası | `DGX_NAME="DGX Spark"`, `DGX_PLATFORM="GX10"`, `DGX_SWBUILD_VERSION="7.2.3"`, `DGX_OTA_VERSION="7.3.1"` | `/etc/dgx-release` (seri no alanı da var — **asla loglanmaz**) |
| Çekirdek | `7.0.0-1025-nvidia` (meta: `linux-nvidia-hwe-24.04`) | `uname -r`, dpkg |
| Sürücü | `595.99.02` **open** kernel module | `/proc/driver/nvidia/version`, `nvidia-smi` |
| Sürücü kaynağı | Ubuntu `noble-security/restricted` + `noble-updates/restricted` | `apt-cache policy nvidia-driver-595-open` |
| Çekirdek modülü | Canonical'ın önceden derlenmiş, imzalı modülü: `linux-modules-nvidia-595-open-7.0.0-1025-nvidia` → `/lib/modules/<kver>/kernel/nvidia-595-open/nvidia.ko` | dpkg, dosya sistemi |
| Modül meta paketi | `linux-modules-nvidia-595-open-nvidia-hwe-24.04` (çekirdek ile modülü eşleştiren meta) | dpkg |
| CUDA | Toolkit 13.0 (`cuda-toolkit-13-0`), NVIDIA CUDA reposundan | dpkg |
| Python | 3.12.3, `python3-apt` 2.7.7ubuntu5.3 (lisans: GPL-2+) | `python3 --version`, `/usr/share/doc/python3-apt/copyright` |
| apt | 2.8.4 | `apt --version` |
| Dosya sistemi | `/` ext4, `/boot` ayrı bölüm değil | `findmnt`, `df` |
| Varsayılan hedef | `graphical.target` (masaüstü) | `systemctl get-default` |
| Ubuntu Pro | `esm-apps` ve `esm-infra` etkin | `pro status` |
| Paket yöneticileri | apt, snap (snapd soketi `/run/snapd.socket`), flatpak, fwupd 2.0.20 (`--json` destekli) | `command -v`, `fwupdmgr --help` |
| GPU bellek modu | `/proc/driver/nvidia/params` → `CoherentGPUMemoryMode: ""` (R595) | procfs |
| Not | `/proc/driver/nvidia/gpus/*/information` → `Model: Unknown` (GB10'da model adı procfs'te yok) | procfs |

**Sonuç (profil tespiti için):** GB10 tespiti ürün adına (OEM'e göre değişir) değil;
`nvidia-smi`/NVML GPU adı (`NVIDIA GB10`), `/etc/dgx-release` (`DGX_NAME`, `DGX_PLATFORM`),
DMI `product_family` ve mimari (`arm64`) sinyallerinin birleşimine dayanmalıdır.
procfs'teki model alanı **kullanılamaz**.

---

## 2. APT kaynakları ve pin'ler

### 2.1 Kaynaklar (repo) ve sahipleri

| Repo | Label / Origin | Pin önceliği | `.sources` dosyasının sahibi (dpkg -S) |
|---|---|---|---|
| Ubuntu ports (noble, -updates, -security) | Ubuntu | 500 | — |
| Ubuntu ESM apps / infra | UbuntuESMApps / UbuntuESM | 510 | ubuntu-pro-client |
| NVIDIA BaseOS (`repo.download.nvidia.com/baseos`) | `Base OS Repository`, `Base OS Updates Repository` | **600** | `dgx-repo` |
| NVIDIA Spark (`repo.download.nvidia.com/spark`) | `NVIDIA Spark Updates Repository` | **700** | `nvidia-spark-repo` |
| NVIDIA CUDA (`developer.download.nvidia.com/compute/cuda/repos/ubuntu2404/sbsa`) | `NVIDIA CUDA` (flat repo, `apt list`'te suite `unknown` görünür) | 500 (kısmi pin'ler, bkz. 2.2) | `cuda-compute-repo-lowpri` |
| NVIDIA HPC SDK | `NVIDIA HPC SDK` | 600 | `hpc-sdk-repo` |
| libnvidia-container (`nvidia.github.io`) | — | 500 | (paketsiz) |
| AI Workbench | — | 500 | `ai-workbench-desktop-repo` |
| PPA `canonical-nvidia/linux-firmware-mbssid-patches` (snapshot) | — | 500 | `nvidia-spark-wifi-fw-ppa` (**vendor kurmuş**) |
| PPA `canonical-nvidia/nvidia-desktop-edge` (snapshot) | — | 500 | `nvidia-spark-desktop-edge-ppa` (**vendor kurmuş**) |
| PPA `canonical-nvidia/vulkan-packages-nv-desktop` (snapshot) | — | 500 | `nv-vulkan-desktop-ppa` (**vendor kurmuş**) |
| PPA `pipewire-debian/pipewire-upstream` | — | 500 | (paketsiz — **kullanıcı eklemiş**) |
| Üçüncü parti: docker, google-chrome (**2 ayrı dosya**), tailscale, infisical (**2 ayrı dosya**), git-lfs, windsurf, cursor, chatgpt, devin | — | 500 | (paketsiz) |

Ek gözlemler:
- `canonical-nvidia-ubuntu-linux-firmware-mbssid-patches-noble.sources.dpkg-dist` mevcut:
  vendor paketi bu kaynak dosyasının **yeni bir sürümünü** getirmiş ama yerel değiştirilmiş
  dosya korunmuş. Uygulanmamış bir vendor konfigürasyon değişikliği anlamına gelir.
- Birçok `*.save` dosyası var (`2026-02-20`) — yükseltme/araç artığı, zararsız.
- `nvidia-container-toolkit` hem CUDA reposundan hem `nvidia.github.io` reposundan aynı
  sürümle sunuluyor (kaynak belirsizliği).
- Tüm kaynaklar `Signed-By` kullanıyor, **ama** `/etc/apt/trusted.gpg.d/` altında sahibi
  olmayan üç anahtar var: `DEV_REPO_SIGNING_KEY.gpg`, `ai-workbench-desktop-key.asc`,
  `dgx_debian_prod.gpg`. `trusted.gpg.d` altındaki anahtarlar **tüm repolar için** global
  güvenilir sayılır (Signed-By kapsamlamasını zayıflatır). Bilgilendirme amaçlı raporlanmalı.

### 2.2 Pin dosyaları (`/etc/apt/preferences.d/`)

| Dosya | Sahip paket | İçerik özeti |
|---|---|---|
| `nvidia-dgx` | dgx-repo | `l=Base OS Repository` ve `l=Base OS Updates Repository` → 600 |
| `nvidia-spark-repo` | nvidia-spark-repo | `l=NVIDIA Spark Updates Repository` → 700 |
| `hpc-sdk-repo` | hpc-sdk-repo | `l=NVIDIA HPC SDK` → 600 |
| `cuda-compute-repo-lowpri` | cuda-compute-repo-lowpri | `cuda-drivers*` @ `l=NVIDIA CUDA` → **-1**; `nsight-compute`, `nsight-systems` @ ubuntu.com → -1 |
| `cuda-compute-repo-lowpri2` | cuda-compute-repo-lowpri | CUDA reposundan `libnvidia-*580`, `nvidia-*580`, `nvidia-*580*-open`, `xserver-xorg-video-nvidia-580`, `nvidia-fabricmanager`, `nvidia-imex`, `nvidia-persistenced`, `libnvidia-nscq` → **-1** |
| `ubuntu-pro-esm-apps/infra` | ubuntu-pro-client | ESM → 510 |

**Kritik bulgu (K-1):** NVIDIA'nın kendi pin'i, CUDA reposundaki sürücü paketlerini
**yalnızca 580 dalı için** engelliyor. Sistem 595 dalında. CUDA reposundaki şu paketler
priority **500** ile engellenmemiş durumda ve **620** dalındalar:
`nvidia-open`, `nvidia-driver-open`, `nvidia-dkms-open`, `nvidia-kernel-source-open`,
`libnvidia-compute` (sürümsüz isimler), ayrıca `nvidia-driver-pinning-*` paketleri.
`nvidia-driver-open` → `nvidia-dkms-open` bağımlılığı taşıyor, yani bu yoldan gelen sürücü
**DKMS** tabanlı. Bugünkü `dist-upgrade` simülasyonu bunları çekmiyor (hiçbir kurulu paket
bunlara bağımlı değil), ancak `apt install nvidia-open` veya bu isimlere bağımlı bir meta
paket kurulumu, Ubuntu'nun imzalı/önceden derlenmiş modül yığını ile çakışan bir DKMS
sürücüsü getirebilir.

**Kritik bulgu (K-2):** NVIDIA'nın resmi `nvidia-driver-pinning-595` paketi incelendi
(indirildi, kurulmadı). İçeriği: `src:nvidia-graphics-drivers`, `src:nvidia-kmod-open`,
`src:nvidia-modprobe`, `src:nvidia-persistenced`, `src:nvidia-settings`, `src:nvidia-xconfig`,
`src:cuda-drivers`, `src:nvidia-open` ve fabric paketleri için `Pin: version 595*`,
`Pin-Priority: 1000`. Priority 1000 **sürüm düşürmeye izin verir**: kurulu 615 sürümündeki
`nvidia-modprobe`/`nvidia-settings` 595'e düşürülür. Bu paket körü körüne önerilmemeli.

---

## 3. Sürücü dalı geçmişi ve "vendor izi" (vendor track)

### 3.1 apt geçmişi (özet, kullanıcı adı çıkarıldı)

| Tarih | Komut | Sonuç |
|---|---|---|
| (kurulum) | Vendor provisioning: `apt-get install ... nvidia-driver-580-open ... linux-modules-nvidia-580-open-nvidia-hwe-24.04 ... --allow-downgrades` | Fabrika imajı **580** dalında |
| 2026-02-20 | Kullanıcı: `apt-get -y install libnvidia-cfg1-590` ve `apt-get -y install nvidia-driver-590-open` | Elle **590** dalına geçiş |
| 2026-05-16 | Kullanıcı: `apt upgrade -y` | Canonical'ın 590→595 geçiş (transitional) paketleri üzerinden **595** dalına geçiş |
| 2026-11-06 | Dashboard (Requested-By yok, root servis): 6 ardışık batch | Bkz. 3.3 |

### 3.2 590 paketleri geçiş paketi (transitional)

- `nvidia-driver-590-open` → `Depends: nvidia-driver-595-open`
- `linux-modules-nvidia-590-open-nvidia-hwe-24.04` → `Depends: linux-modules-nvidia-595-open-nvidia-hwe-24.04`,
  açıklaması "dummy transitional package".
- Kaldırma simülasyonu (`apt-get -s purge` 590 paketleri) başka hiçbir paketi etkilemiyor.
- Dashboard'un apt komutu `linux-modules-nvidia-590-open-nvidia-hwe-24.04`'ü **adıyla** güncelliyor.

**Sonuç:** 590 paketleri ayrı/çakışan bir yığın **değil**; Canonical'ın dal geçiş kanalıdır.
Silinmeleri gereksiz ve Dashboard'un beklediği paket setini bozabilir.

### 3.3 Dashboard'un güncelleme tekniği (apt geçmişinden)

2026-11-06'da `Requested-By` alanı olmayan (root servis = `dgx-dashboard-admin.service`)
6 ardışık apt çağrısı:

```
/usr/bin/apt-get -y -o DPkg::Lock::Timeout=60 -o Acquire::Retries=0 \
  -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold \
  --no-remove --only-upgrade install pkg1=ver1 pkg2=ver2 ...
```

Batch sırası: (1) `apt`, `apt-utils`, `apt-transport-https`, `libapt-pkg6.0t64` → (2) genel
Ubuntu paketleri (21) → (3) `tailscale` tek başına → (4) `infisical` tek başına →
(5) masaüstü/üçüncü parti (`cursor`, `gnome-shell`, `google-chrome-stable`, …) →
(6) **en son** çekirdek + modül meta paketleri + CUDA config (14).

**Sonuç (K-3):** NVIDIA'nın Dashboard'u zaten "kör full-upgrade" yapmıyor: **açık sürümlü
liste**, `--only-upgrade`, `--no-remove`, conffile için `confdef/confold`, paket yönetimi
önce / çekirdek en son olacak şekilde **batch**. uptriage'ın uygulama tekniği bununla
**uyumlu** olmalı (aynı teknik + önüne sınıflandırma, gate ve rapor katmanı).

### 3.4 NVIDIA OTA reçeteleri ve `nvidia-spark-ota-check`

- Paket: `nvidia-spark-ota-check` 1.0.23-1, `/usr/bin/nvidia-spark-ota-check` →
  `/opt/nvidia/spark-ota-check/check_ota_status.py`. Lisans: **BSD-3-Clause** (SPDX başlığı).
- Alt komutlar: `is-ota-available`, `torn-score`, `installed-name`, `installed-versions`,
  `ota-versions`, `summary`. **Hepsi root ister** (`_require_root()`).
- **UYARI:** `is-ota-available`, Dashboard otomatik yönetmiyorsa önce `apt-get -qq update`
  çalıştırır ve kendini `apt-get install --only-upgrade -y` ile günceller (**yan etkili**).
  uptriage bu alt komutu **asla** çağırmamalı.
- Reçeteler: `/opt/nvidia/spark-ota-check/metadata/spark-ota-*.json` (13 adet, **root
  gerektirmeden okunabilir**). Şema: `metadata{name, external_name, priority, releaseNotesUrl,
  releaseDate, required_match?}`, `package[{name, version}]`, `firmware[{name, version, guid}]`,
  `connectx[{name, version}]`, `software[{name: kernel|driver, version}]`.
- "Torn" kavramı: kurulu sistemin bir OTA reçetesine ne kadar uyduğu; eşik
  `TORN_THRESHOLD_PCT = 70`. Dashboard'daki "Some components failed to install during the last
  update" uyarısı bununla ilişkili.
- En yeni reçete `spark-ota-2610.json` ("October 2026", releaseDate 2026-10-15):
  - software: kernel `7.0.0-1019-nvidia`, driver **`580.178.04`**
  - firmware: SOCFW 2.158.15, EC 3.13.7, USBPD 0.5.25, TPM 7.516.1; ConnectX-7 28.50.1002
  - 149 paket; `required_match`: SOCFW, EC, dgx-dashboard, nvidia-dgx-telemetry
  - Referans sistemde 149 paketten **34'ü** reçete sürümünden farklı.

**Kritik bulgu (K-4): Referans sistem vendor izinin dışında ("off-track").** Vendor'un en
son test ettiği set **580** dalını beklerken sistem **595** dalında ve daha yeni bir
çekirdekte. Bu durum kullanıcının elle 590 kurmasıyla başladı; sonrasında Ubuntu arşivinin
geçiş paketleri sistemi otomatik olarak ileri taşıdı. Kullanıcının "NVIDIA güncellemeleri
çakışma yapıyor" deneyiminin en olası kök nedeni, sürücü dalının **iki farklı otorite**
(NVIDIA OTA reçetesi ↔ Ubuntu arşivi/CUDA reposu) arasında kayması. uptriage'ın en değerli
özelliklerinden biri bu durumu **görünür kılmak** olmalı: "vendor izinde / önde / geride /
yarım (torn)".

### 3.6 Vendor OTA ölçümü: referans cihaz "torn" (2026-11-27)

Referans ASUS Ascent GX10 için `summary` ve `torn-score` gözlemlerinin
kişisel bilgilerden arındırılmış özeti:

- `detected_ota = OTA2607` (2026-07-15), **torn = 16.3** (Tektorn-score tam sayı: 16).
- En yüksek `match` aslında **OTA2610 (%83.2)**; ancak `detection_rank` OTA2607'yi öne
  koyuyor (71.34) — sıralama salt eşleşme yüzdesi değil, `required_match` ağırlıklı.
- Başarısız kontroller **tüm reçetelerde neredeyse aynı**:
  - ~22 paket = **580 sürücü yığını** (`nvidia-driver-580-open`, `libnvidia-*-580`,
    `nvidia-firmware-580-*`, `nvidia-kernel-*-580`, `xserver-xorg-video-nvidia-580`).
    Sistem 595'te olduğu için hiçbir reçetede bu kontroller geçemiyor.
  - `nvidia-system-station*` seti (DGX OS masaüstü/sistem meta paketleri).
  - Firmware kontrolleri: `SOCFW`, `EC`, `EC Unfused`, `USBPD` — **hiçbir reçetede
    geçmiyor** ve `required_satisfied` her yerde `false`. ASUS GX10'un firmware sürümleri
    NVIDIA'nın FE merkezli reçeteleriyle uyuşmuyor (ya da ASUS'ta okunamıyor).
- `summary` ve `torn-score` alt komutları gözlemlendiği kadarıyla **yan etkisiz** çalıştı
  (`is-ota-available`'ın aksine).

**Sonuç (K-5):**
1. Vendor izi kavramı teorik değil: NVIDIA'nın kendi aracı bu sistemi **%16.3 torn** olarak
   ölçüyor. uptriage aynı hesabı reçete JSON'larından (root'suz okunabilir) yapabilir —
   kullanıcıya "vendor'un ölçtüğü torn skoru"nu göstermek güven inşa eder.
2. **FE dışı OEM'lerde firmware kontrolleri güvenilmez.** uptriage vendor-iz skorunu
   hesaplarken firmware boyutunu paket boyutundan **ayrı** raporlamalı ve non-FE cihazlarda
   "unknown/OEM-specific" olarak işaretlemeli; aksi halde her ASUS/MSI cihazı haksız yere
   "torn" görünür.
3. `nvidia-system-station*` uyumsuzluğu ayrıca incelenmeye değer (sürüm mü farklı, yapılandırma
   mı?) — açık soru olarak kalsın, aracın sınıflandırmasını etkilemiyor.

### 3.5 Dal değişiminin davranışsal etkisi (topluluk kanıtı)

`graham33/nixos-dgx-spark` sürüm notları: R615 sürücüsü GB10 dahil coherent sistemlerde
varsayılan bellek yönetimini NUMA'dan **CDMM**'ye çeviriyor
(`grep Coherent /proc/driver/nvidia/params`). Bildirilen etki: vLLM'in safetensors yüklerken
"asılı kalması". **Sonuç:** sürücü dal atlaması yalnızca paket çakışması riski değil,
çalışma zamanı davranış değişikliğidir → dal değişimi her zaman açık onay gerektirmeli ve
raporda bellek modu gösterilmeli.

---

## 4. Çekirdek ve modül durumu

| Kurulu çekirdek (`/boot/vmlinuz-*`) | `/lib/modules/<k>/kernel/nvidia*` |
|---|---|
| 6.11.0-1014-nvidia | **YOK** |
| 6.14.0-1015-nvidia | **YOK** |
| 6.17.0-1008-nvidia | `nvidia-590-open` (eski dal) |
| 6.17.0-1031-nvidia | **YOK** |
| 7.0.0-1019-nvidia | `nvidia-595-open` |
| 7.0.0-1024-nvidia | `nvidia-595-open` |
| 7.0.0-1025-nvidia (çalışan) | `nvidia-595-open` |

Ek: `/lib/modules` altında imajı silinmiş çekirdeklere ait artık dizinler var
(6.17.0-1014/1018/1021).

**Kritik bulgu (K-5):** 7 kurulu çekirdekten 3'ünde GPU modülü yok, 1'inde farklı dalın
modülü var. GRUB menüsünden (veya bir sorun sonrası) bunlardan biriyle açılış = **GPU yok**.
"Bilinen sağlam yedek çekirdek" kavramı = **eşleşen dalın NVIDIA modülü olan** bir önceki
çekirdek (burada `7.0.0-1024-nvidia`). `apt autoremove` listesi `7.0.0-1019` gibi sağlam
yedekleri de içeriyor.

GRUB: `/etc/default/grub` `GRUB_DEFAULT=0`; `grub.d/` altında hem `menu.cfg` (TIMEOUT=5,
menu) hem `no-grubmenu.cfg` (TIMEOUT=0, hidden) var (vendor `nv-no-grubmenu` paketi) —
yedek çekirdeğe dönüş için menü erişimi belgelenmeli (NVIDIA doc: "System Repair →
Previously Installed Kernel").

---

## 5. Otomatik güncelleme ve yardımcı servisler

- `/etc/apt/apt.conf.d/10periodic` ve `99update-notifier-nvidia`: `Update-Package-Lists "0"`,
  `Unattended-Upgrade "0"` → **apt listeleri otomatik yenilenmiyor**, otomatik güncelleme yok.
- `unattended-upgrades` kurulu değil. `apt-daily(.upgrade).timer` etkin ama Periodic=0
  olduğu için fiilen iş yapmıyor.
- `fwupd-refresh.timer` etkin. `update-notifier-download.timer`, `update-notifier-motd.timer` etkin.
- `21apt-nvidia-esm-hook-epilogue`: apt CLI JSON hook'u (`AptCli::Hooks::Upgrade`) kullanılıyor
  → apt'nin hook mekanizması vendor tarafından da kullanılıyor.
- **needrestart** kurulu; `/etc/needrestart/conf.d/50-dgx-dashboard.conf` ve `dgx-oobe.conf`
  Dashboard/OOBE servislerini otomatik yeniden başlatmadan muaf tutuyor.
  Ubuntu 24.04'te needrestart etkileşimsiz modda servisleri otomatik yeniden başlatabilir
  (bu sistemde test edilmedi) → otomasyonda `NEEDRESTART_MODE=l` (liste modu) kullanılmalı.
- MOTD (`/etc/update-motd.d/`): `60-nvidia-health`, `85-fwupd`, `90-updates-available`,
  `98-reboot-required` vb. mevcut → uptriage kendi özetini `88-uptriage` olarak eklemeli,
  MOTD betiği **apt çağırmadan** önceden yazılmış state dosyasını okumalı.
- DGX servisleri: `dgx-dashboard.service`, `dgx-dashboard-admin.service` (root),
  `nvidia-cdi-refresh.path` (container CDI yenileme), `nvidia-persistenced`, telemetri vb.

---

## 6. Firmware

- fwupd 2.0.20; cihaz örneği: Phison NVMe (`Updatable`, `Needs shutdown after installation`,
  `System requires external power source`).
- OTA reçetesindeki firmware'ler: SOCFW, EC, EC Unfused, USBPD, TPM (GUID'li) + ConnectX-7
  (`nvidia-spark-mlnx-firmware-manager` ile, fwupd dışı).
- NVIDIA güncelleme rehberi: "**Founders Edition Only** — diğer üreticilerin prosedürü
  farklı olabilir". Referans cihaz ASUS → firmware için OEM yönergesi önceliklidir.

---

## 7. Snap / Flatpak

- Snap: firefox, brave, gedit, firmware-updater, çekirdek snap'ler (core22/24/26, bare) vb.
  Snap kendi kendine (refresh.timer) güncelleniyor; kullanıcı kontrolü yok.
- Flatpak kurulu; liste boş/az.
- Programatik erişim: snapd REST API (`/run/snapd.socket`, JSON — `GET /v2/find?select=refresh`
  ve `/v2/snaps`), `flatpak remote-ls --updates --columns=...`, `fwupdmgr get-updates --json`.

---

## 8. 2026-11-17 itibarıyla bekleyen güncellemeler (örnek anlık görüntü)

`apt list --upgradable` (kullanıcının çalıştırdığı) ~77 paket. Beklenen sınıflandırma
(M1 kabul testi için referans; fixture yakalandığı günkü duruma göre güncellenir):

| Katman | Paketler |
|---|---|
| **T0 platform** | **yok** (çekirdek/sürücü güncellemesi bekleyen yok) |
| **T1 vendor** | `nvidia-container-toolkit`, `nvidia-container-toolkit-base`, `libnvidia-container1`, `libnvidia-container-tools` (1.20.1→1.20.2, CUDA + libnvidia-container repo); `nvidia-modprobe`, `nvidia-settings`, `libxnvctrl0` (615→620, CUDA repo); `nvidia-redfish-config` (26.01→26.10, BaseOS Updates) |
| **T2 security** | libc6 ailesi (`libc6`, `libc-bin`, `libc6-dev`, `libc-dev-bin`, `libc-devtools`, `libc6-dbg`, `locales`), perl ailesi (`perl`, `perl-base`, `perl-modules-5.38`, `libperl5.38t64`), gstreamer ailesi, `libsoup-3.0-*`/`gir1.2-soup-3.0`, freerdp/winpr, hplip ailesi + yazıcı sürücüleri, `libgphoto2-*`, `libnfs14`, `openjdk-8-jre(-headless)`, `ca-certificates-java`, `apache2-bin`, `python3-pil`, `python3-pyasn1`, `sosreport`, `linux-firmware-amd-graphics` |
| **T3 updates** | mesa ailesi (`libegl-mesa0`, `libgl1-mesa-dri`, `libglx-mesa0`, `libgbm1`, `mesa-*`, `libegl1-mesa-dev`), webkitgtk / javascriptcoregtk ailesi, `libnma*`/`gir1.2-nma4-1.0`, `sqlite3`/`libsqlite3-0`, `snapd`, `distro-info`/`python3-distro-info` |
| **T4 third-party** | `google-chrome-stable`, `windsurf`, `devin-desktop`, `infisical` |

Dikkat edilmesi gereken sınıflandırma tuzakları (bu anlık görüntüden):
- CUDA reposu paketlerinde suite `unknown` → katman **label/origin**'den belirlenmeli.
- Aynı sürüm hem `-security` hem `-updates`'te → **security** kazanır.
- `linux-firmware-amd-graphics` adı `linux-` ile başlıyor ama T0 değil (AMD GPU firmware'i,
  GB10 ile ilgisiz). İsim regex'i ile değil kaynak paket/desen listesiyle sınıflandır.
- `nvidia-modprobe`/`nvidia-settings` adı `nvidia-` ile başlıyor ama sürücüye gevşek bağlı
  kullanıcı alanı araçları → T1 (T0 değil). Sistemde zaten sürücüden (595) ileri bir sürüm
  (615) sorunsuz çalışıyor.

Etki açısından: libc6/perl → servis yeniden başlatmaları; snapd → snap daemon yeniden
başlatma; mesa/webkit/gnome bileşenleri → masaüstü oturumu/uygulama yeniden başlatma;
container toolkit → container/CDI etkisi; windsurf/devin-desktop/chrome → uygulama yeniden
başlatma.

---

## 9. Topluluk ve resmi kaynak kanıtları

| Kaynak | Ne söylüyor | Plan üzerindeki etkisi |
|---|---|---|
| NVIDIA DGX Spark User Guide — OS and Component Update Guide | Dashboard "primary and recommended"; manuel yol: `apt update && apt dist-upgrade && fwupdmgr refresh && fwupdmgr upgrade && reboot`; **sadece Founders Edition için geçerli** | Dashboard ile çakışma değil uyum; OEM farkındalığı |
| NVIDIA DGX Spark — DGX Dashboard dokümanı | Güncelleme sudo ister; admin politikası ile kapatılabilir ("Updates Disabled") | Dashboard durumunu tespit et, kapatmayı önerme |
| NVIDIA Developer Forums: "Apt upgrade has broken nvidia driver" (DGX Spark/GB10, 2026-05-30) | MSI EdgeXpert, 3 cihaz: çekirdek 6.17.0-1021'e güncellendi ama eşleşen `linux-modules-nvidia-*` gelmedi (580 ↔ 595 `nvidia-kernel-common` çakışması), `nvidia-smi` çalışmadı; DKMS'in arm64'te başarısız olduğu belirtiliyor; forumda "blanket apt upgrade yerine Dashboard kullanın" tavsiyesi ve "Dashboard bende hiç çalışmadı" yorumu | **Reboot öncesi modül kapısı (G-KMOD)**, DKMS kapısı, dal çakışması kapısı; Dashboard'un herkes için çalışmadığı gerçeği |
| `graham33/nixos-dgx-spark` sürüm notları | R595→R615: CDMM bellek modu varsayılan oluyor, vLLM etkisi | Dal değişimi = davranış değişimi |
| `ArgentAIOS/dgx-spark-cluster` dokümanı | Çok düğümlü kurulumlarda OFED/mlx5 güncellemesi "High" risk (NCCL takılır) | `cluster` profil bayrağı: RDMA/fabric paketlerini yükselt |
| K-Lab (nemotos.net) rehberi | Sürücüyü Ubuntu reposundan al, NVIDIA reposundan değil; CUDA meta paketleri sürücüyü sürükleyebilir; hold tek başına yetmez | Tek sürücü kaynağı kuralı |
| Kika's Blog, çeşitli gist'ler | CUDA reposunu `Pin-Priority: -1` ile susturma | Pin yaklaşımı yaygın ve kabul görmüş |
| `straylight-software/dgx-forge` dokümanı | Spark firmware: UEFI capsule + fwupd + ConnectX için ayrı yönetici | Firmware ayrı akış |

---

## 10. Benzer projeler (rekabet analizi)

| Proje | Yaptığı | uptriage farkı |
|---|---|---|
| **unattended-upgrades** (Debian/Ubuntu) | Origin desenlerine göre otomatik apt güncellemesi | Sadece uygula/uygulama; rapor, GPU farkındalığı, gate, snap/fwupd yok. Origin desen sözdizimi **örnek alınacak** |
| **ATPspy** (Rust TUI) | `apt list --upgradable`'ı isim tabanlı risk renkleriyle gösterir, seçileni kurar | İsim regex'i (kaynak değil), GPU/vendor/gate yok |
| **os-update-checker** (OpenClaw skill) | Çoklu paket yöneticisi, changelog, salt okunur JSON risk raporu | Genel kurallar; kurulum yok. Güvenlik tasarımı (`shell=False`, allowlist regex) **örnek alınacak** |
| **wachturm** | Changelog'u LLM'e (OpenAI) puanlatıp düşük riskliyi uygular | Dış API bağımlılığı; sistem/GPU bağlamı yok |
| **aptwarden** | Debian için ajansız CVE tarama + Proxmox snapshot'lı aşamalı yama | Sunucu/Proxmox odaklı. "Kaynak paket bazlı eşleştirme" ve "staged safety net" fikirleri **örnek alınacak** |
| **topgrade** | Tüm paket yöneticilerini sırayla günceller | Debian'da `apt dist-upgrade` çalıştırır — kaçınılan davranış |
| **nvidia-egpu-boot-guard** | Açılışta eksik NVIDIA modülünü onarmaya çalışan guard + HWE meta | Reaktif (sorun sonrası); uptriage önleyici (reboot öncesi) |
| **nvidia-kernel-rebuild**, **update_nvidia** | DKMS yeniden derleme / hold-unhold döngüsü | DKMS ve hold yaklaşımı GB10 için uygun değil |
| **NVIDIA DGX Dashboard** | Vendor'un test ettiği güncelleme yolu (UI) | Kapalı kaynak, web UI, headless için tünel ister, sınıflandırma/rapor/CLI/otomasyon yok, OEM'lerde davranışı belirsiz |

**Sonuç:** GB10 ekosistemine özel, GPU yığınını tanıyan, vendor güncelleyicisiyle uyumlu,
headless dostu bir triyaj aracı **mevcut değil**. Boşluk gerçek ve kanıtlı.

---

## 11. Önceki tasarım turlarındaki düzeltmeler (builder bunları TEKRARLAMAMALI)

| # | Eski/yanlış öneri | Doğrusu | Kanıt |
|---|---|---|---|
| D-1 | "`nvidia-modprobe` 615→620 sürücü 595 ile tehlikeli uyumsuzluk" | Gevşek bağlı araç; 615 zaten 595 ile çalışıyor | Bölüm 8 |
| D-2 | "`apt-get -s upgrade`'de `Remv` varsa dur" | `upgrade` hiç kaldırmaz; kaldırma riski için **dist-upgrade simülasyonu** + uygulamada `--no-remove` | apt semantiği |
| D-3 | "Riskli paketleri `apt-mark hold` ile dondur" | Hold, `noble-security`'den gelen sürücü yamalarını da engeller → kullanılmaz | Bölüm 1 (sürücü kaynağı security cebi) |
| D-4 | "Paket adı regex'i ile sınıflandır" | **Kaynak (origin/label/suite) + kaynak paket adı** ile sınıflandır | Bölüm 8 tuzakları |
| D-5 | "Snapshot ile geri al" | ext4, snapshot yok; eski sürümler arşivden düşer → yerel .deb arşivi / dpkg-repack / snapshot.ubuntu.com, çekirdekte yedek çekirdek | Bölüm 1, 4 |
| D-6 | "CUDA reposu pin'i sadece `cuda-drivers*`'ı engelliyor" | `lowpri2` dosyası 580 dalını da engelliyor; 595/620 ve sürümsüz isimler açık | Bölüm 2.2 |
| D-7 | "590 yığını kurulu, çakışma riski" | 590 paketleri geçiş paketi; silinmemeli | Bölüm 3.2 |
| D-8 | "Ubuntu sürücüsüne `595.*` dal pin'i koy" | Dal pin'i vendor/Canonical geçişlerini engelleyip sistemi yarım bırakabilir → pin yerine **simülasyon kapısı** (dal değişimi = açık onay) | Bölüm 3 |
| D-9 | "`nvidia-driver-pinning-595` paketini kur" | Priority 1000, kurulu daha yeni araçları düşürür → önerilmez | Bölüm 2.2 K-2 |
| D-10 | "Dashboard T0'ı her zaman halletsin" | Vendor izindeki sistemler için evet; **off-track** sistemlerde Dashboard davranışı belirsiz (muhtemelen `--only-upgrade/--no-remove` sayesinde zararsız ama "torn" kalır) → doğrulanacak (08, AQ-3) | Bölüm 3.3–3.4 |
