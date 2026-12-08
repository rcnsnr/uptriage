# 06 — Test, Kalite ve Güvenlik

## 1. Test piramidi

| Seviye | Ne test edilir | Nerede çalışır | Root? | Oran (hedef) |
|---|---|---|---|---|
| **Unit** | Saf politika fonksiyonları, ayrıştırıcılar (apt-get -s, needrestart, dgx-release, OTA JSON, sources/preferences), doğrulayıcılar, rapor biçimleyicileri | Her yerde (CI + yerel) | Hayır | ~70% |
| **Fixture tabanlı backend** | Backend'ler `FsRoot` (sahte kök dizin) + sahte `Runner` (argv → kayıtlı çıktı) ile | Her yerde | Hayır | ~15% |
| **CLI golden** | `scan/doctor/plan/preboot/explain` metin ve JSON çıktılarının fixture'a karşı birebir karşılaştırması (`tests/golden/`) | Her yerde | Hayır | ~5% |
| **Sandbox entegrasyon** | Gerçek apt/dpkg ile `apply`, gate'ler, sahte repolar, systemd birim sözdizimi, `.deb` kurulumu | Sadece container (`UPTRIAGE_TEST_SANDBOX=1`) | Container içinde evet | ~10% |
| **Canlı salt okunur duman testi** | Gerçek cihazda `scan/doctor/plan/preboot/profile/explain` | Referans GX10 (manuel) | Hayır | sürüm başına |

