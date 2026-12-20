# UPT-SYS-003

[English](./UPT-SYS-003.md)

Varsayılan önem: **WARNING**

## Nedir

`/` veya `/boot` üzerindeki boş alan `gates.min_free_mb` değerinin (varsayılan 2048 MiB) altında.

## Neden önemli

Dolu diskte paket indirme ve initramfs üretimi başarısız olup paketleri yarım yapılandırılmış bırakabilir.

## Kanıt örneği

```text
/boot: 180 MiB free (minimum 2048 MiB)
```

## Ne yapmalı

Güncelleme kurmadan önce yer açın; örneğin kullanılmayan çekirdekleri dikkatle kaldırarak.

## Yanlış pozitifler

Küçük ayrı bir `/boot` bölümü varsayılan alt sınıra hiç ulaşamayabilir; bu beklenen bir durumsa `gates.min_free_mb` değerini düşürün.
