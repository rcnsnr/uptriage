# UPT-REPO-006

[English](./UPT-REPO-006.md)

Varsayılan önem: **INFO**

## Nedir

Bekleyen bir güncelleme birden fazla depo sitesi tarafından sunuluyor.

## Neden önemli

Paketi hangi deponun sağlayacağı pin'lere ve önceliğe bağlıdır; kaynak sessizce değişebilir.

## Kanıt örneği

```text
nvidia-container-toolkit 1.17.8-1: developer.download.nvidia.com, nvidia.github.io
```

## Ne yapmalı

Paket için tek bir depo bırakın ya da güvendiğiniz depoya sabitleyin.

## Yanlış pozitifler

Aynı arşivin aynaları da raporlanır.
