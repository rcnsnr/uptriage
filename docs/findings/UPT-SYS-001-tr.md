# UPT-SYS-001

[English](./UPT-SYS-001.md)

Varsayılan önem: **INFO**

## Nedir

Varsayılan systemd hedefi `graphical.target` değil.

## Neden önemli

Ekransız sistemler genellikle SSH ile yönetilir ve zamanlanmış tarama ile bildirimlerden yararlanır.

## Kanıt örneği

```text
Default target: multi-user.target
```

## Ne yapmalı

Tarama timer'ını, MOTD özetini ve bildirimleri değerlendirin (headless rehberine bakın).

## Yanlış pozitifler

Yok; bilgilendirme amaçlıdır.
