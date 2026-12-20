# UPT-KRN-005

[English](./UPT-KRN-005.md)

Varsayılan önem: **INFO**

## Nedir

`/lib/modules` altındaki dizinler imajı artık kurulu olmayan çekirdeklere ait.

## Neden önemli

Bunlar açılabilir çekirdek değildir; genellikle çekirdek kaldırıldıktan sonra artık modül dosyalarıyla kalır.

## Kanıt örneği

```text
/lib/modules/6.17.0-1014-nvidia
```

## Ne yapmalı

Bir şey yapmanız gerekmez. Yer kazanmak isterseniz elle silin.

## Yanlış pozitifler

Paket yöneticisi dışında derlenen çekirdekler imajlarını başka yerde tutabilir.
