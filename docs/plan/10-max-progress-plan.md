# 10 — Maksimum İlerleme Planı (v0.3.0 → v0.4.0)

> Durum: **ONAYLI (2026-12-20)** · Hazırlanma: 2026-12-20 (GMT+03)
> Kaynak kararlar: bakımcı ile 2026-12-20 oturumu. Bu belge, 05'teki görev listesinin
> üstünde duran **yürütme sırası ve durma noktası** planıdır. Görev ayrıntısı 05'te zaten
> varsa (T2.x, T4.x, T5.4, T6.x, T7.x) oraya atıf yapılır, tekrar yazılmaz.

## 1. Başlangıç durumu (2026-12-20, doğrulanmış)

| Konu | Durum | Kanıt |
|---|---|---|
| Canonical çalışma kopyası | `uptriage-public` (origin `github.com/rcnsnr/uptriage`, public) | `git remote -v`, `.codex/memory.md` |
| Eski kopya | `../uptriage` = private archive, **bayat** (v0.2.1 düzeltmesi yok); geliştirme yapılmaz | `diff -rq src` |
| Yayın | `v0.2.0`, `v0.2.1` yayında (2026-12-08, attested `.deb`) | `gh release view v0.2.1` |
| Kalite kapıları | ruff / format / mypy strict (43 dosya) / pytest / sanitize temiz (x86_64 `.venv`) | 2026-12-20 yerel koşum |
| Kapsam boşlukları | `apply/workflow.py` %20, `report/text.py` %16 | `pytest --cov` |
| Eksik milestone'lar | M2 `doctor`, M4 headless, T6.1 `verify`, M7 snap/flatpak/fwupd; `doctor/` ve `notify/` boş | `src/uptriage/` ağacı |
| Bu makine | x86_64, Docker 29 var, **arm64 emülasyonu yok** (binfmt/qemu kayıtlı değil) | `docker run --platform linux/arm64` → exec format error |

## 2. Onaylanmış kararlar (2026-12-20)

