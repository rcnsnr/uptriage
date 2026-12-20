# UPT-KRN-001

[English](./UPT-KRN-001.md)

Varsayılan önem: **WARNING**

## Nedir

Kurulu çekirdeklerde NVIDIA modülü yok ya da çalışan sürücüden farklı bir dalın modülü var. Varsayılan açılış çekirdeği etkileniyorsa bulgu CRITICAL olur.

## Neden önemli

Böyle bir çekirdekle açılış (GRUB menüsünden veya başarısız bir güncellemeden sonra) sistemi çalışan GPU olmadan bırakır.

## Kanıt örneği

```text
6.11.0-1014-nvidia: no NVIDIA module
6.17.0-1008-nvidia: NVIDIA 590 module (running branch 595)
```

## Ne yapmalı

Bu çekirdeklerle açmayın. Kaldırın ya da eşleşen `linux-modules-nvidia-<dal>-open-<çekirdek>` paketini kurun. Her reboot'tan önce `uptriage preboot` çalıştırın.

## Yanlış pozitifler

GRUB yapılandırması yoksa varsayılan çekirdek, kurulu en yeni çekirdek olarak tahmin edilir.
