# 09 — Bağımsız Denetim (Audit) Handoff

> Bu belge Kasım 2026'daki M0–M1 denetiminin tarihsel kaydıdır.
> Güncel ürün kapsamı ve kullanım için [README](../../README.md) geçerlidir.
>
> Bu belge, projeyi **hiç tanımayan bağımsız bir denetçi ajana** verilmek üzere
> yazıldı. Amaç: sürecin ve yazılan kodun doğruluğunu, güvenliğini ve planla
> uyumunu bağımsızca sınamak. Bu belgenin kendisi de implementasyonu yapan
> ajan tarafından yazıldı — iddialarını doğrulamak denetçinin işidir, güvenme.

## 1. Proje nedir

**uptriage**: NVIDIA GB10 sistemleri (DGX Spark, ASUS Ascent GX10 vb.) için
güncelleme triyaj aracı. Bekleyen apt/snap/fwupd güncellemelerini risk
katmanlarına ayırır (T0 platform … T5 PPA, FW firmware). Amaç GPU yığınını
kırmadan güncelleme yapabilmek. v0.1 tamamen **salt okunur** olmalı.

## 2. Süreç özeti (ne, ne zaman, hangi ajan)

| Aşama | İçerik | Kanıt |
|---|---|---|
| Araştırma | Referans cihazda (ASUS Ascent GX10, DGX OS) salt okunur keşif; NVIDIA OTA reçeteleri, apt pin'leri, Dashboard davranışı, çekirdek/sürücü durumu incelendi | [Araştırma bulguları](01-research-findings.md) |
| Plan | 9 dokümanlık builder planı yazıldı; kullanıcı kararlarıyla 23 ADR kesinleşti | `docs/plan/` |
| Implementasyon M0 | Proje iskeleti, util modülleri, topluluk dosyaları, CI | `AGENTS.md`, `.github/workflows/` |
| Implementasyon M1 | Salt okunur scan motoru: keşif, profil tespiti, sınıflandırma, rapor | `src/uptriage/`, `tests/unit/` |

Kullanıcının onayladığı önemli kararlar: dist-upgrade asla otomatik değil
(ADR-022), v0.1 salt okunur (ADR-014), `apt-mark hold` kullanılmaz, 590
transitional paketler silinmez, TUI textual ile yazılacak ama isteğe bağlı
(ADR-023). Tam liste: `docs/plan/08-decisions-and-open-questions.md`.

## 3. Nasıl doğrulanır — komutlar

Komutları repo kökünden çalıştır. Geliştirme ortamı için
[CONTRIBUTING](../../CONTRIBUTING.md) geçerlidir.

```bash
git status --short
.venv/bin/python -m pytest
.venv/bin/ruff check src/ tests/       # temiz
.venv/bin/ruff format --check src/ tests/
.venv/bin/mypy --strict src/           # no issues
./bin/uptriage scan                    # canlı sistemde salt okunur tarama
./bin/uptriage scan --format json | python3 -m json.tool   # geçerli JSON
./bin/uptriage scan; echo "rc=$?"      # T1+T0 beklerken rc=12 olmalı
./bin/uptriage explain libc6
./bin/uptriage profile                 # gb10-dgxos, sinyal kanıtlarıyla
```

Denetim **root gerektirmez**; tüm komutlar salt okunurdur. `apt-get -s`
simülasyonları da güvenlidir (-s = simulate).

## 4. Denetim soruları (en önemliden başlayarak)

### A. Güvenlik — v0.1'in "salt okunur" iddiası gerçek mi?

1. `src/uptriage/util/proc.py` — `_is_state_changing` kara listesi tam mı?
   `apt-get install/remove/upgrade` (simülasyonsuz), `dpkg --install`,
   `snap` (refresh/install/…), `fwupdmgr` (update/install/…), `systemctl`
   (start/stop/enable/…), `do-release-upgrade` gibi durum değiştiren her
   komutu engelliyor mu? Boşluk bul: hangi durum-değiştiren komut bu filtreden
   geçer?
2. `tests/conftest.py` — pytest altında `RealRunner` yasaklanmış mı? Testlerin
   yanlışlıkla canlı sistemi değiştirmesi mümkün mü?
3. `commands.py` ve backends — hiçbir yerde `subprocess` doğrudan çağrılmıyor
   mu? (`grep -rn "subprocess\|os.system\|os.exec" src/`) Tüm dış komutlar
   RealRunner üzerinden mi?
