# UPT-DRV-002

[English](./UPT-DRV-002.md)

Varsayılan önem: **WARNING** · yönetilen düzeltme planlanıyor

## Nedir

NVIDIA CUDA deposu etkin ve hiçbir APT pin'i tarafından 0'ın altına çekilmemiş GPU sürücü paketleri sunuyor (`nvidia-open` gibi sürümsüz adlar veya çalışan dal).

## Neden önemli

Bu adlardan biri doğrudan ya da bağımlılık yoluyla kurulursa CUDA deposundan Ubuntu'nun imzalı, önceden derlenmiş modül yığınıyla çakışan bir DKMS sürücüsü gelebilir.

## Kanıt örneği

```text
CUDA repository source: /etc/apt/sources.list.d/cuda-compute-repo-lowpri.list
Not pinned below 0: nvidia-open, nvidia-driver-open, nvidia-dkms-open, nvidia-kernel-source-open, libnvidia-compute, nvidia-driver-595-open, libnvidia-compute-595
```

## Ne yapmalı

Bu paketleri `l=NVIDIA CUDA` için `-1` önceliğine sabitleyen bir preferences dosyası ekleyin. Yönetilen sürümü `uptriage fix UPT-DRV-002` olarak planlanıyor.

## Yanlış pozitifler

uptriage yalnızca CUDA etiketini veya sitesini hedefleyen, 0'ın altındaki `Pin-Priority` değerlerini okur. Başka origin seçicileriyle yazılmış pin'ler tanınmaz.
