# UPT-DRV-003

[English](./UPT-DRV-003.md)

Varsayılan önem: **INFO**

## Nedir

Eski bir dalın sürücü paketleri kurulu ve dpkg bunları geçiş (transitional) paketi olarak tanımlıyor.

## Neden önemli

Ubuntu sistemleri bu paketlerle sürücü dalları arasında taşır; Dashboard bazılarını adıyla günceller.

## Kanıt örneği

```text
linux-modules-nvidia-590-open-nvidia-hwe-24.04
nvidia-driver-590-open
```

## Ne yapmalı

Silmeyin. Kaldırmak neredeyse hiç yer kazandırmaz ve Dashboard'un beklediği paket setini bozabilir.

## Yanlış pozitifler

Tespit, paket açıklamasındaki "transitional" sözcüğüne dayanır.
