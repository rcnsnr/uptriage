# Ekransız (headless) kullanım

[English](./headless.md)

uptriage son taramanın özetini diskte tutabilir; böylece SSH girişleri, betikler
ve izleme araçları APT çalıştırmadan bu özeti okur. Buradaki hiçbir adım paket
kurmaz veya kaldırmaz.

## Tarama durumunu kaydetme

Root olarak çalıştırın:

```bash
sudo uptriage scan --write-state
```

Tarama doctor kontrollerini de çalıştırır ve şu dosyaları atomik olarak yazar:

| Dosya | İçerik |
| --- | --- |
| `/var/lib/uptriage/state.json` | Tarama raporu, JSON şeması `uptriage.report/v1`, doctor bulguları dahil |
| `/var/lib/uptriage/doctor.json` | Doctor bulguları, JSON şeması `uptriage.doctor/v1` |
| `/var/lib/uptriage/motd.txt` | Giriş özeti, en fazla altı düz satır |
| `[report] prometheus_textfile` | Prometheus metrikleri, yalnız yapılandırıldıysa |

Durum dizini 0755, dosyalar 0644 izinlidir; her kullanıcı özeti okuyabilir.
Yolları `/etc/uptriage/config.toml` içinde ayarlayın:

```toml
[report]
state_dir = "/var/lib/uptriage"
motd = true
prometheus_textfile = "/var/lib/prometheus/node-exporter/uptriage.prom"
```

## Kaydedilmiş durumu okuma

Bu komutlar tarama yapmaz; her kullanıcı çalıştırabilir.

```bash
uptriage status                    # tek satır; çıkış kodu tarama sözleşmesini izler
uptriage report --format motd
uptriage report --format oneline
uptriage report --format prometheus
uptriage report --format json
```

Durum 24 saatten eskiyse `uptriage status` çıktısına `stale: scanned ...` ekler.

## Giriş mesajı

Debian paketi `/etc/update-motd.d/88-uptriage` betiğini kurar. Betik yalnızca
`motd.txt` dosyasını basar, durum yoksa sessiz kalır ve durum 24 saatten eskiyse
bunu belirtir. Asla APT çalıştırmaz.

## Prometheus metrikleri

Metin dosyası atomik yazılır; node_exporter asla yarım dosya okumaz. Metrik
adları kararlıdır:

| Metrik | Etiketler | Anlam |
| --- | --- | --- |
| `uptriage_updates_pending` | `tier` (T0–T5, FW) | Risk katmanı başına bekleyen güncellemeler |
| `uptriage_security_updates_pending` | — | Bekleyen güvenlik güncellemeleri |
| `uptriage_gate_blocked` | — | Bloklayan bir güvenlik kapısı raporlandıysa 1 |
| `uptriage_reboot_required` | — | Sistem yeniden başlatma istiyorsa 1 |
| `uptriage_vendor_track` | `state` | Geçerli vendor OTA iz durumu için 1 |
| `uptriage_driver_branch` | — | Çalışan NVIDIA sürücü dalı, bilinmiyorsa `NaN` |
| `uptriage_findings` | `severity` | Önem derecesine göre doctor bulguları |
| `uptriage_last_scan_timestamp_seconds` | — | Son tarama zamanı |
| `uptriage_scan_success` | — | APT düzlemi başarıyla tarandıysa 1 |

Tarama kapıları bekleyen güncellemelerin tamamını varsayılan politika altında
tek sanal batch olarak değerlendirir; dal değişikliği yetkisi verilmemiştir.
`plan`/`apply` sırasında kapılar kesin APT çözümüyle batch başına yeniden
değerlendirilir; ek kapılar (G-REMOVE, G-SIMULATION) yalnızca orada oluşabilir.

## Paket listelerini yenileme

`uptriage scan --refresh` taramadan önce `apt-get update` çalıştırır. Root
gerektirir ve host'ta bir şey değiştiren tek tarama kipidir (`/var/lib/apt/lists`
altındaki paket listeleri). Yenilemeden önce uptriage paket yöneticisi
kilitlerini inceler:

- Kilit doluysa (örneğin bir DGX Dashboard güncellemesi sürüyorsa): yenileme
  atlanır, tarama mevcut listelerle yapılır, rapor `refresh.status =
  "skipped-lock"` ve kilit sahibini kaydeder, çıkış kodu 23 olur.
