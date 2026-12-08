# 03 — Mimari

## 1. Teknoloji yığını

| Alan | Seçim | Gerekçe | ADR |
|---|---|---|---|
| Dil | **Python ≥ 3.12** (Ubuntu 24.04 sistem Python'u) | Hedef cihazda hazır; `python3-apt` ile apt'nin kendi çözümleyicisine/politikasına doğrudan erişim; `tomllib` stdlib'de | ADR-001 |
| apt erişimi | **`python3-apt`** (sistem paketi) **+ `apt-get -s` CLI** | python-apt: origin/label/suite/kaynak paket/öncelik metadatası. `apt-get -s`: apt-get'in gerçek davranışının (phasing, kept-back, kaldırmalar) birebir simülasyonu. İkisi çapraz doğrulanır. | ADR-002 |
| Runtime bağımlılıkları | **Yok** (stdlib + python3-apt) | Root çalışan araçta tedarik zinciri yüzeyi minimum | ADR-003 |
| Konfigürasyon | TOML (`tomllib`, salt okunur) | stdlib, okunabilir; araç config'i yazmaz | ADR-004 |
| CLI | `argparse` | stdlib | — |
| Test | `pytest` (dev), fixture tabanlı + container sandbox | 06 | ADR-010 |
| Kalite | `ruff` (lint+format), `mypy --strict` (src/) | 06 | — |
| Paketleme | Debian paketi (`debian/`, dh + pybuild), GitHub Releases'ta `.deb` (arm64 + all), ileride Launchpad PPA | Hedef kitlenin doğal kurulum yolu; `python3-apt` PyPI'da sağlıklı değil | ADR-005 |
| Lisans | Apache-2.0 (öneri) | 07, ADR-006 | ADR-006 |

**Kullanılacak stdlib modülleri (beklenen):** `argparse`, `dataclasses`, `enum`, `json`,
`tomllib`, `pathlib`, `subprocess`, `shlex` (sadece log için quoting), `re`, `os`, `pwd`,
`fcntl`, `socket`, `http.client` (snapd unix soketi), `urllib.request` (webhook/ntfy),
`smtplib`/`email` (e-posta), `ctypes` (NVML/CUDA doğrulama), `logging`, `datetime`,
`hashlib`, `tempfile`, `shutil`, `textwrap`, `uuid`, `platform`.

## 2. Bileşen diyagramı

```
                     ┌──────────────────────────── CLI (argparse) ────────────────────────────┐
                     │ scan · doctor · plan · preboot · apply · verify · report · status ·      │
                     │ timer · history · profile · explain                                     │
                     └───────────────┬─────────────────────────────────────────┬───────────────┘
                                     │                                         │
                        ┌────────────▼────────────┐               ┌────────────▼────────────┐
                        │   Orchestrator /        │               │      Apply runner        │
                        │   Use-case layer        │               │ preflight → snapshot →   │
                        │ (scan, doctor, plan...) │               │ download → batches →     │
                        └──┬─────────┬─────────┬──┘               │ needrestart → verify     │
                           │         │         │                  └────────────┬────────────┘
             ┌─────────────▼──┐ ┌────▼──────┐ ┌▼──────────────┐                 │
             │ Discovery      │ │ Policy    │ │ Doctor        │                 │
             │ (backends)     │ │ engine    │ │ (checks →     │                 │
             │                │ │ classify  │ │  findings)    │                 │
             │ apt · snap ·   │ │ impact    │ └───────────────┘                 │
             │ flatpak ·      │ │ gates     │                                   │
             │ fwupd · system │ │ batches   │◄──── Profile (TOML, data-driven)  │
             │ · vendor OTA   │ └───────────┘◄──── Config (/etc/uptriage)       │
             └──────┬─────────┘                                                 │
                    │                                                           │
          ┌─────────▼─────────────────────────────────────────────────────────▼─────────┐
          │  util.proc (güvenli subprocess) · util.lock · util.validate · util.log       │
          └───────────────────────────────────────────────────────────────────────────────┘
                    │
          ┌─────────▼──────────────────────────────── Outputs ───────────────────────────┐
          │ text · json (schema v1) · motd · prometheus · oneline · notifiers            │
          └───────────────────────────────────────────────────────────────────────────────┘
```

Katman kuralı: **Policy engine saf fonksiyonlardan oluşur** (I/O yok). Tüm I/O backend'lerde
ve orchestrator'da. Bu, politika mantığının fixture'larla root'suz ve hızlı test edilmesini sağlar.

## 3. Dizin yerleşimi (hedef)

```
uptriage/
├── pyproject.toml                 # metadata, ruff/mypy/pytest config; runtime deps: YOK
├── README.md  LICENSE  CHANGELOG.md  CONTRIBUTING.md  SECURITY.md  CODE_OF_CONDUCT.md  AGENTS.md
├── src/uptriage/
│   ├── __init__.py                # __version__
│   ├── __main__.py                # python3 -m uptriage
│   ├── cli.py                     # argparse, alt komut yönlendirme, exit kodları
│   ├── config.py                  # TOML yükleme, varsayılanlar, doğrulama, izin kontrolü
│   ├── model.py                   # dataclass'lar ve enum'lar (bölüm 4)
│   ├── errors.py                  # UptriageError hiyerarşisi
│   ├── context.py                 # RunContext: is_root, profile, config, clock, paths
│   ├── profiles/
│   │   ├── __init__.py            # yükleme + tespit (detection)
│   │   ├── gb10-dgxos.toml        # birincil profil
│   │   ├── gb10-ubuntu.toml       # DGX OS'suz GB10
│   │   └── generic.toml           # GPU'dan bağımsız temel kurallar
│   ├── backends/
│   │   ├── system.py              # DMI, os-release, dgx-release, kernel'ler, modüller, nvidia procfs, systemd hedefi
│   │   ├── apt_meta.py            # python-apt adaptörü (origins, source, policy, installed/candidate)
│   │   ├── apt_sim.py             # apt-get -s çağrısı + çıktı ayrıştırıcı
│   │   ├── locks.py               # dpkg/apt kilit durumu (/proc/locks), kilit sahibi süreç
│   │   ├── dashboard.py           # Dashboard varlığı/aktifliği, güncelleme sürüyor mu
│   │   ├── vendor_ota.py          # OTA reçete JSON okuyucu + iz (track) hesaplama
│   │   ├── needrestart.py         # needrestart -b ayrıştırıcı
│   │   ├── reboot.py              # /var/run/reboot-required(.pkgs)
│   │   ├── snap.py                # snapd REST (unix soket)
│   │   ├── flatpak.py             # flatpak remote-ls
│   │   ├── fwupd.py               # fwupdmgr --json
│   │   └── gpu.py                 # nvidia-smi sorgusu, ctypes NVML/CUDA init (verify)
│   ├── policy/
│   │   ├── classify.py            # katman kuralları (04)
│   │   ├── impact.py              # etki kuralları (04)
│   │   ├── gates.py               # gate değerlendirmesi (04)
│   │   ├── batches.py             # batch oluşturma ve sıralama (04)
│   │   └── matchers.py            # profil desen eşleştirme (glob, kaynak paket, origin)
│   ├── doctor/
│   │   ├── catalog.py             # bulgu ID'leri, başlıklar, doküman linkleri
│   │   └── checks/                # her kontrol ayrı modül: drivers.py, kernels.py, repos.py, ...
│   ├── apply/
│   │   ├── preflight.py
│   │   ├── snapshot.py
│   │   ├── runner.py              # batch başına apt-get çağrısı
│   │   ├── archive.py             # rollback .deb arşivi
│   │   └── transaction.py         # işlem kaydı
│   ├── verify/
│   │   ├── kernel.py              # preboot: hedef çekirdek ↔ modül
│   │   ├── driver.py              # yüklü modül ↔ kullanıcı alanı sürüm eşleşmesi
│   │   └── services.py            # systemctl --failed farkı
│   ├── report/
│   │   ├── text.py  json.py  motd.py  prometheus.py  oneline.py
│   │   └── schema/report.v1.json  # JSON Schema (yayınlanır)
│   ├── notify/
│   │   ├── base.py  webhook.py  ntfy.py  email.py  desktop.py
│   └── util/
│       ├── proc.py                # run(argv, ...) — shell=False, mutlak yol, temiz env, timeout
│       ├── validate.py            # paket adı/sürüm regex'leri
│       ├── lock.py                # /run/uptriage/lock (fcntl)
│       ├── debver.py              # apt_pkg.version_compare sarmalayıcı
│       └── log.py
├── data/
│   ├── systemd/  uptriage-scan.{service,timer}  uptriage-apply.{service,timer}  uptriage-verify.service
│   ├── motd/88-uptriage
│   ├── kernel/zz-uptriage           # /etc/kernel/postinst.d hook (opt-in)
│   └── config/config.toml.example
├── debian/                          # Debian paketleme (M8)
├── docs/
│   ├── plan/                        # bu plan (iç doküman)
│   ├── usage.md  headless.md  configuration.md  devices.md  architecture.md  faq.md
│   └── findings/UPT-XXX-NNN.md      # her doctor bulgusu için açıklama sayfası
├── tests/
│   ├── unit/  integration/  fixtures/<senaryo>/  conftest.py
│   └── sandbox/                     # container tabanlı entegrasyon (Dockerfile, sahte apt repo üretici)
├── tools/
│   ├── capture-fixtures.sh          # salt okunur; topluluk cihaz verisi toplama
│   └── sanitize.py                  # seri no / UUID / MAC / hostname / kullanıcı temizleme
└── .github/
    ├── workflows/ ci.yml  release.yml
    ├── ISSUE_TEMPLATE/ bug.yml  device-report.yml  finding-proposal.yml
    └── PULL_REQUEST_TEMPLATE.md
```

## 4. Veri modeli (`model.py`)

Tüm dataclass'lar `frozen=True, slots=True`. JSON'a çevrim `to_dict()` ile, alan adları
snake_case, şema `report.v1.json` ile doğrulanır.

```text
enum Plane:        APT | SNAP | FLATPAK | FWUPD
enum Tier:         T0_PLATFORM | T1_VENDOR | T2_SECURITY | T3_UPDATES | T4_THIRD_PARTY | T5_PPA | FW
enum Impact:       NONE | SERVICE_RESTART | CONTAINER_RESTART | SESSION_RESTART | APP_RESTART |
                   PKG_MGMT_SELF | DASHBOARD_SELF | GPU_USERSPACE_MISMATCH | REBOOT | SHUTDOWN
enum Action:       UPGRADE | NEW_INSTALL | REMOVE | DOWNGRADE | KEPT_BACK | PHASED_DEFERRED | HELD
enum Severity:     INFO | WARNING | CRITICAL
enum TrackState:   ON_TRACK | AHEAD | BEHIND | TORN | UNKNOWN | NOT_APPLICABLE

Origin:
  origin: str | None        # Release "Origin" (örn. "Ubuntu", "NVIDIA")
  label: str | None         # Release "Label" (örn. "NVIDIA CUDA", "Base OS Updates Repository")
  suite: str | None         # archive (örn. "noble-security"); flat repolarda None
  codename: str | None
  component: str | None     # main/restricted/universe/multiverse/...
  site: str | None          # host adı (örn. "ports.ubuntu.com", "developer.download.nvidia.com")
  trusted: bool
  priority: int             # o sürüm için etkin pin önceliği
  source_file: str | None   # hangi .sources/.list dosyasından geldiği (bulunabiliyorsa)
  source_file_owner: str | None   # dpkg -S sahibi (vendor PPA tespiti için)

PackageUpdate:
  plane: Plane
  name: str                 # binary paket adı (arch eki dahil gerekirse "foo:arm64")
  source_name: str | None   # kaynak paket adı (apt)
  arch: str | None
  installed_version: str | None
  candidate_version: str
  action: Action
  origins: tuple[Origin, ...]       # adayın geldiği tüm origin'ler
  is_security: bool                 # herhangi bir origin -security cebi mi
  section: str | None
  priority_field: str | None        # Debian "Priority:" alanı
  is_auto_installed: bool | None
  download_size: int | None
  extra: Mapping[str, str]          # snap/flatpak/fwupd'e özgü alanlar (örn. fwupd flags)

Classification:
  update: PackageUpdate
  tier: Tier
  impacts: frozenset[Impact]
  rule_id: str              # örn. "TIER.T0.KERNEL_IMAGE"
  reasons: tuple[str, ...]  # insan-okur gerekçeler (en az 1)
  flags: frozenset[str]     # örn. {"driver_branch_change", "from_cuda_repo", "vendor_ppa"}

GateResult:
  gate_id: str              # örn. "G-KMOD"
  severity: Severity        # CRITICAL = blokla
  blocking: bool
  subjects: tuple[str, ...] # ilgili paketler/çekirdekler
  reason: str
  remediation: str | None   # önerilen komut/eylem (araç kendisi çalıştırmaz)
  override_flag: str | None # örn. "--allow-branch-change" (varsa)

Batch:
  batch_id: str             # "B0-pkgmgmt", "B1-security", ...
  tier: Tier | None
  packages: tuple[tuple[str, str], ...]   # (name, version) — apt-get'e pkg=ver olarak verilir
  impacts: frozenset[Impact]
  requires_reboot: bool
  simulated_ok: bool
  simulation_notes: tuple[str, ...]

Plan:
  plan_id: str              # UUIDv4 veya zaman damgalı kısa ID
  created_at: str           # ISO-8601 UTC
  host: HostSummary         # profil, cihaz sınıfı (seri no YOK), kernel, sürücü, iz durumu
  apt_lists_fingerprint: str  # /var/lib/apt/lists içeriğinden türetilmiş özet (bayatlık kontrolü)
  batches: tuple[Batch, ...]
  excluded: tuple[Classification, ...]    # politika gereği plana alınmayanlar (+ neden)
  gates: tuple[GateResult, ...]
  blocked: bool

Finding (doctor):
  finding_id: str           # örn. "UPT-DRV-002"
  severity: Severity
  title: str
  evidence: tuple[str, ...] # somut gözlemler (yol, sürüm, satır)
  recommendation: str
  doc_url: str              # docs/findings/<ID>.md'nin yayın URL'si
  fixable: bool             # v0.5'te yönetilen düzeltmesi var mı

HostSummary:
  profile_id: str
  device_class: str         # "gb10"
  vendor: str | None        # DMI sys_vendor
  product: str | None       # DMI product_name
  os: str  codename: str  dgx_os_version: str | None
  running_kernel: str
  driver_version: str | None  driver_branch: int | None  driver_flavor: "open"|"proprietary"|None
  driver_source: "ubuntu-restricted"|"cuda-repo"|"dkms"|"unknown"
  gpu_memory_mode: str | None    # /proc/driver/nvidia/params CoherentGPUMemoryMode
  vendor_track: TrackState  vendor_track_detail: str | None   # örn. "latest OTA2610 expects driver 580.178.04"
  headless: bool                 # systemctl get-default != graphical.target
  dashboard_present: bool  dashboard_active: bool

Transaction:
  transaction_id: str  plan_id: str  started_at  finished_at
  batches_results: tuple[{batch_id, exit_code, duration_s, log_path}]
  reboot_required: bool  needrestart: {...}  verify: {...} | None
  outcome: "success" | "partial" | "blocked" | "aborted" | "error"
```

## 5. Backend'ler — sözleşmeler ve ayrıntılar

### 5.1 `system.py`
- DMI: `/sys/class/dmi/id/{sys_vendor,product_name,product_family,board_name}` (root gerekmez).
  `product_serial`, `board_serial` vb. **okunmaz**.
- `/etc/os-release`: `ID`, `VERSION_ID`, `VERSION_CODENAME`.
- `/etc/dgx-release`: anahtar=değer ayrıştır; **`DGX_SERIAL_NUMBER` ve adında `SERIAL` geçen
  her anahtar bellekte bile tutulmadan atılır.**
- Çekirdekler: `/boot/vmlinuz-*` listesi + `uname -r`; her biri için
  `/lib/modules/<k>/kernel/nvidia*/nvidia.ko*` varlığı ve dal (dizin adı `nvidia-<branch>-open`);
  `/lib/modules/<k>/updates/dkms/nvidia.ko*` varlığı (DKMS tespiti).
- Sürücü: `/proc/driver/nvidia/version` (yüklü modül sürümü), dpkg'den
  `nvidia-kernel-common-<branch>` / `libnvidia-compute-<branch>` sürümleri.
- `/proc/driver/nvidia/params` → `CoherentGPUMemoryMode`.
- `systemctl get-default` → headless tespiti.

### 5.2 `apt_meta.py` (python-apt)
- `apt.Cache()` **kilit almadan, salt okunur** açılır (`apt.Cache(rootdir=None)`; testlerde
  `rootdir` ile sahte kök).
- Her yükseltilebilir paket için: `pkg.installed.version`, `pkg.candidate.version`,
  `pkg.candidate.source_name`, `pkg.candidate.origins` (origin, label, archive, codename,
  component, site, trusted), `apt_pkg.Policy.get_priority(...)` (etkin öncelik),
  `pkg.is_auto_installed`, `pkg.candidate.section`, `pkg.candidate.priority`,
  `pkg.candidate.size`.
- Origin → kaynak dosyası eşleştirmesi: `/etc/apt/sources.list.d/*` ve `sources.list`
  ayrıştırılarak site+suite eşleşmesi; dosya sahibi `dpkg -S <dosya>` (sonuçlar
  önbelleğe alınır).
- Testlerde bu modül bir **Protocol** arkasında soyutlanır: `AptMetaSource`. Gerçek
  implementasyon `PythonAptMetaSource`, test implementasyonu `FixtureAptMetaSource`
  (JSON fixture'dan).

### 5.3 `apt_sim.py`
- Komut: `/usr/bin/apt-get -s -o Debug::NoLocking=1 -o APT::Color=0 <dist-upgrade | install --only-upgrade --no-remove pkg=ver...>`
  ortam: `LC_ALL=C.UTF-8`, `LANG=C.UTF-8`, `DEBIAN_FRONTEND=noninteractive`.
  Root gerektirmez (uyarı satırı stderr'de, yok sayılır).
- Ayrıştırılacak satırlar:
  - `Inst <pkg> [<old>] (<new> <origin-label-list> [<arch>]) [<extra>]` → UPGRADE
  - `Inst <pkg> (<new> ...)` (köşeli parantezli eski sürüm yok) → NEW_INSTALL
  - `Remv <pkg> [<ver>]` → REMOVE
  - `Conf <pkg> (...)` → yok sayılır (sayılır ama aksiyon değil)
  - Bölümler: `The following packages have been kept back:` → KEPT_BACK;
    `The following upgrades have been deferred due to phasing:` → PHASED_DEFERRED;
    `The following held packages will be changed:` / `The following packages will be DOWNGRADED:`
  - `--no-remove` ile kaldırma gerekiyorsa apt-get non-zero döner ve
    `Packages need to be removed but remove is disabled.` yazar → `RemovalRequired` hatası.
- Ayrıştırıcı **dile bağımlı** olduğu için LC_ALL=C zorunlu; bilinmeyen satırlar `debug`
  logu ile atlanır, test fixture'ları ile kilitlenir.
- Çapraz doğrulama: python-apt'nin yükseltilebilir listesi ile `apt-get -s dist-upgrade`
  `Inst` listesi arasındaki fark (phasing/kept back hariç) raporlanır; beklenmeyen fark
  varsa `WARNING` ve `apt-get -s` esas alınır.

### 5.4 `locks.py` ve `dashboard.py`
- Kilit dosyaları: `/var/lib/dpkg/lock-frontend`, `/var/lib/dpkg/lock`,
  `/var/lib/apt/lists/lock`, `/var/cache/apt/archives/lock`.
- Root'suz tespit: dosyaların inode numaraları `os.stat` ile alınır, `/proc/locks` (herkes
  okuyabilir) içinde bu inode'lar aranır → kilit sahibi PID → `/proc/<pid>/cmdline`,
  `/proc/<pid>/status` (PPid) → üst süreç zinciri.
- Dashboard tespiti: `systemctl is-active dgx-dashboard-admin.service`; kilit sahibinin üst
  süreç zincirinde `/opt/nvidia/dgx-dashboard/dashboard-admin` varsa → "Dashboard güncelleme
  yapıyor".
- Kendi kilidi: `/run/uptriage/lock` (fcntl `LOCK_EX|LOCK_NB`), root olmayan salt okunur
  çalışmalarda kilit alınmaz.

### 5.5 `vendor_ota.py`
- Varsayılan dizin: `/opt/nvidia/spark-ota-check/metadata/` (konfigüre edilebilir).
- `spark-ota-*.json` dosyalarını oku; şema toleranslı ayrıştırma (bilinmeyen alanları yok say,
  eksik alanlarda `UNKNOWN`). En yeni = `metadata.releaseDate` en büyük olan.
- İz (track) hesaplama:
  - `software[name=driver].version` → beklenen dal (major) ve sürüm;
    kurulu sürücü dalı/sürümü ile kıyas → `ON_TRACK` (aynı sürüm), `AHEAD` (daha yüksek dal
    veya sürüm), `BEHIND` (daha düşük), `TORN` (paket eşleşme oranı < %70 veya `required_match`
    öğelerinden biri tutmuyor), `UNKNOWN` (reçete yok/okunamadı), `NOT_APPLICABLE` (profil GB10 değil).
  - `package[]` için eşleşme oranı = kurulu sürümü reçeteyle aynı olan paket sayısı / reçetedeki
    kurulu paket sayısı (kurulu olmayanlar paydaya dahil edilmez — bunu raporda belirt).
- **Asla** `nvidia-spark-ota-check is-ota-available` çağrılmaz. Root ile çalışırken isteğe bağlı
  (`--vendor-tool`) olarak sadece `torn-score` ve `installed-name` çağrılabilir ve sonuç
  kendi hesabımızla yan yana gösterilir.
- NVIDIA kodu kopyalanmaz; sadece JSON verisi çalışma zamanında okunur.

### 5.6 `needrestart.py`
- Komut: `/usr/sbin/needrestart -b` (batch, makine-okur). Root değilse sınırlı bilgi (raporda belirt).
- Satırlar: `NEEDRESTART-VER:`, `NEEDRESTART-KCUR:`, `NEEDRESTART-KEXP:`, `NEEDRESTART-KSTA:`
  (0=bilinmiyor, 1=güncel, 2=ABI uyumlu yükseltme, 3=sürüm yükseltme), `NEEDRESTART-UCSTA:`,
  `NEEDRESTART-SVC: <unit>`, `NEEDRESTART-CONT:`, `NEEDRESTART-SESS:`.
- apply sırasında apt'nin tetiklediği needrestart'ın etkileşimsiz otomatik restart yapmaması için
  apt-get çağrılarında `NEEDRESTART_SUSPEND=1` (veya `NEEDRESTART_MODE=l`) ortam değişkeni;
  işlem sonunda `needrestart -b` ile rapor.

### 5.7 `snap.py`
- `http.client.HTTPConnection` alt sınıfı ile `AF_UNIX` → `/run/snapd.socket`.
- `GET /v2/snaps` (kurulu, `hold` alanı), `GET /v2/find?select=refresh` (bekleyen yenilemeler),
  `GET /v2/system-info` (`refresh.timer`, `refresh.next`, `refresh.hold`).
- Hata: soket yoksa → plane "unavailable" (hata değil).

### 5.8 `flatpak.py`
- `/usr/bin/flatpak remote-ls --updates --system --columns=application,version,branch,origin`
  ve root değilse ayrıca `--user`. Root servis kullanıcı kurulumlarını göremez (dokümante et).

### 5.9 `fwupd.py`
- `/usr/bin/fwupdmgr get-devices --json` ve `/usr/bin/fwupdmgr get-updates --json`
  (güncelleme yoksa çıkış kodu 2 → "yok" olarak yorumla). Metadata yenileme (`refresh`)
  **yapılmaz** (fwupd-refresh.timer zaten var).
- Cihaz bayrakları (`needs-shutdown`, `needs-reboot`, `require-ac`, `updatable`) → Impact.
- Cihaz seri numarası / GUID'ler loglanmaz, rapora sadece cihaz adı ve sürüm girer.

### 5.10 `gpu.py`
- `nvidia-smi --query-gpu=name,driver_version --format=csv,noheader` (timeout 10 sn, yoksa atla).
- `verify` için ctypes:
  - `libnvidia-ml.so.1`: `nvmlInit_v2`, `nvmlSystemGetDriverVersion`, `nvmlDeviceGetCount_v2`,
    `nvmlDeviceGetName`, `nvmlShutdown`. "Driver/library version mismatch" =
    `NVML_ERROR_LIB_RM_VERSION_MISMATCH` (değer 18) → özel teşhis mesajı.
  - `libcuda.so.1`: `cuInit(0)`, `cuDeviceGetCount`, `cuDriverGetVersion`.
  - Kütüphane yoksa: `SKIPPED` (hata değil) + neden.

## 6. CLI tasarımı

### 6.1 Genel seçenekler

| Seçenek | Açıklama |
|---|---|
| `--config PATH` | Varsayılan `/etc/uptriage/config.toml` (yoksa dahili varsayılanlar) |
| `--profile ID` | Otomatik tespit yerine profil zorla (`gb10-dgxos`, `gb10-ubuntu`, `generic`) |
| `--format text\|json` | Çıktı biçimi (varsayılan `text`) |
| `--color auto\|always\|never` | `NO_COLOR` ortam değişkenine saygı |
| `-v/--verbose`, `-q/--quiet` | Log seviyesi |
| `--exit-zero` | Bilgi amaçlı çalıştırmada hep 0 döndür (scriptler için) |
| `--version` | Sürüm |

### 6.2 Alt komutlar

| Komut | Root? | Sürüm | Açıklama |
|---|---|---|---|
| `uptriage scan [--refresh] [--planes apt,snap,flatpak,fwupd] [--tier T..] [--with-doctor] [--write-state] [--notify]` | Hayır (`--refresh`, `--write-state`, `--notify` için evet) | v0.1 (`--write-state`/`--notify` v0.2) | Keşif + sınıflandırma + özet. `--refresh` = önce `apt-get update` (G-LOCK kontrolüyle). `--notify` = yapılandırılmış olaylar için bildirim. |
| `uptriage explain <paket>` | Hayır | v0.1 | Tek paketin origin'leri, öncelikleri, katmanı, etkileri ve hangi kuralla sınıflandığı |
| `uptriage doctor [--only ID,...] [--severity warning]` | Hayır (bazı kontroller root ile zenginleşir) | v0.1 | Sistem sağlık/hijyen bulguları |
| `uptriage plan [--tiers ...] [--include-vendor] [--include-platform] [--save]` | Hayır (`--save` için evet) | v0.1 | Batch'leri ve gate sonuçlarını üretir; `--save` ile `/var/lib/uptriage/plans/<id>.json` |
| `uptriage preboot [--kernel KVER]` | Hayır | v0.1 | Varsayılan açılış çekirdeği (veya verilen) için GPU modülü kontrolü; eksikse 20 döner |
| `uptriage profile` | Hayır | v0.1 | Tespit edilen profil ve tespit sinyalleri |
| `uptriage report [--format text\|json\|motd\|prometheus\|oneline]` | Hayır | v0.2 | Son state dosyasını istenen biçimde basar (tarama yapmaz) |
| `uptriage status` | Hayır | v0.2 | Tek satır özet (`report --format oneline` kısayolu) |
| `uptriage timer enable\|disable\|status scan\|apply\|verify\|kernel-hook` | Evet | v0.2 (`verify`, `kernel-hook` v0.4) | systemd birimlerini / çekirdek postinst kancasını etkinleştirme/kapatma |
| `uptriage notify test` | Evet | v0.2 | Yapılandırılmış kanallara test bildirimi |
| `uptriage apply [--plan ID \| --tiers ...] [--yes] [--download-only] [--allow-branch-change] [--include-vendor] [--include-platform]` | **Evet** | v0.3 (platform v0.4) | Plan uygular (bkz. 04 §6) |
| `uptriage verify [--deep]` | Hayır (bazı kontroller root ile) | v0.4 | GPU/sürücü/servis doğrulama |
| `uptriage history [--last N] [--show ID]` | Hayır | v0.3 | İşlem kayıtları |
| `uptriage kernels [--protect-known-good]` | Evet (`--protect...` için) | v0.4 | Çekirdek/modül tablosu, saklama politikası |
| `uptriage fix <FINDING_ID> [--revert]` | Evet | v0.5 | Yönetilen düzeltmeler (örn. CUDA sürücü pin dosyası) |

### 6.3 Exit kodları (sabit sözleşme — v1'de değişmez)

| Kod | Anlam | Hangi komutlar |
|---|---|---|
| 0 | Başarılı / bekleyen bir şey yok | hepsi |
| 1 | Çalışma zamanı hatası | hepsi |
| 2 | Kullanım hatası (argparse) | hepsi |
| 3 | Desteklenmeyen ortam (apt yok, python3-apt yok, Python < 3.12) | hepsi |
| 4 | Yetki gerekli (root gerektiren işlem root'suz çağrıldı) | yazma işlemleri |
| 10 | Bekleyen güncelleme var (sadece T3/T4/T5) | scan |
| 11 | Bekleyen **güvenlik** güncellemesi var | scan |
| 12 | Bekleyen **vendor/platform/firmware** güncellemesi var (dikkat gerektirir) | scan |
| 13 | Reboot gerekiyor | scan, apply, status |
| 20 | **Kritik**: gate bloklayacak / kritik doctor bulgusu / preboot başarısız / verify başarısız | scan, doctor, plan, preboot, verify, apply |
| 21 | apply kısmen başarısız (en az bir batch başarısız, sonrakiler çalıştırılmadı) | apply |
| 22 | Kullanıcı iptal etti | apply |
| 23 | Kilit dolu / Dashboard güncelleme yapıyor / başka uptriage çalışıyor | apply, scan --refresh |

Birden çok durum varsa **en yüksek kod** döner (20 > 13 > 12 > 11 > 10). JSON çıktıda tüm
durumlar ayrıca `status_flags` dizisinde bulunur.

## 7. Konfigürasyon (`/etc/uptriage/config.toml`)

- Dosya yoksa dahili varsayılanlar kullanılır. Root olarak çalışırken dosya root'a ait değilse
  veya grup/dünya yazılabilir ise **çalışmayı reddet** (exit 1, açıklama).
- Gizli bilgiler satır içi değil, `*_file` anahtarlarıyla (0600 root dosyası) verilir.
- Bilinmeyen anahtar → uyarı (hata değil); yanlış tip → hata.

```toml
[general]
profile = "auto"                 # auto | gb10-dgxos | gb10-ubuntu | generic

[scan]
planes = ["apt", "snap", "flatpak", "fwupd"]
refresh_in_timer = true          # timer servisi apt-get update çalıştırsın mı

[policy]
cluster = false                  # true: RDMA/OFED/mlx/ucx paketleri T0'a yükselir
apply_tiers = ["security", "updates", "third-party"]   # `apply` varsayılan katmanları
include_vendor = false           # T1 varsayılan olarak plana alınmaz
platform = "manual"              # never | manual  (T0 hiçbir zaman otomatik değil)
allow_branch_change = false
ppa_tier = "T5"                  # vendor olmayan PPA'lar

[[policy.override]]              # kullanıcı tanımlı kurallar (profil kurallarından önce)
match = { package = "google-chrome-stable" }
tier = "T4"
reason = "Pinned by user"

[gates]
gpu_busy = "defer"               # defer | warn | ignore
min_free_mb = 2048
block_on_removal = true
block_on_downgrade = true
block_on_dkms = true

[apply.timer]
tiers = ["security"]
on_calendar = "Sun *-*-* 04:00:00"
reboot = "never"                 # never | notify  (v1'de otomatik reboot yok)

[report]
state_dir = "/var/lib/uptriage"
motd = true
prometheus_textfile = ""         # örn. "/var/lib/prometheus/node-exporter/uptriage.prom"

[notify]
events = ["security", "blocked", "reboot-required", "verify-failed", "off-track-change"]
min_interval_hours = 24          # aynı olay için tekrar bildirim aralığı
include_hostname = false         # bildirim yüküne hostname eklensin mi (gizlilik: varsayılan kapalı)
reboot_reminder_days = 3

[notify.webhook]
url = ""
headers_file = ""                # "Header: value" satırları, 0600

[notify.ntfy]
server = "https://ntfy.sh"
topic = ""
token_file = ""

[notify.email]
to = ""
from = ""
method = "sendmail"              # sendmail | smtp
smtp_host = ""
smtp_port = 587
starttls = true
username = ""
password_file = ""

[rollback]
archive = true
keep_versions = 2
dir = "/var/cache/uptriage/debs"

[kernel]
retention = "off"                # off | protect-known-good

[verify]
container_image = ""             # --deep: GPU container testi için imaj (boş = kapalı)

[vendor]
ota_metadata_dir = "/opt/nvidia/spark-ota-check/metadata"
dashboard = "defer-platform"     # defer-platform | ignore
```

## 8. Çalışma zamanı yolları

| Yol | İçerik | Kim yazar |
|---|---|---|
| `/etc/uptriage/config.toml` | Konfigürasyon (dpkg conffile) | Kullanıcı |
| `/usr/share/uptriage/profiles/*.toml` | Paketle gelen profiller | Paket |
| `/etc/uptriage/profiles.d/*.toml` | Yerel profil eklemeleri/geçersiz kılmaları | Kullanıcı |
| `/var/lib/uptriage/state.json` | Son tarama raporu (JSON şema v1) | root `scan --write-state` |
| `/var/lib/uptriage/doctor.json` | Son doctor raporu | root |
| `/var/lib/uptriage/motd.txt` | MOTD özeti (reboot'ta kaybolmaması için `/run` değil) | root |
| `/var/lib/uptriage/notify-state.json` | Bildirim tekrar bastırma durumu | root |
| `/var/lib/uptriage/plans/<id>.json` | Kaydedilmiş planlar | root |
| `/var/lib/uptriage/transactions/<id>/` | `plan.json`, `before.selections`, `before.versions`, `apt-<batch>.log`, `after.versions`, `result.json` | root apply |
| `/var/cache/uptriage/debs/` | Rollback için eski sürüm .deb'leri | root apply |
| `/run/uptriage/lock` | Süreç kilidi | root |
| journald | Servis logları (`uptriage-*.service` stdout/stderr) | systemd |

Root olmayan kullanıcı: hiçbir dosya yazılmaz, sadece stdout. (İleride `$XDG_STATE_HOME`
desteği "nice-to-have".)

## 9. JSON rapor şeması (özet)

```json
{
  "schema": "uptriage.report/v1",
  "tool_version": "0.1.0",
  "generated_at": "2026-11-17T21:00:00Z",
  "host": { "profile_id": "gb10-dgxos", "device_class": "gb10", "vendor": "ASUSTeK COMPUTER INC.",
            "product": "GX10", "os": "ubuntu", "codename": "noble", "dgx_os_version": "7.2.3",
            "running_kernel": "7.0.0-1025-nvidia", "driver_version": "595.99.02", "driver_branch": 595,
            "driver_flavor": "open", "driver_source": "ubuntu-restricted", "gpu_memory_mode": "",
            "vendor_track": "AHEAD", "vendor_track_detail": "Latest OTA2610 expects driver 580.178.04",
            "headless": false, "dashboard_present": true, "dashboard_active": true },
  "summary": { "total": 77, "by_tier": { "T0_PLATFORM": 0, "T1_VENDOR": 8, "T2_SECURITY": 40,
               "T3_UPDATES": 25, "T4_THIRD_PARTY": 4, "T5_PPA": 0, "FW": 0 },
               "reboot_required": false, "status_flags": ["security_pending", "vendor_pending"] },
  "updates": [ { "plane": "apt", "name": "libc6", "source_name": "glibc", "installed_version": "...",
                 "candidate_version": "...", "action": "UPGRADE", "tier": "T2_SECURITY",
                 "impacts": ["SERVICE_RESTART"], "rule_id": "TIER.T2.SECURITY_POCKET",
                 "reasons": ["Candidate is published in noble-security"], "origins": [ ... ] } ],
  "gates": [],
  "findings": [],
  "planes": { "apt": "ok", "snap": "ok", "flatpak": "ok", "fwupd": "ok" }
}
```

Şema dosyası `src/uptriage/report/schema/report.v1.json` (JSON Schema draft 2020-12). v1
içinde sadece **geriye uyumlu** ekleme yapılır (yeni opsiyonel alan); kırıcı değişiklik =
`v2`.

## 10. Hata yönetimi ve loglama

- Hata hiyerarşisi: `UptriageError` → `EnvironmentUnsupported` (3), `PermissionRequired` (4),
  `LockBusy` (23), `GateBlocked` (20), `BackendError` (1), `ConfigError` (1).
- Bir plane'in (snap/flatpak/fwupd) hatası tüm taramayı düşürmez; o plane `"error"` olarak
  işaretlenir ve neden raporlanır. **apt plane'i hata verirse** tarama başarısız sayılır.
- Log formatı: insan-okur (TTY), servislerde sade satır (journald zaman damgası ekler).
  Loglarda seri no / UUID / MAC / kullanıcı adı yok.
- Tüm dış komutlar `util.proc.run()` üzerinden: argv listesi, mutlak yol, `shell=False`,
  `timeout`, temiz ortam (`PATH=/usr/sbin:/usr/bin:/sbin:/bin`, `LC_ALL=C.UTF-8`), stdout/stderr
  yakalama, debug seviyesinde komut satırı loglama.

## 11. Performans hedefleri

- `scan` (apt plane, sıcak cache): < 3 sn; tüm plane'ler: < 5 sn (fwupd/snap zaman aşımı 10 sn).
- python-apt cache bir kez açılır, tüm sorgular aynı nesne üzerinden.
- `dpkg -S` çağrıları toplu (`dpkg -S file1 file2 ...`) ve önbellekli.
- MOTD: sadece `/var/lib/uptriage/motd.txt` okur (< 50 ms).
