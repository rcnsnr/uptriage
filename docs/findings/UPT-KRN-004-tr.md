# UPT-KRN-004

[English](./UPT-KRN-004.md)

Varsayılan önem: **WARNING** · yönetilen düzeltme planlanıyor

## Nedir

`apt-get -s autoremove` (simülasyon), eşleşen NVIDIA modülü olan ve yedek olabilecek bir çekirdeği kaldıracak.

## Neden önemli

Autoremove sonrasında başarısız bir çekirdek güncellemesi, çalışan GPU ile açılabilen hiçbir çekirdek bırakmayabilir.

## Kanıt örneği

```text
autoremove would remove linux-image-7.0.0-1019-nvidia
```

## Ne yapmalı

Başka bir bilinen sağlam çekirdek korunana kadar `apt autoremove` çalıştırmayın; örneğin onu elle kurulmuş olarak işaretleyin. Yönetilen koruma `uptriage kernels --protect-known-good` olarak planlanıyor.

## Yanlış pozitifler

Simülasyon mevcut otomatik kurulum işaretlerini yansıtır; çekirdeği elle işaretlemek sonucu değiştirir.
