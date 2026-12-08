# uptriage

[English](README.md)

**NVIDIA GB10 sistemlerinde GPU uyumluluğunu gözeten güncelleme aracı.** NVIDIA DGX OS
veya Ubuntu çalıştıran NVIDIA DGX Spark Founders Edition, ASUS Ascent GX10 ve diğer
üreticilerin GB10 modellerine yöneliktir.

**0.2.1 ön alfa** sürümü APT taramasını, salt okunur planlamayı ve açık onayla kurulumu
destekler. İlk 0.1 tasarımı salt okunur taramayı kapsıyordu.

## uptriage neden var?

GB10 sistemlerinde geniş kapsamlı bir APT yükseltmesi, eşleşen NVIDIA modülü olmadan
yeni bir çekirdek kurabilir veya sürücü paketlerini yanlış depodan çekebilir. Her iki
durumda da GPU yeniden başlatmanın ardından kullanılamayabilir. Üreticinin OTA kanalı
ile Ubuntu deposu da farklı takvimlerle ilerler. uptriage sistemi değiştirmeden önce bu
riskleri incelemenize yardımcı olur. Platform ve üretici güncellemeleri için varsayılan
kanal NVIDIA DGX Dashboard’dur. Snap, Flatpak ve fwupd desteği planlanıyor.

## Güvenli güncelleme akışı

1. **İnceleyin.** `uptriage` varsayılan olarak terminal arayüzünü (TUI) açar. Yerel APT
   dizinlerini okur ve bekleyen güncellemeleri risk katmanlarına ayırır. Genel toplamı
   ve seçili paket sayısını, geçerli filtre için de görünen ve seçilebilir paket
   sayılarını gösterir. Bu ekrandaki toplam indirme tahmini NVIDIA paketlerini dışarıda
   bırakır. Paketlerin kaynaklarına, sürümlerine ve sınıflandırma
   gerekçelerine bakabilirsiniz.
2. **Seçin.** Bir katman seçip **Select tier** düğmesine veya `a` tuşuna basarak uygun
   güncellemeleri işaretleyin. **Security only** T2 güvenlik güncellemelerini seçer.
   **Routine updates** bilinen bir etkisi tespit edilmemiş T2 ve T3 güncellemelerini seçer.
   Her hazır profil mevcut seçimin yerini alır. **Use** sütunundaki uzun tire, satırın
   yalnızca incelenebildiğini gösterir. Platform ve üretici güncellemeleri ile APT’de
   sabitlenmiş, kademeli dağıtılan veya geride bırakılmış paketler bu kapsamdadır.
   Gerekçeyi görmek için satırı seçin. **Select tier** diğer katmanlardaki seçimlerinizi
   korur.
3. **Önizleyin.** APT simülasyonu için **Preview plan** düğmesine basın. Kesin paket
   sürümlerini, dışarıda kalan paketleri, olası etkileri ve işlemi durduran güvenlik
   kontrollerini inceleyin. Özet, bağımlılıklar dahil plandaki paketlerin tahmini indirme
   boyutunu gösterir. Beklenen etkileri, plan nedeniyle yeniden başlatma beklenip
   beklenmediğini veya sistemde zaten böyle bir gereksinim olup olmadığını vurgular.
4. **Onaylayıp kurun.** Uygun paketleri kurmak için doğrulanmış Debian kurulumunu
   `sudo /usr/bin/uptriage` ile açın, planı inceleyin ve **Apply updates** düğmesini
   etkinleştirmek için `APPLY` yazın. Kurulum için otomatik sistem profili algılaması
   gerekir. uptriage onaylanan planı yeniden doğrular, paketleri kurulumdan önce indirir
   ve zorunlu güvenlik kontrolleri başarısız olursa durur. TUI simülasyon, indirme ve
   kurulum sırasında ilerlemeyi gösterir.

TUI, uygun APT güncellemelerini kurabilir. Komut satırında APT platform ve üretici
paket grupları ayrı ayrı seçilebilir. Ek kontroller için **İncelenen planı uygulama**
bölümüne bakın.

## Gereksinimler

Referans ortam Ubuntu 24.04 veya ona dayalı DGX OS’tur. uptriage, Python 3.12 veya
üzeri ile eşleşen sistem `python3-apt` paketini gerektirir. Ubuntu 22.04’ün varsayılan
Python’u bu gereksinimi karşılamaz. Ubuntu 26.04, izole ARM64 APT test ortamında
denendi. GB10 donanım doğrulaması, Ubuntu 24.04 tabanlı DGX OS referans cihazında yapılıyor.

## Sürüm paketini kurma

Sürüm yayımlandığında `uptriage_0.2.1_all.deb`, `requirements-tui.lock` ve `SHA256SUMS`
dosyalarını aynı dizine indirin. Paketi ve sağlama toplamı listesini doğrulayın.

```bash
gh attestation verify uptriage_0.2.1_all.deb \
  --repo rcnsnr/uptriage --source-ref refs/tags/v0.2.1 \
  --signer-workflow rcnsnr/uptriage/.github/workflows/release.yml &&
  gh attestation verify SHA256SUMS \
    --repo rcnsnr/uptriage --source-ref refs/tags/v0.2.1 \
    --signer-workflow rcnsnr/uptriage/.github/workflows/release.yml &&
  sha256sum --check SHA256SUMS
```

