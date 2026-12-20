# UPT-AUTO-001

[English](./UPT-AUTO-001.md)

Varsayılan önem: **INFO**

## Nedir

APT listelerini hiç otomatik yenilemiyor ve otomatik güncelleme çalışmıyor.

## Neden önemli

Listeler yenilenmezse sistem güvenlik güncellemelerinden haberdar olmaz; DGX OS bunu varsayılan olarak kapatır.

## Kanıt örneği

```text
APT::Periodic::Update-Package-Lists "0"
APT::Periodic::Unattended-Upgrade "0"
unattended-upgrades is not installed
```

## Ne yapmalı

Bekleyen güncellemeleri kurmadan öğrenmek için uptriage tarama timer'ını kullanın (`uptriage timer enable scan`).

## Yanlış pozitifler

Başka bir zamanlayıcıyla (cron, yapılandırma yönetimi) yapılan güncellemeler tespit edilmez.
