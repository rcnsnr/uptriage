# UPT-APT-001

[English](./UPT-APT-001.md)

Varsayılan önem: **INFO**

## Nedir

dpkg/APT ile tutulan (hold) paketler var. Tutulan bir paketin bekleyen güvenlik güncellemesi varsa bulgu WARNING olur.

## Neden önemli

Hold, güvenlik yamaları dahil paketin tüm güncellemelerini durdurur; uptriage asla hold eklemez (ADR-007).

## Kanıt örneği

```text
Held: example-tool
Security updates blocked by holds: example-tool
```

## Ne yapmalı

Artık gerekmeyen hold'ları kaldırın (`sudo apt-mark unhold <paket>`) ve bunun yerine uptriage gate'lerine güvenin.

## Yanlış pozitifler

Yok.
