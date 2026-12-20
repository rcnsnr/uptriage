# UPT-APT-002

[English](./UPT-APT-002.md)

Varsayılan önem: **CRITICAL**

## Nedir

`dpkg --audit` tamamlanmamış paket bildiriyor veya `apt-get check` (simülasyon) karşılanmamış bağımlılık bildiriyor.

## Neden önemli

Tutarsız sistemde güncellemeler yarıda kalabilir; uptriage bu durumda plan uygulamayı reddeder.

## Kanıt örneği

```text
dpkg --audit reports unfinished or broken packages
```

## Ne yapmalı

Önce durumu onarın, örneğin `sudo dpkg --configure -a` ve `sudo apt-get -f install` ile.

## Yanlış pozitifler

Aynı anda çalışan bir paket yöneticisi geçici bir sonuca yol açabilir; ardından doctor'ı tekrar çalıştırın.
