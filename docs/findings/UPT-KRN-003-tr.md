# UPT-KRN-003

[English](./UPT-KRN-003.md)

Varsayılan önem: **WARNING**

## Nedir

Çalışan çekirdek dışında hiçbir kurulu çekirdekte çalışan dalın NVIDIA modülü yok.

## Neden önemli

Bir sonraki çekirdek başarısız olursa dönülecek bilinen sağlam bir çekirdek yok.

## Kanıt örneği

```text
Only the running kernel 7.0.0-1025-nvidia has a matching module
```

## Ne yapmalı

Bir önceki çekirdeği ve modül paketini yedek olarak kurulu tutun.

## Yanlış pozitifler

DKMS modülü kendi çekirdeği için eşleşen sayılır.
