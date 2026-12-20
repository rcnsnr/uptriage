# UPT-REPO-007

[English](./UPT-REPO-007.md)

Varsayılan önem: **WARNING**

## Nedir

Bir APT kaynağında `-proposed` suite etkin.

## Neden önemli

`-proposed`, Ubuntu yayımlamadan önceki güncellemeleri taşır; bunlar bozuk olabilir.

## Kanıt örneği

```text
/etc/apt/sources.list.d/ubuntu.sources: noble-proposed
```

## Ne yapmalı

Yayın öncesi güncellemeleri test etmiyorsanız suite'i kapatın.

## Yanlış pozitifler

Yok.
