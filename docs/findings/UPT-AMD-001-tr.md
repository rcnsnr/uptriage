# UPT-AMD-001

[English](./UPT-AMD-001.md)

Varsayılan önem: **INFO**

## Nedir

amdgpu sürücüsünün `/sys/class/drm/card*/device/fw_version/` altında sunduğu firmware sürümlerini listeler. Okunamayan değer `—` ve gerekçesiyle gösterilir.

## Neden önemli

AMD GPU kararlılığı `linux-firmware` paketinden yüklenen firmware'e bağlıdır; bazı sürümlerde bilinen gerilemeler vardır (örneğin gfx1151'de MES firmware'i). uptriage'ın AMD desteği şimdilik salt okunurdur (ADR-025): AMD GPU paketleri raporlanır ama asla uygulanmaz.

## Kanıt örneği

```text
card1 mes: 0x00000083
card1 smc: — (permission denied; root may be required)
```

## Ne yapmalı

`linux-firmware` güncellemeden önce sürümleri vendor ve topluluk yönergeleriyle karşılaştırın; AMD GPU paketlerini kendiniz güncelleyin.

## Yanlış pozitifler

Yok; bilgilendirme amaçlıdır. Bazı çekirdekler bu dosyaları hiç sunmaz.
