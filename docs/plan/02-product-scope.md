# 02 — Ürün Kapsamı

## 1. Vizyon

> "GB10 sahibi biri `apt full-upgrade` yazmadan önce neyin güncelleneceğini, neyin GPU'yu
> bozabileceğini ve neyin güvenle uygulanabileceğini tek komutla, gerekçeleriyle görebilmeli;
> headless kullanıcı ise bunu hiç oturum açmadan, zamanlanmış görevler ve bildirimlerle
> takip edebilmeli."

## 2. Tasarım ilkeleri

| # | İlke | Somut anlamı |
|---|---|---|
| İ-1 | **Önce görünürlük** | v0.1 tamamen salt okunur. Kullanıcı güveni, sistem değiştiren özelliklerden önce gelir. |
| İ-2 | **Vendor ile uyum, rekabet değil** | Dashboard/OTA'nın tekniğiyle aynı apt çağrı biçimi; Dashboard çalışırken asla eşzamanlı çalışmaz; vendor reçetesini "referans izi" olarak okur. |
| İ-3 | **Güvenli varsayılanlar** | Platform (T0) ve firmware asla otomatik uygulanmaz. Belirsiz durumda "blokla ve açıkla". Yanlış "güvenli" etiketi, yanlış "riskli" etiketinden çok daha kötüdür. |
| İ-4 | **Açıklanabilirlik** | Her karar `rule_id` + insan-okur `reason` taşır. `--explain <paket>` ile tek bir paketin neden o katmanda olduğu gösterilir. |
| İ-5 | **Sıfır runtime bağımlılığı** | stdlib + `python3-apt`. Root olarak çalışan bir araçta tedarik zinciri yüzeyi minimum. |
| İ-6 | **Headless eşitliği** | Masaüstünde yapılabilen her şey CLI + systemd timer + MOTD + bildirim ile headless'ta da yapılabilir. GUI yok (v1). |
| İ-7 | **Gizlilik** | Telemetri yok. Ağ erişimi yalnızca apt/snap/fwupd'nin kendisi ve kullanıcının açıkça yapılandırdığı bildirim hedefleri. |
| İ-8 | **Veri odaklı profil** | Cihaz/vendor bilgisi koda gömülmez; profil dosyalarında (TOML) tutulur, topluluk katkısına açıktır. |

## 3. Hedef kullanıcılar (persona)

| Kod | Persona | Bağlam | Temel ihtiyaç |
|---|---|---|---|
| P1 | **Masaüstü AI geliştiricisi** | GX10/Spark'ı GNOME masaüstüyle iş istasyonu olarak kullanır (referans kullanıcı). | Full-upgrade yapmadan güvenli güncelleme; GPU'nun bozulmaması; ne güncellendiğini anlamak. |
| P2 | **Headless kullanıcı** | Cihaz ekransız; SSH veya NVIDIA Sync ile erişilir; AI sunucusu gibi çalışır. Dashboard'a erişmek için SSH tüneli gerekir. | Oturum açmadan haberdar olmak (MOTD, bildirim); zamanlanmış tarama; bakım penceresinde güvenli otomatik güvenlik yamaları; reboot öncesi/sonrası otomatik kontrol. |
| P3 | **Çok düğümlü kurulum** | 2+ cihaz ConnectX-7 ile bağlı, NCCL/RDMA iş yükleri. | Fabric (RDMA/OFED/mlx) paketlerinin yanlışlıkla güncellenmemesi; düğümler arası sürüm tutarlılığı (JSON çıktı ile). |
| P4 | **Homelab / birden çok cihaz yöneten** | Birkaç cihaz, Ansible, Prometheus/Grafana. | Makine-okur çıktı, kararlı exit kodları, Prometheus metrikleri, uzaktan toplu kullanım. |
| P5 | **Kurumsal BT yöneticisi** | Dashboard güncellemeleri politika ile kapalı olabilir; uyumluluk gereksinimleri. | Merkezi konfigürasyon, denetim izi (transaction log), politika dosyası ile katman kuralları. |

