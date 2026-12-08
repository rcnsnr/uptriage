# 07 — Açık Kaynak Yayını ve Topluluk

## 1. Lisans (ADR-006 — KABUL)

| Seçenek | Artı | Eksi |
|---|---|---|
| **Apache-2.0 (önerilen)** | Açık patent lisansı; madde 6 ticari marka hakkı vermediğini açıkça söyler (NVIDIA/OEM markalarını andığımız için uygun); kurumsal kullanıcılar için tanıdık | GPL-2.0-*only* ile uyumsuz — ancak `python3-apt` **GPL-2+** ("or later") olduğundan GPL-3 üzerinden uyumlu birleşim mümkün; ayrıca python3-apt ile birlikte dağıtılmıyor, sistem bağımlılığı |
| MIT | En basit, en geniş uyumluluk | Patent maddesi yok |
| GPL-3.0-or-later | apt ekosistemindeki araçlarla (unattended-upgrades GPL) aynı ruh | Bazı kurumlar için benimseme engeli |

Öneri: **Apache-2.0** + katkılar için **DCO** (`Signed-off-by`), CLA yok. (Bu bir hukuki görüş değildir;
nihai karar kullanıcınındır.)

## 2. GitHub repo ayarları (kullanıcı yapar — builder repo ayarlarını değiştirmez)

Repo: `https://github.com/rcnsnr/uptriage`

- Açıklama: "GPU-aware update triage for NVIDIA DGX Spark and GB10-based systems — classify, gate and safely apply updates (desktop & headless)."
- Topic'ler: `dgx-spark`, `gb10`, `nvidia`, `ubuntu`, `apt`, `update-manager`, `headless`, `sysadmin`, `arm64`, `cuda`.
- Private vulnerability reporting: **açık**. Discussions: **açık** (Q&A, Device reports, Ideas).
- `main` için branch protection önerisi: PR zorunlu, CI job'ları (`lint`, `unit`, `sanitize`) zorunlu, DCO kontrolü.
- Etiketler: `tier:T0`…`tier:FW`, `area:scan|doctor|plan|apply|headless|packaging`, `device:<oem>`, `finding:<ID>`,
  `good first issue`, `help wanted`, `needs-fixture`, `safety` (GPU kırılma riski taşıyan her şey).

## 3. Sürümleme ve uyumluluk sözleşmesi

- **SemVer.** 0.x boyunca CLI/JSON kırıcı değişikliklere izin var ama her biri CHANGELOG'da `BREAKING` olarak işaretlenir.
- JSON şeması ayrı sürümlü: `uptriage.report/v1`. v1 içinde sadece geriye uyumlu eklemeler.
- Exit kodları (03 §6.3) v0.1'den itibaren **sabit** kabul edilir (headless otomasyonlar buna dayanır).
- `rule_id`, `gate_id`, `finding_id` değerleri bir kez yayınlandıktan sonra **yeniden kullanılmaz**; kaldırılan ID "deprecated" olarak dokümanda kalır.
- Yol haritası: README §4 / 05.

## 4. Dağıtım

| Kanal | Sürüm | Not |
|---|---|---|
| `git clone` + `./bin/uptriage` | v0.1+ | Runtime bağımlılığı olmadığından yeterli; salt okunur özellikler için ideal |
| `.deb` (GitHub Releases, `Architecture: all`) | v0.2+ | `sha256sum -c SHA256SUMS` + imza doğrulaması; kurulum: `sudo apt install ./uptriage_<ver>_all.deb` |
| Launchpad PPA | v1.0 | noble + ardılı; `Architecture: all` |
| PyPI | Kapsam dışı | python3-apt PyPI'da sağlıklı değil |

İmzalama: GitHub Actions'ta **artifact attestations** (build provenance) + Sigstore keyless imza (`cosign sign-blob`)
veya bakımcının GPG anahtarı (08 AQ-8). README'de `curl | bash` tarzı kurulum **önerilmez**.

## 5. Dokümantasyon (çift dilli: İngilizce varsayılan + Türkçe `-tr`, `docs/`)

**Dil kuralı (AQ-1 çözümü, 2026-11-27):** Her kullanıcı dokümanı iki dilde sunulur. Canonical
sürüm **İngilizce** ve soneksiz dosya adını taşır (`README.md`, `docs/usage.md`); Türkçe çeviri
aynı adla `-tr` sonekiyle yanında durur (`README-tr.md`, `docs/usage-tr.md`). İngilizce dosya
her zaman önce yazılır/güncellenir; Türkçe çeviri "best effort" olarak takip eder ve başında
"İngilizce sürüm esastır" notu taşır. Kod, CLI çıktıları, commit mesajları ve issue/PR şablonları
yalnızca İngilizce'dir (ADR-016). Türkçe çeviriler v0.1 için zorunlu değildir; `README-tr.md`
önceliklidir, gerisi v0.x içinde tamamlanır.