| ID | Karar | Not |
|---|---|---|
| ADR-024 | Kapsam **Ubuntu/Debian + NVIDIA** sistemlerine genişler; GB10 birinci sınıf kalır | ADR-015'i genişletir |
| ADR-025 | **AMD/ROCm desteği, önce salt okunur** (scan/plan/doctor/preboot raporu; AMD'ye özgü paketler için apply kapalı) | Donanım doğrulaması sonrası yeniden değerlendirilir |
| ADR-026 | **Bekleme sinyali:** varsayılan çevrimdışı "ilk görülme"; **opt-in** çevrimiçi (yayın tarihi + forum konu sayısı). Varsayılan kapalı; dışarı yalnız sorgulanan sürüm adı gider | ADR-017 (telemetri yok) korunur |
| Süreklilik | GX10 erişimi kesilmeden önce **derin capture + APT durum kapsülü**; tam disk imajı/VM yok | Bkz. A0 |
| Yürütme modu | **Faz A, B ve C yerelde**, görev başına commit; **push / tag / release yok** — bakımcı incelemesinden önce | Durma noktaları "kontrol noktası" olarak işler (§4) |

Bu üç ADR'nin resmî metni A1'de `08-decisions-and-open-questions.md`'ye yazılır.

## 3. Değişmeyen kurallar (her görevde geçerli)

- AGENTS.md sert kuralları: host'u değiştiren komut yok; sistemi değiştiren davranış yalnız Docker
  sandbox'ında (`UPTRIAGE_TEST_SANDBOX=1`); runtime bağımlılığı yok; tüm dış komutlar
  `uptriage.util.proc` üzerinden; her karar `rule_id` + gerekçe taşır; gizlilik (`sanitize --check`).
- 05 §0 Definition of Done her görev için geçerli.
- Commit: Conventional Commits + DCO `Signed-off-by` + görev ID (`[A0]`, `[T2.3]` …).
- Dal düzeni: Faz A+B → yerel `next/v0.3.0` (origin/main'den); Faz C → `next/v0.4.0` (üstüne yığılı).
  `main` origin ile eşit kalır.

### 3.1 Sert durma koşulları (mod ne olursa olsun durulur)

1. Bir ADR ile çelişen kanıt → kod yazılmaz, 08'e açık soru eklenir, görev `blocked`, sonraki bağımsız göreve geçilir.
2. Host değişikliği, `sudo`, qemu/binfmt kurulumu veya kimlik bilgisi gerekmesi.
3. Aynı yaklaşım 3 kez başarısız → yeniden planla, bakımcıya raporla.
4. Push, tag, release, issue/PR açma, dış servise yazma.
5. Dış kaynak belirsizliği (ör. NVIDIA DGX OS repolarına cihazsız erişim, forum API kullanım koşulları) →
   çevrimdışı yedek yol uygulanır, belirsizlik 08'e yazılır.

## 4. Fazlar ve durma noktaları (özet)

```text
Faz A (v0.3 temeli)  ──► 🛑 DN-1: push/PR onayı + GX10 capture ──► Faz B (kapsam genişlemesi, v0.3.0)
                                                                       │
                     ┌─────────────────────────────────────────────────┘
                     ▼
            🛑 DN-2: v0.3.0 tag/release + donanım doğrulaması ──► Faz C (v0.4.0) ──► 🏁 Tek toplu inceleme
```

Seçilen mod "beklemeden devam" olduğundan DN-1 ve DN-2'de **beklenmez**; her birinin "beklemezsek"
yolu varsayılan yoldur. Bakımcı istediği anda bir durma noktasını gerçek durağa çevirebilir.

## 5. Faz A — temel (hedef: v0.3.0'ın altyapısı)

| ID | İş | Dosyalar (ana) | Kabul kriteri (AC) | Test |
|---|---|---|---|---|
| A0 | **Süreklilik araçları:** `tools/apt_capsule.py capture` (GX10'da kullanıcı yetkisiyle, salt okunur dosya okuma): dpkg `status` (Conffiles alanı atılır), `extended_states`, `/etc/apt` (sources, preferences, apt.conf.d, trusted.gpg.d, keyrings; **`auth.conf.d` hariç**), Signed-By ile anılan `/usr/share/keyrings/*`, `os-release`, `dgx-release`, OTA reçeteleri; `--with-lists` ile apt index'leri. Çıktı repo **dışında** (`~/uptriage-capsules/`, 0600 tar.gz) + `capsule.toml` manifest. `tools/capsule/Dockerfile` + `tools/capsule_sim.py` (yalnız container içinde): kapsülü container köküne yerleştirir, `APT::Architecture` override ile **emülasyonsuz** arm64 simülasyonu, isteğe bağlı container içi `apt-get update`, `uptriage scan --format json` çıktısı. Mevcut `capture-fixtures.sh` ile birlikte kullanım rehberi | `tools/apt_capsule.py`, `tools/capsule_sim.py`, `tools/capsule/Dockerfile`, `tests/fixtures/README.md` | Kapsül sanitize kontrolünden geçer (lists hariç, public repo metadata'sı olarak belgelenir); URI kimlik bilgileri temizlenir; `capsule_sim.py` container dışında çalışmayı reddeder; sentetik arm64 kapsülüyle amd64 container'da `scan` JSON üretir | Birim (FsRoot sahte ağaç) + manuel/sandbox duman testi |
| A1 | **Hazırlık + ADR metinleri:** `next/v0.3.0` dalı; ADR-024/025/026'nın 08'e yazımı; AQ listesine bilinmeyenler (NVIDIA repo erişimi, forum API koşulları, amdgpu sysfs `fw_version` okunabilirliği) | `docs/plan/08-…`, `docs/plan/README.md` (yol haritası tablosu) | ADR'ler KABUL olarak, gerekçe + alternatiflerle | Doküman lint |
| A2 | **Test borcu:** `apply/workflow.py`, `report/text.py`, `context.py`, `commands.py` | `tests/unit/…` | workflow ≥ %80, text ≥ %90, toplam ≥ %85 | pytest --cov |
| A3 | **M2 doctor** — 05'teki T2.1–T2.4 (vendor izi, locks/dashboard, bulgu kataloğu, `doctor` komutu) | `src/uptriage/doctor/…`, `backends/locks.py`, `backends/dashboard.py`, `docs/findings/UPT-*.md` | 05 T2.3 AC'si (GX10 fixture bulgu seti) | Birim + golden |
| A4 | **spark-center desenleri (ADR gerektirmeyenler):** `UPT-REL-001` release-upgrade prompt raporu (`/etc/update-manager/release-upgrades`; yalnız rapor, ADR-022); "okunamayan değer = `—` + gerekçe" denetimi; `history --show` içinde rollback arşivindeki `.deb` listesi | `doctor/checks/release.py`, `report/text.py`, `commands.py` | Bulgu ayarı değiştirmez, komut önermez-uygulamaz; bilinmeyen alanlar gerekçesiz görünmez | Birim |
| A5 | **Headless salt okunur kısım** — 05 T4.1: `scan --write-state` (kendi state dizini), `status`, `report`, formatlar `motd` / `prometheus` / `oneline`; MOTD betiği | `src/uptriage/report/…`, `data/motd/88-uptriage` | Atomik yazım, metrik adları 05 T4.1 ile birebir (AQ-14 dondurma) | Birim (tmp state dizini) |

### 🛑 DN-1 — Faz A sonu kontrol noktası

**Bakımcıdan beklenen:** (1) `next/v0.3.0` commit'lerinin incelenmesi ve push/PR onayı; (2) GX10
erişimi sürerken A0 araçlarıyla **en az 2 farklı günde** derin capture + `--with-lists` kapsül alınması
(talimat `tests/fixtures/README.md`); (3) ADR metinlerinin okunması.

**Beklemezsek nasıl devam edilir (varsayılan yol):**

1. Push yapılmaz; Faz A commit'leri yerelde kalır, Faz B aynı dala eklenir.
2. GX10 kapsülü gelene kadar **sentetik kapsül** kullanılır: amd64 container'da `APT::Architecture=arm64`
   ile `ports.ubuntu.com` arm64 index'leri + 2026-11-27 GX10 fixture'ındaki paket kimlikleri. Gerçek
   kapsül gelince sentetik testler gerçek kapsülle değiştirilir (B5).
3. ADR metinleri "KABUL (2026-12-20)" olarak işlenir; bakımcı itiraz ederse ilgili B görevleri
   geri alınabilir tek commit'ler olarak tutulur (her B görevi ayrı commit).

## 6. Faz B — kapsam genişlemesi (hedef: v0.3.0)

| ID | İş | AC | Test |
|---|---|---|---|
| B1 | **GPU yığını soyutlaması:** profil şemasına `[gpu] vendor = nvidia\|amd`, `module_source = prebuilt\|dkms\|inkernel`, vendor'a özgü paket/modül desenleri. Davranış değişmez (saf refactor) | Mevcut tüm testler değişmeden yeşil; GB10 profilleri aynı çıktıyı verir | Birim + golden |
| B2 | **`ubuntu-nvidia` profili:** GB10 dışı NVIDIA tespiti (PCI `0x10de`), prebuilt (`linux-modules-nvidia-*`) vs DKMS dalı, HWE kernel meta takibi, `UPT-SB-001` (Secure Boot açık + DKMS modülü + kayıtlı olduğu doğrulanamayan imza anahtarı; efivars + `/var/lib/shim-signed/mok` okunarak, `mokutil` çağrılmadan), `G-KMOD`'un generic flavor için çalışması | x86_64 fixture'larında doğru profil + bulgular; GB10 regresyonu yok | Birim + sentetik fixture |
| B3 | **AMD profili (salt okunur, ADR-025):** PCI `0x1002` tespiti, amdgpu firmware sürümleri (sysfs `fw_version`, okunamazsa `—` + gerekçe), `linux-firmware` / `amdgpu-dkms` / `repo.radeon.com` origin sınıflandırması; AMD'ye özgü paketler planda **inspect-only** | Strix Halo sentetik fixture'ında profil + bulgular; apply yolu AMD paketlerini reddeder (rule_id ile) | Birim + sentetik fixture |
| B4 | **Yeni gate'ler:** `G-DKMS-BUILD` (hedef kernel için header + DKMS modül uyumu, `/var/lib/dkms` FsRoot ile okunur; NVIDIA ve AMD ortak), `G-FW-KNOWNBAD` (bilinen kötü firmware listesi, kaynak linkli veri dosyası; ilk kayıt: `linux-firmware 20251125` / MES 0x83 / gfx1151) | Her gate pozitif + negatif senaryo; blok gerekçesi kaynak linki içerir | Birim + sandbox |
| B5 | **Kapsül tabanlı simülasyon testleri:** sentetik (sonra gerçek) GX10 kapsülüyle container'da `scan` golden çıktısı; CI'da amd64 job (arch override). Opsiyonel: GitHub `ubuntu-24.04-arm` runner'ı | Golden JSON kararlı; kapsül yokken test atlanır (skip gerekçeli) | Sandbox/CI |
| B6 | **Bekleme sinyali (ADR-026):** çevrimdışı — state'te `first_seen` (aday sürüm ilk görüldüğü tarih); çevrimiçi opt-in — paket havuzu `Last-Modified` + NVIDIA forum konu sayısı; zaman aşımı, önbellek, hiçbir cihaz kimliği gönderilmez; config `[signals] online = false` | Çevrimdışı varsayılan; opt-in kapalıyken sıfır ağ çağrısı (testle kanıtlı); sinyal **bilgilendirir, bloklamaz** | Birim (sahte HTTP) |
| B7 | **Bildirim + timer:** 05 T4.2 (`notify` webhook/ntfy/email) ve T4.3 (systemd birimleri devre dışı gelir, `timer` komutu; testlerde sahte Runner) | Birimler paketle gelir ama etkinleşmez (ADR-012); host'ta hiçbir birim etkinleştirilmez | Birim + sandbox |
| B8 | **v0.3.0 hazırlığı:** CHANGELOG, iki dilli README (konumlanma: "GPU-aware APT update triage for Ubuntu/Debian + NVIDIA and AMD — first-class DGX Spark/GB10"), cihaz matrisi, `docs/headless.md` | DoD + `sanitize --check`; `.deb` yerelde derlenir ve amd64 sandbox'ta duman testi geçer | Paketleme duman testi |

### 🛑 DN-2 — Faz B sonu kontrol noktası

**Bakımcıdan beklenen:** (1) GX10 kapsülü/capture ile B5 golden'ının gerçek veriyle doğrulanması;
(2) mümkünse topluluktan bir NVIDIA x86 ve bir Strix Halo capture'ı (hardware-feedback şablonu);
(3) `v0.3.0` tag + release onayı (**geri alınamaz, public**).

**Beklemezsek nasıl devam edilir (varsayılan yol):**

1. Release adayı yerelde üretilir (`packaging/build_deb.py` + `smoke_deb`), amd64 sandbox'ta doğrulanır;
   **tag atılmaz**, artefaktlar `dist/` altında kalır (gitignore'da).
2. README cihaz matrisinde doğrulanmamış hedefler açıkça "hardware-unverified" işaretlenir.
3. `next/v0.4.0` dalı açılır ve Faz C başlar.

## 7. Faz C — doğrulama ve diğer düzlemler (hedef: v0.4.0)

| ID | İş | AC | Test |
|---|---|---|---|
| C1 | **`rollback` komutu** (ADR-021 en iyi çaba): arşivlenmiş `.deb`'lerden geri dönüş planı → simülasyon → açık onay → uygulama; platform/sürücü için ek onay | Yalnız sandbox'ta uygulanır; simülasyon başarısızsa uygulama yok | Sandbox entegrasyon |
| C2 | **`verify`** — 05 T6.1: güncelleme sonrası GPU doğrulaması (NVIDIA: modül/userspace sürüm eşleşmesi, NVML mismatch tespiti; AMD: amdgpu yüklü + firmware raporu). Gerekli salt okunur komutlar `proc` izin listesine tam argüman biçimiyle eklenir | Komut izin listesi testleri; okunamayan değer `—` + gerekçe | Birim |
| C3 | **snap / flatpak / fwupd raporlama** — 05 T7.1–T7.3; fwupd "firmware doğruluğu" (raporlanan ↔ beklenen sürüm uyuşmazlığı, spark-center deseni). Uygulama yok | Her düzlem yoksa `NOT_APPLICABLE`; fwupd uyuşmazlığı bulgu olarak | Birim + fixture |
| C4 | **Kernel saklama raporu** — 05 T6.3'ün yalnız rapor kısmı (bilinen sağlam kernel önerisi) | Silme/uygulama yok | Birim |
| C5 | **v0.4.0 hazırlığı:** CHANGELOG, iki dilli dokümanlar, yerel RC | DN-2 "beklemezsek" adımlarıyla aynı | Paketleme duman testi |

### 🏁 Son kontrol noktası — tek toplu inceleme

Bakımcıya sunulur: dal başına commit listesi, kapı sonuçları, kapsam, sandbox kanıtları, açık sorular,
önerilen PR bölünmesi (Faz A / Faz B / Faz C) ve tag önerileri. Push/tag yalnız bakımcı onayıyla.

## 8. Riskler

| Risk | Etki | Azaltma |
|---|---|---|
| GX10 erişimi A0 araçları hazır olmadan kesilir | Gerçek veri kaybı | A0 ilk görev; mevcut `capture-fixtures.sh` hemen kullanılabilir |
| NVIDIA DGX OS repoları cihazsız erişilemez | Kapsül index'leri tazelenemez | `--with-lists` ile donmuş index; Ubuntu ports index'leri tazelenebilir |
| Forum API kullanım koşulları/limitleri | ADR-026 çevrimiçi kısmı | Opt-in + önbellek; uygun değilse yalnız `Last-Modified` |
| AMD donanımı yok | Yanlış sınıflandırma | ADR-025 salt okunur; "hardware-unverified" etiketi; topluluk capture'ı |
| Kapsam büyümesi (tek bakımcı) | Takılan teslim | Faz sınırları, görev başına commit, sert durma koşulları |
| Uzun yerel dal birikmesi | İnceleme yükü | Faz başına PR bölünmesi önerisi |

## 9. Model / akıl yürütme önerisi

| İş | Önerilen | Düşük maliyetli alternatif |
|---|---|---|
| A0, A2–A5, B7, C3–C5 (uygulama + test) | Claude Opus, orta | Claude Sonnet, orta |
| A1 ADR metinleri, B1 soyutlama, B4 gate'ler, B6, C1 rollback | Claude Opus, yüksek | — (güvenlik kritik; düşürülmez) |
| Doküman çevirisi, CHANGELOG | Claude Sonnet, düşük | — |