Doğrulamadan sonra yerel paketi kurun. Paket TUI’yi içerir ve dağıtımın Python ve
`python3-apt` paketlerini kullanır.

```bash
sudo apt install ./uptriage_0.2.1_all.deb
uptriage --version
```

`--version` sürümü, bakım ekibini, lisansı, kaynak kod deposunu ve sorun bildirim
adresini gösterir. Doğrulanan dosyadan aynı sürümü yeniden kurmak için `apt install`
komutuna `--reinstall` ekleyin.

## Kaynak koddan çalıştırma (salt okunur, root gerekmez)

Kaynak kod dizininde sistem Python’uyla bir sanal ortam oluşturun ve Textual arayüzünü
kurun.

```bash
/usr/bin/python3 -m venv --system-site-packages .venv
. .venv/bin/activate
python -m pip install -e '.[tui]'
uptriage
```

## Komut satırından kullanma

Metin çıktılı tarama için `--no-tui` kullanın veya doğrudan bir alt komut çalıştırın.
Örneklerde kaynak kod dizinindeki başlatıcı kullanılır ve temel bağımlılıklar yeterlidir.
Debian kurulumunda `./bin/uptriage` yerine `uptriage` kullanın.

```bash
./bin/uptriage --no-tui
./bin/uptriage scan --format json
./bin/uptriage explain libc6
./bin/uptriage profile
./bin/uptriage plan --tiers security
./bin/uptriage preboot
```

## İncelenen planı uygulama

Doğrulanmış Debian kurulumundan `sudo /usr/bin/uptriage apply --tiers security`
komutunu terminalde çalıştırın. Kesin paket sürümlerini inceleyip onaylayın. Onaylı
paketler indirildiğinde durmak için `--download-only` kullanın. Bir planı daha sonra
`apply --plan ID` ile kullanmak üzere kaydetmek için `uptriage plan --save` komutunu
root olarak çalıştırın. `uptriage history` yerel ve özel işlem kayıtlarını gösterir ve
root yetkisi gerektirir.

Varsayılan planlama katmanları güvenlik, Ubuntu güncellemeleri ve üçüncü taraf
paketleridir. Planı Ubuntu/ESM güvenlik güncellemeleriyle sınırlamak için
`--tiers security` kullanın. `--include-vendor` ve `--include-platform` ayrı açık
seçimlerdir. Platform kurulumu için doğrulanabilir bir önyükleme yapılandırması ve
etkileşimli terminalde `APPLY PLATFORM` onayı gerekir. Sürücü dalı değişiklikleri ayrıca
`--allow-branch-change` seçeneğini ve `CHANGE DRIVER BRANCH` onayını gerektirir. uptriage,
platform kurulumundan sonra bir sonraki açılışta kullanılacak çekirdeği ve NVIDIA
modülünü kontrol eder. Bunları doğrulayamazsa sistemi yeniden başlatmamanızı söyler.
İş yüklerinizde kullanmadan önce paket kurulumunu Docker test ortamında sınayın.

## uptriage’ın yapmadıkları

- APT `dist-upgrade` komutunu yalnızca salt okunur simülasyonda kullanır. Dağıtım sürümü
  geçişleri uptriage dışında yönetilir. `full-upgrade` veya `do-release-upgrade` çalıştırmaz.
- Sürücü güvenlik yamalarını engelleyeceği için `apt-mark hold` kullanmaz.
- Platform (çekirdek ve sürücü) veya donanım yazılımı güncellemelerini otomatik kurmaz.
- Sistemi otomatik yeniden başlatmaz.
- Telemetri göndermez.

## Desteklenen cihazlar

| Cihaz | Durum |
|---|---|
| ASUS Ascent GX10 | Doğrulandı (referans cihaz) |
| NVIDIA DGX Spark Founders Edition | Çalışması bekleniyor, doğrulama bekleniyor |
| Diğer üreticilerin GB10 sistemleri (MSI, Dell, HP, Lenovo…) | Çalışması bekleniyor, doğrulama bekleniyor |

Tasarım belgelerinin tamamı şu anda Türkçe olarak `docs/plan/` dizininde bulunur.
İleride İngilizce belgeler esas alınacak ve Türkçe çeviriler `-tr` sonekiyle yanlarında
yer alacaktır.

## Bağımsız proje bildirimi

uptriage bağımsız bir topluluk projesidir. NVIDIA Corporation veya herhangi bir üreticiyle
bağlantısı yoktur ve bu kuruluşların onayına ya da desteğine sahip değildir. “DGX”,
“DGX Spark” ve “NVIDIA”, NVIDIA Corporation’ın ticari markalarıdır ve burada yalnızca
uyumluluğu belirtmek için kullanılır.

## Lisans

Apache-2.0. `LICENSE` dosyasına bakın. Katkılarda DCO onayı gerekir. Ayrıntılar için
`CONTRIBUTING.md` dosyasına bakın.
