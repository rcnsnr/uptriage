# UPT-DRV-001

[English](./UPT-DRV-001.md)

Varsayılan önem: **WARNING**

## Nedir

Kurulu NVIDIA sürücüsü en yeni NVIDIA OTA reçetesindeki sürüm değil: önde, geride ya da reçetenin paket seti yalnızca kısmen eşleşiyor (torn).

## Neden önemli

DGX Dashboard sistemi aynı reçetelerle karşılaştırır. İz dışındaki sistem "torn" görünebilir ve Dashboard güncellemesi sürücü dalını değiştirmeye çalışabilir.

## Kanıt örneği

```text
Vendor track: AHEAD (OTA driver 580.95.05; 2/2 installed recipe packages match)
```

## Ne yapmalı

Dal seçimini bilinçli yapın. Dalı yalnızca açık onayla değiştirin (`uptriage plan --include-platform --allow-branch-change`). Yalnızca bu bulguyu susturmak için sürüm düşürmeyin.

## Yanlış pozitifler

uptriage yalnızca kurulu reçete paketlerini sayar. Reçetedeki OEM firmware kontrolleri değerlendirilmez.
