# UPT-APT-004

[English](./UPT-APT-004.md)

Varsayılan önem: **WARNING**

## Nedir

En yeni APT `Release`/`InRelease` dosyası üç günden eski.

## Neden önemli

Tarama ve planlar bayat index'lerle çalışır ve güvenlik güncellemelerini kaçırabilir.

## Kanıt örneği

```text
Newest Release file: 2026-11-17 (10 days)
```

## Ne yapmalı

Index'leri `sudo apt-get update` ile yenileyin veya uptriage tarama timer'ını etkinleştirin.

## Yanlış pozitifler

Hiç index dosyası yoksa tazelik değerlendirilemeyeceği için raporlanmaz.