## 4. Kullanıcı hikâyeleri (önceliklendirilmiş)

| ID | Persona | Hikâye | Sürüm |
|---|---|---|---|
| US-01 | P1, P2 | Bekleyen tüm güncellemeleri katman ve etkiye göre gruplanmış, gerekçeli görmek istiyorum (`uptriage scan`). | v0.1 |
| US-02 | P1, P2 | Sistemimin sürücü/çekirdek sağlığını ve repo hijyenini kontrol eden bir rapor istiyorum (`uptriage doctor`). | v0.1 |
| US-03 | P1, P2 | Sistemimin vendor'un (NVIDIA OTA) test ettiği sette olup olmadığını, önde/geride/yarım olduğunu görmek istiyorum. | v0.1 |
| US-04 | P1, P2 | Bir güncellemeyi uygulamadan önce, uygulanırsa neyin kırılabileceğini (gate'ler) görmek istiyorum (`uptriage plan`). | v0.1 |
| US-05 | P1, P2 | Reboot etmeden önce yeni çekirdekte GPU modülünün olduğundan emin olmak istiyorum (`uptriage preboot`). | v0.1 |
| US-06 | P2, P4 | Her gün otomatik tarama yapılsın ve SSH ile girdiğimde MOTD'de özet göreyim. | v0.2 |
| US-07 | P2, P4 | Güvenlik güncellemesi veya bloklanmış bir kritik durum olduğunda telefonuma (ntfy/webhook/e-posta) bildirim gelsin. | v0.2 |
| US-08 | P4 | Prometheus ile tüm cihazlarımın güncelleme durumunu izleyebileyim. | v0.2 |
| US-09 | P1, P2 | Güvenli katmanları (security/updates/third-party) tek komutla, Dashboard'un tekniğiyle uygulayabileyim (`uptriage apply`). | v0.3 |
| US-10 | P2 | Haftalık bakım penceresinde, GPU meşgul değilse, sadece güvenlik güncellemeleri otomatik uygulansın (opt-in). | v0.3 |
| US-11 | P1, P2 | Güncelleme/reboot sonrası GPU'nun gerçekten çalıştığını doğrulayan bir kontrol istiyorum (`uptriage verify`). | v0.4 |
| US-12 | P2 | Reboot sonrası otomatik doğrulama çalışsın, sorun varsa bildirim gelsin. | v0.4 |
| US-13 | P1, P2 | Dashboard kullanamadığım durumda (OEM, headless) platform güncellemesini gate'lerle korunarak açık onayla uygulayabileyim. | v0.4 |
| US-14 | P1 | Bilinen sağlam yedek çekirdeğin `autoremove` ile silinmemesini istiyorum. | v0.4 |
| US-15 | P1, P2 | snap/flatpak/firmware güncellemelerini de aynı raporda göreyim. | v0.5 |
| US-16 | P1 | CUDA reposundan yanlışlıkla DKMS sürücüsü gelmesini engelleyen pin'i araç benim için yönetsin (opt-in, geri alınabilir). | v0.5 |
| US-17 | P3 | Fabric paketlerini platform katmanına yükselten bir "cluster" modu istiyorum. | v0.4 |
| US-18 | P5 | Katman kurallarını konfigürasyon dosyasıyla özelleştirebileyim. | v0.3 |

## 5. Headless için zamanlanmış görev fikirleri (ürün kapsamına alındı)

| Birim / mekanizma | Ne yapar | Varsayılan | Sürüm |
|---|---|---|---|
| `uptriage-scan.timer` → `uptriage-scan.service` | Günlük `apt-get update` (konfigüre edilebilir) + `scan` + `doctor`; state JSON, MOTD özeti, Prometheus dosyası yazar; eşik aşılırsa bildirim gönderir. `RandomizedDelaySec`, `Persistent=true`. | **Kapalı**; `uptriage timer enable scan` ile tek komutla açılır (vendor `Update-Package-Lists "0"` tercihine saygı) — bkz. 08 ADR-012 | v0.2 |
| `/etc/update-motd.d/88-uptriage` | Son taramanın 3–6 satırlık özeti; apt çağırmaz, sadece state dosyasını okur. State dosyası yoksa hiçbir şey yazmaz. | Etkin (state yoksa sessiz) | v0.2 |
| `uptriage-apply.timer` → `uptriage-apply.service` | Bakım penceresinde (örn. Pazar 04:00) sadece izin verilen katmanları (varsayılan: `security`) uygular; GPU meşgulse, kilit doluysa, gate bloklu ise erteler; reboot yapmaz, sadece bildirir. | **Kapalı** (opt-in) | v0.3 |
| `uptriage-verify.service` (boot sonrası oneshot) | Açılıştan sonra GPU modülü yüklendi mi, sürücü/kütüphane sürümü eşleşiyor mu, CUDA init başarılı mı kontrol eder; başarısızsa bildirim + MOTD uyarısı. | Kapalı (opt-in) | v0.4 |
| `/etc/kernel/postinst.d/zz-uptriage` | Yeni çekirdek kurulduğunda (kim kurarsa kursun: apt, Dashboard, unattended) `preboot` kontrolünü çalıştırır; modül yoksa MOTD + bildirim. **Hiçbir şeyi bloklamaz, sadece uyarır.** | Kapalı (opt-in) | v0.4 |
| Reboot hatırlatıcı | `reboot-required` N günden uzun süredir bekliyorsa bildirim. | Etkin (bildirim yapılandırılmışsa) | v0.2 |
| `uptriage status` | Tek satırlık özet (shell prompt, tmux status line, SSH banner için). | — | v0.2 |
| Bildirim kanalları | Genel webhook (JSON POST), ntfy, e-posta (yerel `sendmail` veya SMTP), (masaüstü için) `notify-send` | Hepsi kapalı; kullanıcı yapılandırır | v0.2 (`notify-send` v0.4) |
| Prometheus textfile | node_exporter textfile collector dizinine `uptriage.prom` | Kapalı; dizin yapılandırılınca açık | v0.2 |

## 6. Desteklenen platformlar

### 6.1 Cihazlar (GB10 ailesi)

Durum sütunu: **Doğrulandı** = referans cihazda test edildi; **Beklenen** = aynı yazılım
yığınını çalıştırdığı biliniyor/varsayılıyor, topluluk doğrulaması gerekiyor.

| Cihaz | Üretici | Durum | Not |
|---|---|---|---|
| Ascent GX10 | ASUS | **Doğrulandı** | DMI: `ASUSTeK COMPUTER INC.` / `GX10` / family `DGX Spark`; `DGX_PLATFORM="GX10"` |
| DGX Spark (Founders Edition) | NVIDIA | Beklenen | NVIDIA güncelleme rehberinin doğrudan geçerli olduğu tek model |
| EdgeXpert | MSI | Beklenen | Forum kanıtındaki cihaz |
| Pro Max with GB10 | Dell | Beklenen | |
| ThinkStation PGX | Lenovo | Beklenen | |
| ZGX Nano G1n AI Station | HP | Beklenen | |
| AI TOP ATOM | GIGABYTE | Beklenen | |
| Veriton GN100 | Acer | Beklenen | |

> Cihaz listesi ve DMI değerleri `docs/devices.md` dosyasında topluluk katkısıyla
> güncellenecek (bkz. 07). Yukarıdaki OEM listesi planlama anındaki bilgidir ve her biri
> için DMI/`dgx-release` değerleri bir katkıcı tarafından doğrulanmalıdır.

### 6.2 İşletim sistemi

| Hedef | Durum |
|---|---|
| NVIDIA DGX OS 7 (Ubuntu 24.04 noble), arm64 | **Birincil hedef** |
| DGX OS'un gelecekteki Ubuntu 26.04 tabanlı sürümü | Tasarım buna hazır olmalı: kod hiçbir yerde `noble` sabitlememeli; codename `/etc/os-release`'ten okunmalı. CI'da 26.04 container'ı ile de test (07). |
| GB10 üzerinde DGX OS olmadan saf Ubuntu | İkincil (profil `gb10-ubuntu`, OTA reçetesi/dashboard özellikleri devre dışı) |
| GB10 olmayan Ubuntu + NVIDIA sistemleri (x86_64 dahil) | **v1 kapsam dışı**, ama mimari engellememeli (profil sistemi). `generic` profil: sadece GPU'dan bağımsız katmanlama + doctor'ın genel kontrolleri. |
| Debian, Fedora, vb. | Kapsam dışı |

## 7. Kapsam dışı (v1 non-goals)

- Paket yöneticisinin yerini almak (çözümleme her zaman apt'nindir).
- CVE taraması / güvenlik açığı veritabanı (aptwarden, `pro fix`, OSV bu işi yapar). Not:
  `-security` cebi bilgisi yeterlidir; USN/CVE eşleştirmesi ileride "nice-to-have".
- LLM ile changelog yorumlama.
- GUI / web arayüzü (v1). JSON çıktı üçüncü parti arayüzlere izin verir.
- Platform (T0) veya firmware'i **otomatik** uygulamak.
- Sürücüyü otomatik onarmak / değiştirmek (doctor öneri komutu yazar, kendisi çalıştırmaz).
- Merkezi filo sunucusu (fleet server). Ansible örneği dokümante edilir.
- pip/conda/npm/docker imajı güncellemeleri.
- Sürücü dalı seçimi önermek ("580'e dön" gibi). Araç durumu ve riski raporlar; dal kararı kullanıcınındır.
- **Dağıtım (release) yükseltmesi yapmak veya teklif etmek** (`do-release-upgrade` ve eşdeğeri).
  Yeni Ubuntu/DGX OS sürümü en fazla raporlanır; geçiş her zaman kullanıcının açık, manuel
  kararıdır ve araç dışında yapılır (ADR-022). Zamanlanmış hiçbir görev bunu tetikleyemez.

## 8. Başarı ölçütleri

| Ölçüt | Hedef |
|---|---|
| uptriage'ın uyguladığı işlemlerden kaynaklanan GPU kırılması | **0** (her kırılma P0 hata) |
| `scan` süresi (soğuk cache, referans cihaz) | < 5 sn (apt-get update hariç) |
| MOTD betiği süresi | < 50 ms (sadece dosya okur) |
| Yanlış "güvenli" sınıflandırma (T0/T1 paketinin T2–T4'e düşmesi) | 0 — her vaka regresyon testi olur |
| Topluluk cihaz matrisi | v1.0'a kadar ≥ 4 farklı OEM doğrulaması |
| Runtime bağımlılık sayısı | stdlib + python3-apt dışında 0 |

## 9. İsim ve marka kuralları

- Proje adı: **uptriage** ("update triage"). GitHub, PyPI, crates.io ve Ubuntu paket
  adlarında 2026-11-17 itibarıyla boş.
- Repo adı, paket adı, logo ve komut adında `nvidia`, `dgx`, `spark`, `gb10`, `asus` vb.
  ticari markalar **kullanılmaz**.
- README ve dokümanlarda tanımlayıcı (nominative) kullanım serbesttir:
  "for NVIDIA DGX Spark and other NVIDIA GB10-based systems".
- README'de feragat zorunlu: "uptriage is an independent community project and is not
  affiliated with, endorsed by, or sponsored by NVIDIA, ASUS, or any other hardware vendor.
  All trademarks are the property of their respective owners."
- GitHub topic önerileri: `dgx-spark`, `gb10`, `nvidia`, `ubuntu`, `apt`, `update-manager`,
  `headless`, `sysadmin`, `arm64`.
