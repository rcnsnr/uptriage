# uptriage — Geliştirme Planı (DRAFT v0.1)

> Durum: **ONAYLI (2026-11-27).** Tüm ADR'ler KABUL durumunda (08). Bu dizindeki dokümanlar,
> planlama aşamasında yapılan araştırmanın, sistem bulgularının ve tasarım kararlarının tek
> doğruluk kaynağıdır (single source of truth). Implementasyon bir "builder" model tarafından
> aşama aşama yürütülecektir.
>
> Hazırlanma tarihi: 2026-11-17 · Onay: 2026-11-27 · Referans cihaz: ASUS Ascent GX10 (GB10, DGX OS 7, Ubuntu 24.04.5, arm64)

## 1. uptriage nedir? (tek paragraf)

`uptriage`, NVIDIA GB10 tabanlı sistemler (NVIDIA DGX Spark Founders Edition, ASUS Ascent GX10
ve diğer OEM varyantları) için **GPU yığınının farkında olan bir güncelleme triyaj aracıdır**.
apt, snap, flatpak ve fwupd'deki tüm bekleyen güncellemeleri keşfeder, **kaynağa (origin)** göre
risk katmanlarına ve **etkiye** göre (servis yeniden başlatma, reboot, …) sınıflandırır,
kör `apt full-upgrade`'in GPU sürücüsünü/çekirdek modülünü bozabileceği durumları
**güncelleme yapılmadan önce** tespit eden güvenlik kapıları (gates) uygular, ve güvenli kısmı
kontrollü şekilde uygular. Masaüstü kullanıcıları kadar **headless** (SSH ile yönetilen,
ekransız) kullanıcılar için zamanlanmış tarama, MOTD özeti, Prometheus metrikleri ve
bildirimler sunar. NVIDIA'nın DGX Dashboard'unun **yerine geçmez, onu tamamlar**.

## 2. Doküman haritası

| # | Dosya | İçerik |
|---|---|---|
| 01 | [01-research-findings.md](01-research-findings.md) | Referans sistemde yapılan tüm incelemeler, kanıtlar, benzer projeler, topluluk/forum kanıtları, önceki tasarım turlarındaki düzeltmeler |
| 02 | [02-product-scope.md](02-product-scope.md) | Vizyon, hedef kullanıcılar (persona), desteklenen cihazlar, kapsam / kapsam dışı, başarı ölçütleri, isim ve marka kuralları |
| 03 | [03-architecture.md](03-architecture.md) | Teknoloji yığını, bileşenler, veri modeli, CLI, konfigürasyon, dosya/dizin yerleşimi, çalışma zamanı yolları |
| 04 | [04-policy-engine.md](04-policy-engine.md) | Risk katmanları (T0–T5, FW), etki sınıfları, sınıflandırma kuralları, güvenlik kapıları (gates), batch sıralaması, GB10 profili, doctor bulgu kataloğu |
| 05 | [05-implementation-phases.md](05-implementation-phases.md) | Builder'ın takip edeceği milestone'lar ve görevler; her görev için dosyalar, kabul kriterleri, testler, yasaklar |
| 06 | [06-testing-quality-security.md](06-testing-quality-security.md) | Test stratejisi, fixture'lar, sandbox, CI, kod kalitesi, aracın kendi güvenliği, gizlilik |
| 07 | [07-oss-release-community.md](07-oss-release-community.md) | Lisans, repo hijyeni, paketleme ve dağıtım, sürümleme, dokümantasyon, topluluk ve cihaz matrisi |
| 08 | [08-decisions-and-open-questions.md](08-decisions-and-open-questions.md) | Karar kayıtları (ADR — tümü KABUL), açık sorular, riskler |
| 10 | [10-max-progress-plan.md](10-max-progress-plan.md) | Maksimum ilerleme planı (v0.3.0 → v0.4.0): fazlar, durma noktaları, "beklemezsek" yolları |

Okuma sırası builder için: **README → 08 → 02 → 03 → 04 → 05 → 06 → 07 → 01** (01 referans/kanıt
dokümanıdır; bir kuralın "neden"ini merak ettiğinde oraya dön).

## 3. Builder model için temel kurallar (ZORUNLU)

Bu kurallar her görevde geçerlidir. Bir görev metni bu kurallarla çelişirse **kurallar kazanır**
ve çelişki 08 dosyasındaki "Açık sorular" bölümüne yazılır.

1. **Sırayı bozma.** Görevler 05 dosyasındaki sırayla yapılır. Bir görevin kabul kriterlerinin
   tamamı sağlanmadan sonraki göreve geçilmez. Her görev ayrı bir commit (veya PR) olur.
