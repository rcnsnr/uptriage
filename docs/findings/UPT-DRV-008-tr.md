# UPT-DRV-008

[English](./UPT-DRV-008.md)

Varsayılan önem: **CRITICAL**

## Nedir

Sistemde NVIDIA sürücüsü çalışmalı (GB10 profili veya NVIDIA PCI aygıtı) ama yüklü NVIDIA modülü yok.

## Neden önemli

GPU kullanılamaz ve GPU güvenlik kontrolleri sürücü dalını doğrulayamaz.

## Kanıt örneği

```text
/proc/driver/nvidia/version is missing or unreadable
```

## Ne yapmalı

`lsmod | grep nvidia`, `dmesg | grep -i nvidia` ve `nvidia-smi` çıktısını kontrol edin. Çalışan çekirdeğin modül paketinin kurulu olduğunu doğrulayın.

## Yanlış pozitifler

`/proc/driver/nvidia` olmayan container veya chroot ortamları, host'ta sürücü olsa bile bunu raporlar.
