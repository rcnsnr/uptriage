# UPT-DASH-001

[English](./UPT-DASH-001.md)

Varsayılan önem: **INFO**

## Nedir

NVIDIA DGX Dashboard yönetici servisi kurulu.

## Neden önemli

Dashboard çekirdek, sürücü ve NVIDIA bileşenlerini kendisi günceller; onu ve uptriage'ı aynı anda çalıştırmak güvenli değildir.

## Kanıt örneği

```text
Dashboard admin service: active
Vendor track: AHEAD
```

## Ne yapmalı

Platform ve vendor güncellemelerini Dashboard'a bırakın; uptriage'ı Ubuntu ve üçüncü parti güncellemeleri için kullanın ve ikisini asla aynı anda çalıştırmayın.

## Yanlış pozitifler

Yok; bilgilendirme amaçlıdır.
