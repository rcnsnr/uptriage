# UPT-KRN-002

[English](./UPT-KRN-002.md)

Varsayılan önem: **INFO**

## Nedir

GRUB'un varsayılan olarak açtığı çekirdek, çalışan çekirdek değil.

## Neden önemli

Reboot çekirdeği değiştirecek; yeni çekirdeğin NVIDIA modülüne ihtiyacı var.

## Kanıt örneği

```text
Running kernel: 7.0.0-1024-nvidia
Default boot kernel: 7.0.0-1025-nvidia
```

## Ne yapmalı

`uptriage preboot` çalıştırın ve başarılı olunca yeniden başlatın.

## Yanlış pozitifler

Yalnızca varsayılan giriş GRUB yapılandırmasından okunabildiğinde raporlanır.