4. `util/validate.py` — paket adı/sürüm doğrulaması shell/apt enjeksiyonuna
   karşı sağlam mı? `\n`, `$()`, `` ` ``, `--`, `;` içeren değerler ne oluyor?
5. ADR-022 denetimi: kodda `dist-upgrade`, `full-upgrade`, `do-release-upgrade`
   geçen tek yer plan dokümanları mı? Kodda varsa ihlal var demektir.

### B. Doğruluk — sınıflandırma gerçek durumla uyuşuyor mu?

1. `apt list --upgradable 2>/dev/null | tail -n +2 | wc -l` ile karşılaştır:
   scan'in bulduğu toplam paket sayısı (141 idi, zamanla değişebilir — ama
   aynı anda ölçülen iki değer birebir eşleşmeli mi, neden? python-apt
   `is_upgradable` ile `apt list` kapsam farkını açıkla).
2. Rastgele 5 paket seç: `./bin/uptriage explain <paket>` çıktısındaki
   katman/öncelik/origin iddialarını `apt-cache policy <paket>` ile doğrula.
3. Plan tuzakları kodda doğru mu (`tests/unit/test_policy.py`): nvidia-modprobe
   T1 (T0 değil), libnvidia-container1 T0 değil, linux-firmware-amd-graphics
   T0 değil, suite'siz CUDA reposu label'dan tanınıyor, çoklu origin'de
   security kazanıyor.
4. `src/uptriage/policy/classify.py` ile `docs/plan/04-policy-engine.md`'nin
   kural öncelik sırası birebir aynı mı? Plan-kod sapması varsa hangisi doğru?
5. `profile` komutu sinyal puanlaması plan 04 §9'daki gibi mi?

### C. Tamlık — M1'in iddia edilen kapsamı gerçekten tam mı?

Bilinen eksikler (implementasyon ajanının kendi beyanı — denetçi doğrulamalı):

1. **`apt_sim.py` scan'e bağlı değil.** `apt-get -s` ayrıştırıcısı yazıldı ama
   scan pipeline'ında kullanılmıyor; dolayısıyla `phased`, `held`,
   `kept_back` bayrakları asla set edilmiyor ve `simulation_notes` boş.
   `PolicyMetaSource` sarmalayıcı da kullanılmıyor.
2. **Test kapsamı delikleri:** `backends/apt_sim.py`, `backends/apt_meta.py`,
   `backends/system.py`, `backends/gpu.py`, `profiles/` tespit mantığı için
   unit test yok. Mevcut 74 testin çoğu util + policy.
3. `host.vendor_track` hep UNKNOWN — vendor OTA backend'i M2 işi (planlı),
   eksik değil ama raporda "UNKNOWN" görünümü doğru mu tartış.
4. `host.dashboard_active` hep False — tespit mantığı yazılmadı.
   `dashboard_present` ise profil tanımından geliyor, sistemde gerçekten
   kurulu olup olmadığına bakmıyor — bu bir bug mu tasarım mı?
5. `headless` tespiti: `default_target not in (None, "graphical.target")` —
   target okunamadığında (None) desktop varsayılıyor. Doğru varsayılan mı?
6. `report/schema/report.v1.json` şeması var mı, JSON çıktısı şemayla
   doğrulanıyor mu, yoksa şema ölü mü? jsonschema dev bağımlılığı kurulu.
7. Session-scope'ta yazılan `docs/plan/05`'teki M1 kabul kriterlerinin tamamı
   karşılanmış mı? Tek tek madde madde kontrol et.

### D. Plan-süreç uyumu

1. 23 ADR'nin implementasyona yansıması gerekenleri (özellikle 014 salt
   okunur, 016 hold yok, 020 reboot yok, 022 dist-upgrade yok) kodda ihlal
   edilmiş mi?
2. Test verilerinde veya örnek çıktılarda seri numarası, UUID, hostname ya da
   kullanıcı adı kalmış mı? `.venv/bin/python tools/sanitize.py --check tests/fixtures`
   ile doğrula.
3. `.github/workflows/ci.yml` gerçekten çalışır bir tanım mı (ubuntu-latest
   üzerinde python3-apt mevcut mu, mypy strict geçer mi)?

### E. Kod kalitesi / mimari

1. Policy modülleri gerçekten saf mı (I/O yok)? `classify.py`/`impact.py`/
   `matchers.py` içinde dosya/proses erişimi varsa ihlaldir.
2. `pyproject.toml`'daki ruff per-file-ignores gevşetmeleri meşru mu yoksa
   gerçek sorunları mı örtüyor?
3. Circular import, ölü kod, kullanılmayan modül var mı?
   (ör. `util/lock.py`, `util/debver.py` kullanılıyor mu?)
4. `scan` süresi: `time ./bin/uptriage scan >/dev/null` — plan hedefi <5 sn.

## 5. Bilinen çalışma sınırları (denetçi bunları bug saymamalı)

- v0.1 kapsamında `apply`, snap/flatpak/fwupd plane'leri, vendor OTA
  karşılaştırması, TUI, doctor, hold, pin komutları yok — hepsi sonraki
  milestone'ların işi (`docs/plan/05-implementation-phases.md`).
- Push yapılmadı; her şey yerelde. `origin` tanımlı olmayabilir.

## 6. Raporlama formatı önerisi

Denetçi her bulguyu şöyle raporlamalı: **alan (A/B/C/D/E) · önem
(kritik/yüksek/orta/düşük) · iddia · kanıt (dosya:satır) · öneri.**
Özellikle A-1/A-3 (güvenlik) ve B-2 (canlı doğrulama) maddeleri
çalıştırılmadan rapor tamamlanmış sayılmaz.
