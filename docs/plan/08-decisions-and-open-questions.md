# 08 — Kararlar (ADR), Açık Sorular ve Riskler

Durumlar: **KABUL** (değiştirilmez) · **ÖNERİ — onay bekliyor** (builder önerilen varsayılanla ilerler, aksi
kanıt bulursa durur) · **AÇIK** (karar verilmeden ilgili görev başlamaz).

> 2026-11-27: ADR-001…006 ve ADR-012 kullanıcı tarafından **onaylandı** (KABUL). Aynı oturumda
> ADR-022 eklendi; AQ-1 ve AQ-3 çözüldü.
>
> 2026-12-20: ADR-024, ADR-025 ve ADR-026 bakımcı tarafından **onaylandı** (KABUL); yürütme sırası
> [10-max-progress-plan.md](10-max-progress-plan.md). AQ-16…AQ-18 eklendi.

## 1. Karar kayıtları

| ADR | Karar | Durum | Gerekçe / Kanıt | Değerlendirilen alternatifler |
|---|---|---|---|---|
| ADR-001 | Uygulama dili **Python ≥ 3.12** | KABUL | Hedef cihazda hazır (3.12.3); python3-apt ile apt'nin kendi politika/çözümleyicisine doğrudan erişim; NVIDIA'nın kendi OTA aracı da Python | Go/Rust: tek binary avantajı, ama libapt erişimi yok (CLI ayrıştırma veya cgo/FFI gerekir), arm64 derleme/dağıtım yükü |
| ADR-002 | apt erişimi: **python3-apt (metadata) + `apt-get -s` (simülasyon)** | KABUL | python-apt origin/label/suite/kaynak paket/öncelik verir; `apt-get -s` apt-get'in gerçek davranışını (phasing, kept-back, kaldırma) birebir yansıtır | Yalnız python-apt (phasing/CLI davranış farkı riski); yalnız CLI ayrıştırma (metadata zayıf) |
| ADR-003 | **Sıfır runtime bağımlılığı** (stdlib + python3-apt) | KABUL | Root çalışan araçta tedarik zinciri yüzeyi; kurulumsuz `./bin/uptriage` kullanımı | rich/click/pydantic vb. (daha hoş CLI, ama bağımlılık) |
| ADR-004 | Konfigürasyon ve profiller **TOML** (`tomllib`) | KABUL | stdlib, okunabilir | YAML (stdlib'de yok), JSON (yorum yok), INI (yetersiz) |
| ADR-005 | Dağıtım: clone (v0.1) → **.deb** (v0.2) → PPA (v1.0); PyPI yok | KABUL | Hedef kitlenin doğal kurulum yolu; python3-apt PyPI'da sağlıklı değil | pipx, snap (classic confinement gerekir), PyPI |
| ADR-006 | Lisans **Apache-2.0** + DCO | KABUL | 07 §1 | MIT, GPL-3.0-or-later |
| ADR-007 | **`apt-mark hold` kullanılmaz** (önerilmez, uygulanmaz) | KABUL | Sürücü paketleri `noble-security`'den geliyor; hold güvenlik yamalarını engeller (01 D-3) | hold tabanlı araçlar (update_nvidia vb.) |
| ADR-008 | Ubuntu sürücüsüne **dal pin'i konmaz**; dal değişimi simülasyon kapısıyla (`G-BRANCH`) yönetilir | KABUL | Pin, vendor/Canonical geçişlerini engelleyip sistemi yarım bırakabilir (01 D-8); `nvidia-driver-pinning-*` priority 1000 ile sürüm düşürür (01 K-2) | `595.*` pin, NVIDIA pinning paketi |
| ADR-009 | **Geçiş (transitional) sürücü meta paketleri silinmez/silinmesi önerilmez** | KABUL | Canonical'ın dal geçiş kanalı; Dashboard adıyla güncelliyor (01 §3.2–3.3) | Temizlik |
| ADR-010 | Test stratejisi: **saf politika + fixture (FsRoot, sahte Runner) + container sandbox**; host'ta durum değiştiren test yok | KABUL | 06 §1 | Gerçek sistemde test (kabul edilemez risk) |
| ADR-011 | **Dashboard ile uyum:** aynı apt çağrı tekniği (`--only-upgrade --no-remove`, açık sürümler, confdef/confold, batch); Dashboard varken T0/T1 ona bırakılır; asla eşzamanlı çalışılmaz | KABUL | 01 K-3, NVIDIA dokümanı | Dashboard'u yok saymak; Dashboard'un yerine geçmek |
| ADR-012 | Paket kurulumunda **timer'lar etkin değil**; `uptriage timer enable ...` ile açılır. MOTD betiği kurulur ama state yoksa sessizdir | KABUL | Vendor `Update-Package-Lists "0"` tercihine saygı; güvenli varsayılan (02 İ-3) | Scan timer'ını varsayılan açmak (daha iyi headless deneyimi ama sürpriz) |
| ADR-013 | **T0 (platform) ve firmware asla otomatik uygulanmaz**; T0 sadece interaktif TTY + açık bayrak | KABUL | GPU kırılma riski (01 §9 forum), dal = davranış değişimi (01 §3.5) | — |
| ADR-014 | **İlk sürüm (v0.1) tamamen salt okunur** | KABUL | Güven önce (02 İ-1) | — |
| ADR-015 | Kapsam: **GB10 ailesi (tüm OEM'ler)**, profil tabanlı mimari; genel Ubuntu+NVIDIA v1 dışı ama engellenmez | KABUL | Kullanıcı hedefi; OEM'ler aynı yazılım yığınını çalıştırıyor | Sadece ASUS; genel araç |
| ADR-016 | Kamuya açık her şey (kod, CLI, docs, commit) **İngilizce**; plan dokümanları Türkçe | KABUL | Dünya çapında kitle | — |
| ADR-017 | **Telemetri yok** | KABUL | 06 §6 | Opt-in anonim istatistik |
| ADR-018 | Vendor OTA reçeteleri **JSON olarak doğrudan okunur**; `nvidia-spark-ota-check is-ota-available` **asla** çağrılmaz | KABUL | Yan etki: apt-get update + kendini güncelleme (01 §3.4) | Aracı her zaman çağırmak (root + yan etki) |
| ADR-019 | Sınıflandırma **origin/label/suite + kaynak paket + profil desenleri** ile; isim regex'i tek başına kullanılmaz | KABUL | 01 D-4, §8 tuzakları | ATPspy tarzı isim tabanlı |
| ADR-020 | **Otomatik reboot yok** (v1) | KABUL | Kullanıcı/iş yükü kontrolü; headless'ta bildirim yeterli | Bakım penceresinde opsiyonel reboot (v1 sonrası değerlendirilebilir) |
| ADR-021 | Rollback **en iyi çaba** (.deb arşivi + yedek çekirdek); otomatik rollback yok | KABUL | ext4, snapshot yok; eski sürümler arşivden düşer (01 D-5) | Dosya sistemi snapshot'ı (btrfs/LVM gerekir) |
| ADR-022 | **Dağıtım (release) yükseltmesi asla otomatik/araç tarafından uygulanmaz; yalnızca kullanıcının açık talebiyle, araç dışında yapılır.** uptriage yeni Ubuntu/DGX OS sürümünü en fazla **raporlar**; `do-release-upgrade`'i ne zamanlanmış görevle ne interaktif komutla çalıştırır, teklif dahi etmez. Paket uygulamasında `dist-upgrade`/`full-upgrade` hiçbir modda kullanılmaz (gerçek); `-s` simülasyonu salt okunur olduğundan izinlidir | KABUL | Kullanıcı talimatı 2026-11-27: "dist-upgrade konusu manuel kullanıcı tarafından talep edilmeli, her yeni distro versiyon geçişinde otomatik olmamalı". DGX OS'un kendi OTA takvimi Ubuntu sürüm takviminden farklıdır; kör sürüm geçişi vendor izini kırar (01 §3.4 K-4) | do-release-upgrade sarmalayıcısı; bakım penceresinde otomatik sürüm geçişi |
| ADR-023 | **TUI ana arayüz**; kullanıcı etkileşimli terminal arayüzüyle triage yapar. TUI `textual` ile yazılır ve **kurulum öncesinde kullanıcıya açıkça bildirilir** (paket açıklaması + README + textual'sız çalıştırmada hata mesajı). Revize ADR-003: sıfır bağımlılık yalnızca **çekirdek motor** için geçerlidir — textual isteğe bağlıdır, `.deb` paketinde `Recommends:` (Depends değil); textual yoksa CLI/JSON tam fonksiyonel kalır, yalnızca `uptriage tui` kullanılamaz | KABUL | Kullanıcı kararı 2026-11-28. Triage doğası gereği seçim işidir; etkileşimli işaretleme/gezinme deneyimi iyileştirir. CLI + JSON otomasyon için ana arayüz olarak korunur | curses ile sıfır bağımlılıklı TUI; TUI'siz yalnız CLI |
| ADR-024 | **Kapsam Ubuntu/Debian + NVIDIA sistemlerine genişler; GB10 ailesi birinci sınıf kalır.** ADR-015'i genişletir (geçersiz kılmaz): GB10 profilleri, OTA izi ve Dashboard uyumu aynen korunur; GB10 dışı NVIDIA makineleri (PCI vendor `0x10de`) yeni bir `ubuntu-nvidia` profiliyle tanınır. Sürücü kaynağı profil verisidir: Ubuntu'nun önceden derlenmiş modülleri (`linux-modules-nvidia-*`), DKMS veya çekirdek içi. Yeni profiller ilk sürümde "hardware-unverified" olarak işaretlenir | KABUL (2026-12-20) | Bakımcı kararı 2026-12-20. Politika motoru zaten profil tabanlı (04 §3); GPU yığını riskleri (dal değişimi, modül/çekirdek uyumu, NVML mismatch) GB10'a özgü değildir; ADR-015 genel Ubuntu+NVIDIA'yı "engellenmez" diye bırakmıştı | Yalnız GB10'da kalmak (kitle dar, kodun genelliği kullanılmaz); her NVIDIA makinesini GB10 profiliyle eşlemek (yanlış sınıflandırma riski) |
| ADR-025 | **AMD/ROCm desteği önce salt okunur.** AMD GPU (PCI vendor `0x1002`) sistemlerde `scan`, `plan`, `doctor` ve `preboot` raporları üretilir; AMD'ye özgü paketler (`amdgpu-dkms`, `repo.radeon.com` kökenli, `linux-firmware` AMD bölümü) planda **inspect-only** kalır ve `apply` bunları `rule_id` ile reddeder. Okunamayan firmware değeri `—` + gerekçe ile gösterilir. Gerçek donanımda doğrulama sonrası yeniden değerlendirilir | KABUL (2026-12-20) | Bakımcı kararı 2026-12-20. Bakımcının AMD donanımı yok; yanlış "güvenli" sınıflandırma riskinin (R-10) etkisi rapor modunda sınırlı kalır. Strix Halo topluluğunda `linux-firmware` regresyonları belgelenmiş (B4 `G-FW-KNOWNBAD`) | AMD'yi tamamen dışarıda bırakmak; donanım doğrulaması olmadan apply'ı açmak |
| ADR-026 | **Bekleme sinyali: varsayılan çevrimdışı, çevrimiçi kısmı opt-in.** Varsayılan: state'te her aday sürümün "ilk görülme" tarihi (`first_seen`), ağ çağrısı yok. Opt-in (`[signals] online = true`, varsayılan `false`): paket havuzu `Last-Modified` başlığı ve NVIDIA forumunda sürüm adına ait konu sayısı; zaman aşımı + önbellek. Dışarı **yalnızca sorgulanan paket/sürüm adı** gider; cihaz kimliği, hostname veya kurulu paket listesi gönderilmez. Sinyal **bilgilendirir, bloklamaz** (gate değildir) | KABUL (2026-12-20) | Bakımcı kararı 2026-12-20. "Yeni sürüm birkaç gün beklesin" pratiği forum kanıtlarıyla destekleniyor (01 §9); ADR-017 (telemetri yok) korunur çünkü veri cihaz hakkında değil, kamuya açık sürüm hakkındadır ve kullanıcı açmadıkça ağ kullanılmaz | Varsayılan çevrimiçi sinyal (gizlilik/sürpriz ağ trafiği); sinyali gate yapmak (güvenlik yamasını geciktirme riski); hiç sinyal yok |

## 2. Açık sorular

| ID | Soru | Önerilen yanıt / nasıl çözülür | Engellediği görev |
|---|---|---|---|
| AQ-1 | Türkçe plan dokümanları public repoda kalsın mı? | **ÇÖZÜLDÜ (2026-11-27):** Tüm kullanıcı dokümantasyonu **çift dilli**: İngilizce varsayılan dosya adı (`README.md`, `docs/usage.md`, …), Türkçe çeviri `-tr` sonekiyle yanında (`README-tr.md`, `docs/usage-tr.md`, …). Plan dokümanları da aynı kurala tabi: İngilizce sürüm canonical, Türkçe `-tr` ile (çeviri v0.1 öncesi zorunlu değil, sonraki milestone'larda tamamlanabilir). 07 §5 güncellendi | — |
| AQ-2 | Lisans (ADR-006) | Apache-2.0 | T0.4 (LICENSE) |
| AQ-3 | Vendor izinin dışındaki (AHEAD) bir sistemde Dashboard güncellemesi ne yapıyor? Sadece "torn" mu gösteriyor, 580 paketlerini kurmaya mı çalışıyor? | **KISMEN ÇÖZÜLDÜ (2026-11-27):** Referans cihaz gözleminin arındırılmış özeti [araştırma bulgularında](01-research-findings.md). Bulgular (01 §3.6): sistem `detected_ota=OTA2607`, **torn %16.3**; en yüksek eşleşme OTA2610 (%83.2) ama detection_rank OTA2607'yi seçiyor; başarısız kontroller **her reçetede aynı ~22 paket** = 580 sürücü yığını (sistem 595'te, hiçbir reçete 595 beklemiyor) + `nvidia-system-station*` seti + firmware kontrolleri (SOCFW/EC/USBPD, ASUS'ta **hiçbir reçetede** geçmiyor, `required_satisfied` her yerde `false`). Sonuçlar: (a) vendor izi kavramı NVIDIA'nın kendi aracıyla ölçülebilir — uptriage reçete JSON'larını okuyarak aynı hesabı yapabilir; (b) FE dışı OEM'lerde firmware kontrolleri güvenilmez → vendor-iz skorunda firmware ayrı/belirsiz raporlanmalı; (c) `summary`/`torn-score` alt komutları yan etkisiz çalıştı. **Hâlâ açık:** Dashboard'un bu durumda güncelleme düğmesinin ne yaptığı (580'e düşürmeye çalışıyor mu?) — kullanıcı gözlemi gerekir; `G-PLATFORM-DEFER` davranışı bu yüzden korunuyor | — |
| AQ-4 | Dashboard (dashboard-admin) apt listelerini periyodik yeniliyor mu? | `journalctl -u dgx-dashboard-admin --since -7d` incelemesi (kullanıcı). Yeniliyorsa timer'ın `--refresh`'i opsiyonel kalabilir | T4.3 varsayılanı (bloklamaz) |
| AQ-5 | Dashboard "Updates Disabled" admin politikası nereden okunur? | `/opt/nvidia/dgx-dashboard/settings.json` adayı; dokümandaki "Administrator Policy Settings" bölümü incelenmeli | `UPT-DASH-002` (yeni bulgu, M2'de opsiyonel) |
| AQ-6 | fwupd firmware uygulaması v1 kapsamında mı? | Hayır — v1'de sadece rapor; OEM yönergesine yönlendirme | T7.5 |
| AQ-7 | Dokümantasyon sitesi aracı | Başlangıçta düz GitHub markdown; v1'de gerekirse mkdocs-material (sadece docs CI bağımlılığı) | M8 |
| AQ-8 | Sürüm imzalama yöntemi | GitHub artifact attestations + Sigstore keyless; bakımcı GPG anahtarı varsa ek olarak | T4.4 / M8 |
| AQ-9 | Diğer OEM'lerin DMI ve `dgx-release` değerleri | Topluluk capture'ları (07 §6) | Cihaz matrisi (bloklamaz; tespit gpu_name + dgx_release ile çalışır) |
| AQ-10 | Araç "vendor izine dönüş" rehberliği vermeli mi? | v1'de hayır (02 §7); sadece durum + risk + resmi doküman linki | — |
| AQ-11 | Ubuntu 26.04 tabanlı DGX OS ne zaman, Python sürümü ne? | CI'da `successor-os` job'u ile erken uyarı | — |
| AQ-12 | Bu sistemde needrestart etkileşimsiz modda gerçekten otomatik restart yapıyor mu? | Sandbox'ta doğrula; uptriage her durumda `NEEDRESTART_SUSPEND=1` kullanır | T5.5 (bloklamaz) |
| AQ-13 | Phased update'leri dahil etme seçeneği sunulmalı mı? | Hayır (v1); sadece raporla | — |
| AQ-14 | Prometheus metrik adları | 05 T4.1 listesi; v0.2 yayınından önce dondurulur | T4.1 |
| AQ-15 | Webhook yükünde hostname | Varsayılan kapalı, `notify.include_hostname = true` ile açılır | T4.2 |
| AQ-16 | NVIDIA DGX OS depolarına cihaz olmadan erişilebilir mi; kimlik doğrulaması veya cihaz sertifikası gerekir mi? | Bilinmiyor. Kapsül `--with-lists` ile donmuş index'leri saklar (A0); container içi `apt-get update` bu depolarda başarısız olursa simülasyon donmuş index'le sürer ve uyarı verir. GX10 erişimi sürerken bakımcı depo URI'lerini kapsülle birlikte doğrulamalı | B5 golden'ın tazelenebilirliği (bloklamaz) |
| AQ-17 | NVIDIA geliştirici forumu (Discourse) API'sinin kullanım koşulları ve hız limitleri çevrimiçi bekleme sinyaline izin veriyor mu? | Bilinmiyor. B6'da forum sorgusu ayrı bir opt-in alt ayar olur; koşullar uygun değilse yalnız `Last-Modified` sinyali uygulanır (10 §3.1 madde 5) | B6 forum kısmı |
| AQ-18 | amdgpu sysfs `fw_version` dosyaları (ör. `/sys/class/drm/card*/device/fw_version/*`) root olmadan okunabiliyor mu ve Strix Halo'da (gfx1151) hangi alanlar var? | Bilinmiyor; donanım yok. B3 okunamayan değeri `—` + gerekçe ile gösterir; topluluk capture'ı (hardware-feedback şablonu) ile doğrulanır | B3 doğruluğu (bloklamaz) |
| AQ-19 | Ubuntu'nun x86 `linux-modules-nvidia-*` paketleri modülü hangi dizine kurar (`kernel/nvidia-<dal>`, `nvidia-<dal>-open`, sunucu için `nvidia-<dal>srv`)? Paket adı `linux-modules-nvidia-<dal>[-open]-<kver>` deseni generic/HWE flavor'ları için doğru mu? | Bilinmiyor; donanım yok. B2 tanıma regex'i üç biçimi de kabul eder ve `ubuntu-nvidia` profili "hardware-unverified" işaretlidir. Topluluk capture'ı veya bir Ubuntu x86 arşiv paketinin içeriğiyle (`dpkg-deb -c`, kurulum yapmadan) doğrulanır | B2 doğruluğu (bloklamaz) |

## 3. Riskler

| ID | Risk | Olasılık | Etki | Azaltma |
|---|---|---|---|---|
| R-1 | `apt-get -s` çıktı formatı apt sürümüyle değişir | Orta | Yüksek | `LC_ALL=C`; apt sürümü başına fixture; CI'da 26.04 job'u; bilinmeyen satırları güvenli atla + WARNING |
| R-2 | NVIDIA OTA reçete şeması/konumu değişir | Orta | Orta | Toleranslı ayrıştırıcı; `UNKNOWN` durumu; konum config'te |
| R-3 | Canonical çekirdek/modül paket adlandırmasını değiştirir | Düşük-Orta | Yüksek | Desenler profil verisinde; topluluk fixture'ları; G-KMOD için hem paket hem dosya sistemi kontrolü |
| R-4 | DKMS kullanan (alışılmadık) kurulumlarda G-KMOD yanlış alarm | Düşük | Orta | DKMS modül yolunu da kontrol et; `driver_source = dkms` profil dalı |
| R-5 | Tek bakımcı (bus factor) | Yüksek | Orta | İyi dokümantasyon, plan, testler; katkıcı kazanımı |
| R-6 | Ticari marka şikâyeti | Düşük | Orta | 02 §9 kuralları, feragat |
| R-7 | Kullanıcının zaten bozuk sistemde apply çalıştırması | Orta | Yüksek | `G-DPKG`, `UPT-APT-002`, açık öneriler |
| R-8 | Dashboard ile uptriage farklı şey söyler, kullanıcı kafası karışır | Orta | Orta | "Deferred to DGX Dashboard" açık mesajı, FAQ, iz durumu açıklaması |
| R-9 | python3-apt API değişiklikleri | Düşük | Orta | Adaptör katmanı (`AptMetaSource`), CI successor job |
| R-10 | Yanlış "güvenli" sınıflandırma ile GPU kırılması | Düşük | Çok yüksek | ADR-013, gate'ler, regresyon testi, `safety` etiketi süreci |

## 4. Referans sistem için öneriler (araçtan bağımsız; kullanıcının kendi kararları)

Planlama sırasında referans GX10 için çıkan best-practice önerileri (uptriage bunları **raporlar**, kendisi uygulamaz):

| # | Konu | Öneri |
|---|---|---|
| RS-1 | `nvidia-modprobe`/`nvidia-settings`/`libxnvctrl0` 615→620 | 595'e sabitleme; bağımsız olarak da güncelleme gerekmiyor; vendor kanalı ne getirirse onu takip etsin |
| RS-2 | 590 geçiş paketleri | Silme (ADR-009). Sadece eski çekirdeklere bağlı modül paketleri (ör. `linux-modules-nvidia-590-open-6.17.0-1008-nvidia`) çekirdek saklama politikasıyla temizlenebilir |
| RS-3 | Sürücü dal içi güvenlik yamaları | Otomatik değil: bildirim → bakım penceresinde kurulum + aynı oturumda reboot (NVML mismatch'i önlemek için) |
| RS-4 | Dashboard | İş bölümü: Dashboard = çekirdek/sürücü/NVIDIA bileşenleri/firmware; uptriage = Ubuntu/üçüncü parti + rapor + gate'ler; eşzamanlı çalıştırma yok; Dashboard'u admin politikasıyla kapatma |
| RS-5 | CUDA reposu sürücü sızıntısı | `UPT-DRV-002` pin dosyası (04 §11) — doğrulama görevinden sonra |
| RS-6 | Vendor PPA'ları | Dokunma (vendor kurmuş, snapshot) |
| RS-7 | `pipewire-upstream` PPA | Belirli bir ihtiyaç yoksa ileride Ubuntu sürümüne dönüş (ses yığını değişikliği — ayrı ve bilinçli iş) |
| RS-8 | Tekrarlanan kaynaklar | Chrome (2 dosya), infisical (2 dosya), container toolkit (2 repo) birleştirilsin |
| RS-9 | Çekirdekler | 3 modülsüz + 1 farklı dal modüllü çekirdek: bunlarla açılmayın; saklama politikası = çalışan + bir önceki modüllü (7.0.0-1024) |
| RS-10 | Firmware | GX10 bir ASUS cihazı; NVIDIA rehberi FE için. ASUS GX10 destek yönergesini önceliklendirin; AC güçte, ayrı pencerede |
| RS-11 | needrestart | Otomasyonda liste modu (`l`) / `NEEDRESTART_SUSPEND=1` |
| RS-12 | Vendor izi | Sistem en yeni OTA reçetesinin (580) önünde (595) ve NVIDIA'nın kendi ölçümüyle **torn %16** (01 §3.6). Bilinçli karar olarak not edin; dal değişimlerini sadece açık onayla yapın. Kalan doğrulama: Dashboard'un Updates sekmesinin bu durumda ne önerdiğini gözlemleyin |