2. **Host sistemde durum değiştiren komut çalıştırma.** Geliştirme makinesinde (referans GX10
   dahil) şunlar **yasaktır**: `apt-get`/`apt` ile `-s`/`--simulate` olmadan kurulum/güncelleme/
   kaldırma, `apt-get update` (root gerektirir, kullanıcının sistemi), `dpkg -i/-r/-P`,
   `apt-mark`, `snap refresh/install/remove`, `flatpak update/install`, `fwupdmgr update/install/
   upgrade/refresh`, `systemctl enable/start/stop` (uptriage birimleri dahil), `/etc` altına
   yazma, `sudo` ile herhangi bir şey, `nvidia-spark-ota-check is-ota-available`. Bu tür davranışlar
   **sadece** 06 dosyasında tanımlanan container sandbox'ında ve `UPTRIAGE_TEST_SANDBOX=1`
   ortam değişkeni varken test edilir.
3. **Runtime bağımlılığı ekleme.** Çalışma zamanı bağımlılıkları yalnızca: Python ≥ 3.12 standart
   kütüphanesi + sistem paketi `python3-apt`. Başka hiçbir PyPI paketi runtime'a eklenmez.
   Geliştirme araçları (pytest, ruff, mypy) sadece dev bağımlılığıdır.
4. **Kararları yeniden tartışma.** 08 dosyasındaki tüm ADR'ler KABUL durumundadır ve
   değiştirilmez. Bir ADR'nin yanlış olduğuna dair kanıt bulunursa kod yazılmaz; durulur,
   08'e soru olarak yazılır ve bakımcı kararı beklenir.
5. **Her karar açıklanabilir olmalı.** Her sınıflandırma, her gate ve her doctor bulgusu,
   kullanıcıya gösterilebilir bir `reason` (neden) metni ve makine-okunur bir `rule_id` taşır.
   "Sessiz" karar yoktur.
6. **Varsayılan salt okunur.** Root gerektiren ve sistemi değiştiren her eylem: açık bir alt
   komut + açık onay (interaktif `y/N` veya konfigürasyonda izin + `--yes`) gerektirir.
7. **Gizlilik.** Fixture'lara, loglara, örnek çıktılara seri numarası, GPU UUID, MAC adresi,
   hostname, kullanıcı adı **girmez**. 06 dosyasındaki sanitizasyon kuralları uygulanır.
8. **Dil.** Kod, tanımlayıcılar, CLI çıktısı, log mesajları, commit mesajları ve issue
   şablonları **İngilizce** yazılır. Kullanıcı dokümantasyonu **çift dilli**dir: canonical
   İngilizce soneksiz ada sahiptir (`README.md`), Türkçe çeviri `-tr` sonekiyle yanında durur
   (`README-tr.md`) — önce İngilizce yazılır (AQ-1 çözümü, 07 §5). Plan dokümanlarının
   İngilizce'ye taşınması ayrı bir iş kalemidir, implementasyonu bloklamaz.
9. **Belirsizlikte dur.** Plan bir konuda sessizse veya iki bölüm çelişiyorsa, tahmin etme;
   08 dosyasına soru ekle, ilgili görevi "blocked" işaretle ve bir sonraki bağımsız göreve geç.

## 4. Sürüm yol haritası (özet)

> 2026-12-20: v0.2.0 ve v0.2.1 yayınlandı; ilk sürümlerde salt okunur tarama ile açık onaylı
> `apply` birlikte geldi (CHANGELOG). v0.3.0 ve v0.4.0'ın içeriği ve sırası
> [10-max-progress-plan.md](10-max-progress-plan.md) ile yeniden tanımlandı; aşağıdaki tablo onu
> özetler.

| Sürüm | Tema | Sistemi değiştirir mi? |
|---|---|---|
| v0.1–v0.2 (yayında) | `scan`, `explain`, `profile`, `plan`, `preboot`, `history`, TUI ve platform dışı katmanlar için açık onaylı `apply` | Evet (opt-in) |
| v0.3.0 | Faz A + B: APT durum kapsülü, `doctor`, headless salt okunur çıktılar (MOTD/Prometheus/state), Ubuntu/Debian + NVIDIA ve salt okunur AMD profilleri (ADR-024/025), DKMS/firmware gate'leri, bekleme sinyali (ADR-026), bildirim + devre dışı gelen timer | Hayır (yeni işlevler salt okunur veya yalnız kendi state dosyaları) |
| v0.4.0 | Faz C: `rollback` (en iyi çaba), `verify` (GPU doğrulama), snap / flatpak / fwupd raporlama, çekirdek saklama raporu | Evet (`rollback`, opt-in) |
| v0.5 | Platform (T0) için opt-in uygulama, yönetilen düzeltmeler (pin dosyası), snap/flatpak sınırlı uygulama | Evet (opt-in) |
| v1.0 | Kararlı JSON şeması, kararlı CLI, cihaz matrisi, .deb + PPA dağıtımı | — |

Detaylar: [05-implementation-phases.md](05-implementation-phases.md).
