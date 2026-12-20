# UPT-SB-001

[English](./UPT-SB-001.md)

Varsayılan önem: **WARNING**

## Nedir

Secure Boot açık, bir çekirdekte DKMS ile derlenmiş NVIDIA modülü var ve uptriage DKMS imza anahtarının (`/var/lib/shim-signed/mok/MOK.der`) Machine Owner Key olarak kayıtlı olduğunu doğrulayamıyor.

## Neden önemli

Secure Boot açıkken çekirdek yalnızca güvenilir bir anahtarla imzalanmış modülleri yükler. DKMS anahtarı kayıtlı değilse NVIDIA modülü reboot sonrasında yüklenmez ve GPU kullanılamaz.

## Kanıt örneği

```text
Secure Boot: enabled
DKMS NVIDIA module for: 6.8.0-51-generic
/var/lib/shim-signed/mok/MOK.der is not in the enrolled MOK list (MokListRT)
```

## Ne yapmalı

Anahtarı dağıtımınızın MOK yöntemiyle kaydedin ve bir sonraki açılışta onaylayın ya da MOK gerektirmeyen, Ubuntu'nun imzalı ve önceden derlenmiş `linux-modules-nvidia-*` paketlerine geçin. uptriage yalnızca EFI değişkenlerini okur; `mokutil` çalıştırmaz ve anahtarları değiştirmez.

## Yanlış pozitifler

Kayıtlı başka bir anahtarla imzalanmış modüller veya MOK listesini çalışan sistemden gizleyen firmware, anahtar eşleştirilene kadar raporlanır.
