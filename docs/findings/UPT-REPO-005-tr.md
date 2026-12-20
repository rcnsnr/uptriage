# UPT-REPO-005

[English](./UPT-REPO-005.md)

Varsayılan önem: **INFO**

## Nedir

`/etc/apt` altında `.dpkg-dist`, `.dpkg-new` veya `.ucf-dist` uzantılı dosyalar var.

## Neden önemli

Bir paket yeni bir yapılandırma getirmiş ama değiştirilmiş dosyanız korunmuş; vendor'ın değişikliği uygulanmamış.

## Kanıt örneği

```text
/etc/apt/sources.list.d/canonical-nvidia-ubuntu-linux-firmware-mbssid-patches-noble.sources.dpkg-dist
```

## Ne yapmalı

İki dosyayı karşılaştırın, gerekenleri birleştirin ve artığı silin.

## Yanlış pozitifler

Yok; bilgilendirme amaçlıdır.
