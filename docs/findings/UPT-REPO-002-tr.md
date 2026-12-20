# UPT-REPO-002

[English](./UPT-REPO-002.md)

Varsayılan önem: **INFO**

## Nedir

Kaynak dosyası bir vendor paketine ait olmayan bir Launchpad PPA'sı etkin.

## Neden önemli

PPA paketleri Ubuntu paketlerini Ubuntu'nun test etmediği veya yamalamadığı sürümlerle değiştirebilir.

## Kanıt örneği

```text
pipewire-debian/pipewire-upstream (/etc/apt/sources.list.d/pipewire-debian-ubuntu-pipewire-upstream-noble.sources)
```

## Ne yapmalı

PPA'ya hâlâ ihtiyacınız olduğunu doğrulayın. Değilse kaldırın ve bilinçli bir sürüm düşürmeyle Ubuntu paketlerine dönün.

## Yanlış pozitifler

Profilin vendor sahip listesinde olmayan vendor paketleri burada raporlanır.
