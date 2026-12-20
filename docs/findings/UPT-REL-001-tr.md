# UPT-REL-001

[English](./UPT-REL-001.md)

Varsayılan önem: **INFO**

## Nedir

`/etc/update-manager/release-upgrades`, Ubuntu'nun yeni sürümleri duyurmasına izin veriyor (`Prompt=lts` veya `Prompt=normal`; ayar yoksa `lts` anlamına gelir).

## Neden önemli

Giriş mesajı ve güncelleme araçları bir sonraki Ubuntu sürümüne geçmeyi önerebilir. DGX OS'ta platform NVIDIA'nın OTA takvimini izler; desteklenmeyen bir sürüm yükseltmesi GPU yığınını vendor izinin dışında veya bozuk bırakabilir.

## Kanıt örneği

```text
/etc/update-manager/release-upgrades: Prompt=lts
DGX OS follows NVIDIA's OTA schedule, not Ubuntu's release schedule
```

## Ne yapmalı

Sürüm yükseltmesini ayrı ve bilinçli bir karar olarak ele alın. uptriage sürüm yükseltmesini asla çalıştırmaz, zamanlamaz veya önermez ve bu ayarı değiştirmez (ADR-022). DGX OS'ta NVIDIA yeni sürümü destekleyene kadar bekleyin. Duyuruyu istemiyorsanız ayarı kendiniz değiştirebilirsiniz.

## Yanlış pozitifler

Yok; bilgilendirme amaçlıdır. Dosya yoksa veya prompt `never` ise bulgu raporlanmaz.
