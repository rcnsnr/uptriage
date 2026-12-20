# UPT-DRV-005

[English](./UPT-DRV-005.md)

Varsayılan önem: **WARNING**

## Nedir

Bir çekirdekte hem `kernel/nvidia-*` altında önceden derlenmiş hem de `updates/dkms` altında DKMS ile derlenmiş NVIDIA modülü var.

## Neden önemli

Çekirdek arama sırasında kazanan modülü yükler; ikisi farklı sürücü sürümlerinden gelebilir.

## Kanıt örneği

```text
7.0.0-1025-nvidia: prebuilt nvidia-595 and DKMS module
```

## Ne yapmalı

Hangi yığını istediğinize karar verin. Ubuntu ve DGX OS'ta varsayılan önceden derlenmiş, imzalı modüllerdir; DKMS paketini kendiniz kaldırmayı değerlendirin. uptriage kaldırmaz.

## Yanlış pozitifler

Eski bir denemeden kalan DKMS modülü de kaldırılana kadar bu bulguyu tetikler.
