# Bekleme sinyali

[English](./wait-signal.md)

Yeni bir paket sürümünü kurmadan önce birkaç gün beklemek, yeni gerilemelerden
kaçınmanın yaygın yoludur. Bekleme sinyali, bir adayın ne zamandır mevcut olduğunu
gösterir. Yalnızca bilgilendirir; planı asla bloklamaz veya değiştirmez (ADR-026).

## Çevrimdışı (varsayılan)

`uptriage scan --write-state`, bu sistemin her aday sürümü ilk gördüğü tarihi
`/var/lib/uptriage/first-seen.json` dosyasına kaydeder. Tarama, `uptriage explain` ve
JSON çıktısı `first_seen` ile `first_seen_days` alanlarını gösterir. Ağ kullanılmaz.

## Çevrimiçi (opt-in)

```toml
[signals]
online = true      # varsayılan false
forum = false      # varsayılan false; NVIDIA geliştirici forumu konularını da ara
hosts = []         # boş = Ubuntu ve NVIDIA depo sunucularının yerleşik listesi
```

`online = true` iken uptriage, adayın paket dosyası için izin listesindeki bir depo
sunucusuna HTTPS `HEAD` isteği gönderir ve `Last-Modified` değerini yayın tarihi olarak
okur. `forum = true` ise ayrıca `forums.developer.nvidia.com` üzerinde paket adı ve
sürümünü arar ve konu sayısını raporlar. Cihazdan yalnızca paket dosyası yolu veya paket
adı ve sürümü çıkar: host adı, cihaz kimliği veya kurulu paket listesi gönderilmez. İzin
listesi dışındaki sunuculara (örneğin özel aynalara) hiç bağlanılmaz. İstekler 10 saniye
sonra zaman aşımına uğrar, bir kez yeniden denenir ve 24 saat önbelleğe alınır. Başarısız
sorgu hiçbir şey eklemez.
