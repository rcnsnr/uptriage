# UPT-DRV-007

[English](./UPT-DRV-007.md)

Varsayılan önem: **WARNING**

## Nedir

Birden fazla dalın geçiş olmayan `nvidia-driver-<N>` veya `libnvidia-compute-<N>` paketleri kurulu.

## Neden önemli

Karışık dallar kullanıcı alanı kütüphanelerini ve çekirdek modülünü uyumsuz bırakabilir.

## Kanıt örneği

```text
Branch 580: libnvidia-compute-580
Branch 595: libnvidia-compute-595, nvidia-driver-595-open
```

## Ne yapmalı

Hangi dalın kullanıldığını kontrol edin (`cat /proc/driver/nvidia/version`) ve hiçbir şey ihtiyaç duymuyorsa diğer dalın paketlerini kaldırın.

## Yanlış pozitifler

Bazı iş yükleri uyumluluk için bilerek eski bir `libnvidia-compute-<N>` kurar.