| Sayfa | İçerik |
|---|---|
| `README.md` | Tek cümlelik tanım; "Why" (kör full-upgrade'in GB10'da GPU'yu bozabildiğini gösteren forum kanıtı, vendor izi kavramı); Quick start (salt okunur); örnek çıktı; güvenlik modeli ("what uptriage never does"); desteklenen cihazlar; headless; FAQ kısa; katkı; feragat |
| `docs/usage.md` | Tüm komutlar, seçenekler, exit kodları |
| `docs/headless.md` | Timer, MOTD, bildirimler, Prometheus, Ansible |
| `docs/configuration.md` | Tüm config anahtarları (03 §7) |
| `docs/safety-model.md` | Katmanlar, gate'ler, apply tekniği (Dashboard ile aynı apt çağrısı), asla yapılmayanlar |
| `docs/devices.md` | Cihaz matrisi + DMI/dgx-release değerleri + doğrulayan katkıcı + tarih |
| `docs/findings/UPT-*.md` | Her doctor bulgusu |
| `docs/faq.md` | "Dashboard'un yerine mi geçiyor?" (hayır), "Sürücümü 580'e döndürmeli miyim?" (araç karar vermez), "Neden hold kullanmıyor?", "Neden Python?" |
| `docs/architecture.md`, `docs/design-decisions.md` | 03 ve 08'in kamuya açık İngilizce özetleri |

**Plan dokümanlarının yayınlanması (AQ-1 çözümü):** `docs/plan/` dizini şu an Türkçe. Çözüme göre canonical sürüm
İngilizce olmalı: v0.1 öncesi zorunlu değil, ancak v1.0'a kadar her plan dosyasının İngilizce sürümü soneksiz ada,
mevcut Türkçe dosyalar `-tr` sonekine taşınarak (ör. `01-research-findings.md` EN + `01-research-findings-tr.md` TR)
çift dilli hale getirilir. Geçiş döneminde Türkçe dosyalar oldukları yerde kalabilir; yeni yazılan kullanıcı
dokümanları (`README.md`, `docs/usage.md`…) baştan İngilizce yazılır. `docs/architecture.md` +
`docs/design-decisions.md` v0.1 ile birlikte İngilizce yayınlanır.

## 6. Topluluk ve benimseme

- **Duyuru (v0.1 sonrası):** NVIDIA Developer Forums "DGX Spark / GB10" kategorisi — vurgu: salt okunur, gerekçeli
  rapor, forumdaki "apt upgrade broke my driver" vakasını önleyen `preboot`/gate kontrolü. Pazarlama dili değil, teknik
  ve mütevazı; herhangi bir vendor ile bağlantı iddiası yok.
- **Cihaz doğrulama kampanyası:** Her OEM için bir "help wanted: verify on <OEM model>" issue'su; capture betiği talimatı;
  doğrulayan katkıcılar `docs/devices.md`'de anılır.
- **Issue şablonları:** `bug.yml` (uptriage sürümü, profil, `uptriage scan --format json` çıktısı — sanitize edilmiş),
  `device-report.yml` (OEM, model, DMI alanları, `dgx-release` (seri olmadan), capture arşivi), `finding-proposal.yml`
  (gözlem, kanıt, önerilen kontrol), `feature.yml`.
- **PR şablonu:** 05 §0 Definition of Done kontrol listesi + "Bu değişiklik T0 davranışını etkiliyor mu?" sorusu.
- **Yönetişim:** tek bakımcı (repo sahibi) ile başlar; `CODEOWNERS`; `safety` etiketli PR'lar en az bir gerçek cihaz
  doğrulaması olmadan birleştirilmez.

## 7. v0.1.0 yayın kontrol listesi

- [ ] 05 M0–M3 tüm AC'ler sağlandı
- [ ] Referans cihazda manuel QA (06 §9) geçti
- [ ] README, usage, devices, findings sayfaları güncel; feragat metni var
- [ ] `CHANGELOG.md` 0.1.0 bölümü
- [ ] LICENSE (ADR-006 kararı) eklendi
- [ ] `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` var
- [ ] Tag `v0.1.0`, GitHub Release + `SHA256SUMS`
- [ ] Repo ayarları (§2) kullanıcı tarafından yapıldı
