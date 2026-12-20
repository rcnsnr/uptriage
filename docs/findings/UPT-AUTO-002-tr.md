# UPT-AUTO-002

[English](./UPT-AUTO-002.md)

Varsayılan önem: **INFO**

## Nedir

needrestart kurulu ve liste moduna (`$nrconf{restart} = 'l'`) ayarlanmamış.

## Neden önemli

Etkileşimsiz oturumdaki paket güncellemelerinden sonra needrestart servisleri otomatik yeniden başlatabilir.

## Kanıt örneği

```text
restart mode not configured (automatic when not interactive)
```

## Ne yapmalı

uptriage kendi işlemlerinde `NEEDRESTART_SUSPEND=1` kullanır. Diğer araçların servisleri yeniden başlatmasını istemiyorsanız liste modunu ayarlayın.

## Yanlış pozitifler

Bulgu yalnızca `needrestart.conf` ve `conf.d/*.conf` dosyalarını okur.