- `apt-get update` kendisi başarısız olursa (kırılgan bir yansı sık görülür):
  tarama mevcut listelerle sürer ve rapor `refresh.status = "failed"` kaydeder.

## Günlük tarama zamanlayıcısı

Debian paketi bir systemd servisi ve zamanlayıcısıyla gelir; **varsayılan olarak
devre dışıdır** (ADR-012). Açıkça etkinleştirin:

```bash
sudo uptriage timer enable scan
sudo uptriage timer status scan
sudo uptriage timer disable scan
```

Zamanlayıcı taramayı günde bir kez (bir saate kadar rastgele gecikmeyle)
`uptriage scan --refresh --write-state --notify --quiet --exit-zero` olarak
çalıştırır: listeleri yeniler, giriş mesajı ve metrikler için durumu kaydeder,
yapılandırılmış bildirimleri gönderir. `--exit-zero`, "bekleyen güncelleme var"
gibi bilgi amaçlı çıkış kodlarında birimin failed durumuna düşmesini engeller;
tarama sağlığı journal'da ve `uptriage_scan_success` metriğinde görünür kalır.

Zamanlayıcının taramasının listeleri yenileyip yenilemeyeceği yapılandırılabilir:

```toml
[scan]
refresh_in_timer = true   # false: zamanlayıcı yalnızca mevcut listeleri tarar
```

Ayar yalnızca systemd altında geçerlidir; etkileşimli bir `scan --refresh` her
zaman yeniler. Host'un kendi unattended-upgrades veya Dashboard yenileme
düzeni iki durumda da el değmeden kalır.

Servis `ProtectSystem=strict` ile çalışır: state dizini (systemd servis
başlamadan önce `/var/lib/uptriage` dizinini `StateDirectory=uptriage` ile
oluşturur) ve APT yolları `/var/lib/apt/lists` ile `/var/cache/apt` dışında
tüm dosya sistemi ona salt okunurdur. Varsayılanlar başka bir şey
gerektirmez. Farklı bir
`state_dir` veya bu yolların dışında bir `prometheus_textfile` yapılandırırsanız
`/etc/systemd/system/uptriage-scan.service.d/paths.conf` gibi bir drop-in ile
izin verin:

```ini
[Service]
ReadWritePaths=/var/lib/prometheus/node-exporter
```

Özel bir `state_dir` ile paketlenen MOTD betiği gerçeklikten kopar:
`88-uptriage` yalnızca varsayılan `/var/lib/uptriage/motd.txt` yolunu okur.
Varsayılanı koruyun ya da özel yolu okuyan kendi betiğinizi kurun.

## Bildirimler

`scan --notify` (root olarak) taramadan sonra bildirim olaylarını değerlendirir
ve yeni olanları yapılandırılmış tüm kanallara gönderir. Gönderim sorunları
günlüğe yazılır ve taramayı asla başarısız yapmaz.

| Olay | Anlamı |
| --- | --- |
| `security` | Bekleyen yeni güvenlik güncellemeleri var |
| `blocked` | Bloklayan bir güvenlik kapısı raporlandı |
| `reboot-required` | Sistem yeniden başlatma gerektiriyor |
| `reboot-reminder` | Bu yeniden başlatma `reboot_reminder_days` sonra hâlâ bekliyor |
| `off-track-change` | Vendor OTA iz durumu değişti |
| `verify-failed` | `uptriage verify` için ayrıldı (v0.4) |

Tekrarlar bastırılır: bir olay ancak `min_interval_hours` sonra veya içeriği
değiştiğinde hemen yeniden gönderilir. Kanallar `/etc/uptriage/config.toml`
içinde yapılandırılır; gizli bilgiler root'a ait dosyalarda yaşar ve asla
günlüğe yazılmaz. 10 saniyelik zaman aşımı ve bir yeniden deneme uygulanır.

