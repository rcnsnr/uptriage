# 05 — Uygulama Aşamaları (Builder Görev Listesi)

> Builder bu dosyayı **yukarıdan aşağıya** uygular. Her görev: amaç, dosyalar, ayrıntılar,
> kabul kriterleri (AC), testler ve yasaklar içerir. README'deki temel kurallar her görevde
> geçerlidir. Görev ID'leri commit mesajlarında kullanılır: `feat(scan): ... [T1.6]`.


> **Not (2026-11-28, ADR-023):** TUI ana arayüzdür ve `textual` ile yazılır.
> Yeni milestone: **M-TUI — etkileşimli arayüz** (M5 apply'dan sonra; apply
> olmadan TUI'nin değeri sınırlıdır). Kabul kriterleri: textual yoksa CLI/JSON
> eksiksiz çalışır; `uptriage tui` textual'sız ortamda kurulum talimatı veren
> net hata üretir; TUI'de katman katman gezinme, paket seçme/işaretleme,
> explain görünümü ve apply onay akışı vardır.

## 0. Genel "Definition of Done" (her görev için)

- [ ] `ruff check .` ve `ruff format --check .` temiz
- [ ] `mypy --strict src/` temiz
- [ ] `pytest -q` yeşil; yeni kodun satır kapsamı ≥ %90 (policy/ ve backends/ ayrıştırıcıları için ≥ %95)
- [ ] Yeni/değişen davranış için test var (pozitif + negatif)
- [ ] Kullanıcıya görünen değişiklik → `CHANGELOG.md` "Unreleased" girdisi
- [ ] Kullanıcıya görünen değişiklik → ilgili `docs/` sayfası güncel (İngilizce)
- [ ] Hiçbir fixture/log/örnekte seri no, UUID, MAC, hostname, kullanıcı adı yok (`tools/sanitize.py --check` temiz)
- [ ] Host sistemde durum değiştiren komut çalıştırılmadı (README kural 2)
- [ ] Conventional Commit mesajı + `Signed-off-by` (DCO) + görev ID'si

---

## M0 — Repo iskeleti (v0.0)

### T0.1 — Proje metadatası ve araç konfigürasyonu
- **Dosyalar:** `pyproject.toml`, `.gitignore`, `.editorconfig`
- **Ayrıntılar:**
  - `[project]`: `name = "uptriage"`, `requires-python = ">=3.12"`, `dependencies = []`,
    `license = "Apache-2.0"` (ADR-006), `classifiers` (Linux, Python 3.12/3.13, System :: Systems Administration).
  - `[project.scripts] uptriage = "uptriage.cli:main"`.
  - Dev bağımlılıkları `[dependency-groups] dev = [...]` (veya `[project.optional-dependencies] dev`):
    `pytest`, `pytest-cov`, `ruff`, `mypy`, `jsonschema` (sadece testlerde şema doğrulama).
    Sürümler **en az 7 gün önce yayımlanmış** kararlı sürümlere sabitlenir (`==`).
  - `[tool.ruff]` line-length 100, target py312, kurallar: `E,F,W,I,B,UP,S,SIM,RUF,PL` (S = bandit
    güvenlik kuralları; `S603/S607` subprocess uyarıları sadece `util/proc.py`'de `noqa` ile ve gerekçeyle).
  - `[tool.mypy] strict = true`, `packages = ["uptriage"]`, `mypy_path = "src"`;
    `apt`/`apt_pkg` için `ignore_missing_imports` **sadece** bu iki modül için.
  - `[tool.pytest.ini_options] testpaths = ["tests"]`, `markers = ["sandbox: requires container sandbox"]`.
- **AC:** `python3 -c "import tomllib;tomllib.load(open('pyproject.toml','rb'))"` başarılı.

### T0.2 — Kaynak iskeleti ve `--version`
- **Dosyalar:** `src/uptriage/{__init__,__main__,cli,errors,model,context}.py`, `bin/uptriage`
- **Ayrıntılar:** `bin/uptriage` = repo içinden kurulumsuz çalıştırma için küçük sarmalayıcı
  (`sys.path`'e `src/` ekler, `uptriage.cli.main()` çağırır). `model.py`'de 03 §4'teki enum'lar ve
  dataclass'lar (alanlar tam). `errors.py`'de 03 §10 hiyerarşisi + her birinin exit kodu.
- **AC:** `python3 -m uptriage --version` ve `./bin/uptriage --version` sürümü basar; `exit 0`.
- **Test:** `tests/unit/test_cli_version.py`, `tests/unit/test_model_serialization.py` (to_dict round-trip).

### T0.3 — Güvenli alt süreç ve doğrulama yardımcıları
- **Dosyalar:** `src/uptriage/util/{proc,validate,debver,log,lock}.py`
- **Ayrıntılar:**
  - `proc.run(argv: Sequence[str], *, timeout: float, env_extra: Mapping[str,str] | None = None, check: bool = False) -> ProcResult`:
    `argv[0]` mutlak yol olmalı (değilse `ValueError`), `shell=False`, temiz ortam
    (`PATH=/usr/sbin:/usr/bin:/sbin:/bin`, `LC_ALL=C.UTF-8`, `LANG=C.UTF-8`), stdin `DEVNULL`,
    `timeout` zorunlu. Testlerde enjekte edilebilir bir `Runner` protokolü (gerçek / sahte).
  - `validate.package_name(s)`: `^[a-z0-9][a-z0-9+.\-]+(:[a-z0-9\-]+)?$`;
    `validate.version(s)`: `^[0-9A-Za-z.+~:\-]+$`; apt-get'e gidecek her `pkg=ver` bu iki
    kontrolden geçer.
  - `debver.compare(a, b)`: `apt_pkg.version_compare` (python3-apt), yoksa `dpkg --compare-versions`.
  - `lock.ProcessLock(path)`: fcntl `LOCK_EX|LOCK_NB`, context manager.
- **AC/Test:** `proc` için: göreli yol reddi, timeout, ortam temizliği; `validate` için geçerli/geçersiz tablo
  (enjeksiyon denemeleri: `foo;rm`, `-o`, `foo bar`, boş, `--allow-downgrades`).
- **Yasak:** `os.system`, `shell=True`, `subprocess` doğrudan çağrısı (`util/proc.py` dışında).

### T0.4 — Topluluk ve repo dosyaları
- **Dosyalar:** `README.md` (İngilizce; ne/neden, durum "pre-alpha, read-only", feragat metni 02 §9,
  kurulum = clone + `./bin/uptriage`), `LICENSE` (ADR-006), `CONTRIBUTING.md` (DCO, dev ortamı,
  test, fixture katkısı), `SECURITY.md` (GitHub private vulnerability reporting), `CODE_OF_CONDUCT.md`
  (Contributor Covenant 2.1), `CHANGELOG.md` (Keep a Changelog), `AGENTS.md` (README kurallarının
  kısa özeti + `docs/plan/` linki + doğrulama komutları).
- **AC:** Tüm linkler göreli ve geçerli.

### T0.5 — Geliştirme ortamı ve CI
- **Dosyalar:** `.github/workflows/ci.yml`, `CONTRIBUTING.md` (bölüm), `Makefile` (opsiyonel kısayollar)
- **Ayrıntılar:**
  - Yerel: `python3 -m venv --system-site-packages .venv` (python3-apt erişimi için) →
    `.venv/bin/pip install -e . --group dev` (veya eşdeğeri). **Sistem genelinde pip kurulumu yok.**
  - CI matrisi: `ubuntu-24.04` (amd64) ve `ubuntu-24.04-arm` (arm64); adımlar:
    `sudo apt-get install -y python3-apt python3-venv` (CI runner'ı geçicidir, burada serbest) →
    venv → ruff → mypy → pytest (sandbox marker'ı hariç).
  - Tüm action'lar **commit SHA ile** sabitlenir; `permissions: contents: read`;
    `pull_request` (fork'lardan gelen için secret yok).
  - İkinci iş (job): `ubuntu:26.04` container'ında (mevcutsa) aynı testler — "allowed to fail" başlangıçta.
- **AC:** CI yeşil.

---

## M1 — Keşif ve sınıflandırma (v0.1 / 1. kısım)

### T1.1 — `backends/system.py`
- **Amaç:** Host özetinin (03 §4 `HostSummary`, 03 §5.1) salt okunur toplanması.
- **Ayrıntılar:** Tüm dosya okumaları bir `FsRoot` soyutlaması üzerinden (`root=Path("/")` varsayılan;
  testlerde `tests/fixtures/<senaryo>/root/`). `dgx-release` ayrıştırıcısı adında `SERIAL` geçen
  anahtarları **okuma anında atar**. Çekirdek listesi + modül varlığı + modül dalı + DKMS modül varlığı.
  `nvidia-smi` ve `systemctl get-default` çağrıları `Runner` üzerinden (testte sahte).
- **AC:** Referans GX10 fixture'ında: `vendor=ASUSTeK COMPUTER INC.`, `product=GX10`,
  `driver_branch=595`, `running_kernel=7.0.0-1025-nvidia`, çekirdek/modül tablosu 01 §4 ile birebir.
- **Test:** serial atma testi (fixture'a sahte `DGX_SERIAL_NUMBER` koy, çıktıda/repr'da olmadığını doğrula).

### T1.2 — Profiller ve tespit
- **Dosyalar:** `src/uptriage/profiles/{__init__.py,gb10-dgxos.toml,gb10-ubuntu.toml,generic.toml}`,
  `cli.py` (`profile` komutu)
- **Ayrıntılar:** 04 §3'teki içerik. TOML şema doğrulaması (bilinmeyen anahtar → uyarı, tip hatası → hata).
  Tespit algoritması 04 §3.4. `{codename}`/`{os_version}` yer tutucuları çalışma zamanında doldurulur.
- **AC:** GX10 fixture → `gb10-dgxos` (puan ve sinyaller gösterilir); dgx-release olmayan GB10
  fixture → `gb10-ubuntu`; x86 Ubuntu fixture → `generic`.

### T1.3 — Fixture yakalama ve sanitizasyon araçları
- **Dosyalar:** `tools/capture-fixtures.sh`, `tools/sanitize.py`, `tools/dump-apt-meta.py`,
  `tests/fixtures/README.md`
- **Ayrıntılar:**
  - `capture-fixtures.sh` **yalnızca salt okunur** komutlar çalıştırır (root istemez; `sudo` içermez):
    `apt-get -s dist-upgrade` (LC_ALL=C), `apt-mark showhold`, `apt-cache policy` (yükseltilebilirler + seçili
    NVIDIA paketleri), `dpkg-query -W -f='${Package}\t${source:Package}\t${Version}\t${db:Status-Abbrev}\n'`,
    `/etc/os-release`, `/etc/dgx-release`, DMI (seri olmayan alanlar), `/proc/driver/nvidia/{version,params}`,
    `uname -r`, `/boot/vmlinuz-*` listesi, `/lib/modules/*/kernel/nvidia*` listesi,
    `/etc/apt/sources.list.d/*`, `/etc/apt/preferences.d/*`, `dpkg -S` sahiplikleri, `trusted.gpg.d` listesi,
    `systemctl get-default`, `systemctl is-active dgx-dashboard-admin.service`, OTA reçete **dosya adları ve
    `metadata`/`software` alanları** (paket listesinin tamamı değil), `dump-apt-meta.py` çıktısı.
  - Çıktı: `tests/fixtures/<cihaz>-<tarih>/` altında; ardından `sanitize.py` otomatik çalışır.
  - `sanitize.py`: seri no, UUID (GPU-…, RFC4122), MAC, IPv4/IPv6, hostname, `/home/<user>`, `Requested-By`,
    e-posta adreslerini maskeler; `--check` modu CI'da tüm fixture'ları tarar ve bulgu varsa başarısız olur.
  - NVIDIA OTA reçete JSON'ları **olduğu gibi kopyalanmaz**; testler için şemayı taklit eden **sentetik**
    reçeteler elle yazılır (`tests/fixtures/ota/`).
- **AC:** Referans cihazda betik root'suz çalışır, sistemde hiçbir dosyayı değiştirmez (sadece repo
  içindeki hedef dizine yazar), `sanitize.py --check` temiz.
- **Ek görev:** 01 §8'deki 2026-11-17 anlık görüntüsünden **sentetik** bir fixture
  (`snapshot-2026-11-17`) oluştur: paket adları, sürümler ve origin'ler oradaki tabloya göre.
  Bu fixture belgelenen beklentileri kilitler.

### T1.4 — `backends/apt_meta.py`
- **Ayrıntılar:** 03 §5.2. `AptMetaSource` Protocol: `upgradable() -> list[PackageUpdate]`,
  `installed(name) -> str | None`, `policy_priority(name, version) -> int`, `holds() -> set[str]`,
  `sources() -> list[SourceEntry]`. `PythonAptMetaSource` (gerçek) ve `FixtureAptMetaSource`
  (JSON). `tools/dump-apt-meta.py` gerçek implementasyonu kullanarak fixture JSON'u üretir.
  Kaynak dosyası eşleştirmesi ve `dpkg -S` sahipliği (toplu, önbellekli).
- **AC:** Referans cihazda canlı (salt okunur) çalışır; fixture ile gerçek çıktı alan bazında eşleşir.
- **Yasak:** `apt.Cache().commit()`, `cache.update()`, `open(..., 'w')` ile apt dizinlerine yazma.

### T1.5 — `backends/apt_sim.py`
- **Ayrıntılar:** 03 §5.3'teki komut ve ayrıştırma kuralları. Ayrıştırıcı saf fonksiyon:
  `parse_simulation(stdout: str, stderr: str, exit_code: int) -> SimulationResult`.
- **Test fixture'ları (her biri ayrı dosya):** referans GX10 `dist-upgrade` çıktısı; sentetik:
  `Remv` içeren, kept back içeren, phasing ile ertelenen, NEW_INSTALL içeren, DOWNGRADE içeren,
  `--no-remove` hatası veren, boş (güncelleme yok).
- **AC:** Tüm satır türleri doğru eşleniyor; bilinmeyen satırlar hata vermeden atlanıyor.

### T1.6 — Politika: eşleştiriciler, sınıflandırma, etki, bayraklar, dal tespiti
- **Dosyalar:** `src/uptriage/policy/{matchers,classify,impact}.py`
- **Ayrıntılar:** 04 §2, §4, §5, §6 — kurallar, `rule_id`'ler ve öncelik sırası **birebir**.
  Tüm fonksiyonlar saf (I/O yok); girdi olarak `PackageUpdate`, `Profile`, `Config`, `HostSummary` alır.
- **Testler (zorunlu):**
  - Her `rule_id` için ≥1 pozitif ve ≥1 negatif test.
  - Çoklu origin testleri: `libc6` (security+updates → T2), `nvidia-container-toolkit`
    (CUDA + nvidia.github.io → T1), güvenlik cebinden çekirdek (→ T0 + `security` bayrağı).
  - Tuzak testleri (01 §8): `linux-firmware-amd-graphics` ≠ T0; `nvidia-modprobe`/`nvidia-settings`
    → T1 ve dal kontrolü dışı; `libnvidia-container1` ≠ T0; suite'i olmayan CUDA reposu paketi → label'dan T1.
  - 04 §5 dal regex test tablosunun tamamı.
  - `snapshot-2026-11-17` fixture'ı için katman dağılımı 01 §8 tablosuyla **birebir**.
  - `headless=true` iken `SESSION_RESTART` üretilmediği testi.

### T1.7 — Rapor (text/json), şema, `scan` ve `explain`
- **Dosyalar:** `src/uptriage/report/{text,json}.py`, `report/schema/report.v1.json`, `cli.py`
- **Ayrıntılar:**
  - Metin çıktısı: başlıkta host özeti (profil, cihaz, çekirdek, sürücü+dal+kaynak, vendor izi, headless,
    dashboard), sonra katman başına tablo (paket, eski→yeni, etkiler, kısa neden), sonra özet satırı ve
    önerilen sonraki komut. TTY değilse renk yok; `NO_COLOR` saygısı.
  - JSON: 03 §9 yapısı; testlerde `jsonschema` ile doğrulanır.
  - `scan` (bu aşamada yalnız apt plane), `--tier` filtresi, `--format json`, exit kodları 03 §6.3.
  - `explain <paket>`: 04 §13 formatı.
- **AC:** Referans GX10'da canlı `./bin/uptriage scan` < 5 sn, root istemez, sistemde hiçbir dosya
  değiştirmez; `--format json | python3 -m json.tool` geçerli; exit kodu durumla tutarlı.

---

## M2 — Doctor ve vendor izi (v0.1 / 2. kısım)

### T2.1 — `backends/vendor_ota.py` ve iz hesaplama
- **Ayrıntılar:** 03 §5.5. Sentetik reçetelerle senaryolar: ON_TRACK, AHEAD (referans durumu: kurulu 595,
  reçete 580.178.04), BEHIND, TORN (eşleşme < %70 veya `required_match` tutmuyor), UNKNOWN (dizin yok /
  bozuk JSON), NOT_APPLICABLE (generic profil).
- **Yasak:** `nvidia-spark-ota-check` çağırmak (bu görevde hiç; root'lu `torn-score` entegrasyonu M7'de opsiyonel).

### T2.2 — `backends/locks.py` ve `backends/dashboard.py`
- **Ayrıntılar:** 03 §5.4. `/proc/locks` + inode eşleştirme; kilit sahibi süreç zinciri; Dashboard tespiti.
  Testlerde sahte `/proc` ağacı (`FsRoot`).
- **AC:** Kilit yokken "free"; sahte kilit fixture'ında sahibi PID ve "dashboard-admin" zinciri tespit ediliyor.

### T2.3 — Doctor çatısı ve kontroller
- **Dosyalar:** `src/uptriage/doctor/{catalog.py,checks/*.py}`, `docs/findings/UPT-*.md`
- **Ayrıntılar:** 04 §10'daki tüm bulgular (`UPT-SNAP-001`, `UPT-FW-*` hariç → M7). Her kontrol:
  `check(ctx) -> list[Finding]`, saf mantık + backend verisi. Her bulgu için İngilizce doküman sayfası
  (şablon: What / Why it matters / Evidence example / What to do / False positives).
- **AC (referans GX10 fixture'ı için beklenen bulgu seti):**
  `UPT-DRV-001` (AHEAD), `UPT-DRV-002`, `UPT-DRV-003`, `UPT-DRV-006`, `UPT-KRN-001` (6.11/6.14/6.17-1031 modülsüz;
  6.17-1008 farklı dal), `UPT-KRN-005`, `UPT-KRN-006`, `UPT-REPO-001` (chrome ×2, infisical ×2,
  container toolkit iki kaynak), `UPT-REPO-002` (pipewire-upstream), `UPT-REPO-003` (3 vendor PPA),
  `UPT-REPO-004` (sahipsiz trusted.gpg.d anahtarları), `UPT-REPO-005` (`.dpkg-dist`), `UPT-AUTO-001`,
  `UPT-DASH-001`, `UPT-OEM-001`. `UPT-KRN-004` fixture'daki `apt-get -s autoremove` çıktısına göre.
  Fixture yakalandığı günkü duruma göre farklılık varsa beklenen set gerekçesiyle güncellenir.

### T2.4 — `doctor` komutu
- `--only`, `--severity`, `--format json`; exit 20 sadece CRITICAL bulguda. `scan` JSON'una `findings`
  alanı (opsiyonel `--with-doctor`).

---

## M3 — Plan, gate'ler, preboot → **v0.1.0 sürümü**

### T3.1 — Batch oluşturma ve çözümleme döngüsü
- **Dosyalar:** `src/uptriage/policy/batches.py`
- **Ayrıntılar:** 04 §8 — batch tablosu, site başına üçüncü parti batch'leri, T0 meta'larının bölünmemesi,
  çözümleme döngüsü (en fazla 3 tur). Simülasyon `Simulator` protokolü ile (gerçek: `apt_sim`; test: argv →
  hazır çıktı eşlemesi yapan sahte).

### T3.2 — Gate'ler
- **Dosyalar:** `src/uptriage/policy/gates.py`
- **Ayrıntılar:** 04 §7.2'deki tüm plan gate'leri; her biri `GateResult` (neden + öneri + override bayrağı).
- **Zorunlu senaryo testleri:**
  1. **Forum senaryosu:** kurulu 580 dalı + çekirdek `6.17.0-1021-nvidia` yükseltmesi, eşleşen
     `linux-modules-nvidia-580-open-6.17.0-1021-nvidia` yok, `nvidia-kernel-common-595` çakışması → `G-KMOD` CRITICAL,
     T0 batch bloklu, diğer batch'ler etkilenmez.
  2. Referans durum + CUDA reposundan `nvidia-open 620` çekecek sentetik plan → `G-FOREIGN` + `G-BRANCH` + `G-DKMS`.
  3. `dist-upgrade` kaldırma gerektiren sentetik paket → `G-REMOVE`, kök paket `excluded`.
  4. Dashboard aktif + T0/T1 → `G-PLATFORM-DEFER` (INFO), `--include-platform` ile kalkar.
  5. AHEAD izinde T0 planı → `G-OFFTRACK` WARNING.
  6. `apt` paketinin yükseltmesi → B0'a alınır (`G-SELF`).
  7. T2 paketinin T3 bağımlılığı → bağımlılık açık sürümle B1'e eklenir; T5 bağımlılığı → kök paket hariç (`G-CROSS-TIER-DEP`).

### T3.3 — `plan` komutu
- Root'suz: plan stdout'a; `--save` (root) → `/var/lib/uptriage/plans/<id>.json` + `apt_lists_fingerprint`
  (`/var/lib/apt/lists/*_InRelease` ve `*_Packages*` dosyalarının ad+boyut+mtime'ından sha256).
- Çıktıda: batch'ler (sıra, paketler, etkiler, simülasyon notu), hariç tutulanlar (neden), gate'ler, sonraki komut.

### T3.4 — `preboot`
- **Dosyalar:** `src/uptriage/verify/kernel.py`, `cli.py`
- **Ayrıntılar:** Hedef çekirdek: `/boot/grub/grub.cfg` okunabilirse varsayılan girdi (`GRUB_DEFAULT=0` → ilk
  `menuentry`; `saved` → `/boot/grub/grubenv` `saved_entry`) içindeki `linux /boot/vmlinuz-<k>`; okunamazsa en yüksek
  sürümlü `/boot/vmlinuz-*`. Kontrol: `/lib/modules/<k>/kernel/nvidia-<branch>-open/nvidia.ko*` (veya DKMS yolu)
  mevcut ve dal = current_branch. Sonuç tablosu tüm çekirdekler için gösterilir.
- **AC:** Referans fixture'da varsayılan çekirdek 7.0.0-1025 → OK (exit 0); sentetik "yeni çekirdek modülsüz" → exit 20
  ve "DO NOT REBOOT" mesajı.

### T3.5 — v0.1.0 dokümantasyonu ve sürüm
- `docs/usage.md`, `docs/devices.md` (GX10 doğrulandı; diğerleri "help wanted" + capture betiği talimatı),
  `docs/architecture.md` (03'ün kamuya açık özeti, İngilizce), README güncel.
- Sürüm: `v0.1.0` etiketi, GitHub Release (kaynak arşivi + `SHA256SUMS`), sürüm notları.
- **Not:** Bu sürüm hâlâ "clone + `./bin/uptriage`" ile kullanılır (runtime bağımlılığı olmadığı için yeterli).

---

## M4 — Headless (v0.2)

### T4.1 — State, ek rapor formatları, `report`, `status`
- `scan --write-state` (root): `state.json`, `doctor.json`, `motd.txt` (atomik yazım: geçici dosya + `os.replace`,
  izinler 0644, dizin 0755 root).
- Formatlar: `motd` (≤ 6 satır, ANSI yok), `prometheus` (aşağıdaki metrikler), `oneline`.
- Prometheus metrikleri: `uptriage_updates_pending{tier="..."}`, `uptriage_security_updates_pending`,
  `uptriage_gate_blocked`, `uptriage_reboot_required`, `uptriage_vendor_track{state="..."}` (1/0),
  `uptriage_driver_branch`, `uptriage_findings{severity="..."}`, `uptriage_last_scan_timestamp_seconds`,
  `uptriage_scan_success`. Dosya atomik yazılır (node_exporter yarım dosya okumasın).

### T4.2 — Bildirimler
- **Dosyalar:** `src/uptriage/notify/{base,webhook,ntfy,email}.py`
- Olaylar: `security`, `blocked`, `reboot-required`, `verify-failed` (v0.4), `off-track-change` (iz durumu değişti),
  `reboot-reminder`. Tekrar bastırma: `notify-state.json` (olay anahtarı + içerik özeti + zaman; `min_interval_hours`).
- Webhook: JSON POST (`event`, `host` (profil + cihaz sınıfı, hostname **opsiyonel**, varsayılan kapalı), `summary`, `report_url` yok).
  ntfy: başlık + öncelik eşlemesi. E-posta: `sendmail -t` veya `smtplib` (STARTTLS zorunlu varsayılan).
  Zaman aşımı 10 sn, 1 yeniden deneme; bildirim hatası taramayı başarısız yapmaz (log + exit kodu değişmez).
- `notify test` komutu. Gizli bilgiler `*_file`'dan okunur, loglanmaz.

### T4.3 — systemd birimleri, MOTD, `timer` komutu
- `data/systemd/uptriage-scan.service`: `Type=oneshot`, `ExecStart=/usr/bin/uptriage scan --refresh --write-state --notify --quiet`,
  sertleştirme: `NoNewPrivileges=yes`, `PrivateTmp=yes`, `ProtectHome=read-only`, `ProtectKernelTunables=yes`,
  `ProtectControlGroups=yes`, `RestrictSUIDSGID=yes`, `LockPersonality=yes`, `ProtectSystem=strict`,
  `StateDirectory=uptriage`, `ReadWritePaths=/var/lib/apt/lists /var/cache/apt`
  (+ yapılandırılmışsa prometheus dizini — servis drop-in ile). `Nice=10`, `IOSchedulingClass=idle`.
- `uptriage-scan.timer`: `OnCalendar=daily`, `RandomizedDelaySec=1h`, `Persistent=true`.
- `--refresh` öncesi `G-LOCK` kontrolü; kilit doluysa (örn. Dashboard) tarama mevcut listelerle yapılır ve raporda belirtilir.
- `data/motd/88-uptriage`: POSIX sh, sadece `motd.txt`'yi `cat` eder; dosya yoksa/24 saatten eskiyse uygun tek satır.
- `uptriage timer enable|disable|status <scan|apply|verify>` → `systemctl` çağrıları (testlerde sahte Runner).
- **Yasak (host):** Builder bu birimleri kendi sisteminde etkinleştirmez; sadece sandbox'ta test eder.

### T4.4 — Debian paketi
- **Dosyalar:** `debian/{control,rules,changelog,copyright,install,uptriage.links,...}`
- `Depends: python3 (>= 3.12), python3-apt`; `Recommends: needrestart`; `Suggests: fwupd, snapd, flatpak, dpkg-repack`.
  `Architecture: all`. systemd birimleri paketle gelir ama **etkinleştirilmez** (dh_installsystemd `--no-enable --no-start`).
  `/etc/uptriage/config.toml` conffile (tüm satırlar yorumlu örnek).
- CI: `.deb` derleme + sandbox container'ında `dpkg -i` + `uptriage scan` duman testi + `lintian` (uyarılar raporlanır).

### T4.5 — Headless dokümantasyonu
- `docs/headless.md`: SSH MOTD, timer kurulumu, ntfy örneği, Prometheus/node_exporter örneği, Ansible ile çoklu cihaz
  örneği (`uptriage scan --format json` toplama), NVIDIA Sync / SSH tüneli notu.
- Sürüm `v0.2.0` (+ `.deb` release asset'i).

---

## M5 — Platform dışı uygulama (v0.3)

### T5.1 — Sandbox altyapısı
- **Dosyalar:** `tests/sandbox/Dockerfile`, `tests/sandbox/make_repo.py`, `tests/sandbox/scenarios/*.toml`, `tests/integration/`
- `ubuntu:24.04` imajı + `python3-apt` + `dpkg-dev` + `apt-utils`. `make_repo.py`: senaryo TOML'undan sahte `.deb`'ler
  (`dpkg-deb --build`, boş içerik + control alanları: Depends/Conflicts/Provides/Source/Description) ve birden çok sahte
  repo üretir; her repo için `Release` dosyasında `Origin`/`Label`/`Suite`/`Codename` (Ubuntu-security, Ubuntu-updates,
  "NVIDIA CUDA" flat repo, PPA, üçüncü parti) taklit edilir. `[trusted=yes]` ile yerel `file:` kaynakları.
- Testler sadece `UPTRIAGE_TEST_SANDBOX=1` ve container içindeyken çalışır (`/.dockerenv` veya `container` env kontrolü);
  aksi halde `pytest.skip`.

### T5.2 — Ön uçuş, snapshot, işlem kaydı
- 04 §7.1, §9 adım 1–6; `transactions/<id>/` yapısı 03 §8.

### T5.3 — Batch çalıştırıcı
- 04 §9 adım 8–9: **birebir argv ve ortam**. B0 sonrası yeniden simülasyon; `P-DPKG`; başarısızlıkta kalan batch'ler
  çalışmaz (exit 21). Her batch logu ayrı dosya.

### T5.4 — Rollback arşivi (en iyi çaba)
- 04 §9 adım 7. `history --show <id>` arşivlenen/arşivlenemeyen sürümleri gösterir. **Otomatik rollback yok**;
  dokümanda manuel geri dönüş (`apt-get install ./pkg_oldver.deb` / `dpkg -i`) anlatılır.

### T5.5 — Sonrası kontroller
- `needrestart -b` ayrıştırma, reboot-required, conffile taraması (04 §7.3).

### T5.6 — `apply` komutu ve apply timer'ı
- İnteraktif onay ekranı (batch özeti + gate'ler + etkiler). `--yes` sadece config izin veriyorsa veya interaktif değilse
  ve `--tiers` açıkça verilmişse. `uptriage-apply.service/.timer` (opt-in): `apply --tiers <config> --yes --notify`,
  `G-GPUBUSY` = ertele, reboot asla.

### T5.7 — `history`
### T5.8 — `[[policy.override]]` desteği (config)

- **M5 AC (sandbox senaryoları):** (a) yalnız güvenlik uygulaması başarılı; (b) kaldırma gerektiren paket hariç tutulup
  diğerleri uygulanır; (c) bir üçüncü parti batch'i başarısız (bozuk postinst) → sonraki batch'ler çalışmaz, exit 21,
  dpkg durumu raporlanır; (d) sahte kilit → exit 23; (e) bayat plan → exit 20; (f) conffile değişikliği `confold` ile
  sessiz geçer ve `.dpkg-dist` raporlanır; (g) apt-get argv'si 04 §9 ile birebir (log'dan doğrulanır).
- Sürüm `v0.3.0`.

---

## M6 — Doğrulama ve platform opt-in (v0.4)

### T6.1 — `verify`
- `verify/driver.py`: NVML (ctypes) ve CUDA init (ctypes) kontrolleri (03 §5.10), `/proc/driver/nvidia/version` ↔
  dpkg sürüm eşleşmesi, `UPT-DRV-004` mantığı; `verify/services.py`: `systemctl --failed` farkı (önceki state ile).
  `--deep` (opsiyonel): kullanıcı tanımlı container imajıyla `docker run --rm --gpus all <image> nvidia-smi` (config'te
  imaj belirtilmişse; varsayılan kapalı).
- `uptriage-verify.service` (boot sonrası oneshot, opt-in): `After=multi-user.target nvidia-persistenced.service`;
  başarısızlıkta bildirim + MOTD.

### T6.2 — T0 uygulama yolu
- Sadece interaktif TTY + `--include-platform` + Dashboard varsa ek uyarı. Zorunlu gate'ler: `G-KMOD`, `G-BRANCH`
  (override yalnız `--allow-branch-change` + ikinci onay), `G-DKMS`, `G-FOREIGN`. Uygulama sonrası `P-KMOD`.
- Sandbox: sahte çekirdek + sahte modül paketleriyle (dosya olarak `/lib/modules/<k>/kernel/nvidia-<b>-open/nvidia.ko`
  boş dosya) başarı ve G-KMOD senaryoları.

### T6.3 — `kernels` ve bilinen sağlam çekirdek koruması
- Tablo: çekirdek, imaj paketi, GPU modülü (dal), varsayılan mı, çalışan mı, autoremove adayı mı.
- `--protect-known-good` (root, onaylı): çalışan çekirdek ve bir önceki modüllü çekirdeğin imaj + modül paketlerini
  `apt-mark manual`; yapılan değişiklik `state` içinde kaydedilir; `--unprotect` geri alır. Çekirdek **silmez**.

### T6.4 — Çekirdek postinst kancası (opt-in)
- `data/kernel/zz-uptriage`: `$1` = kver; `uptriage preboot --kernel "$1" --notify --quiet || true` (**asla** non-zero
  dönmez, kurulumu bloklamaz). `uptriage timer enable kernel-hook` benzeri bir alt komutla kurulur/kaldırılır
  (dosyayı `/etc/kernel/postinst.d/`'ye kopyalama/silme; paket tarafından varsayılan kurulmaz).

### T6.5 — Cluster modu
- `policy.cluster = true` → `T0_cluster` desenleri; doctor'da "fabric" paket sürümleri tablosu.

### T6.6 — Masaüstü bildirimi (opsiyonel)
- `notify-send`'i aktif grafik oturumun kullanıcısı olarak çalıştırma (`loginctl` + `runuser -u <user> -- env DBUS_SESSION_BUS_ADDRESS=...`).
  Başarısızsa sessizce atla.

- Sürüm `v0.4.0`.

---

## M7 — Diğer düzlemler ve yönetilen düzeltmeler (v0.5)

### T7.1 — snap (`backends/snap.py`), T4 sınıflandırma, `UPT-SNAP-001`
### T7.2 — flatpak (`backends/flatpak.py`)
### T7.3 — fwupd (`backends/fwupd.py`), FW katmanı, `UPT-FW-001`, `UPT-FW-002` (reçete GUID eşleştirmesi)
### T7.4 — `fix` çatısı + `UPT-DRV-002` pin dosyası (04 §11 doğrulama görevi **zorunlu**) + `--revert`
### T7.5 — (opsiyonel, kayabilir) snap/flatpak için interaktif uygulama (`snap refresh <ad>`, `flatpak update <ref>`);
fwupd uygulaması v1 kapsamı dışında kalabilir (karar 08 AQ-6).
### T7.6 — (opsiyonel) root ile `nvidia-spark-ota-check torn-score`/`installed-name` sonuçlarını kendi hesabımızın yanında gösterme
(**`is-ota-available` asla**).

- Sürüm `v0.5.0`.

---

## M8 — v1.0 sertleştirme

- JSON şeması ve CLI dondurulur (v1 sözleşmesi); kırıcı değişiklik listesi boş olmalı.
- Cihaz matrisi: ≥ 4 OEM doğrulaması (topluluk fixture'larıyla).
- Launchpad PPA yayını (arm64 + amd64, `Architecture: all` paket), imzalı GitHub Release asset'leri (07).
- OpenSSF Scorecard ≥ 7; güvenlik kontrol listesi (06 §5) baştan sona gözden geçirilir.
- Dokümantasyon sitesi (GitHub Pages; araç seçimi 08 AQ-7).
- Sürüm `v1.0.0`.
