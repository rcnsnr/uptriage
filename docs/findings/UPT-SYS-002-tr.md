# UPT-SYS-002

[English](./UPT-SYS-002.md)

Varsayılan önem: **WARNING**

## Nedir

`/run/reboot-required` yedi günden uzun süredir var.

## Neden önemli

Güncellenen çekirdek, sürücü veya kütüphaneler reboot'a kadar etkin değildir.

## Kanıt örneği

```text
/run/reboot-required since 2026-11-18 (9 days)
```

## Ne yapmalı

Bir reboot planlayın; önce `uptriage preboot` çalıştırın.

## Yanlış pozitifler

Dosyanın değişiklik zamanı kullanılır; dosyaya tekrar dokunan araçlar süreyi sıfırlar.
