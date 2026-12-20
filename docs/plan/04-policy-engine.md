# 04 — Politika Motoru

> Bu doküman uptriage'ın "beyni"dir. Builder, sınıflandırma/gate/batch mantığını burada
> yazıldığı gibi uygular. Her kuralın bir `rule_id`'si vardır; kod ve testler bu ID'lere
> referans verir. Kanıtlar için 01'deki K-x ve D-x referanslarına bakın.

## 1. Kavramlar

- **Katman (Tier):** "Bu güncelleme ne kadar riskli ve kim yönetmeli?" — **tek** değer.
- **Etki (Impact):** "Uygulanırsa ne olur?" — **küme** (birden çok olabilir), katmandan bağımsız.
- **Bayrak (Flag):** Ek bağlam (örn. `security`, `from_cuda_repo`, `driver_branch_change`).
- **Gate:** Plan/uygulama düzeyinde "bu yapılırsa bir şey kırılır" kontrolü. Bloklayıcı
  (CRITICAL) veya bilgilendirici (INFO/WARNING).
- **Batch:** Birlikte tek bir `apt-get` çağrısıyla uygulanan paket grubu.

## 2. Katmanlar

| Katman | Ad | Tanım | Varsayılan politika |
|---|---|---|---|
| **T0** | Platform | Çekirdek, çekirdek modülleri (GPU dahil), GPU sürücüsü ve kullanıcı alanı kütüphaneleri, GPU firmware paketleri, bootloader. (`cluster=true` ise fabric/RDMA) | Asla otomatik. Dashboard varsa ona bırakılır. Manuel: açık bayrak + interaktif onay + tüm gate'ler. |
| **T1** | Vendor | NVIDIA BaseOS/Spark/CUDA/HPC/container/AI Workbench repolarından veya vendor'ın kurduğu PPA'lardan gelen ve T0 olmayan paketler (container toolkit, CUDA toolkit, dgx-*, nvidia-spark-*, nvidia-modprobe/settings…) | Varsayılan olarak plana alınmaz (`--include-vendor`). Dashboard varsa ona bırakılır. |
| **T2** | Security | Ubuntu/ESM `*-security` cebinde yayınlanan, T0/T1 olmayan paketler | Uygulanabilir; timer ile otomatik uygulanabilen **tek** katman (opt-in). |
| **T3** | Updates | Ubuntu `<codename>-updates` (ve `-backports`, bayraklı) | Uygulanabilir (manuel). |
| **T4** | Third-party | Diğer tüm repolar (docker, chrome, tailscale, IDE'ler...), snap ve flatpak | Uygulanabilir (manuel), origin başına ayrı batch. |
| **T5** | PPA / proposed | Vendor'a ait olmayan PPA'lar, `<codename>-proposed` | Varsayılan olarak plana alınmaz (`--tiers ppa`). |
| **FW** | Firmware | fwupd cihaz güncellemeleri | Sadece raporlanır (v0.5'te interaktif uygulama). |

**Öncelik sırası (precedence):** `T0 > FW > T1 > T2 > T3 > T5 > T4`.
- T0 eşleşmesi **paket kimliğine** bakar, origin'e değil: güvenlik cebinden gelen bir çekirdek
  yine T0'dır ama `security` bayrağı alır ve raporda "T0 (security)" + aciliyet gösterilir.
- Bir aday sürüm birden fazla origin'den sunuluyorsa (örn. `libc6` hem `-security` hem
  `-updates`; container toolkit hem CUDA hem `nvidia.github.io`), **her origin ayrı
  değerlendirilir** ve öncelik sırasına göre **en yüksek** katman seçilir. Seçilmeyen origin'ler
  de `reasons` içinde listelenir.

## 3. Profil dosyası formatı (veri odaklı)

Profil = cihaz sınıfına özgü tüm bilgi. Kodda cihaz/paket adı sabitlenmez (testler hariç).
Konum: `src/uptriage/profiles/<id>.toml` (paketle gelir), yerel ekleme: `/etc/uptriage/profiles.d/`.

### 3.1 `gb10-dgxos.toml` (birincil profil — taslak içerik)

```toml
[profile]
id = "gb10-dgxos"
name = "NVIDIA GB10 systems running NVIDIA DGX OS"
device_class = "gb10"
min_score = 4

# Tespit: sinyal puanları toplanır; required=true olan sinyal sağlanmazsa profil elenir.
[detect]
signals = [
  { kind = "arch",        equals = "arm64",                          score = 1, required = true },
  { kind = "gpu_name",    equals = "NVIDIA GB10",                    score = 3 },
  { kind = "dgx_release", key = "DGX_NAME", equals = "DGX Spark",    score = 2, required = true },
  { kind = "dmi",         field = "product_family", contains = "DGX Spark", score = 1 },
]

[driver]
primary_source = "ubuntu-restricted"      # sürücünün beklenen tek kaynağı
module_dir_pattern = "nvidia-{branch}-open"   # /lib/modules/<k>/kernel/<bu>
module_meta_pattern = "linux-modules-nvidia-{branch}-open-nvidia-hwe-{os_version}"
module_pkg_pattern = "linux-modules-nvidia-{branch}-open-{kver}"
# Dal kontrolünden muaf tutulan, sürücüye gevşek bağlı araçlar (01 D-1):
branch_check_exclude = ["nvidia-modprobe", "nvidia-settings", "libxnvctrl0", "nvidia-xconfig"]
cuda_repo_label = "NVIDIA CUDA"
branch_name_regexes = [
  '^(?:lib)?nvidia-[a-z0-9-]*?-(\d{3})(?:-server)?(?:-open)?(?:[:-]|$)',
  '^linux-modules-nvidia-(\d{3})(?:-server)?(?:-open)?-',
  '^xserver-xorg-video-nvidia-(\d{3})(?:-server)?$',
]

[vendor_ota]
metadata_dir = "/opt/nvidia/spark-ota-check/metadata"
recipe_glob = "spark-ota-*.json"
torn_threshold_pct = 70

[dashboard]
admin_unit = "dgx-dashboard-admin.service"
admin_exe = "/opt/nvidia/dgx-dashboard/dashboard-admin"

[tiers.T0]
binary_globs = [
  "linux-image-*", "linux-modules-*", "linux-headers-*-nvidia*", "linux-nvidia*",
  "linux-tools-*-nvidia*", "linux-*-nvidia-hwe-*",
  "nvidia-driver-*", "nvidia-kernel-*", "nvidia-dkms-*", "nvidia-utils-*",
  "nvidia-compute-utils-*", "nvidia-firmware-*", "libnvidia-*", "xserver-xorg-video-nvidia-*",
  "nvidia-open", "nvidia-open-*", "cuda-drivers*", "nvidia-driver-pinning-*",
  "grub-efi-arm64*", "grub-common", "grub2-common", "shim-signed", "initramfs-tools*",
]
binary_exclude = [
  "libnvidia-container*",        # T1: container toolkit kütüphaneleri
  "linux-firmware*",             # T1/T2/T3 (origin'e göre), impact REBOOT
  "linux-libc-dev", "linux-tools-common", "linux-crashdump",
]
source_globs = [
  "linux-signed-nvidia-*", "linux-meta-nvidia-*", "linux-nvidia-*",
  "linux-restricted-modules-nvidia-*", "linux-restricted-signatures-nvidia-*",
  "nvidia-graphics-drivers-*", "nvidia-kmod-open", "nvidia-open", "grub2-signed", "shim-signed",
]

[tiers.T0_cluster]   # sadece policy.cluster = true iken T0'a eklenir; aksi halde impact FABRIC
binary_globs = [
  "rdma-core", "ibverbs-*", "libibverbs*", "librdmacm*", "libibumad*", "libibmad*",
  "mlnx-*", "nvidia-mlnx-*", "mstflint", "ucx-*", "libucx*", "perftest", "srptools",
  "rdmacm-utils", "infiniband-diags", "libnccl*",
]

[tiers.T1]
origin_labels = [
  "Base OS Repository", "Base OS Updates Repository", "NVIDIA Spark Updates Repository",
  "NVIDIA CUDA", "NVIDIA HPC SDK",
]
sites = [
  "repo.download.nvidia.com", "developer.download.nvidia.com", "nvidia.github.io",
  "workbench.download.nvidia.com",
]
# .sources dosyası bu paketlerden birine aitse (dpkg -S) o repo "vendor" sayılır (vendor PPA'lar):
vendor_source_owner_globs = ["nvidia-*", "nv-*", "dgx-*", "cuda-*", "hpc-sdk-repo", "ai-workbench-*"]
binary_globs = [
  "dgx-*", "nvidia-spark-*", "nvidia-dgx-*", "nvidia-container-*", "libnvidia-container*",
  "nvidia-modprobe", "nvidia-settings", "libxnvctrl0", "nvidia-persistenced",
  "nvidia-redfish-config", "nv-*", "cuda-*", "nsight-*",
]

[tiers.T2]
origins = ["Ubuntu", "UbuntuESM", "UbuntuESMApps"]
suite_suffixes = ["-security", "-apps-security", "-infra-security"]

[tiers.T3]
origins = ["Ubuntu", "UbuntuESM", "UbuntuESMApps"]
suites = ["{codename}", "{codename}-updates", "{codename}-backports",
          "{codename}-apps-updates", "{codename}-infra-updates"]
flag_suites = { "{codename}-backports" = "backports" }

[tiers.T5]
ppa_sites = ["ppa.launchpadcontent.net", "ppa.launchpad.net", "snapshot.ppa.launchpadcontent.net"]
proposed_suites = ["{codename}-proposed"]
```

> **Builder notu:** Yukarıdaki desen listeleri, referans sistemdeki gerçek paket ve kaynak
> paket adlarıyla doğrulanmıştır (01 §1, §8). Yeni bir desen eklendiğinde mutlaka bir
> fixture testi eklenir. `{codename}` ve `{os_version}` çalışma zamanında `/etc/os-release`'ten
> doldurulur — **`noble` asla sabitlenmez.**

### 3.2 `gb10-ubuntu.toml`
`gb10-dgxos` ile aynı, farkları: `dgx_release` sinyali yok, `gpu_name` sinyali `required = true`,
`[vendor_ota]` ve `[dashboard]` bölümleri yok (iz durumu `NOT_APPLICABLE`).

### 3.3 `generic.toml`
GPU'ya özgü hiçbir T0 deseni yok (sadece `linux-image-*`, `linux-modules-*`, bootloader);
T1 boş; T2/T3/T4/T5 aynı. Tespit: her zaman eşleşir (en düşük öncelik). Doctor'da GPU
kontrolleri atlanır.

### 3.4 Profil seçimi
1. `--profile` veya config `general.profile` ≠ `auto` → o profil (tespit sinyalleri yine
   hesaplanır ve uyumsuzsa WARNING).
2. Aksi halde tüm profiller puanlanır; `required` sinyalleri tutan ve `min_score`'u geçenler
   arasından en yüksek puanlı seçilir; eşitlikte daha spesifik (dosya sırası: gb10-dgxos,
   gb10-ubuntu, generic).
3. `uptriage profile` komutu her sinyalin sonucunu gösterir.

## 4. Sınıflandırma algoritması

Girdi: `PackageUpdate`, profil, config, sistem bağlamı. Çıktı: `Classification`.
Kurallar **sırayla** denenir; ilk eşleşen katmanı belirler (bayraklar birikir).

| Sıra | rule_id | Koşul | Sonuç |
|---|---|---|---|
| 0 | `USER.OVERRIDE` | `[[policy.override]]` eşleşmesi (package / source / origin_label / site) | Override'daki katman + kullanıcının `reason`'ı |
| 1 | `TIER.FW.DEVICE` | plane = FWUPD | FW |
| 2 | `TIER.T0.KERNEL_IMAGE` | binary `linux-image-*` veya source `linux-signed-nvidia-*`/`linux-meta-nvidia-*` | T0 |
| 2 | `TIER.T0.KERNEL_MODULES` | `linux-modules-*` (GPU olmayan) veya source `linux-nvidia-*` | T0 |
| 2 | `TIER.T0.GPU_KERNEL_MODULE` | `linux-modules-nvidia-*` veya source `linux-restricted-*-nvidia-*` | T0 |
| 2 | `TIER.T0.GPU_DRIVER` | source `nvidia-graphics-drivers-*` veya binary T0 GPU desenleri | T0 |
| 2 | `TIER.T0.GPU_DRIVER_FOREIGN` | GPU sürücü deseni **ve** origin label = `NVIDIA CUDA` (birincil kaynak değil) | T0 + bayrak `from_cuda_repo` |
| 2 | `TIER.T0.BOOTLOADER` | grub/shim/initramfs desenleri | T0 |
| 2 | `TIER.T0.CLUSTER_FABRIC` | `policy.cluster = true` ve `T0_cluster` deseni | T0 |
| 3 | `TIER.T1.VENDOR_PACKAGE` | T1 `binary_globs` | T1 |
| 3 | `TIER.T1.VENDOR_REPO` | herhangi bir origin'in label'ı `T1.origin_labels`'ta veya site'ı `T1.sites`'ta | T1 |
| 3 | `TIER.T1.VENDOR_PPA` | origin'in `.sources` dosyasının sahibi `vendor_source_owner_globs` ile eşleşiyor | T1 + bayrak `vendor_ppa` |
| 4 | `TIER.T2.SECURITY_POCKET` | herhangi bir origin: origin ∈ `T2.origins` ve suite `T2.suite_suffixes` ile bitiyor | T2 |
| 5 | `TIER.T5.PROPOSED` | suite ∈ `proposed_suites` | T5 + bayrak `proposed` |
| 5 | `TIER.T3.UBUNTU` | origin ∈ `T3.origins` ve suite ∈ `T3.suites` | T3 (backports ise bayrak) |
| 6 | `TIER.T5.PPA` | site ∈ `ppa_sites` (vendor PPA değil) | T5 |
| 7 | `TIER.T4.SNAP` / `TIER.T4.FLATPAK` | plane = SNAP / FLATPAK | T4 |
| 8 | `TIER.T4.THIRD_PARTY` | diğer her şey | T4 |

Not: Adım 2–3 paket kimliğine, 4–8 origin'e bakar. Origin bazlı adımlar her origin için
ayrı değerlendirilir; sonuçlardan öncelik sırasına göre en yükseği alınır.

**Bayraklar** (katmandan bağımsız, her paket için hesaplanır):

| Bayrak | Koşul |
|---|---|
| `security` | herhangi bir origin güvenlik cebi |
| `from_cuda_repo` | aday sürümün origin label'ı `NVIDIA CUDA` |
| `vendor_ppa` | bkz. yukarı |
| `transitional` | paket özeti/açıklaması "transitional" içeriyor veya tek bağımlılığı başka dalın aynı rol paketi |
| `driver_branch_change` | bkz. §5 |
| `dkms` | ad `*-dkms*` veya `dkms` |
| `phased` | apt phasing nedeniyle ertelenmiş |
| `held` | `apt-mark showhold` listesinde |
| `kept_back` | `apt-get -s dist-upgrade` kept back |
| `new_dependency` | NEW_INSTALL ve bir yükseltmenin bağımlılığı |
| `backports`, `proposed` | ilgili cep |
| `fabric` | `T0_cluster` deseni (cluster=false iken bilgi amaçlı) |

## 5. Sürücü dalı tespiti

1. **Mevcut dal (current_branch):**
   a. `/proc/driver/nvidia/version` → `NVRM version: ... <X.Y.Z>` → major X.
   b. Yoksa (modül yüklü değil): çalışan çekirdek için `/lib/modules/<running>/kernel/nvidia-<N>-open` dizin adından N.
   c. Yoksa: kurulu `nvidia-kernel-common-<N>` paketlerinden en yüksek N (birden fazla ise WARNING).
   d. Hiçbiri yoksa: `None` (GPU sürücüsü yok → GPU gate'leri atlanır, doctor CRITICAL bulgu).
2. **Paket dalı (package_branch):**
   - Ad içinden (regex listesi profilde `driver.branch_name_regexes` olarak tutulur):
     `^(?:lib)?nvidia-[a-z0-9-]*?-(\d{3})(?:-server)?(?:-open)?(?:[:-]|$)`,
     `^linux-modules-nvidia-(\d{3})(?:-server)?(?:-open)?-`,
     `^xserver-xorg-video-nvidia-(\d{3})(?:-server)?$`.
     Zorunlu test tablosu: `libnvidia-compute-595` → 595; `nvidia-driver-595-open` → 595;
     `nvidia-kernel-common-595` → 595; `nvidia-firmware-595-595.99.02` → 595;
     `linux-modules-nvidia-595-open-7.0.0-1025-nvidia` → 595;
     `linux-modules-nvidia-595-open-nvidia-hwe-24.04` → 595; `xserver-xorg-video-nvidia-580` → 580;
     `nvidia-container-toolkit` → yok; `libnvidia-container1` → yok; `nvidia-modprobe` → yok (ad
     içinde dal yok, ayrıca `branch_check_exclude`'da).
   - Ad sürümsüzse (`nvidia-open`, `libnvidia-compute`, `nvidia-driver-open`): aday sürümün
     major'ı (`620.70.06-1ubuntu1` → 620).
   - `branch_check_exclude` listesindekiler dal kontrolüne girmez.
3. **driver_branch_change** = paket T0 GPU sürücü/modül paketi **ve** package_branch ≠
   current_branch **ve** `transitional` değil **ve** aksiyon NEW_INSTALL veya UPGRADE.
4. Rapor ek bilgisi: hedef dal en yeni OTA reçetesinin dalıyla aynı mı (`matches_vendor`),
   mevcut GPU bellek modu, "R615+ sürümlerde bellek modu CDMM'ye geçebilir" uyarısı (01 §3.5).

## 6. Etki (Impact) kuralları

| Impact | rule_id | Koşul (profilde `[[impacts]]` olarak tanımlanır) |
|---|---|---|
| `REBOOT` | `IMPACT.REBOOT.KERNEL` | `linux-image-*`, `linux-modules-*` |
| `REBOOT` | `IMPACT.REBOOT.FIRMWARE_PKG` | `linux-firmware*`, `nvidia-firmware-*` |
| `REBOOT` | `IMPACT.REBOOT.CORE` | `dbus`, `dbus-daemon`, `dbus-broker` (Ubuntu reboot-required ekler) |
| `GPU_USERSPACE_MISMATCH` | `IMPACT.GPU.USERSPACE` | `libnvidia-*` (container hariç), `nvidia-utils-*`, `nvidia-compute-utils-*`, `nvidia-kernel-common-*`. Açıklama: "Yüklü çekirdek modülü ile kullanıcı alanı sürümü reboot'a kadar uyuşmaz; NVML 'Driver/library version mismatch' verir." |
| `CONTAINER_RESTART` | `IMPACT.CONTAINER` | `docker-ce*`, `containerd*`, `runc`, `nvidia-container-*`, `libnvidia-container*` |
| `SESSION_RESTART` | `IMPACT.SESSION` | (sadece `headless=false`) `gnome-shell*`, `mutter*`, `libmutter*`, `gdm3`, `xserver-xorg-core`, `xwayland`, `pipewire*`, `wireplumber`, mesa ailesi |
| `APP_RESTART` | `IMPACT.APP` | `google-chrome-*`, `firefox`, `brave-*`, `windsurf`, `cursor`, `code`, `devin-desktop`, `libwebkit2gtk-*`, `libwebkitgtk-*`, `libjavascriptcoregtk-*` |
| `PKG_MGMT_SELF` | `IMPACT.PKGMGMT` | `apt`, `apt-utils`, `apt-transport-https`, `libapt-pkg*`, `dpkg`, `python3-apt`, `debconf`, `uptriage` |
| `DASHBOARD_SELF` | `IMPACT.DASHBOARD` | `dgx-dashboard*`, `nvidia-spark-ota-check` |
| `SERVICE_RESTART` | `IMPACT.SERVICE.LIB` | `libc6`, `libssl3*`, `openssl`, `libsystemd0`, `perl-base`, `python3.*-minimal`, `systemd` |
| `SERVICE_RESTART` | `IMPACT.SERVICE.UNIT` | Kurulu paketin `/var/lib/dpkg/info/<pkg>[:arch].list` dosyası `*.service` birimi içeriyor |
| `SHUTDOWN` | `IMPACT.FW.SHUTDOWN` | fwupd cihaz bayrağı `needs-shutdown` |
| `REBOOT` | `IMPACT.FW.REBOOT` | fwupd cihaz bayrağı `needs-reboot` |
| `NONE` | `IMPACT.NONE` | hiçbiri eşleşmezse |

Etki tahmini **en iyi çaba**dır; uygulama sonrası gerçek durum `needrestart -b` ve
`/var/run/reboot-required.pkgs` ile raporlanır ve tahminle karşılaştırılır (sapma `debug` logu).

## 7. Gate'ler

### 7.1 Ön uçuş (preflight) gate'leri — `apply` başlamadan

| ID | Koşul | Sonuç | Override |
|---|---|---|---|
| `G-ROOT` | apply root değil | exit 4 | — |
| `G-LOCK` | dpkg/apt kilidi dolu (§03 5.4) | exit 23; kilit sahibi PID + komut + "Dashboard güncelleme yapıyor" tespiti | — |
| `G-SELFLOCK` | başka uptriage çalışıyor | exit 23 | — |
| `G-DPKG` | `dpkg --audit` çıktısı boş değil veya `apt-get check` başarısız | exit 20 + öneri (`sudo dpkg --configure -a`, araç çalıştırmaz) | — |
| `G-DISK` | `/` veya `/var/cache/apt/archives` boş alanı < max(`min_free_mb`, indirme boyutu × 2.5) | exit 20 | config |
| `G-STALE` | Plan kaydedildikten sonra apt listeleri değişmiş (fingerprint farklı) veya plan > 24 saat | exit 20, "yeniden planla" | `--replan` |
| `G-GPUBUSY` | `nvidia-smi --query-compute-apps=pid,process_name` boş değil **ve** plandaki herhangi bir batch `GPU_USERSPACE_MISMATCH`, `CONTAINER_RESTART` veya `REBOOT` etkisine sahip | interaktif: uyar + onay; timer: **ertele** (exit 23) | `gates.gpu_busy` |

### 7.2 Plan gate'leri — simülasyon üzerinde

| ID | Koşul | Severity | Davranış | Override | Kanıt |
|---|---|---|---|---|---|
| `G-REMOVE` | Batch simülasyonu kaldırma gerektiriyor (`--no-remove` hatası veya `Remv` satırı) | CRITICAL | Sorunlu kök paket(ler) plandan çıkarılır (`excluded`, neden: "would remove X"), batch yeniden simüle edilir; 3 denemede çözülmezse batch bloklanır | — | D-2 |
| `G-DOWNGRADE` | Simülasyonda sürüm düşürme | CRITICAL | Paket hariç tutulur | — | K-2 |
| `G-KMOD` | Plan bir `linux-image-<kver>` kuruyor/yükseltiyor ama `linux-modules-nvidia-<current_branch>-open-<kver>` ne planda ne kurulu | CRITICAL | **T0 batch'i bloklanır**. Neden: "New kernel <kver> has no matching NVIDIA <branch> module yet; booting it would leave the GPU unusable." Öneri: "Canonical modülü genellikle kısa süre içinde yayınlar; bekleyin ve tekrar tarayın. Reboot etmeyin." | — | Forum (01 §9), K-5 |
| `G-DKMS-BUILD` | T0 batch yeni çekirdek getiriyor ama `linux-headers-<kver>` ne kurulu ne planda, ya da bir DKMS modülünün `BUILD_EXCLUSIVE_KERNEL`'i çekirdeği dışlıyor (`/var/lib/dkms` okunur; NVIDIA ve AMD ortak) | CRITICAL | **Batch bloklanır**; neden hangi çekirdek/modül olduğunu söyler. Öneri: eşleşen header'ları planlayın veya DKMS modülü çekirdeği destekleyene kadar bekleyin | — | plan 10 B4 |
| `G-FW-KNOWNBAD` | Plan, `known_bad_firmware.toml` kaydıyla eşleşen bir firmware paketi sürümü getiriyor (ilk kayıt: `linux-firmware 20251125*`, AMD gfx1151 MES 0x83) | CRITICAL | **Batch bloklanır**; neden kayıt kimliğini ve kaynak bağlantılarını içerir. Her kayıt en az bir kamuya açık kaynak gerektirir | — | plan 10 B4 |
| `G-INSPECT-ONLY` | Profil bir paketi salt okunur işaretlemiş (`[gpu] inspect_only_globs/sites`, AMD: ADR-025) | INFO (kök) / CRITICAL (bağımlılık olarak batch'e girerse) | Kök olarak plana alınmaz (`RULE.GPU.INSPECT_ONLY`); bağımlılık olarak gelirse batch bloklanır | — | ADR-025 |
| `G-BRANCH` | Herhangi bir paket `driver_branch_change` bayrağı taşıyor | CRITICAL | Bloklanır. Neden metninde: mevcut dal, hedef dal, en yeni OTA reçetesinin dalı, bellek modu uyarısı | `--allow-branch-change` (sadece interaktif) | §5, 01 §3.5 |
| `G-DKMS` | Mevcut sürücü önceden derlenmiş (Ubuntu restricted) iken plan herhangi bir `*-dkms*`/`dkms` paketi kuruyor | CRITICAL | Bloklanır | — (v1'de yok) | Forum, K-1 |
| `G-FOREIGN` | Plan GPU sürücü/modül paketini birincil kaynak dışından (`from_cuda_repo`) getiriyor | CRITICAL | Bloklanır; doctor `UPT-DRV-002`'ye link | — | K-1 |
| `G-PLATFORM-DEFER` | Dashboard mevcut, `vendor.dashboard = "defer-platform"` ve plan T0/T1 içeriyor | INFO | T0/T1 `excluded` (neden: "Deferred to NVIDIA DGX Dashboard") | `--include-platform` / `--include-vendor` | K-3 |
| `G-OFFTRACK` | `vendor_track` ∈ {AHEAD, BEHIND, TORN} ve plan T0 içeriyor | WARNING | Bloklamaz; raporda belirgin uyarı | — | K-4 |
| `G-HELD` | Plan adaylarından biri held | INFO | Hariç tutulur (apt zaten yapmaz), raporlanır | — | D-3 |
| `G-PHASED` | Phasing nedeniyle ertelenen güncellemeler | INFO | Hariç tutulur, raporlanır (phasing **zorlanmaz**) | — | — |
| `G-SELF` | Plan `PKG_MGMT_SELF` paketleri içeriyor | INFO | Bunlar her zaman ilk batch'e (B0) alınır; B0 sonrası kalan batch'ler **yeniden simüle edilir** | — | K-3 |
| `G-CROSS-TIER-DEP` | Bir batch'in simülasyonu, izin verilmeyen bir katmandan ek paket çekiyor | WARNING | Kök paket izin verilen bir sonraki batch'e taşınır veya hariç tutulur (neden yazılır) | — | §8 |

### 7.3 Uygulama sonrası kontroller (v0.3+)

| ID | Kontrol | Sonuç |
|---|---|---|
| `P-DPKG` | Her batch sonrası `dpkg --audit` boş | Değilse sonraki batch'ler çalışmaz, exit 21 |
| `P-CONFFILE` | Yeni `*.dpkg-dist`/`*.dpkg-new`/`*.ucf-dist` dosyaları | INFO, listelenir |
| `P-REBOOT` | `/var/run/reboot-required(.pkgs)` | exit 13 + MOTD/bildirim |
| `P-NEEDRESTART` | `needrestart -b` çıktısı | Etkilenen servisler listelenir (araç kendisi restart etmez) |
| `P-KMOD` | T0 uygulandıysa `preboot` kontrolü otomatik çalışır | Başarısızsa exit 20 + "REBOOT ETMEYİN" uyarısı |

## 8. Batch oluşturma ve sıralama

| Batch | İçerik | Varsayılan dahil mi? |
|---|---|---|
| `B0-pkgmgmt` | `PKG_MGMT_SELF` etkili paketler (katmanı izinliyse) | Evet (diğer bir batch varsa) |
| `B1-security` | T2 | Evet |
| `B2-updates` | T3 | Evet |
| `B3-thirdparty-<site>` | T4, **origin site'ı başına ayrı batch** (hata izolasyonu; Dashboard da üçüncü partileri tek tek kurdu) | Evet |
| `B4-ppa` | T5 | Hayır (`--tiers ppa`) |
| `B5-vendor` | T1 | Hayır (`--include-vendor`); Dashboard varsa ertelenir |
| `B6-platform` | T0 — **tüm meta paketler tek batch'te** (image/headers/modules/nvidia-modules/fs/tools meta'ları ve geçiş meta'ları asla bölünmez) | Hayır (`--include-platform` + interaktif onay); timer'da **asla** |
| (ayrı) | FW | `apply` kapsamı dışında (v0.5: `uptriage apply --planes fwupd`, sadece interaktif) |

**Batch çözümleme döngüsü (her batch için):**
1. Batch paket listesi `name=version` olarak hazırlanır.
2. `apt-get -s --no-remove --only-upgrade install <liste>` simüle edilir.
3. Simülasyon, listede olmayan ek `Inst` satırları üretirse (bağımlılıklar):
   - Ek paketin katmanı bu batch'te veya önceki bir batch'te izinliyse → listeye açık sürümüyle eklenir.
   - Değilse → ek paketi çeken kök paket hariç tutulur veya izinli bir sonraki batch'e taşınır
     (`G-CROSS-TIER-DEP`), neden yazılır.
   - NEW_INSTALL ek paketleri (örn. yeni çekirdek ABI paketi) sadece T0 batch'inde ve sadece
     onaylı bir meta paketin bağımlılığıysa kabul edilir.
4. 2–3 en fazla 3 kez tekrarlanır; yakınsamazsa batch `simulated_ok=false` ve bloklanır.
5. Plan gate'leri (§7.2) değerlendirilir.

## 9. Uygulama prosedürü (`apply`)

```
 1. Ön uçuş gate'leri (G-ROOT, G-SELFLOCK, G-LOCK, G-DPKG, G-DISK)
 2. Plan yükle (--plan) veya oluştur; G-STALE kontrolü
 3. Plan gate'leri; CRITICAL varsa (override yoksa) dur → exit 20
 4. Kullanıcıya plan özeti; interaktifse onay (y/N); timer'da config izni + --yes
 5. G-GPUBUSY
 6. Snapshot: dpkg --get-selections, apt-mark showmanual, dpkg-query -W (sürümler) → transactions/<id>/
 7. Rollback arşivi (config rollback.archive=true): planlanan paketlerin MEVCUT sürüm .deb'leri
    a. /var/cache/apt/archives'ta varsa kopyala (sha256 kaydet)
    b. yoksa ve kaynak hâlâ sunuyorsa `apt-get download pkg=oldver` (geçici dizinde)
    c. yoksa "rollback unavailable" olarak işaretle (hata değil)
 8. Tüm batch'ler için download-only: apt-get --download-only ... (ağ hatası burada yakalanır)
 9. Batch döngüsü (sırayla):
      /usr/bin/apt-get -y -q \
        -o DPkg::Lock::Timeout=60 -o Acquire::Retries=3 \
        -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold \
        --no-remove --only-upgrade install pkg1=ver1 pkg2=ver2 ...
      ortam: DEBIAN_FRONTEND=noninteractive NEEDRESTART_SUSPEND=1 APT_LISTCHANGES_FRONTEND=none
             LC_ALL=C.UTF-8 PATH=/usr/sbin:/usr/bin:/sbin:/bin
      stdout/stderr → transactions/<id>/apt-<batch>.log
      - B0'dan sonra kalan batch'ler yeniden simüle edilir
      - P-DPKG; başarısızsa dur (exit 21)
10. Sonrası: needrestart -b, reboot-required, P-CONFFILE, T0 uygulandıysa P-KMOD (preboot)
11. Hafif doğrulama: T0/T1 dokunulduysa sürücü sürüm tutarlılığı (beklenen: "reboot gerekli")
12. Transaction kaydı (result.json), state/MOTD yenileme, bildirim
```

**Asla yapılmayanlar:** `apt-get dist-upgrade`/`full-upgrade` (gerçek), `do-release-upgrade` (ADR-022 — release geçişi kullanıcının manuel işidir), `apt` (CLI kararlı
değil), `--allow-downgrades`, `--allow-remove-essential`, `--allow-change-held-packages`,
`--force-yes`, `APT::Get::Always-Include-Phased-Updates=true`, otomatik reboot, `autoremove`.

## 10. Doctor bulgu kataloğu (ilk sürüm)

Her bulgunun `docs/findings/<ID>.md` sayfası olur (ne, neden önemli, kanıt örneği, öneri,
yanlış pozitif notları). "Fix" sütunu v0.5'teki `uptriage fix` desteğini gösterir.

| ID | Varsayılan severity | Koşul | Öneri özeti | Fix | Kanıt |
|---|---|---|---|---|---|
| `UPT-DRV-001` | WARNING | Vendor izi AHEAD/BEHIND/TORN | Dal kararını bilinçli verin; Dashboard "torn" gösterebilir; körü körüne düşürmeyin | — | K-4 |
| `UPT-DRV-002` | WARNING | CUDA reposunda mevcut dal veya sürümsüz isimlerle sunulan GPU sürücü paketleri priority > 0 | uptriage tarafından yönetilen `-1` pin dosyası (içerik §11) | ✔ | K-1 |
| `UPT-DRV-003` | INFO | Geçiş (transitional) sürücü meta paketleri kurulu | Silmeyin; Canonical'ın dal geçiş kanalıdır | — | D-7 |
| `UPT-DRV-004` | CRITICAL | Yüklü modül sürümü ≠ kurulu kullanıcı alanı sürümü (`/proc/driver/nvidia/version` vs `libnvidia-compute-N`) | Reboot gerekli (NVML mismatch) | — | §6 |
| `UPT-DRV-005` | WARNING | Hem önceden derlenmiş hem DKMS NVIDIA modülü mevcut | DKMS paketini kaldırmayı değerlendirin (araç yapmaz) | — | Forum |
| `UPT-DRV-006` | INFO | GPU bellek modu raporu (`CoherentGPUMemoryMode`) | Bilgi; dal değişiminde değişebilir | — | 01 §3.5 |
| `UPT-DRV-007` | WARNING | Birden fazla dalın **gerçek** (geçiş olmayan) sürücü paketi `ii` durumda | Çakışma riski; hangisinin kullanıldığını doğrulayın | — | Forum |
| `UPT-DRV-008` | CRITICAL | GPU sürücüsü yüklü değil / `nvidia-smi` başarısız | Teşhis komutları | — | — |
| `UPT-KRN-001` | WARNING (varsayılan açılış çekirdeğiyse CRITICAL) | GPU modülü olmayan kurulu çekirdekler | Bu çekirdeklerle açmayın; temizlik veya modül kurulumu | — | K-5 |
| `UPT-KRN-002` | INFO | Varsayılan açılış çekirdeği ≠ çalışan çekirdek | Reboot beklemede; önce `uptriage preboot` | — | — |
| `UPT-KRN-003` | WARNING | Eşleşen modüle sahip yedek çekirdek yok (tek sağlam çekirdek) | Bir önceki çekirdeği koruyun | — | K-5 |
| `UPT-KRN-004` | WARNING | `apt-get -s autoremove` bilinen sağlam yedek çekirdeği kaldıracak | `uptriage kernels --protect-known-good` (v0.4) | ✔ | K-5 |
| `UPT-KRN-005` | INFO | İmajı olmayan artık `/lib/modules/<k>` dizinleri | Bilgi | — | K-5 |
| `UPT-KRN-006` | INFO | Kurulu çekirdek sayısı > 4 | Saklama politikası | — | K-5 |
| `UPT-REPO-001` | WARNING | Aynı URI+suite birden fazla kaynak dosyasında | Tekrarlananı kaldırın | — | 01 §2.1 |
| `UPT-REPO-002` | INFO | Vendor olmayan PPA, kurulu Ubuntu paketlerini geçersiz kılıyor | Liste + bilinçli tercih | — | 01 §2.1 |
| `UPT-REPO-003` | INFO | Vendor tarafından kurulmuş PPA'lar | Beklenen durum | — | 01 §2.1 |
| `UPT-REPO-004` | WARNING | `/etc/apt/trusted.gpg.d/` altında paket sahibi olmayan anahtarlar veya eski `/etc/apt/trusted.gpg` | Anahtarları `Signed-By` ile kapsamlayın | — | 01 §2.1 |
| `UPT-REPO-005` | INFO | `/etc/apt` altında `*.dpkg-dist`/`*.dpkg-new`/`*.ucf-dist` | Vendor'ın yeni konfigürasyonunu inceleyin | — | 01 §2.1 |
| `UPT-REPO-006` | INFO | Aynı paket farklı repolardan, adayı belirleyen pin ile sunuluyor | Bilgi (kaynak belirsizliği) | — | 01 §2.1 |
| `UPT-REPO-007` | WARNING | `-proposed` cebi etkin | Kapatın | — | — |
| `UPT-APT-001` | INFO (T0'da güvenlik yaması engelleniyorsa WARNING) | `apt-mark` hold'lar | Hold yerine uptriage gate'leri | — | D-3 |
| `UPT-APT-002` | CRITICAL | `dpkg --audit` / `apt-get check` sorunlu | `sudo dpkg --configure -a` vb. | — | — |
| `UPT-APT-003` | INFO | Phasing ile ertelenen güncellemeler | Bilgi | — | — |
| `UPT-APT-004` | WARNING | apt listeleri N günden (varsayılan 3) eski (`/var/lib/apt/lists/*InRelease` mtime) | `uptriage scan --refresh` / timer | — | 01 §5 |
| `UPT-AUTO-001` | INFO | Otomatik güncelleme tamamen kapalı (Periodic=0, unattended yok) | uptriage timer önerisi | — | 01 §5 |
| `UPT-AUTO-002` | INFO | needrestart etkileşimsiz otomatik restart modunda | uptriage `NEEDRESTART_SUSPEND` kullanır; bilgi | — | 01 §5 |
| `UPT-SNAP-001` | INFO | Snap otomatik yenileme zamanlaması/hold durumu | `snap refresh --hold` / `refresh.timer` örneği | — | 01 §7 |
| `UPT-FW-001` | INFO | fwupd güncellemesi mevcut (+ Founders Edition değilse OEM notu) | OEM yönergesi | — | 01 §6 |
| `UPT-FW-002` | INFO | fwupd cihaz sürümleri en yeni OTA reçetesindeki firmware'den farklı (GUID eşleştirmesi) | Bilgi | — | 01 §3.4 |
| `UPT-DASH-001` | INFO | Dashboard mevcut/aktif; kendi torn hesabımız | Uyum notu | — | K-3 |
| `UPT-SYS-001` | INFO | Headless sistem | Headless özelliklerini önerir | — | — |
| `UPT-SYS-002` | WARNING | Reboot N günden uzun süredir bekliyor | Reboot planlayın (önce preboot) | — | — |
| `UPT-SYS-003` | WARNING | Disk alanı düşük | — | — | — |
| `UPT-OEM-001` | INFO | Cihaz Founders Edition değil (DMI vendor ≠ NVIDIA) | NVIDIA güncelleme rehberi FE içindir; OEM'e bakın | — | 01 §6 |

## 11. Yönetilen düzeltme: CUDA reposu sürücü pin dosyası (v0.5, `uptriage fix UPT-DRV-002`)

Hedef dosya: `/etc/apt/preferences.d/uptriage-cuda-no-driver` (başında "managed by uptriage" yorumu).

```
# Managed by uptriage (UPT-DRV-002). Remove with: uptriage fix UPT-DRV-002 --revert
# Prevents GPU driver / kernel module packages from the NVIDIA CUDA repository from being
# selected, because this system's driver comes from Ubuntu's restricted pocket.
Package: src:nvidia-graphics-drivers src:nvidia-kmod-open src:nvidia-open src:cuda-drivers
Pin: release l=NVIDIA CUDA
Pin-Priority: -1
```

**Builder için zorunlu doğrulama görevi (fix'i yayınlamadan önce):**
1. CUDA reposu `Packages` dosyasından bu kaynak paketlerin ürettiği tüm binary'leri listele
   (`Source:` alanı; alan yoksa binary adı = kaynak adı).
2. Bu listede T1 olarak kalması gereken bir paket (`nvidia-modprobe`, `nvidia-settings`,
   `libxnvctrl0`, container toolkit, CUDA toolkit) **olmadığını** doğrula.
3. Sandbox'ta pin uygulandıktan sonra `apt-cache policy nvidia-open nvidia-driver-open
   nvidia-dkms-open libnvidia-compute` → aday `(none)`; `nvidia-modprobe`, `cuda-toolkit-13-0`
   adaylarının değişmediğini doğrula.
4. `src:` sözdiziminin apt 2.8'de çalıştığını sandbox testinde kanıtla (NVIDIA'nın kendi
   `nvidia-driver-pinning-*` paketleri aynı sözdizimini kullanıyor — 01 K-2).
5. `--revert` dosyayı sadece "Managed by uptriage" başlığı varsa siler.

## 12. Özet ve exit kodu hesaplama

- `status_flags` üretimi: `security_pending` (T2>0 veya security bayraklı T0/T1), `updates_pending`
  (T3/T4/T5>0), `vendor_pending` (T1>0), `platform_pending` (T0>0), `firmware_pending` (FW>0),
  `reboot_required`, `gate_blocked` (CRITICAL gate), `critical_finding` (doctor CRITICAL),
  `off_vendor_track`.
- Exit kodu: 03 §6.3 tablosu ("en yüksek kazanır").

## 13. `explain` çıktısı örneği (hedef)

```
$ uptriage explain nvidia-modprobe
nvidia-modprobe 615.71.10-1ubuntu1 -> 620.70.06-1ubuntu1   (UPGRADE)
  Source package : nvidia-modprobe
  Origins        : NVIDIA CUDA (developer.download.nvidia.com, suite: -, priority 500)
  Tier           : T1 Vendor        [TIER.T1.VENDOR_PACKAGE]
                   - Matches vendor package pattern "nvidia-modprobe" (profile gb10-dgxos)
                   - Also served by vendor repository label "NVIDIA CUDA"
  Impacts        : NONE              [IMPACT.NONE]
  Flags          : from_cuda_repo
  Branch check   : excluded (loosely coupled helper; driver branch 595 is unaffected)
  Default policy : not applied by `uptriage apply` unless --include-vendor
```
