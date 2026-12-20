# uptriage

NVIDIA veya AMD GPU'lu Ubuntu ve Debian sistemleri için GPU-bilinçli APT
güncelleme triyajı. uptriage, APT adaylarını riske göre gruplar ve GPU yazılım
yığınına hiçbir şey dokunmadan önce paketlerin tam olarak nasıl değişeceğini
gösterir — DGX OS veya Ubuntu çalıştıran
**NVIDIA DGX Spark, ASUS Ascent GX10 ve diğer NVIDIA GB10 sistemleri** birinci
sınıf desteklenir.

[English](README.md) · [Hızlı başlangıç](#hızlı-başlangıç) ·
[Desteklenen cihazlar](#desteklenen-cihazlar) · [Sponsor ol](#sponsor-ol)

[![Sürekli entegrasyon](https://github.com/rcnsnr/uptriage/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rcnsnr/uptriage/actions/workflows/ci.yml)
[![Apache-2.0 lisansı](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

![Örnek GX10 sisteminde platform, üretici, güvenlik ve rutin APT paketlerini gösteren salt okunur uptriage ekranı](docs/images/tui-overview.png)

**Bekleyen güncellemeleri inceleyin.** Kurulu ve aday sürümleri karşılaştırın,
paketin neden o risk katmanına girdiğini görün. Platform ve üretici satırlarını
terminal arayüzünde inceleyebilirsiniz. Her iki ekran görüntüsünde de sentetik
paket verileri kullanıldı.

## Hızlı başlangıç

Ubuntu 24.04 veya DGX OS üzerinde **v0.3.0** kodunu denemek için Python
3.12+ ve sistem `python3-apt` paketi gerekir. Bu tarama yerel APT dizinlerini
okur ve root yetkisi gerektirmez.

```bash
git clone https://github.com/rcnsnr/uptriage.git
cd uptriage
./bin/uptriage --no-tui
```

[Terminal arayüzünü açın](#kaynak-koddan-çalıştırma-salt-okunur-root-gerekmez)
veya [yayımlanan paketi doğrulayıp kurun](#sürüm-paketini-kurma).

## Güncelleme planını önizleme

![Üç ARM64 güvenlik paketini, indirme boyutunu, olası yeniden başlatma etkilerini ve devre dışı kurulum düğmesini gösteren plan](docs/images/tui-plan.png)

**Onay vermeden önce planı inceleyin.** **Security only** seçeneğini kullanın
veya paketleri tek tek işaretleyip **Preview plan** düğmesine basın. İndirme
boyutunu, beklenen etkileri ve kesin sürümleri kontrol edin. Görseldeki salt
okunur oturumda kurulum düğmesi devre dışıdır.

## uptriage neden var?

GB10 sistemlerinde geniş kapsamlı bir APT yükseltmesi, eşleşen NVIDIA modülü
olmadan yeni bir çekirdek kurabilir veya sürücü paketlerini yanlış depodan
çekebilir. Her iki durumda da GPU yeniden başlatmanın ardından
kullanılamayabilir. Üreticinin OTA kanalı ile Ubuntu deposu da farklı
takvimlerle ilerler. uptriage sistemi değiştirmeden önce bu riskleri
incelemenize yardımcı olur. Platform ve üretici güncellemeleri için varsayılan
kanal NVIDIA DGX Dashboard’dur. Diğer NVIDIA veya AMD GPU'lu masaüstü ve sunucu
Ubuntu/Debian sistemleri de aynı risk sınıfıyla karşı karşıyadır — eşleşen
modülü olmayan bir çekirdek veya yanlış depodan çekilen bir sürücü; uptriage
donanım doğrulaması tamamlanana dek bunları salt okunur sınıflandırır. Snap,
Flatpak ve fwupd desteği planlanıyor.

## Güvenli güncelleme akışı

1. **İnceleyin.** `uptriage` varsayılan olarak terminal arayüzünü (TUI) açar.
   Yerel APT dizinlerini okur ve bekleyen güncellemeleri risk katmanlarına
   ayırır. Genel toplamı ve seçili paket sayısını, geçerli filtre için de
   görünen ve seçilebilir paket sayılarını gösterir. Bu ekrandaki toplam indirme
   tahmini NVIDIA paketlerini dışarıda bırakır. Paketlerin kaynaklarına,
   sürümlerine ve sınıflandırma gerekçelerine bakabilirsiniz.
2. **Seçin.** Bir katman seçip **Select tier** düğmesine veya `a` tuşuna basarak
   uygun güncellemeleri işaretleyin. **Security only** T2 güvenlik
   güncellemelerini seçer. **Routine updates** bilinen bir etkisi tespit
   edilmemiş T2 ve T3 güncellemelerini seçer. Her hazır profil mevcut seçimin
   yerini alır. **Use** sütunundaki uzun tire, satırın yalnızca
   incelenebildiğini gösterir. Platform ve üretici güncellemeleri ile APT’de
   sabitlenmiş, kademeli dağıtılan veya geride bırakılmış paketler bu
   kapsamdadır. Gerekçeyi görmek için satırı seçin. **Select tier** diğer
   katmanlardaki seçimlerinizi korur.
3. **Önizleyin.** APT simülasyonu için **Preview plan** düğmesine basın. Kesin
   paket sürümlerini, dışarıda kalan paketleri, olası etkileri ve işlemi
   durduran güvenlik kontrollerini inceleyin. Özet, bağımlılıklar dahil plandaki
   paketlerin tahmini indirme boyutunu gösterir. Beklenen etkileri, plan
   nedeniyle yeniden başlatma beklenip beklenmediğini veya sistemde zaten böyle
   bir gereksinim olup olmadığını vurgular.
4. **Onaylayıp kurun.** Uygun paketleri kurmak için doğrulanmış Debian
   kurulumunu `sudo /usr/bin/uptriage` ile açın, planı inceleyin ve
   **Apply updates** düğmesini etkinleştirmek için `APPLY` yazın. Kurulum için
   otomatik sistem profili algılaması gerekir. uptriage onaylanan planı yeniden
   doğrular, paketleri kurulumdan önce indirir ve zorunlu güvenlik kontrolleri
   başarısız olursa durur. TUI simülasyon, indirme ve kurulum sırasında
   ilerlemeyi gösterir.

TUI, uygun APT güncellemelerini kurabilir. Komut satırında APT platform ve
üretici paket grupları ayrı ayrı seçilebilir. Ek kontroller için
**İncelenen planı uygulama** bölümüne bakın.

## Gereksinimler

Referans ortam Ubuntu 24.04 veya ona dayalı DGX OS’tur. uptriage, Python 3.12
veya üzeri ile eşleşen sistem `python3-apt` paketini gerektirir. Ubuntu 22.04’ün
varsayılan Python’u bu gereksinimi karşılamaz. Ubuntu 26.04, izole ARM64 APT
test ortamında denendi. GB10 donanım doğrulaması, Ubuntu 24.04 tabanlı DGX OS
referans cihazında yapılıyor.

## Sürüm paketini kurma

[v0.3.0 `.deb` paketini][v030-deb] indirin. `requirements-tui.lock`
ve `SHA256SUMS` dosyalarını [v0.3.0 sürüm sayfasından][v030-release] aynı dizine
indirin. Paketi ve sağlama toplamı listesini doğrulayın.

[v030-deb]: https://github.com/rcnsnr/uptriage/releases/download/v0.3.0/uptriage_0.3.0_all.deb
[v030-release]: https://github.com/rcnsnr/uptriage/releases/tag/v0.3.0

```bash
gh attestation verify uptriage_0.3.0_all.deb \
  --repo rcnsnr/uptriage --source-ref refs/tags/v0.3.0 \
  --signer-workflow rcnsnr/uptriage/.github/workflows/release.yml &&
  gh attestation verify SHA256SUMS \
    --repo rcnsnr/uptriage --source-ref refs/tags/v0.3.0 \
    --signer-workflow rcnsnr/uptriage/.github/workflows/release.yml &&
  sha256sum --check SHA256SUMS
```

Doğrulamadan sonra yerel paketi kurun. Paket TUI’yi içerir ve dağıtımın Python
ve `python3-apt` paketlerini kullanır.

```bash
sudo apt install ./uptriage_0.3.0_all.deb
uptriage --version
```

`--version` sürümü, bakım ekibini, lisansı, kaynak kod deposunu ve sorun
bildirim adresini gösterir. Doğrulanan dosyadan aynı sürümü yeniden kurmak için
`apt install` komutuna `--reinstall` ekleyin.

## Kaynak koddan çalıştırma (salt okunur, root gerekmez)

Kaynak kod dizininde sistem Python’uyla bir sanal ortam oluşturun ve Textual
arayüzünü kurun.

```bash
/usr/bin/python3 -m venv --system-site-packages .venv
. .venv/bin/activate
python -m pip install -e '.[tui]'
uptriage
```

## Komut satırından kullanma

Metin çıktılı tarama için `--no-tui` kullanın veya doğrudan bir alt komut
çalıştırın. Örneklerde kaynak kod dizinindeki başlatıcı kullanılır ve temel
bağımlılıklar yeterlidir. Debian kurulumunda `./bin/uptriage` yerine `uptriage`
kullanın.

```bash
./bin/uptriage --no-tui
./bin/uptriage scan --format json
./bin/uptriage doctor
./bin/uptriage explain libc6
./bin/uptriage profile
./bin/uptriage plan --tiers security
./bin/uptriage preboot
```

`uptriage doctor` salt okunur sağlık ve hijyen bulgularını raporlar: eşleşen NVIDIA
modülü olmayan çekirdekler, pin'lenmemiş CUDA sürücü paketleri, yinelenen veya
güvenilmeyen APT kaynakları ve daha fazlası. Her bulgu
[docs/findings](docs/findings/README-tr.md) altındaki bir sayfaya bağlanır. Yalnız
kritik bir bulguda 20 koduyla çıkar.

## İncelenen planı uygulama

Doğrulanmış Debian kurulumundan `sudo /usr/bin/uptriage apply --tiers security`
komutunu terminalde çalıştırın. Kesin paket sürümlerini inceleyip onaylayın.
Onaylı paketler indirildiğinde durmak için `--download-only` kullanın. Bir planı
daha sonra `apply --plan ID` ile kullanmak üzere kaydetmek için
`uptriage plan --save` komutunu root olarak çalıştırın. `uptriage history` yerel
ve özel işlem kayıtlarını gösterir ve root yetkisi gerektirir.

Varsayılan planlama katmanları güvenlik, Ubuntu güncellemeleri ve üçüncü taraf
paketleridir. Planı Ubuntu/ESM güvenlik güncellemeleriyle sınırlamak için
`--tiers security` kullanın. `--include-vendor` ve `--include-platform` ayrı
açık seçimlerdir. Platform kurulumu için doğrulanabilir bir önyükleme
yapılandırması ve etkileşimli terminalde `APPLY PLATFORM` onayı gerekir. Sürücü
dalı değişiklikleri ayrıca `--allow-branch-change` seçeneğini ve
`CHANGE DRIVER BRANCH` onayını gerektirir. uptriage, platform kurulumundan sonra
bir sonraki açılışta kullanılacak çekirdeği ve NVIDIA modülünü kontrol eder.
Bunları doğrulayamazsa sistemi yeniden başlatmamanızı söyler. İş yüklerinizde
kullanmadan önce paket kurulumunu Docker test ortamında sınayın.

## uptriage’ın yapmadıkları

- APT `dist-upgrade` komutunu yalnızca salt okunur simülasyonda kullanır.
  Dağıtım sürümü geçişleri uptriage dışında yönetilir. `full-upgrade` veya
  `do-release-upgrade` çalıştırmaz.
- Sürücü güvenlik yamalarını engelleyeceği için `apt-mark hold` kullanmaz.
- Platform (çekirdek ve sürücü) veya donanım yazılımı güncellemelerini otomatik
  kurmaz.
- Sistemi otomatik yeniden başlatmaz.
- Telemetri göndermez.

## Desteklenen cihazlar

| Sistem | Durum |
| --- | --- |
| ASUS Ascent GX10 (GB10) | Doğrulandı — referans cihaz |
| NVIDIA DGX Spark Founders Edition | Bekleniyor — doğrulama aranıyor |
| Diğer üreticilerin GB10 sistemleri | Bekleniyor — doğrulama aranıyor |
| Başka NVIDIA GPU'lu Ubuntu/Debian | Donanım-doğrulanmamış |
| AMD GPU'lu Ubuntu/Debian | Donanım-doğrulanmamış |

Otomatik algılama uygun profili seçer — GB10 sistemlerinde `gb10-dgxos` veya
`gb10-ubuntu`, diğerlerinde `ubuntu-nvidia` veya `ubuntu-amd`; hangi profilin
uygulandığını `uptriage profile` gösterir. **Donanım-doğrulanmamış** satırlar
yalnızca test ortamındaki sentetik paket verileriyle doğrulanmıştır, gerçek
donanımla değil; topluluk capture'ları onaylayana dek sonuçlarını yol gösterici
sayın. AMD sistemlerde GPU paketlerinin kendisi asla uygulanmaz: onları içeren
planlar donanım doğrulamasına dek G-INSPECT-ONLY geçidiyle engellenir. Her
durumda güncelleme uygulamak otomatik profil algılaması gerektirir ve güvenlik
geçitleri her planı kurulumdan önce yeniden doğrular.

Uptriage’ı bu sistemlerden birinde denediyseniz [donanımınızı ve salt okunur
tarama sonucunu bildirin][hardware-feedback]. Cihaz modelini, işletim sistemi
sürümünü ve uptriage sürümünü paylaşın. Sonucu özetleyin ve alıntılardan kimlik
bilgilerini çıkarın.

[hardware-feedback]: https://github.com/rcnsnr/uptriage/issues/new?template=hardware-feedback.yml

[Tasarım belgelerinin](docs/plan/) tamamı şu anda Türkçe olarak
yayımlanmaktadır. İleride İngilizce belgeler esas alınacak ve Türkçe çeviriler
`-tr` sonekiyle yanlarında yer alacaktır.

## Bağımsız proje bildirimi

uptriage bağımsız bir topluluk projesidir. NVIDIA Corporation veya herhangi bir
üreticiyle bağlantısı yoktur ve bu kuruluşların onayına ya da desteğine sahip
değildir. “DGX”, “DGX Spark” ve “NVIDIA”, NVIDIA Corporation’ın ticari
markalarıdır ve burada yalnızca uyumluluğu belirtmek için kullanılır.

## Sponsor ol

uptriage, Apache-2.0 lisanslı, ücretsiz ve açık kaynak bir projedir. GitHub
üzerindeki gönüllü sponsorluk, bakım, dokümantasyon ve GB10 donanımındaki
testleri destekler.
[Aylık 5 USD’den başlayan destek](https://github.com/sponsors/rcnsnr).

## Lisans

[Apache-2.0](LICENSE). Katkılarda DCO onayı gerekir. Ayrıntılar için
[katkı rehberine](CONTRIBUTING.md) bakın.
