# UPT-DRV-004

[English](./UPT-DRV-004.md)

Varsayılan önem: **CRITICAL**

## Nedir

Yüklü NVIDIA çekirdek modülünün sürümü, kurulu `libnvidia-compute-<dal>` kullanıcı alanı kütüphanesinden farklı.

## Neden önemli

Reboot'a kadar NVML ve CUDA "Driver/library version mismatch" hatası verir; GPU iş yükleri ve `nvidia-smi` çalışmaz.

## Kanıt örneği

```text
Loaded module: 595.99.02
libnvidia-compute-595: 595.100.01-0ubuntu0.24.04.1
```

## Ne yapmalı

`uptriage preboot` çalıştırın, ardından bir bakım penceresinde yeniden başlatın.

## Yanlış pozitifler

Bilinen yok: iki sürüm de doğrudan `/proc/driver/nvidia/version` ve dpkg veritabanından okunur.
