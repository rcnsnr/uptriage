# UPT-REPO-004

[English](./UPT-REPO-004.md)

Varsayılan önem: **WARNING**

## Nedir

`/etc/apt/trusted.gpg.d/` altındaki anahtarların sahibi paket yok ya da eski `/etc/apt/trusted.gpg` anahtarlığı var.

## Neden önemli

Buradaki anahtarlar tüm depolar için güvenilir sayılır; bu, depo başına `Signed-By` kapsamlamasını zayıflatır.

## Kanıt örneği

```text
/etc/apt/trusted.gpg.d/dgx_debian_prod.gpg: no owning package
```

## Ne yapmalı

Her anahtarı deposunun yanına taşıyın (örneğin `/etc/apt/keyrings/`) ve `Signed-By` ile kullanın.

## Yanlış pozitifler

Bir paketin kurduğu ve sonradan yeniden adlandırılan anahtarlar sahibini kaybeder.
