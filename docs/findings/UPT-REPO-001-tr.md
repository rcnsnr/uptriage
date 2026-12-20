# UPT-REPO-001

[English](./UPT-REPO-001.md)

Varsayılan önem: **WARNING**

## Nedir

Aynı depo URI'si ve suite birden fazla kaynak dosyasında tanımlı.

## Neden önemli

APT yinelenen hedefler için uyarı verir; bir dosyayı silmek depoyu beklenmedik şekilde etkin bırakabilir.

## Kanıt örneği

```text
https://dl.google.com/linux/chrome/deb stable: /etc/apt/sources.list.d/google-chrome-stable.list, /etc/apt/sources.list.d/google-chrome.list
```

## Ne yapmalı

Tek bir tanım bırakıp diğerini silin.

## Yanlış pozitifler

URI'ler sondaki eğik çizgi atılarak karşılaştırılır; farklı host adlı aynalar yineleme sayılmaz.