**Altın kural:** Host üzerinde çalışan hiçbir test sistem durumunu değiştiremez. Bunu koruyan
mekanizmalar: (1) sistemi değiştiren her kod yolu `Runner` üzerinden geçer ve testlerde sahte
Runner kullanılır; (2) gerçek Runner, `UPTRIAGE_TEST_SANDBOX=1` yokken pytest altında
**durum değiştiren argv'leri** (apt-get `-s`'siz, dpkg, apt-mark, systemctl enable/start,
snap refresh, fwupdmgr install/update, flatpak update) çalıştırmayı reddeden bir koruma içerir
(`conftest.py` otomatik fixture'ı ile etkinleşir).

## 2. Fixture'lar

### 2.1 Dizin yapısı

```
tests/fixtures/<cihaz>-<YYYY-MM-DD>/        # ör. gx10-2026-11-17 (gerçek, sanitize edilmiş)
├── meta.toml                               # cihaz, tarih, capture aracı sürümü, notlar, kaynak (gerçek/sentetik)
├── root/                                   # FsRoot: yalnızca okunan dosyaların kopyaları
│   ├── etc/os-release  etc/dgx-release  etc/default/grub  etc/default/grub.d/*
│   ├── etc/apt/sources.list.d/*  etc/apt/preferences.d/*  etc/apt/apt.conf.d/{10periodic,...}
│   ├── etc/needrestart/conf.d/*
│   ├── sys/class/dmi/id/{sys_vendor,product_name,product_family,board_name}
│   ├── proc/driver/nvidia/{version,params}  proc/locks
│   ├── boot/vmlinuz-<k> (boş dosyalar)  boot/grub/grub.cfg (kırpılmış)
│   └── lib/modules/<k>/kernel/nvidia-<b>-open/nvidia.ko (boş dosyalar)
├── commands/                               # sahte Runner: argv anahtarı → stdout/stderr/exit
│   ├── index.toml                          # argv → dosya eşlemesi
│   ├── apt-get-s-dist-upgrade.txt  apt-get-s-autoremove.txt  apt-mark-showhold.txt
│   ├── dpkg-query-W.tsv  dpkg-S-sources.txt  systemctl-get-default.txt  nvidia-smi-query.txt ...
├── apt-meta.json                           # tools/dump-apt-meta.py çıktısı
└── expected/
    ├── classification.json                 # paket → (tier, rule_id, impacts, flags)
    ├── findings.json                       # doctor beklenen bulgu ID'leri
    └── host.json                           # beklenen HostSummary
```

### 2.2 Senaryo kataloğu (minimum)

| Fixture | Tür | Amaç |
|---|---|---|
| `gx10-<capture-date>` | Gerçek (referans cihaz) | Uçtan uca gerçekçi durum; doctor beklenen seti (05 T2.3) |
| `snapshot-2026-11-17` | Sentetik | 01 §8 katman dağılımını kilitler |
| `forum-kernel-without-module` | Sentetik | 580 dalı + 6.17.0-1021 çekirdek + modül yok + `nvidia-kernel-common` çakışması → `G-KMOD` |
| `cuda-repo-dkms-leak` | Sentetik | CUDA reposundan `nvidia-open 620` → `G-FOREIGN`, `G-BRANCH`, `G-DKMS` |
| `branch-change-ubuntu` | Sentetik | Ubuntu arşivinden 595→6xx geçişi (geçiş paketi olmayan) → `G-BRANCH`; geçiş paketiyle → transitional bayrağı |
| `removal-required` | Sentetik | dist-upgrade kaldırma gerektirir → `G-REMOVE` |
| `phased-and-held` | Sentetik | Phasing + hold raporlaması |
| `dashboard-updating` | Sentetik | `/proc/locks` + dashboard-admin süreç zinciri → `G-LOCK` |
| `on-track` / `behind` / `torn` | Sentetik | Vendor izi durumları |
| `gb10-no-dgxos` | Sentetik | `gb10-ubuntu` profili |
| `x86-generic` | Sentetik | `generic` profil, GPU kontrolleri atlanır |
| `headless` | Sentetik | `multi-user.target` → SESSION_RESTART yok, `UPT-SYS-001` |
| `no-driver` | Sentetik | GPU sürücüsü yok → `UPT-DRV-008` |
| `noble-successor` | Sentetik | codename ≠ noble (ör. 26.04) → hiçbir kural `noble` sabitine bağlı değil |

### 2.3 Sanitizasyon kuralları (`tools/sanitize.py`)

| Veri | Kural |
|---|---|
| Seri numaraları (`*SERIAL*` anahtarları, `Serial Number:` satırları, DMI serial dosyaları) | Satır/anahtar tamamen kaldırılır |
| GPU UUID (`GPU-xxxxxxxx-...`), RFC4122 UUID'ler, fwupd Device ID (40 hex) | `GPU-00000000-0000-0000-0000-000000000000` / sıfırlanmış |
| MAC adresleri | `00:00:00:00:00:00` |
| IPv4/IPv6 | `192.0.2.1` / `2001:db8::1` (dokümantasyon blokları) |
| Hostname | `uptriage-host` |
| `/home/<user>`, `Requested-By: <user> (<uid>)` | `/home/user`, `Requested-By: user (1000)` |
| E-posta adresleri | `user@example.com` |
| Token/anahtar görünümlü diziler (≥ 32 base64/hex) | `REDACTED` |

`sanitize.py --check tests/fixtures` CI'da zorunludur; eşleşme bulursa başarısız olur.

### 2.4 Topluluk fixture katkı akışı
1. Kullanıcı `tools/capture-fixtures.sh` çalıştırır (root gerekmez, salt okunur).
2. Betik çıktıyı sanitize eder ve bir `.tar.gz` üretir; kullanıcıya **içeriği gözden geçirmesini** söyler.
3. Kullanıcı "Device report" issue şablonuyla paylaşır (07).
4. Bakımcı fixture'ı `tests/fixtures/<oem>-<model>-<tarih>/` olarak ekler, beklenen dosyaları yazar.

## 3. Sandbox (container) entegrasyon testleri

- İmaj: `ubuntu:24.04` (+ ileride `ubuntu:26.04`), paketler: `python3-apt`, `dpkg-dev`, `apt-utils`, `systemd` (sadece
  `systemd-analyze verify` için).
- Sahte repolar `tests/sandbox/make_repo.py` ile senaryo TOML'undan üretilir (05 T5.1). Her repo `Release` dosyası
  gerçek origin/label/suite değerlerini taklit eder (ör. `Origin: Ubuntu`, `Suite: noble-security`; `Label: NVIDIA CUDA`
  flat repo).
- Çalıştırma: `make sandbox-test` → `docker run --rm -e UPTRIAGE_TEST_SANDBOX=1 -v $PWD:/src:ro ...` (kaynak salt okunur
  bağlanır; container içinde kopyalanıp kurulur).
- Testler: `apply` senaryoları (05 M5 AC), T0 senaryoları (05 T6.2), `.deb` kurulum duman testi, `systemd-analyze verify`
  ile birim dosyası doğrulama, `fix UPT-DRV-002` pin testi (04 §11).
- Builder geliştirme makinesinde Docker yoksa: sandbox testleri sadece CI'da çalışır; yerelde `skip` olur (hata değil).
  **Builder Docker'ı kendisi kurmaz** (host değişikliği); gerekiyorsa kullanıcıya sorar.

## 4. CI

| Job | Tetikleyici | Adımlar |
|---|---|---|
| `lint` | push, PR | ruff check, ruff format --check, mypy --strict |
| `unit` | push, PR | matris: `ubuntu-24.04` (amd64), `ubuntu-24.04-arm` (arm64) × Python sistem sürümü; pytest + coverage |
| `sanitize` | push, PR | `tools/sanitize.py --check tests/fixtures` |
| `sandbox` | push (main), PR (etiketle veya her PR, süreye göre) | Docker sandbox testleri (arm64 + amd64) |
| `deb` | tag, main | `.deb` derleme, lintian, sandbox'ta kurulum duman testi, artifact |
| `release` | `v*` tag | deb + kaynak arşivi + `SHA256SUMS` + imza (07 §4) → GitHub Release |
| `successor-os` | haftalık (cron) | `ubuntu:26.04` container'ında unit + sandbox (başlangıçta `continue-on-error`) |

Kurallar: action'lar SHA ile sabit; `permissions` en az yetki; secret'lar sadece `release` job'unda; Dependabot sadece
GitHub Actions ve dev bağımlılıkları için.

## 5. Aracın kendi güvenliği (tehdit modeli)

**Varlıklar:** root yetkisiyle paket durumu değiştirme kabiliyeti; bildirim gizli bilgileri; kullanıcının sistem kararlılığı.

| # | Tehdit | Önlem |
|---|---|---|
| S-1 | Kötü niyetli/bozuk repo metadatasındaki paket adı/sürümü ile **komut/argüman enjeksiyonu** (ör. `-o` ile başlayan "paket") | Tüm `pkg=ver` argümanları `validate.package_name/version` regex'lerinden geçer; liste argümanı (`shell=False`); `--` ayırıcısı desteklenen yerlerde |
| S-2 | `PATH` ele geçirme | Mutlak binary yolları; temiz `PATH`; `util/proc.py` göreli yolu reddeder |
| S-3 | Konfigürasyon kurcalama (root servis kullanıcı yazabilir dosyayı okursa) | Root iken config/profil dosyaları root'a ait ve grup/dünya yazılamaz olmalı, aksi halde ret |
| S-4 | State dizininde symlink/TOCTOU saldırıları | `/var/lib/uptriage` root:root 0755; yazımlar geçici dosya + `os.replace`; dizin sahipliği ve symlink olmadığı her yazımdan önce kontrol (`os.lstat`) |
| S-5 | Gizli bilgilerin loglara/rapora sızması | Gizliler `*_file`'dan okunur; log/rapor biçimleyicilerinde redaksiyon; `repr` içermeyen Secret tipi |
| S-6 | Tedarik zinciri | Sıfır runtime bağımlılığı; dev bağımlılıkları `==` sabit (+ mümkünse hash); SHA-pinli action'lar; imzalı sürümler; `SECURITY.md` |
| S-7 | Bozuk/zararlı OTA reçete JSON'u | Boyut sınırı (1 MiB), yalnızca `json.loads`, şema toleranslı ama tip kontrollü; dosya root'a ait değilse yok say + WARNING |
| S-8 | Yanlış "güvenli" sınıflandırma ile GPU'nun bozulması | T0 asla otomatik değil; gate'ler bloklayıcı; regresyon testi zorunlu (02 §8) |
| S-9 | Dashboard ile eşzamanlı apt (dpkg bozulması) | `G-LOCK`, `DPkg::Lock::Timeout=60`, kendi süreç kilidi |
| S-10 | Bildirim hedefine istenmeyen veri sızması | Asgari yük; hostname varsayılan kapalı; seri/UUID asla |
| S-11 | Topluluk fixture'larıyla kötü amaçlı içerik | Fixture'lar yalnızca veri (asla çalıştırılmaz/`exec` edilmez); PR incelemesi; sanitize kontrolü |
| S-12 | `nvidia-spark-ota-check is-ota-available` yan etkisi | Kodda bu alt komut için açık engel (sabit `FORBIDDEN_VENDOR_SUBCOMMANDS`) + test |

**Yetki modeli:** salt okunur komutlar asla root istemez ve root ile çalıştırılsalar da hiçbir şey yazmaz (yalnızca
`--write-state`, `--save`, `apply`, `timer`, `fix`, `kernels --protect-known-good` yazar).

**Sürüm öncesi güvenlik kontrol listesi:** S-1…S-12 için test var mı; `ruff` S kuralları temiz mi; yeni dış komut
eklendiyse mutlak yol + doğrulama var mı; yeni yazma yolu eklendiyse S-4 uygulanıyor mu; README'deki yetki tablosu güncel mi.

## 6. Gizlilik

- Telemetri, "phone home", güncelleme kontrolü **yok**.
- Ağ erişimi: `apt-get update`/indirme (sadece `--refresh` ve `apply`), kullanıcının yapılandırdığı bildirim hedefleri.
- Raporlarda/loglarda seri no, UUID, MAC, IP, kullanıcı adı yok; hostname sadece opt-in.
- Fixture paylaşımı her zaman kullanıcının gözden geçirmesinden sonra ve gönüllüdür.

## 7. Kod kalitesi kuralları

- Tip ipuçları zorunlu; `Any` sadece python-apt sınırında.
- Dataclass'lar `frozen=True, slots=True`; global değiştirilebilir durum yok; bağımlılıklar `RunContext` ile enjekte edilir.
- Fonksiyonlar küçük ve tek amaçlı; politika modülleri I/O içermez.
- Kullanıcıya dönük mesajlar İngilizce, eyleme dönük ("Run `uptriage preboot` before rebooting").
- Hata mesajlarında ne oldu + neden + ne yapmalı.
- Her `rule_id`, `gate_id`, `finding_id` bir sabit olarak tek yerde tanımlanır (yazım hatasına karşı) ve dokümanla eşleşir
  (CI'da `docs/findings/` ↔ `catalog.py` tutarlılık testi).
- Yorumlar "neden"i açıklar; kanıt referansı gerekiyorsa `# See docs/findings/UPT-DRV-002.md`.

## 8. Performans testleri
- 2.000 sentetik paketlik fixture'da politika katmanı (classify+impact+batch, simülasyon hariç) < 1 sn.
- MOTD betiği: `motd.txt` okuma < 50 ms (sandbox'ta ölçülür).

## 9. Sürüm başına manuel QA (referans cihaz)
1. `./bin/uptriage profile|scan|scan --format json|explain <pkg>|doctor|plan|preboot` — hepsi root'suz, hata yok, süreler hedefte.
2. Çıktıların 01'deki gerçeklerle tutarlılığı (iz durumu, çekirdek tablosu, repo bulguları).
3. `git status` → çalıştırma sonrası repo dışında hiçbir dosya değişmedi (`find / -newer` gibi ağır kontroller yerine:
   `/var/lib/uptriage` yok, `/etc/uptriage` yok, `/etc/apt` mtime'ları değişmedi).
4. `apply`, `timer`, `fix` sadece sandbox'ta; gerçek cihazda bunların denenmesi **kullanıcının kararıdır**, builder yapmaz.