Teslimat en-az-bir-kanal semantiğindedir: bir olay, kanallardan herhangi biri
kabul ettiği anda bildirilmiş sayılır ve kalıcı olarak bozuk bir kanal, başka
bir kanala zaten ulaşmış olayların yeniden denenmesine yol açmaz — onun
hataları her yeni olayda günlüğe yazılır. Tüm kanallar başarısız olursa olay
kaydedilmez, böylece sonraki tarama yeniden dener. Root iken gizli dosyalar
root'a ait olmalı, grup veya diğerleri tarafından yazılabilir olmamalı ve
diğer kullanıcılar tarafından erişilebilir olmamalıdır; bunu ihlal eden dosya
reddedilir ve kanal, nedeni günlüğe yazılarak başarısız olur. Yönlendirmeler
asla takip edilmez, böylece yönlendirme yapan bir uç nokta token'ı veya
içeriği asla alamaz.

```toml
[notify]
events = ["security", "blocked", "reboot-required", "reboot-reminder", "off-track-change"]
min_interval_hours = 24
include_hostname = false        # hostname ancak true ise host'tan çıkar
reboot_reminder_days = 3

[notify.ntfy]                   # https://ntfy.sh veya kendi sunucunuz
server = "https://ntfy.sh"
topic = "uptriage-benim-host"   # uzun ve tahmin edilemez bir konu seçin
token_file = "/etc/uptriage/ntfy-token"        # isteğe bağlı, korumalı konular için

[notify.webhook]                # genel JSON POST
url = "https://example.invalid/hook"
headers_file = "/etc/uptriage/webhook-headers" # isteğe bağlı, satır başına bir "Ad: değer"

[notify.email]
method = "smtp"
smtp_host = "smtp.example.invalid"
smtp_port = 587
starttls = true
from = "uptriage@example.invalid"
to = "ops@example.invalid"
username = "uptriage"                            # isteğe bağlı
password_file = "/etc/uptriage/smtp-password"    # username ile zorunlu
```

Yapılandırmayı sınayın (gizli dosyalar root'a ait olduğu için root olarak):

```bash
sudo uptriage notify test
```

Webhook yükü olayı, host profilini ve cihaz sınıfını ve tarama özetini taşır —
asla paket listesini değil; hostname'i de yalnızca `include_hostname = true`
iken.

## Ansible ile birden çok cihaz

Tasarım gereği merkezi bir filo sunucusu yoktur. Makine-okur çıktı ve kararlı
çıkış kodları entegrasyon yüzeyidir: her host'tan `scan --format json` çıktısını
toplayıp kendiniz birleştirirsiniz. Yeniden tarama yapmadan kaydedilmiş tarama
durumunu toplayan bir Ansible örneği:

```yaml
- hosts: gpu_nodes
  gather_facts: false
  tasks:
    - name: Kaydedilmiş uptriage taramasını JSON olarak üret
      ansible.builtin.command: uptriage report --format json
      register: uptriage_report
      changed_when: false

    - name: Raporları kontrolörde topla
      ansible.builtin.copy:
        content: "{{ uptriage_report.stdout }}"
        dest: "collected/{{ inventory_hostname }}-uptriage.json"
      delegate_to: localhost
```

`uptriage report` kaydedilmiş taramayı yeniden tarama yapmadan üretir ve okumak
için root gerekmez; bu yüzden bu kalıp filonuzda asla iş tetiklemez — her
cihazdaki systemd zamanlayıcısı durumu taze tutar. Henüz tarama yapmamış
host'lar ilk görevde hata verir; boş bir toplama kabul edilebilirse
`failed_when: false` ve bir `when` koşulu ekleyin.

## NVIDIA Sync ve SSH tünelleri

Ekransız GB10 cihazlarına genellikle SSH veya NVIDIA Sync ile erişilir.
uptriage'in kendisi zaten kullanmakta olduğunuz erişimin ötesinde bir gelen
bağlantı gerektirmez: zamanlayıcı yerelde tarar, bildirimler olayları dışarı
iter ve MOTD sizi girişte karşılar. Üreticinin kendi güncelleme kanalı olan
NVIDIA DGX Dashboard cihazın localhost 11000 portunda dinler ve NVIDIA Sync
veya `ssh -L 11000:localhost:11000 <kullanıcı>@<spark-host>` gibi bir SSH
tüneliyle ziyaret edilir; uptriage onu ikame etmez veya vekil olmaz — yalnızca
Dashboard'a uğramanın zamanınıza değeceğini size söyler.
