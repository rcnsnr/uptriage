# UPT-KRN-006

[English](./UPT-KRN-006.md)

Varsayılan önem: **INFO**

## Nedir

Dörtten fazla çekirdek imajı kurulu.

## Neden önemli

Eski çekirdekler `/boot` alanını kullanır ve çoğu zaman eşleşen NVIDIA modülüne sahip değildir (bkz. UPT-KRN-001).

## Kanıt örneği

```text
7 kernels: 6.11.0-1014-nvidia, 6.14.0-1015-nvidia, ...
```

## Ne yapmalı

Çalışan çekirdeği ve bir bilinen sağlam yedeği tutun; kalanları dikkatle kaldırın.

## Yanlış pozitifler

Yok; bilgilendirme amaçlıdır.
