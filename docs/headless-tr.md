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
