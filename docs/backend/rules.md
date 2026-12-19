# Kural ve uyarı kodları (başvuru)

Bu belge `nightshift layout check`'in ürettiği her kural ve uyarı kodunu anlatır: ne denetler, neden vardır, kötü ve iyi örnek, nasıl düzeltilir, varsa istisna. Bir hata satırı gördüğünüzde kodundan buraya gelin. Kodlar `standards/backend/core.yaml`, profil dosyaları (`profiles/sql.yaml`, `profiles/nosql.yaml`) ve kural scriptlerinden çıkarılmıştır: `scripts/layout.py` (S1–S3, LA), `scripts/placement.py` (A1–A4), `scripts/imports.py` (B0–B5, L3, LK), `scripts/migrations.py` (MG), `scripts/contracts.py` (CT, PG, DG), `scripts/content.py` (C1, CR, DB, EW, EX, PH), `scripts/client.py` (A4, CR, SZ), `scripts/surface.py` (C2–C6, D0–D3, L1, L2, L4, LS, LD, LP, LY, LT, HP, SZ), `scripts/amproj.py` (F2, F4, F7–F9; cephe `scripts/archmap.py`), `scripts/flowload.py` (F0, FS), `scripts/flowcheck.py` (FP), `scripts/routes.py` (O1), `scripts/check.py` (BL, CY, MG, OB, T1, UY), `scripts/reqs.py` (DM, MN, RQ), `scripts/data.py` (DC, DM, RS, SY), `scripts/apps.py` ve `scripts/system.py` (SY), `scripts/resources.py` (RS), `scripts/dmcheck.py` (P0, P1, P4, P5, P7, P8, P9), `scripts/dmspec.py` (P2, P3, P4, P5, P6), `scripts/dmread.py` (P10, P11; cephe `scripts/deploymap.py`), `scripts/deploy.py` (P2), `scripts/uimap.py` (U0–U12), `scripts/libmap.py`, `scripts/libtree.py` ve `scripts/afwrite.py` (AR, PK; cephe `scripts/archfacts.py`). `scripts/rules.py` kural çağrılarını sarmalar. Katmanların kendisini anlatan belgeler için [overview.md](overview.md) ile başlayın.

## Özet tablo

**Hata** olan kod çıkış kodunu 1 yapar ve `nightshift close` ile CI'ı durdurur; **uyarı** yalnız bildirir. Taban listesindeki eski hatalar sayılmaz (bkz. [Taban listesi](#taban-listesi)).

| Kod | Ad | Tür | Kısaca |
|---|---|---|---|
| [A1](#a1-kapalı-yerleşim) | kapalı yerleşim | hata (bir ileti uyarı) | Kökte, katmanda ya da envanterde olmayan yer |
| [A2](#a2-yasak-adlar) | yasak adlar | hata | Torba ve kategori adları |
| [A3](#a3-paket-dosya-kümeleri) | paket dosya kümeleri | hata | Paket kökünde ve alt pakette izinli dosyalar; zorunlu `__init__.py` |
| [A4](#a4-profil-ve-birim-şekli) | profil ve birim şekli | hata | `infra/database`, `infra/store`, yüzeyler, worker kapalı şekli; infra istemci şekli (uyarı) |
| [B0](#b0-ayrıştırılamayan-dosya) | ayrıştırılamayan dosya | hata | Sözdizimi hatası yüzünden import okunamadı |
| [B1](#b1-katman-matrisi) | katman matrisi | hata | Yasak yönde katman importu |
| [B2](#b2-yalıtım) | yalıtım | hata | lib paketleri ve yüzeyler birbirini import etmez |
| [B3](#b3-feature-sırası) | feature sırası | hata | Envanter sırası ve yalnız paket kökü |
| [B4](#b4-sdk-hapsi) | SDK hapsi | hata | Üçüncü taraf paket izinli yol dışında |
| [B5](#b5-infra-kullanımı) | infra kullanımı | uyarı / hata | Kullanıcısız infra paketi; yalnız `bootstrap` kullanıyorsa hata |
| [C1](#c1-içerik-kuralları) | içerik kuralları | hata | İşleyicide `try`, oturum çağrısı, oturum düzeyi `SET`, kiracı başlığı |
| [C2](#c2-servis-girdi-ve-çıktı) | servis girdi ve çıktı | hata | Servis `*In` alır, `*Out` döner |
| [C3](#c3-şema-adları) | şema adları | hata | `schema.py` yalnız `*In`/`*Out` |
| [C4](#c4-depo-sözleşmesi) | depo sözleşmesi | hata | Depo model alır, model döner |
| [C5](#c5-feature-içinde-port-yok) | feature içinde port yok | hata | Feature'da `Protocol` yok |
| [C6](#c6-modül-düzeyinde-istemci-yok) | modül düzeyinde istemci yok | hata | İstemci, `global`, singleton |
| [CR](#cr-core-standartları) | core standartları | uyarı | config dışında ortam okuma, doğrudan saat ve `uuid4`, kayıt yapılandırması yok, iskelet dışı modülde karar, katman import'u, giriş-çıkış, tek katman |
| [D0](#d0-d1-d2-paket-amacı-ve-yüzeyi) | paket sözdizimi | hata | Paket `__init__.py` ayrıştırılamıyor |
| [D1](#d0-d1-d2-paket-amacı-ve-yüzeyi) | paket amacı | hata | `__init__.py`'de amaç docstring'i yok |
| [D2](#d0-d1-d2-paket-amacı-ve-yüzeyi) | paket yüzeyi | hata | `__init__.py`'de `__all__` yok |
| [D3](#d3-docstring-biçimi) | docstring biçimi | hata | docstring biçimi uymuyor (tırnak, tek/çok satır, modül docstring'inden sonra boş satır) |
| [L1](#l1-lib-saflığı) | lib saflığı | hata | lib'de somut I/O |
| [L2](#l2-lib-dış-paket-izin-listesi) | lib dış paket | hata | İzin listesinde olmayan dış paket |
| [L3](#l3-lib-paket-kökü) | lib paket kökü | hata | lib'e yalnız paket kökünden girilir |
| [L4](#l4-motor-katmanı) | motor katmanı | hata | Aşama kapısı, yukarıyı bilmeme |
| [LK](#lk-test-çifti-üretimde-yok) | test çifti üretimde yok | hata | `testing.py` üretimde import edilmez |
| [S1](#s1-işleyici-dosya-adı) | işleyici dosya adı | hata | Dosya adı feature adı olmalı |
| [S2](#s2-zincir-kaydı) | zincir kaydı | hata | Ara katman dosyası listede kayıtlı olmalı |
| [S3](#s3-işleyici-kaydı) | işleyici kaydı | hata | İşleyici dosyası `HANDLERS`'ta kayıtlı olmalı |
| [F8](#f8-http-durum-tablosu) | HTTP durum tablosu | hata | Hata kodu `STATUS`'ta yok |
| [O1](#o1-veri-sahipliği) | veri sahipliği | hata | Başka feature'ın verisine erişim |
| [F0, F2, F4, F7, F9, FS, FP](#akış-dosyası-kodları) | akış denetimleri | hata / uyarı | Akış dosyası şeması ve kodla çelişki |
| [HP](#hp-tek-kullanıcılı-yardımcı) | tek kullanıcılı yardımcı | uyarı | `helpers.py` fonksiyonu tek yerde kullanılıyor |
| [SZ](#sz-büyüyen-dosya) | büyüyen dosya | uyarı | Servis ya da lib modülü 400, infra istemci modülü 200 kod satırını aştı |
| [LA](#la-lib-ağacı) | lib ağacı | hata / uyarı | `arch/libs.yaml` varken plan kusuru ya da kod sapması (hata); envanterdeki paket kayıtsız (uyarı) |
| [CY](#cy-servis-döngüsü) | servis döngüsü | uyarı | Feature içinde servisler döngü kuruyor |
| [LY](#ly-lib-döngüsü) | lib döngüsü | hata | lib içinde aşama ya da modül döngüsü |
| [LS](#ls-motor-durumsuz) | motor durumsuz | hata | `engine.py` cephe metodunda `__init__` dışında `self.x =` |
| [LD](#ld-degraded-listesi) | degraded listesi | hata | `ports.py` Protocol varken sonuç tipinde `degraded: list` yok |
| [LP](#lp-motor-port-yutması) | motor port yutması | hata | `engine.py` geniş `except` asıl portu yutuyor |
| [LT](#lt-tip-yolu) | tip yolu | uyarı | lib tipi kanonik yol dışında ya da interface'te |
| [C2L](#c2l-lib-açık-imzası) | lib açık imzası | hata | lib açık imzasında ham ya da tipsiz tip |
| [T1](#t1-test-paketi-eksik) | test paketi eksik | uyarı | Test klasöründe `__init__.py` yok |
| [AR](#ar-türetilmiş-dosya-bayat) | türetilmiş dosya bayat | uyarı | `arch/*.yaml` türevi kodla uyuşmuyor |
| [PK](#pk-paket-kartı-bayat) | paket kartı bayat | uyarı | Onaylanmış kart, onaydan sonra değişen kod |
| [SY](#sy-kök-mimari) | kök mimari | hata / uyarı | `arch/system.yaml` okunamıyor, bir bilgi iki yerde duruyor, apps/processes başvurusu ya da veritabanı türü yanlış (hata); süreç kod kanıtıyla uyuşmuyor (uyarı) |
| [DC](#dc-karar-kimliği) | karar kaydı | hata / uyarı | karar kimliği bozuk ya da iki kararda (hata); `superseded_by` ya da `resources` bilinmeyen yeri anıyor (uyarı) |
| [RQ](#rq-gereksinimler) | gereksinimler | hata / uyarı | `arch/requirements.yaml` biçimi, başvuruları ve data.yaml ile veri kuralları |
| [MN](#mn-test-ile-gereksinim) | test ile gereksinim | uyarı | bağlı test, FR'nin `does` cümlesiyle örtüşmüyor |
| [DM](#dm-planlı-veri-modeli) | veri modeli | hata / uyarı | `arch/data.yaml` biçimi bozuk, sahiplik iki yerde, kodda olup planda olmayan tablo ya da alan, planla koddaki tip, null, unique, ref, on_delete ya da enum farkı (hata); planlı ama kodda olmayan ya da okunamayan (uyarı) |
| [RS](#rs-dış-kaynak-kaydı) | dış kaynak kaydı | uyarı | Kaynak kaydı (`arch/system.yaml` `resources` ya da `arch/resources.yaml`) kodla, örnek ortam dosyasıyla ya da karar kaydıyla uyuşmuyor |
| [BL](#bl-düzelmiş-taban-kaydı) | düzelmiş taban kaydı | uyarı | Tabandaki eski hata artık yok |
| [MG](#mg-göç) | göç | uyarı (politikasız RLS + iki rol + kiracı kararı: hata) | `downgrade` yok; politikalı RLS'te `FORCE` yok (çok kiracılı); politikasız RLS; kiracı modeli kararı yok |
| [PG](#pg-üretim-açılış-denetimi) | üretim açılış denetimi | hata (mapped: uyarı) | `Settings`'te sır alanı var ama `config/checks.py` kapısı yok ya da `bootstrap`'ta çağrılmıyor |
| [DG](#dg-debug) | debug | hata (mapped: uyarı) | `Settings.debug` var ama `production_problems` bu ada bakmıyor |
| [CT](#ct-sözleşme-bağı) | sözleşme bağı | hata / uyarı | `# contract: <ad>.<kural>` bağı sözleşmedeki kuralla uyuşmalı; kimlik sözleşmede olmalı; bağsız kural uyarı; `credentials`/`passwords`/`pricing`/`tenancy`/`money` lib'inde sözleşme yoksa hata |
| [EX](#ex-sessiz-geniş-yakalama) | sessiz geniş yakalama | uyarı / worker'da hata | `except Exception` / `BaseException` / çıplak `except:` hatayı yutuyor: gövdede `raise` ya da kayıt çağrısı yok, satırda gerekçe yok; worker'da noqa muaf değil (EW) |
| [PH](#ph-zayıf-parola-özeti) | zayıf parola özeti | hata | lib `hash_password` / `verify_password` / `PasswordHasher` tuzsuz hashlib.md5/sha1/sha256 kullanıyor |
| [DB](#db-veritabanı-motoru) | veritabanı motoru | uyarı | Motor `hide_parameters=True` olmadan kuruluyor |
| [OB](#ob-kuyruk-ve-outbox-iskeleti) | kuyruk ve outbox iskeleti | uyarı | SQL'de queue/publisher/outbox/jobs/processed, NoSQL'de outbox/leases yok |
| [UY](#uy-eşlemeli-yerleşim) | eşlemeli yerleşim | uyarı | `layout: mapped` projede uyum sayısı |
| [P0–P11](#p0p11-dağıtım) | dağıtım | hata / uyarı | `deploy/` kapalı yerleşimi |

Kuralların bir kısmı makine tarafından yakalanmaz; "inceleme" etiketli kuralları reviewer diff'te arar. Bu belgede yalnız `nightshift layout check`'in ürettiği kodlar vardır; inceleme kuralları katman belgelerinde anlatılır.

## Çıktıyı okumak

```text
HATA   [A2] src/app/features/identity/utils.py: yasak dosya adı 'utils': torba ad
uyarı  [HP] src/app/features/orders/helpers.py: lonely: 1 kullanıcı; tek kullanıcılı yardımcı kullanıldığı dosyada özel fonksiyon olur (uyarı)
layout: 12 hata, 6 uyarı · tabanda 3 eski hata (nightshift layout baseline --list)
```

Satır biçimi `HATA|uyarı  [KOD] <depo-göreli yol>: <ileti>`'dir. Hatalar önce, uyarılar sonra, en sonda özet satırı gelir. Hata varsa çıkış kodu 1'dir. `--json` aynı bilgiyi `{"root", "errors", "warnings", "baseline"}` olarak verir; `--since <ref>` işin payını ayırır. Komut ayrıntıları: [../commands/layout.md](../commands/layout.md).

Bazı iletiler `dosya:satır` ya da `Sınıf.metot:satır` taşır. Satır numaraları (`:31`, `satır 7`, `(satır 1)`) taban listesi anahtarına girmez; satır kayınca eski hata "yeni" sayılmaz.

---

## A: yerleşim ve adlar

### A1: kapalı yerleşim

**Ne denetler.** Dosyanın bulunduğu yer standartta tanımlıdır: kökte yalnız `__init__.py`, `bootstrap.py`, `main.py`; ilk klasör bir katman adıdır; `infra`, `lib`, `features`, `interface` paketi envanterde yazılıdır; yüzey adı izinli listededir. Ayrıca profilin istediği paket envanterde olmalıdır (SQL: `database`, NoSQL: `store`).

**Neden.** Dosyanın nerede duracağı tartışma konusu olmasın; yeni bir paket (yapısal değişiklik) insan onayından geçsin.

✗

```text
HATA   [A1] src/app/stray.py: kökte yalnız __init__.py, bootstrap.py, main.py olabilir
HATA   [A1] src/app/api/routes.py: 'api' bir katman değil (katmanlar: core, config, infra, lib, features, interface, worker, bootstrap)
HATA   [A1] src/app/infra/access/__init__.py: 'infra/access' envanterde yok: önce nightshift layout scaffold infra access, yapısal değişiklik insan onayı ister
```

✓ Paketi `scaffold` ile aç; envanter güncellenir ve değişiklik `nightshift close`'ta insan onayına gider:

```bash
nightshift layout scaffold infra access --purpose "Erişim sağlayıcısı istemcisi."
```

Diğer iletiler: `'<katman>/<paket>' planlı paket, kodu henüz açılmadı` (`planned` listesindeki paket; `scaffold` onu envantere taşır), `'<katman>/<paket>' izinli değil` (yüzey adı kapalı listede yok), `inventory.infra içinde 'database' olmalı (profil sql ister)`. Envanterde olup klasörü olmayan paket için **uyarı** çıkar: `envanterde var ama klasör yok (uyarı)`.

**Düzeltme.** Dosyayı doğru katmana taşıyın ya da paketi `scaffold` ile açın; kök dizine dosya koymayın. **İstisna:** `architecture.yaml` `allow_files` (desenler kaynak köküne göredir, örneğin `infra/store/extra.py`; `src/app/…` yazılmaz) eşleşen dosyayı yerleşim denetiminden (A1, A3 yerleşimi, profil şekli A4) muaf tutar. Muaf tutmadıkları: ad kuralları (A2), profilin yasak yolları (NoSQL'de `migrations/`) ve paketin zorunlu `__init__.py` dosyası (A3 `zorunlu dosya yok`).

### A2: yasak adlar

**Ne denetler.** İşini söylemeyen torba adlar:

| Tür | Yasak |
|---|---|
| Klasör | `helpers`, `utils`, `util`, `common`, `misc`, `tools`, `managers`, `mappers`, `dto`, `dtos` |
| Dosya | `utils`, `util`, `common`, `misc`, `tools`, `manager`, `mapper`, `mappers`, `dto`; features'ta ayrıca `base` |
| Kalıp | `*_service`, `*_services`, `*_manager`, `*_helper`, `*_helpers`, `*_utils`, `*_mapper`, `*_dto` |
| Kategori adı (dosya) | `auth`, `core`, `security` (paket adı olabilir; işleyici klasörleri `routes/`, `channels/`, `handlers/`, `topics/`, `commands/` hariç) |

**Neden.** `utils.py` her şeyi çeker ve kimse sahibi olmaz; `ticket_service.py` büyüyen servisin yanına kardeş dosya açma kaçışıdır. Tek kavram, tek ad.

✗

```text
HATA   [A2] src/app/features/identity/utils.py: yasak dosya adı 'utils': torba ad
HATA   [A2] src/app/lib/pricing/core.py: dosya kategori adı taşıyamaz 'core': paket adı olabilir, dosya adı olamaz
HATA   [A2] src/app/features/orders/base.py: yasak dosya adı 'base': torba ad
```

✓ İşin adını söyleyin: `lib/pricing/discounts.py`, `features/identity/schema.py`; kategori adı gerekiyorsa paket yapın: `infra/auth/` (ya da `interface/api/routes/auth.py`).

**Düzeltme.** Dosyayı adlandırın ya da büyüyen servisi bölmek için `loading.py`/`saving.py`'ye ya da kavram alt paketine geçin ([features.md](features.md#servicepy-büyüdü-çare-sırası-sz-uyarısı)). **İstisna yok** (yasak adlar `allow_files` ile açılmaz).

### A3: paket dosya kümeleri

**Ne denetler.** `infra`, `lib`, `features`, `interface` katman kökünde `.py` olmaz (paket olmalı); feature kökünde yalnız `__init__.py, errors.py, wiring.py, adapters.py, helpers.py, service.py, schema.py, runner.py` durur; alt pakette `__init__.py, service.py, schema.py, errors.py, helpers.py, runner.py, loading.py, saving.py`; her paketin `__init__.py`'si zorunludur.

**Neden.** Bir feature'ı açan herkes aynı dosyaları aynı yerde bulur; `loading`/`saving` gibi geçiş dosyaları kökte dağılmaz.

✗

```text
HATA   [A3] src/app/features/orders/loading.py: features/orders kökünde bu dosya olmaz (izinliler: __init__.py, errors.py, wiring.py, adapters.py, helpers.py, service.py, schema.py, runner.py)
HATA   [A3] src/app/features/orders/support/misc.py: alt pakette bu dosya olmaz (izinliler: __init__.py, service.py, schema.py, errors.py, helpers.py, runner.py, loading.py, saving.py)
HATA   [A3] src/app/infra/cache.py: infra altında tek dosya olmaz, 'cache' bir paket (klasör) olmalı
HATA   [A3] src/app/features/orders: zorunlu dosya yok: __init__.py
```

✓ `loading.py` yalnız alt pakette (`features/orders/support/loading.py`); `infra/cache/` paket olarak `scaffold` ile.

**Düzeltme.** Dosyayı izinli bir ada taşıyın ya da alt paket açın. **İstisna:** `allow_files` dosyayı kümeden muaf tutar; zorunlu `__init__.py` eksikliğini muaf tutmaz.

### A4: profil ve birim şekli

**Ne denetler.** (1) Profilin veri paketi kapalı bir dosya kümesi taşır: SQL `infra/database` (`__init__.py, engine.py, uow.py, rls.py, base.py, notify.py, queue.py, publisher.py, models/*.py, repos/*.py, migrations/*.py, migrations/versions/*.py`; son ikisi eski göç yeri, yeni projede göçler kaynak kökünün dışındaki `migrations/`'tadır; `engine.py` ve `uow.py` zorunlu), NoSQL `infra/store` (`__init__.py, client.py, indexes.py, tenant.py, outbox.py, leases.py, collections/*.py, repos/*.py`; `client.py`, `indexes.py`, `tenant.py` zorunlu). (2) Her yüzey ve `worker` tek giriş dosyası, sabit klasörler ve tek seviye taşır. (3) NoSQL'de `**/migrations/**`, `**/alembic/**`, `infra/**/models/**` yasak yoldur. (4) Uyarı: veri paketi ve `telemetry` dışındaki infra paketi istemci şeklini taşır: rol dosyaları, zorunlu `client.py`, paket içi tek yön ([infra.md](infra.md#client)). Eşlemeli yerleşimde (4) bakılmaz.

**Neden.** Profilin yapısı bütün projelerde aynı kalsın; yüzeyin açtığı her şey `app.py`'de görünsün.

✗

```text
HATA   [A4] src/app/infra/database/cache.py: infra/database yalnız şunları taşır: __init__.py, engine.py, uow.py, rls.py, base.py, notify.py, queue.py, publisher.py, models/*.py, repos/*.py, migrations/*.py, migrations/versions/*.py
HATA   [A4] src/app/interface/api/middleware.py: interface/api yalnız şunları taşır: __init__.py, app.py, middleware/*.py, routes/*.py
HATA   [A4] src/app/infra/database: zorunlu dosya yok: uow.py
uyarı  [A4] src/app/infra/mailer: istemci paketinde şekil dışı dosya: helpers.py; izinliler: __init__.py, errors.py, types.py, parse.py, credentials.py, verify.py, client.py (docs/backend/infra.md "İstemci şekli") (uyarı)
```

✓ Önbellek ayrı infra paketidir (`infra/cache/`); ara katman `middleware/cors.py` içindedir ve `app.py`'de listelenir.

**Düzeltme.** Dosyayı doğru klasöre taşıyın ya da ayrı paket açın. **İstisna:** `allow_files` profil şeklini (dosya kümesi) aşar ama önerilmez; bu bir mimari karardır. NoSQL'in yasak yolları (`migrations/` vb.) ve A2 `allow_files` ile açılmaz.

---

## B: import kuralları

### B0: ayrıştırılamayan dosya

**Ne denetler.** Import okunamadığında (sözdizimi hatası) bildirilir; dosya için başka import kuralı çalışamaz.

```text
HATA   [B0] src/app/features/chat/service.py: ayrıştırılamadı: invalid syntax (satır 1)
```

Bozuk bir paket `__init__.py` (`infra`, `lib`, `features` altında) hem B0 hem [D0](#d0-d1-d2-paket-amacı-ve-yüzeyi) üretir; tek düzeltme sözdizimini onarmaktır.

**Düzeltme.** Sözdizimi hatasını giderin. **İstisna yok.**

### B1: katman matrisi

**Ne denetler.** Bir katmanın yalnız izinli katmanları import etmesini ([overview.md](overview.md#import-yönleri) matrisi).

**Neden.** Bağımlılık tek yönde akar; alt katman üst katmanı bilmez. Aksi hâlde `lib` veritabanına, `interface` altyapıya bağlanır ve katmanlar anlamını yitirir.

✗

```text
HATA   [B1] src/app/interface/api/routes/identity.py: interface -> infra import edemez: infra/store
```

```python
# interface/api/routes/identity.py
from app.infra.store import StoreClient       # ✗
```

✓ Çağrıyı feature servisine verin; yüzey yalnız servisi çağırır:

```python
from app.bootstrap import Container
# ... c.identity.login(data)
```

**Düzeltme.** Importu doğru katmandaki bir arayüze çevirin: yüzey ihtiyacı için bir feature servisi sarmalar ([infra.md](infra.md#yüzeyin-dış-sisteme-ihtiyacı)). **İstisna:** `architecture.yaml`:

```yaml
exceptions:
  - {from: worker, to: infra/store/leases, why: "iş kirası worker'ın kendi tablosudur"}
```

`from` ve `to` yol önekidir (dosya, klasör ya da `lib` için noktalı modül); `why` zorunludur. İstisna insan onayı ister.

### B2: yalıtım

**Ne denetler.** `lib` paketleri birbirini, `interface` yüzeyleri birbirini import etmez. Çekirdek `interface/http` hiçbir yüzeyi import etmez. Yüzeyler yalnız `interface/http`'yi kullanabilir. Uyarı: çekirdek (`deps.py`, `security/`, `middleware/` dahil) feature import ederse; feature kuralı yüzeyin `deps.py`'sine gider.

**Neden.** Bir yüzeyi ayrı sürece taşırken diğerlerini sürüklememek; bir lib kararını başka bir lib'e gömüp saf paketleri birbirine bağlamamak.

✗

```text
HATA   [B2] src/app/lib/pricing/engine.py: lib paketleri birbirini import etmez: pricing -> refunds
HATA   [B2] src/app/interface/webhooks/providers/stripe.py: interface paketleri birbirini import etmez: webhooks -> admin
uyarı  [B2] src/app/interface/http/deps.py: çekirdek interface/http feature bilmez: features/identity. Feature'a bağlı bağımlılığı (caller gibi) yüzeyin deps.py'sine taşı (ör. interface/http/api/deps.py); teknik parça interface/http/security/'de (uyarı)
```

✓ Ortak kavramı her lib paketi kendi dilinde tanımlar, feature çevirir; kavram tek alanınsa iki paket birleşir (karar `arch/decisions.yaml`). Yüzeyler arası ortaklık `interface/http` çekirdeğine ya da servise iner.

**Düzeltme.** Bağımlılığı feature'a taşıyın. **İstisna:** `exceptions` (B1 ile aynı biçim).

### B3: feature sırası

**Ne denetler.** `inventory.features` sıralıdır: soldaki feature yalnız sağındakileri, yalnız paket kökünden import eder.

**Neden.** Feature'lar arası döngüyü yapısal olarak imkânsız kılmak.

✗

```text
HATA   [B3] src/app/features/billing/billing/service.py: billing solundaki orders'i import edemez (envanter sırası)
```

```python
from app.features.conversations.schema import ConversationOut     # ✗ B3: yalnız paket kökünden
```

✓

```python
from app.features.conversations import ConversationOut
```

**Düzeltme.** Bağımlılığı tersine çevirin: ters yönlü tepki olayla kurulur ([events.md](events.md)); sıra yanlışsa `scaffold --position` ile yeni feature'ı doğru yere koyun (envanter değişikliği insan onayı ister). **İstisna:** `exceptions`.

### B4: SDK hapsi

**Ne denetler.** Üçüncü taraf paketlerin yalnız izinli yollarda import edilmesi: `httpx, requests, aiohttp, openai, anthropic, stripe, sendgrid, postmarker, resend, twilio` yalnız `infra`; SQL'de `sqlalchemy, asyncpg, psycopg, alembic` yalnız `infra/database`; NoSQL'de `pymongo, motor, beanie` yalnız `infra/store`; `redis` her iki profilde `infra`; `boto3` NoSQL profilinde `infra`. Tam liste: [infra.md](infra.md#sdk-hapsi-b4).

**Neden.** Dış sistemin değişimi tek pakete sığsın; feature ya da lib bir SDK'ya bağlanmasın.

✗

```text
HATA   [B4] src/app/features/orders/service.py: 'httpx' yalnız infra içinde import edilir
HATA   [B4] src/app/lib/refunds/http.py: 'requests' yalnız infra içinde import edilir
```

✓ İstemci `infra/<ad>/client.py`'de, servis onu kurucudan alır.

**Düzeltme.** Kullanımı `infra`'ya taşıyın. **İstisna:** projeye özgü ek hapis için `architecture.yaml` `confine: {paket: [yol, ...]}`; hapis kuralını gevşetmek mimari karardır.

### B5: infra kullanımı

**Ne denetler.** Her infra paketini bir feature, worker ya da başka bir infra paketi kullanmalıdır (`needs_user`). Kullanıcısı yoksa **uyarı**; yalnız `bootstrap` kullanıyorsa **hata**: sağlayıcı iş kuralını atlayıp yüzeye sızmış demektir. Kullanıcı katmanları (feature, worker) henüz yoksa kural erkendir ve çalışmaz. `nightshift layout init` `identity` feature'ını açar; identity veri paketini kullandığı için ilk `check` B5 vermez. Worker `infra`'yı yalnız `exceptions` satırıyla import edebilir (B1).

**Neden.** Yalnız `bootstrap` kurup yüzeye verdiği bir paket iş kuralı olmadan çalışır: yüzey doğrudan sağlayıcıyı çağırır.

✗

```text
uyarı  [B5] src/app/infra/llm: kullanıcısı yok (silinebilir mi?)
HATA   [B5] src/app/infra/llm: yalnız bootstrap kullanıyor; yeri o katman olmalı ya da features/worker/infra kullanmalı (yüzeyin ihtiyacıysa, ör. belge/jeton doğrulama: bir features servisi bu paketi sarar, bootstrap o servisi kurar, ara katman yalnız servisi çağırır; standards/backend/README.md "Yüzeyin dış sisteme ihtiyacı")
```

✓ Bir feature servisi paketi sarar (`XService.authenticate(token)`), `bootstrap` servisi kurar, yüzey yalnız servisi çağırır.

**Düzeltme.** Uyarı: paketi silin ya da kullanan feature'ı yazın. Hata: bir feature servisi paketi kullansın. **İstisna yok.**

---

## C: içerik ve sözleşme

### C1: içerik kuralları

**Ne denetler.** Dosya metninde yasak kalıplar. Yorumlar ve docstring'ler sayılmaz (kural, kuralı anlatan yorumu değil kodu yakalar). Beş kural:

| Nerede | Yasak | Neden |
|---|---|---|
| İşleyici klasörü (`routes/`, `providers/`, `channels/`, `handlers/`, `topics/`, `commands/`) | `try:` | İşleyici incedir: girdi → servis → çıktı; hata eşlemesi çekirdekte (`interface/http/errors.py`) |
| `interface/**` | kiracı başlığı: `"x-tenant…"` dizgesi ya da `x_tenant…: … Header()` parametresi | Kiracı istemcinin başlığından alınmaz; `caller` kimliği doğrularken aktörden çözer |
| `features/**` (SQL profili) | `session.add/add_all/delete/execute/merge/flush/commit(` | Feature veritabanına yalnız depo üzerinden gider; oturum çağrısı `infra/database` içinde kalır |
| `features/**` ve `infra/database/**` (SQL profili) | `execute`/`executemany`/`text(` ilk argümanı f-string veya `%` / `+` birleştirmesi | SQL metni kullanıcı girdisiyle birleştirilmez; parametreli sorgu kullanılır |
| Her yer (SQL profili) | `SET [SESSION] app.…` ya da `set_config(..., false)` | Kiracı ve istek ayarı transaction'la sınırlıdır: `SET LOCAL` ya da `set_config(..., true)`; oturum düzeyi ayar havuzdaki bağlantıyla sonraki isteğe sızar |

✗

```text
HATA   [C1] src/app/interface/api/routes/identity.py: işleyici incedir: girdi -> servis -> çıktı; hata eşlemesi çekirdekte (interface/http/errors.py)
HATA   [C1] src/app/interface/api/deps.py: kiracı istemcinin başlığından alınmaz; caller kimliği doğrularken aktörden çözer (README: Çok kiracılık)
HATA   [C1] src/app/features/orders/service.py: feature veritabanına yalnız depo (repo) üzerinden okur ve yazar; oturum çağrısı infra/database içinde kalır
```

```python
@router.post("/login")
async def login(data: CredentialsIn, c: Container = Depends(container)):
    try:                                              # ✗
        return await c.identity.login(data)
    except Exception:
        return None

def tenant(x_tenant_id: str = Header()): ...          # ✗
conn.execute(text("select set_config('app.tenant_id', :t, false)"))   # ✗ oturum düzeyi
```

✓

```python
@router.post("/login")
async def login(data: CredentialsIn, c: Container = Depends(container)):
    return await c.identity.login(data)               # hata AppError olarak yukarı çıkar

conn.execute(text("select set_config('app.tenant_id', :t, true)"), {"t": tenant_id})
```

**Düzeltme.** `try`'ı kaldırın, hatayı `AppError` yapıp `STATUS`'a ekleyin; kiracıyı aktörden alın; veritabanı çağrısını depoya taşıyın; `SET LOCAL` ya da `set_config(..., true)` kullanın. **Sınır:** değişkenle verilen `false` yakalanmaz; inceleyici bakar. **İstisna yok.** Ayrıntı: [tenancy.md](tenancy.md).

### C2: servis girdi ve çıktı

**Ne denetler.** `features/**/service.py` içindeki açık (alt çizgisiz) sınıf metotları ve modül fonksiyonları: parametre ve dönüş tipleri yazılı olmalı; girdi `*In`, düz değer, kap ya da bağlam tipi (`*Actor`, `*Context`, `*Page`, `PageRequest` `core.pagination`'dan, SQL'de `UnitOfWork`, `architecture.yaml` `context:`); en çok 3 düz değer; `*args`/`**kwargs` yok; dönüş `*Out`, düz değer, `None` ya da bunların kabı (`list[...]`, `Page[...]`, `Optional`, `dict[str, int]`). Ofset alanı yoktur. Depo sorgusundaki `OFFSET` inceleyici notudur.

**Neden.** Dış sözleşme `*In`/`*Out`'tur; modeller ve sözlükler yüzeye sızarsa sütun eklemek API'yi kendiliğinden değiştirir.

✗

```text
HATA   [C2] src/app/features/identity/service.py: IdentityService.raw:31 dict dönüyor: servis yalnız *Out döner (model ya da dict dışarı çıkmaz)
HATA   [C2] src/app/features/identity/service.py: IdentityService.peek:34 User dönüyor: servis yalnız *Out döner (model ya da dict dışarı çıkmaz)
HATA   [C2] src/app/features/orders/service.py: OrdersService.create:15 5 düz değer alıyor (en çok 3): bunları bir *In nesnesinde topla
```

Diğer iletiler: `dönüş tipi yazılmamış`, `'<ad>' parametresinin tipi yazılmamış`, `'<ad>': X alıyor: servis girdisi *In nesnesidir (ya da düz kimlik, bağlam)`, `*args/**kwargs alıyor`.

✓

```python
async def create(self, data: OrderIn, actor: Actor) -> OrderOut: ...
```

**Düzeltme.** Girdiyi `*In`'de toplayın, modeli `*Out`'a elle çevirin (`_out(model)`). Projeye özgü bağlam tipi için `architecture.yaml` `context: [Tenant]`. **İstisna yok.** Ayrıntı: [features.md](features.md#servicepy-in-alır-out-döner-c2).

### C3: şema adları

**Ne denetler.** `features/**/schema.py` içindeki her sınıf `*In` ya da `*Out` ile biter. `Enum` alt sınıfları ve alt çizgiyle başlayan taban sınıflar serbesttir.

**Neden.** Dış sözleşmenin dışında ara nesne, DTO ve eşleyici açılmasın.

✗

```text
HATA   [C3] src/app/features/identity/schema.py: UserDTO:20 şema sınıfı *In ya da *Out olmalı (girdi ya da çıktı; ara nesne yok)
```

✓ `class UserOut(FeatureOut): ...`

**Düzeltme.** Sınıfı `*In`/`*Out` olarak adlandırın ya da kaldırın (çeviri servis metodundaki `_özel` fonksiyonda). **İstisna yok.**

### C4: depo sözleşmesi

**Ne denetler.** `infra/*/repos/*.py` içindeki `*Repo` sınıflarının açık metotları: tipler yazılı; `dict`, `Dict`, `Any`, `object`, `Mapping`, `**kwargs`, `*args` yok; `add`/`save`/`insert`/`upsert` (ve ön ekli adlar) tek bir model alır.

**Neden.** Depo kalıcılığın sınırıdır; sözlük taşıyan depo şemayı gizler ve servis modeli kuramaz.

✗

```text
HATA   [C4] src/app/infra/database/repos/orders.py: OrdersRepo.add:8 dict kullanıyor: depo dict değil model alır ve model döner
HATA   [C4] src/app/infra/database/repos/orders.py: OrdersRepo.patch:14 **kwargs kullanıyor: depo dict değil model alır ve model döner
```

✓

```python
def add(self, order: Order) -> Order: ...
def set_status(self, order_id: str, status: str) -> None: ...      # kısmi güncelleme adıyla
```

**Düzeltme.** Modeli servis kursun; kısmi güncellemeyi `set_<alan>` gibi adlandırın. Diğer iletiler: `tipleri eksik`, `yazma metodu tek bir model alır`. **İstisna yok.**

### C5: feature içinde port yok

**Ne denetler.** `features/**` içinde `Protocol` alt sınıfı tanımlanmaz.

**Neden.** Port (dış işe soyutlama) lib motorunundur (`lib/<ad>/ports.py`); feature onu `adapters.py`'de uygular. Feature içinde soyutlama açmak katmanı bulanıklaştırır.

✗

```text
HATA   [C5] src/app/features/orders/service.py: Sink:10 feature içinde port (Protocol) tanımlanmaz: port motorundur (lib/<ad>/ports.py), feature onu adapters.py'de uygular; feature içinde soyutlama açılmaz
```

✓ `Protocol` `lib/<ad>/ports.py`'ye; uygulama feature'ın `adapters.py`'sine.

**İstisna yok.**

### C6: modül düzeyinde istemci yok

**Ne denetler.** `infra` ve `features` içinde modül düzeyinde SDK istemcisi kurulmaz (adı `Client`, `Pool`, `Redis`, `Session`, `Connection`, `Stripe`, `OpenAI`, `Anthropic` ile biten ya da `create_engine`, `connect`, `from_url`, `sessionmaker` çağrısı); `global` ifadesi, `SingletonMeta` ile tekil sınıf yoktur.

**Neden.** Süreç ömürlü nesneyi `bootstrap` bir kez kurar; modül düzeyinde nesne testi ve kapanmayı zorlaştırır. Saf fonksiyonda `@cache` serbesttir; `logger = logging.getLogger(__name__)` istemci sayılmaz.

✗

```text
HATA   [C6] src/app/features/orders/service.py: satır 7: modül düzeyinde istemci kuruluyor; süreç ömürlü nesneyi bootstrap kurar, sınıf constructor'dan alır
HATA   [C6] src/app/features/orders/service.py: satır 16: global durum; nesneyi bootstrap kurar, constructor'dan verilir
```

✓ İstemci sınıfın kurucusundan gelir ([infra.md](infra.md#nesne-ömrü-c6)). **İstisna yok.**

### CR: core standartları

**Ne denetler.** Uyarılar:
- Ortam değişkeni `config` dışında okunuyor (`os.environ`, `os.getenv`); `bootstrap.py` ve `main.py` sayılmaz, `lib` L1'dir. core da sayılır (giriş ölçütü: core ortam okumaz).
- `core/clock.py` varken başka bir dosyada (`core/clock.py` dışında) `datetime.now()`, `datetime.utcnow()` ya da `date.today()`; `core/ids.py` varken `uuid4()` ya da `uuid1()`. Model varsayılanı olarak verilmesi de sayılır (`default_factory=uuid4`, `default=datetime.utcnow`). `time.time()` sayılmaz (süre ölçümünde meşru). Dosya başına ilk satır bildirilir.
- `bootstrap.py` ya da `main.py` var ama hiçbir yerde kayıt yapılandırma **çağrısı** yok (`basicConfig`, `dictConfig`, `fileConfig`, `configure_logging`, `structlog.configure`; tanım ve import sayılmaz).
- İstemci paketinde `Exception`, `RuntimeError`, `ConnectionError` gibi yerleşik hatadan doğrudan türeyen açık sınıf (`verify.py` hariç: imza hatası gelen isteğindir): sağlayıcı hatası `core.errors` ailesinden türer.
- infra dosyasında `"Retry-After"` dizgesi geçiyor ama paketin hiçbir dosyası `core.retry` import etmiyor: başlık elle ayrıştırılıyor.
- İki ya da daha çok infra paketinde aynı gövdeli (en az üç deyim) özel yardımcı (`_ad`, modül fonksiyonu ya da metot). Parametre ve yerel değişken adları farklı olsa da aynı sayılır; `self` alanı kullanan metot (ağ yapar, core'a taşınamaz) ve yapısı farklı bağımsız yazım sayılmaz.
- İskelet dışı `core/<modül>.py` (`errors`, `actor`, `events`, `clock`, `ids`, `context`, `retry`, `pagination`, `schema` dışında) için `arch/decisions.yaml` kaydı `subject: core:<modül>`. Kayıt yoksa uyarı. Açık ve yerine geçmiş kayıt sayılmaz.
- Aynı dosya `core` dışında bir katman import ediyorsa uyarı. Ağ (`socket`, `urllib`, `http`, `requests`, `httpx`, `aiohttp`), `open` ya da kayıt kurulumu da uyarı. Ortam okuma yukarıdaki satırdadır.
- Dosyayı kullanan katman sayısı ikiden azsa ve `choice` içinde `her projede` yoksa uyarı. Çekirdeğin kendi import'u sayılmaz.

**Neden.** Ayar tek yerde ve açılışta doğrulanmazsa eksik değişken ya beklenmedik yerde çöker ya hiç görünmez. Saat ve kimlik tek yerden gelmezse zaman testte sabitlenemez, kimlikler sırasız kalır. Kayıt yapılandırılmazsa satırlar WARNING düzeyinde düz metindir ve istek kimliği taşımaz. Her istemci kendi hata ağacını ve yardımcısını yazarsa feature her sağlayıcıyı ayrı yakalar, bir kopyada düzeltilen hata ötekilerde kalır. Var olan projeleri kırmamak için uyarıdır.

```text
uyarı  [CR] src/app/features/orders/service.py: ortam değişkeni config dışında okunuyor; Settings'e alan ekle, bootstrap değeri verir (uyarı)
uyarı  [CR] src/app/infra/store/repo.py: satır 12: doğrudan sistem saati; zamanı core.clock Clock'tan al (bootstrap verir) (uyarı)
```

✓ Ayar `Settings` alanı olur, zaman ve kimlik `core`'dan gelir, kayıt `infra/telemetry` ile süreç başında yapılandırılır ([core.md](core.md)). Testler (`tests/`) denetlenmez.

---

## D: paket `__init__.py`

### D0, D1, D2: paket amacı ve yüzeyi

**Ne denetler.** `infra/<ad>/`, `lib/<ad>/`, `features/<ad>/` paketlerinin `__init__.py`'si: ayrıştırılabilir olmalı (D0); ilk satır tek cümlelik amaç docstring'i olmalı, scaffold'un yer tutucusu (`<amaç...`) kalmamalı (D1); `__all__` ile dışa açık yüzeyi listelemeli (D2). `interface` paketleri bu denetimin dışındadır.

**Neden.** Paketin ne yaptığı ilk satırdan okunur; başka paketler yalnız `__all__`'daki adları kullanır; çapa (`nightshift layout anchor`) bu bilgiden üretilir.

✗

```text
HATA   [D1] src/app/infra/llm/__init__.py: paketin amacı yok: ilk satıra tek cümlelik docstring yaz (çapa bunu gösterir)
HATA   [D2] src/app/infra/llm/__init__.py: dışa açık yüzey yok: __all__ listesi yaz (başka paketler yalnız bunları kullanır)
```

```python
from .client import LlmClient            # ✗ amaç ve __all__ yok
```

✓

```python
"""LLM istemcisi."""

from .client import LlmClient

__all__ = ["LlmClient"]
```

**Düzeltme.** Docstring ve `__all__` ekleyin; `scaffold --purpose "<cümle>"` amacı baştan yazar. **İstisna yok.**

### D3: docstring biçimi

**Ne denetler.** Kaynak kökündeki her `.py` dosyasında modül, sınıf ve fonksiyon docstring'lerinin biçimi: üç çift tırnak (`"""`) kullanılır; metin tek satırsa docstring tek satırda yazılır; metin birden çok satırsa açan ve kapayan `"""` kendi satırında durur; modül docstring'i ile ilk ifade (import) arasında tam bir boş satır olur (ilk ifade sınıf ya da fonksiyonsa bir ya da iki). Frontend'de aynı biçim `.ts` ve `.tsx` dosyalarındaki satır başı `/** */` açıklamasına uygulanır (`//` yorumu sayılmaz); tek satır `/** metin */`, çok satırda açan `/**` ve kapayan `*/` kendi satırındadır. Dosya başına her ihlal türünün ilki bildirilir. Eşlemeli (`layout: mapped`) projede denetlenmez; projenin kendi biçimi korunur. Frontend'de eşlemeli yerleşim yoktur.

**Neden.** Aynı bilgi aynı biçimde okunur; yazar ajan ve inceleyici biçim tartışmasına girmez, fark küçük ve temiz çıkar.

✗

```python
"""
Tek satırlık metin.
"""
import os


def f():
    """Başlık
    ikinci satır"""
```

```text
HATA   [D3] src/app/core/clock.py: satır 1: tek satırlık metnin docstring'i tek satırda yazılır: """metin"""
HATA   [D3] src/app/core/clock.py: satır 1: modül docstring'i ile ilk ifade (import) arasında tam bir boş satır olur (sınıf ya da fonksiyon başlıyorsa bir ya da iki)
HATA   [D3] src/app/core/clock.py: satır 8: çok satırlı docstring'te açan ve kapayan """ kendi satırında olur, metin aralarındaki satırlardadır
```

✓

```python
"""Tek satırlık metin."""

import os


def f():
    """
    Başlık
    ikinci satır
    """
```

**Düzeltme.** Biçimi elle düzeltin. Var olan bir projeye yeni sürümle gelen D3 ihlalleri `layout baseline --accept-growth` ile tabana alınabilir (insan kararı); yeni yazılan kod tabana girmez.

---

## L: lib

İhlal listesi, motorun `degraded` sonucu ve parola ile jeton tarifi denetim kodu değildir. Yerleri [lib.md](lib.md). L1, L2, L3, L4, LK, LY, LS, LD, LP, LT ve C2L aşağıda kalır.

### L1: lib saflığı

**Ne denetler.** lib'de somut I/O yoktur: saat, rastgelelik, ortam, dosya, süreç, ağ, veritabanı ve log; takma adlar çözülerek aranır, `if TYPE_CHECKING:` bloğu sayılmaz. Yasak adların tam listesi [lib.md](lib.md#somut-io-yok-l1)'de.

**Neden.** Karar kodu girdiyle deterministik olsun; testi veritabanı, ağ ve saat olmadan yazılabilsin.

✗

```text
HATA   [L1] src/app/lib/refunds/windows.py: random:1 (rastgelelik): lib somut I/O yapmaz; değeri argümanla ya da motorun portuyla al (gerekçeli istisna: architecture.yaml exceptions)
HATA   [L1] src/app/lib/refunds/windows.py: datetime.datetime.now:12 (saat): lib somut I/O yapmaz; değeri argümanla ya da motorun portuyla al (gerekçeli istisna: architecture.yaml exceptions)
HATA   [L1] src/app/lib/refunds/windows.py: pathlib.read_text:16 (dosya): lib somut I/O yapmaz; değeri argümanla ya da motorun portuyla al (gerekçeli istisna: architecture.yaml exceptions)
HATA   [L1] src/app/lib/refunds/windows.py: uuid.uuid4:20 (rastgelelik): lib somut I/O yapmaz; değeri argümanla ya da motorun portuyla al (gerekçeli istisna: architecture.yaml exceptions)
```

✓ Değer argümanla gelir, saat bir porttur:

```python
def refundable(paid_at: datetime, now: datetime, days: int) -> bool:
    return now - paid_at <= timedelta(days=days)
```

**Düzeltme.** Değeri argümanla alın; çalışmanın ortasında gerekirse `ports.py`'de bir port açın. **İstisna:** insan onayıyla `architecture.yaml`:

```yaml
exceptions:
  - {from: lib/recovery/codes.py, to: secrets, why: "kurtarma kodu: kriptografik rastgelelik"}
```

### L2: lib dış paket izin listesi

**Ne denetler.** lib yalnız standart kütüphaneyi, çekirdeğin listesini (`pydantic`, `pydantic_core`, `annotated_types`, `typing_extensions`, `regex`) ve projenin eklediği modülleri import eder.

**Neden.** Veritabanı, HTTP ve kuyruk istemcileri listede olmadığı için yakalanır; L1'in tamamlayıcısıdır (izinli paketin içine gizlenmiş I/O'yu statik analiz göremez).

✗

```text
HATA   [L2] src/app/lib/refunds/http.py: requests:1: lib'in izin listesinde değil; saf bir paketse architecture.yaml lib.external'a gerekçesiyle ekle, değilse kullanımı feature ya da infra'ya taşı
```

✓ Saf bir hesaplama paketi (örneğin parola özeti) gerekçeyle eklenir:

```yaml
lib:
  external:
    - {module: argon2, why: "parola özeti: deterministik hesaplama"}
```

**Düzeltme.** Paket saf değilse kullanımı feature ya da infra'ya taşıyın. **İstisna:** `lib.external` (insan onayı; `module` ve `why` zorunlu, yoksa `architecture.yaml` okunamaz).

### L3: lib paket kökü

**Ne denetler.** lib dışındaki katmanlar lib'i yalnız paket kökünden import eder: `from app.lib.pricing import PricingEngine`. Paket kökünün `__all__`'ında alt modül olarak dışa açılan ad (`from app.lib.pricing import evals`) serbesttir.

**Neden.** Paketin iç yapısı (aşamalar, modüller) değişebilsin; dışarıya yalnız kapı görünsün.

✗

```text
HATA   [L3] src/app/features/orders/schema.py: lib/pricing yalnız paket kökünden import edilir: lib/pricing/engine
```

✓ `from app.lib.pricing import PricingEngine` ve adı `__all__`'a eklemek. **İstisna yok:** `exceptions` L3'ü susturmaz. Testler kaynak ağacının dışındadır; L3 onlara uygulanmaz.

### L4: motor katmanı

**Ne denetler.** Aşaması (alt paketi) olan lib paketinde: aşamaya yalnız kapısından girilir (`from .scoring import score`); aşama paket kökünü ve `engine.py`'yi import etmez; başka bir aşamaya yalnız kapısından girer; kök yardımcısı aşama import etmez; cephe kendi paket kökünü import etmez. `if TYPE_CHECKING:` içindeki importlar sayılmaz.

**Neden.** Cephe aşamaları sırayla çağırır; alttaki katman yukarıyı bilirse motor döngüsel ve okunmaz olur.

✗

```text
HATA   [L4] src/app/lib/pricing/engine.py: rules/discounts: aşamaya yalnız kapısından girilir (doğrusu: from .rules import ...)
HATA   [L4] src/app/lib/pricing/rules/discounts.py: scoring/rank: başka aşamaya yalnız kapısından girilir (doğrusu: from ..scoring import ...)
HATA   [L4] src/app/lib/pricing/scoring/extra.py: (paket kökü): aşama paket kökünü import etmez (yukarıyı bilmez)
HATA   [L4] src/app/lib/pricing/text.py: rules: kök yardımcısı aşama import etmez (ortak kod aşamaların altında durur)
```

✓

```python
# engine.py
from .rules import apply            # kapıdan

# rules/discounts.py: başka aşamaya kapıdan
from ..scoring import score

# scoring/extra.py: paket kökü yerine kök yardımcısı
from ..types import Score
```

**Düzeltme.** Ortak kodu köke (kök yardımcısı) indirin. **İstisna yok.** (Ayrıca: `cephe kendi paket kökünü import etmez` iletisi `engine.py` içindeki `from . import ...` için çıkar.)

### LK: test çifti üretimde yok

**Ne denetler.** `lib/<ad>/testing.py` üretim kodunda (feature, `engine.py` dahil) import edilmez.

**Neden.** Test çiftleri yalnız testlerindir; üretimde `FixedClock` gibi sahte nesne çalışmasın.

✗

```text
HATA   [LK] src/app/features/orders/schema.py: testing.py yalnız testlerindir; üretim kodu import etmez: lib/pricing/testing
```

✓ Gerçek uygulamayı feature `adapters.py`'de yazın; test çifti yalnız `tests/` içinde import edilir. **İstisna yok:** `exceptions` LK'yi susturmaz. Denetim yalnız importa bakar; adların `__all__`'da yer almaması inceleme kuralıdır.

---

## S: yüzey kaydı

### S1: işleyici dosya adı

**Ne denetler.** `routes/`, `channels/`, `handlers/`, `topics/`, `commands/` altındaki dosyanın adı envanterdeki bir feature adıdır (`__init__.py` hariç). `webhooks/providers/` altında dosya adı sağlayıcı adıdır; S1 uygulanmaz.

**Neden.** Bir yüzey dosyası hangi feature'ı çağırdığını adıyla söylesin.

✗

```text
HATA   [S1] src/app/interface/api/routes/billing.py: işleyici dosyası bir feature adı taşımalı (envanter: identity)
```

✓ Dosyayı feature adıyla adlandırın (`routes/identity.py`) ya da önce feature'ı `scaffold` ile açın. **İstisna yok.**

### S2: zincir kaydı

**Ne denetler.** `<yüzey>/middleware/<ad>.py` (worker'da `runtime/<ad>.py`) dosyası yüzeyin `app.py`'sindeki `MIDDLEWARE` (worker: `RUNTIME`) listesinde geçmelidir. `interface/http` çekirdeğinde giriş dosyası `server.py`'dir: `http/middleware/<ad>.py` dosyaları `server.py` içindeki `MIDDLEWARE` listesinde aranır.

**Neden.** Sıra listede görünür; kayıtsız dosya ölü koddur.

✗

```text
HATA   [S2] src/app/interface/api/middleware/cors.py: interface/api/app.py içindeki MIDDLEWARE listesinde kayıtlı değil (sıra orada görünür; kayıtsız dosya ölü koddur)
```

✓

```python
from .middleware import cors

MIDDLEWARE: list = [
    cors,
]
```

**İstisna yok.**

### S3: işleyici kaydı

**Ne denetler.** İşleyici dosyası `app.py`'deki `HANDLERS` listesinde geçmelidir.

**Neden.** Yüzeyin açtığı her şey tek yerde listelenir.

✗

```text
HATA   [S3] src/app/interface/webhooks/providers/stripe.py: interface/webhooks/app.py içindeki HANDLERS listesinde kayıtlı değil (yüzeyin açtığı her şey orada listelenir)
```

✓ `from .providers import stripe` ve `HANDLERS = [stripe]`. `app.py` ortak kayıt dosyasıdır: her görev satır ekler, var olanı değiştirmez. **İstisna yok.**

---

## F8, O1 ve akış kodları

### F8: HTTP durum tablosu

**Ne denetler.** HTTP çekirdeğinden geçen girişlerin (`http`, `webhook`, `ws`, `tool`) akış dosyalarındaki her hata kodu `interface/http/errors.py` `STATUS` tablosunda bir HTTP durumuna eşlenmelidir. Hata kodu henüz kodda yazılmadıysa niyet çelişki sayılmaz.

**Neden.** İstemci hangi durumu alacağını bilsin; aynı hata her yüzeyde aynı duruma düşsün.

✗

```text
HATA   [F8] arch/flows/identity/identity.yaml#logout: 'no_session' hata kodu interface/http/errors.py STATUS'ta yok: istemci hangi HTTP durumunu alacak?
```

✓

```python
STATUS: dict[str, int] = {
    "email_taken": 409,
    "bad_credentials": 401,
    "no_session": 404,
}
```

Tablo yoksa ileti: `HTTP girişli akış var ama interface/http/errors.py STATUS tablosu yok (<kod>)`. **Düzeltme.** `STATUS`'a satır ekleyin (ortak kayıt dosyası: yalnız satır eklenir). **İstisna:** yalnız bir plan görevinin sonraki halkası bu satırı yazacaksa `nightshift close` erteler.

### O1: veri sahipliği

**Ne denetler.** `architecture.yaml` `owns` varsa, bir feature başka feature'ın tablosuna ya da deposuna doğrudan erişemez; hiçbir feature'a ait olmayan tablo da hatadır. `owns` yoksa denetim çalışmaz.

**Neden.** Verinin tek sahibi olsun; başkası yalnız sahibin servisinden ulaşsın.

✗

```text
HATA   [O1] src/app/features/identity/service.py: 'sessions' hiçbir feature'a ait değil (architecture.yaml owns)
```

(Başka feature'ın verisinde ileti: `'<tablo>' <sahip> feature'ının verisi; <feature> doğrudan kullanamaz (<ad>)`.)

✓

```yaml
owns:
  identity: [users, sessions]
```

ya da sahibin servisini çağırın. `shared` anahtarı herkesin olan veriyi listeler. **İstisna yok.**

### Akış dosyası kodları

`nightshift layout check` akış dosyalarını (`arch/flows/<feature>/<kavram>.yaml`) da denetler. Bu kodlar akış belgesinde ([arch-files.md](../arch-files.md)) ve `nightshift layout verify` çıktısında ayrıntılanır; burada özetlenir.

| Kod | Tür | Anlamı |
|---|---|---|
| F0 | hata | Akış dosyası şeması bozuk: yanlış yer, ad kalıbı, okunamayan YAML, tekil olmayan kimlik, doldurulmamış `TODO`, bilinmeyen alan, `owns` dışı veri (`'sessions' bu feature'ın verisi değil (owns)`) |
| F2 | hata | Gizli bağımlılık: kod bir paketi kullanıyor, akış adımlarında yok |
| F4 | hata | Akışa bağlanmamış HTTP ucu: uç feature servisini çağırıyor ama akışı yok |
| F7 | hata | Tanımsız dal: kod bir hata kodu atıyor, `outcomes`'ta yok |
| F9 | hata | Yazan giriş (`POST`/`PUT`/`PATCH`/`DELETE`/`job`/`schedule`) `outcomes` içinde en az bir `error` dalı taşımaz |
| FS | uyarı | Bir akış dosyasında 12'den fazla akış var: kavramı alt paketlere böl |
| FP | uyarı | Akış dosyasının yolu, servis metodunun koddaki alt paketini izlemiyor |

Kodu henüz yazılmamış akış hata vermez; eksikler `nightshift plan` ve `nightshift layout verify`'da görünür. `verify` ayrıca kendi kodlarını üretir; bkz. [../commands/layout.md](../commands/layout.md).

---

## Uyarılar

Uyarılar çıkış kodunu değiştirmez; yine de düzeltilmelidir.

### HP: tek kullanıcılı yardımcı

**Ne denetler.** `features/**/helpers.py` içindeki açık fonksiyonun aynı paketteki başka dosyalardan en az iki kullanıcısı olmalıdır.

**Neden.** `helpers.py` her şeyin çöplüğü olmasın; yalnız gerçekten ortak kod orada kalsın.

✗

```text
uyarı  [HP] src/app/features/orders/helpers.py: shared: 0 kullanıcı; tek kullanıcılı yardımcı kullanıldığı dosyada özel fonksiyon olur (uyarı)
uyarı  [HP] src/app/features/orders/helpers.py: lonely: 1 kullanıcı; tek kullanıcılı yardımcı kullanıldığı dosyada özel fonksiyon olur (uyarı)
```

✓ `lonely`'yi kullanıldığı dosyaya `_lonely()` olarak taşıyın.

**Düzeltme.** Kullanıcı sayısı 2'ye çıkarsa kalır. **İstisna yok.**

### SZ: büyüyen dosya

**Ne denetler.** `features/**/service.py` ve her lib modülü 400, infra istemci modülü 200 **kod satırını** geçerse (boş satır, yalnız yorum taşıyan satır ve docstring sayılmaz).

**Neden.** 400 bir inceleme eşiğidir: dosya birden çok kavramı taşıyor olabilir.

✗

```text
uyarı  [SZ] src/app/lib/refunds/big.py: 410 kod satırı (sınır 400): konu modülüne ya da aşamaya böl (uyarı)
```

(Servis için: `… (sınır 400): saf kararı lib'e taşı, dış çağrılı uzun metodu loading.py/saving.py'ye böl ya da kavrama göre alt paket aç; kardeş dosya açma (uyarı)`.)

**Düzeltme.** Servis: önce saf kararı `lib`'e taşıyın, sonra `loading.py`/`saving.py`, sonra kavram alt paketi ([features.md](features.md#servicepy-büyüdü-çare-sırası-sz-uyarısı)). lib: konu modülüne ya da aşamaya bölün. infra istemcisi: rol dosyalarına bölün (hatalar `errors.py`, yanıt çevirme `parse.py`, kimlik doğrulama `credentials.py`; [infra.md](infra.md#client)). Kardeş `ticket_service.py` açmayın (A2).

### LA: lib ağacı

**Ne denetler.** `arch/libs.yaml` varsa her kayıtlı paketin türünü, dosya listesini ve yazılmış kod ağacını karşılaştırır. Saf pakette alt klasör, derin klasör, aynı kavramın bölünmesi, motor iskelet eksiği ve planda olup kodda olmayan ya da kodda olup planda olmayan dosya hatadır. Envanterdeki lib paketinin kaydı yoksa uyarıdır. Dosya yoksa denetim susar.

**Neden.** Ağaç onaydan önce yazılır; yazar kendi klasörünü icat etmez.

✗

```text
HATA   [LA] arch/libs.yaml: lib/pricing: saf pakette alt klasör (quote/base.py)
HATA   [LA] lib/media_plan: lib/media_plan: cap.py kodda var, planda yok
```

✓ `files` listedeki dosyalar kodda durur; listede olmayan dosya yazılmaz.

**Düzeltme.** Planı ya da kodu kayda uydurun. Ağaç değişecekse önce `arch/libs.yaml` güncellenir.

### CY: servis döngüsü

**Ne denetler.** Bir feature içindeki `service.py` dosyaları doğrudan (A ↔ B) ya da dolaylı (A → B → C → A) döngü kurmaz.

✗

```text
uyarı  [CY] src/app/features/billing/invoices/service.py: servis döngüsü: invoices/service.py → ledger/service.py → invoices/service.py; bağımlılık tek yönde olmalı (uyarı)
```

✓ Genel olan (çok kavramın kullandığı) aşağıda, özel olan yukarıda durur: ortak kısmı üstteki `schema.py`/`helpers.py`'ye ya da `lib`'e taşıyın.

### LY: lib döngüsü

**Ne denetler.** lib içinde aşamalar arası ya da aynı klasördeki modüller arası döngü. `if TYPE_CHECKING:` içindeki importlar sayılmaz.

✗

```text
HATA   [LY] src/app/lib/pricing/engine.py: döngü (lib/pricing): engine → rules → scoring → engine; ortak kısım alta (köke) iner, bağımlılık tek yönde olmalı
```

✓ İki aşama birbirine ihtiyaç duyuyorsa ortak kısım köke (kök yardımcısı) iner.

### LS: motor durumsuz

**Ne denetler.** `engine.py` cephe sınıfında `__init__` dışındaki metotta `self.x =` (veya `+=`). Yalnız `kind: engine` / `engine.py` olan paket.

**Neden.** Aynı motor nesnesi eşzamanlı çağrılarda paylaşılır; çağrı verisi alanda durursa karar karışır.

✗

```text
HATA   [LS] src/app/lib/windows/engine.py: WindowEngine.evaluate:18 motor durumsuzdur; çağrı verisi self alanına yazılmaz, dönüş değerinde taşınır
```

✓ Kurucuda `self.clock = clock`; `evaluate` dönüşte `Window(...)` üretir.

### LD: degraded listesi

**Ne denetler.** `ports.py` içinde `Protocol` varken cephe metodunun dönüş tipi `degraded: list[...]` alanı taşır. `missing: bool` veya yalnız `ok: bool` yetmez.

**Neden.** Yardımcı adım turu bozmaz; tek bayrak hangi adımın düştüğünü söylemez.

✗

```text
HATA   [LD] src/app/lib/windows/types.py: Window: sonuç tipinde degraded: list[...] yok; ok bayrağı yetmez
```

✓ `@dataclass class Window: allowed: bool; as_of: datetime; degraded: list[Degraded]`

### LP: motor port yutması

**Ne denetler.** `engine.py` içinde `except Exception` / `BaseException` / çıplak `except:` ve gövdede `raise` yok.

**Neden.** Asıl port düşünce istisna çağırana çıkar. İlerleme (`ProgressSink`) dar istisna ile yutulur.

✗

```text
HATA   [LP] src/app/lib/windows/engine.py: satır 14: motor geniş yakalama asıl portu yutamaz; dar except (port istisnası) ve raise, ProgressSink yutması dar istisna
```

✓ `except ClockError: raise`; `except SinkError: pass`.

### LT: tip yolu

**Ne denetler.** lib'de tanımlı bir tipin (1) `interface`'e ulaşması, (2) lib dışından paket kökü dışındaki yoldan alınması ya da (3) feature `__init__.py`'sinden yeniden dışa açılması.

**Neden.** Kanonik yol lib'in paket köküdür; dış sözleşme feature'ın `*Out`'udur.

✗

```text
uyarı  [LT] src/app/features/orders/__init__.py: lib/pricing tiplerini yeniden dışa açıyor (parse): kanonik yol lib'in paket köküdür; kullananlar oradan alır (uyarı)
```

Diğer iletiler: `<lib> tipi interface'e ulaşıyor (<adlar>, <yol> üzerinden): dış sözleşme feature'ın *Out'udur (uyarı)`; `<lib> tipleri <yol> üzerinden alınıyor (<adlar>): kanonik yol from app.<lib> import ... (uyarı)`.

✓ Tipi `from app.lib.pricing import Quote` ile alın; yüzeye feature `*Out`'u döndürün.

### C2L: lib açık imzası

**Ne denetler.** Lib paket kökünün `__all__`'ındaki fonksiyon ve metotların parametre ve dönüş tipleri yazılı ve ham (`dict`, `Dict`, `Any`, `object`, `Mapping`) olmayan tiplerdir. Parametreli kap (`dict[str, Rights]`) ham sayılmaz. Hata ve enum sınıfları denetlenmez.

✗

```text
HATA   [C2L] src/app/lib/pricing/__init__.py: parse:6 açık imza tipli olmalı (data: Any): lib tipi kullan
```

✓ `def parse(data: QuoteRequest) -> Quote: ...`; ham tipler yalnız `_özel` fonksiyonlarda kalır.

### T1: test paketi eksik

**Ne denetler.** `test_*.py` dosyası olan her test klasöründe ve `tests/` köküne kadar üst klasörlerinde `__init__.py` vardır.

**Neden.** Aynalı ağaçta aynı adlı dosyalar (`test_service.py`) olur; pytest ancak her klasörde `__init__.py` varsa toplar.

✗

```text
uyarı  [T1] tests/unit: __init__.py yok: aynı adlı test dosyaları pytest'te çakışır (uyarı)
uyarı  [T1] tests/unit/features/orders: __init__.py yok: aynı adlı test dosyaları pytest'te çakışır (uyarı)
```

✓ Her klasöre boş `__init__.py` ekleyin.

### AR: türetilmiş dosya bayat

**Ne denetler.** `arch/entries.yaml`, `arch/auth.yaml`, `arch/tests.yaml`, `arch/runtime.yaml` ve `arch/packages/*.yaml` koddan türetilir ve elle yazılmaz. Bu dosyalar varsa her `check` onları yeniden türetip karşılaştırır; farklıysa ya da yoksa uyarı çıkar. (Dosyadaki `verified` bloğu karşılaştırmaya girmez.)

✗

```text
uyarı  [AR] arch/entries.yaml: kodla uyuşmuyor (4 satır farklı): ana dalda nightshift layout facts ile yenile (uyarı)
uyarı  [AR] arch/packages/infra.llm.yaml: türetilmiş dosya yok: nightshift layout facts ile üret (uyarı)
```

✓ Ana dalda `nightshift layout facts` çalıştırıp çıkan dosyaları commit'leyin. Türetilmiş dosyalar görev dallarında yazılmaz (birleşmede çakışırlar); `nightshift close` birleşmeden sonra onları yeniler.

### PK: paket kartı bayat

**Ne denetler.** `nightshift layout review <paket>` ile onaylanmış bir paket kartı, onaydan sonra paketin kodu değişirse bayat sayılır.

```text
uyarı  [PK] arch/packages/lib.credentials.yaml: lib/credentials gözden geçirildikten sonra değişti (bayat): yeniden oku, nightshift layout review lib/credentials (uyarı)
```

✓ Paketi yeniden okuyup `nightshift layout review <paket>` ile tekrar onaylayın (insan kararı).

### BL: düzelmiş taban kaydı

**Ne denetler.** `arch/baseline.json`'daki bir eski hata artık oluşmuyor. Bkz. [Taban listesi](#taban-listesi).

```text
uyarı  [BL] arch/baseline.json: 2 eski ihlal düzelmiş: nightshift layout baseline ile listeyi küçült (uyarı)
```

✓ `nightshift layout baseline` listeyi küçültür.

### MG: göç

**Ne denetler.** Göç kökünün `versions/*.py` dosyalarında (`alembic.ini` `script_location`'ının gösterdiği klasör; varsayılan `src` ile aynı seviyedeki `migrations/`; eski yer `infra/*/migrations/versions/*.py` de okunur, ama ayrıca "göçler kaynak paketinin içinde" uyarısı verir ve `nightshift layout migrate` taşır) (1) `downgrade` yok ya da gövdesi boş (yalnız `pass`/docstring); (2) RLS açılan tablo, göçler `downgrade()` gövdesi olmadan birlikte okunarak (modül sabitleri ve yardımcılar dahil; bir göçte `DISABLE` edilen tablo sayılmaz; yorumlar okunmaz; `ENABLE …, FORCE …` tek deyimde yazılabilir): politikası (`CREATE POLICY … ON <tablo>`) olan tabloda `FORCE ROW LEVEL SECURITY` yok; (3) politikası hiç olmayan tabloda RLS açılıyor. Tablo adı koddan geliyorsa (`f"ALTER TABLE {t} …"`) ad bilinmez: politika denetlenmez, FORCE sayıyla denetlenir.

Kiracı modeli `arch/decisions.yaml`'daki `{subject: tenancy, choice: single|multi}` satırından okunur. Tek kiracılıda FORCE istenmez. Karar yazılıysa ve dağıtım iki rolü kuruyorsa (`deploy/data/` altında `CREATE ROLE` taşıyan betik) politikasız RLS tablosu **hatadır**: "uygulama bu tabloları okuyamaz". İki rol, `deploy/data` altındaki bir `.sh`/`.sql` betiğinde (1 MB'a kadar) ya da göçte superuser olmayan bir giriş rolü kuran deyimden anlaşılır: `CREATE USER` ya da `LOGIN`'li `CREATE ROLE` (çok satırlı olabilir, `SUPERUSER` yazılmamış; deploy-init'in `01-roles.sh`'ı gibi). Bilerek yalnız sahibin kullandığı politikasız tablo için göçe aynı satırda gerekçeli bir yorum yazılır: `# rls-owner-only: <tablo> <gerekçe>`; aynı tablo iskeletin RLS testindeki `IGNORE` listesine de yazılır (biri göç denetimi, öteki canlı katalog denetimi içindir). Karar yoksa ve göçler RLS açıyorsa "kiracı modeli kararı yok" uyarısı çıkar; hata, karar yazılınca etkinleşir. Kayıt okunamıyorsa ya da iki etkin `tenancy` satırı çelişiyorsa uyarı çıkar ve kurallar kararsız denetlenir.

**Neden.** Göç geri alınabilmelidir. FORCE olmadan tablo sahibi RLS'yi aşar. Politikasız RLS tablosunu sahibi olmayan uygulama rolü hiç göremez: sorgu hata vermez, boş döner. Bu durumda FORCE önerilmez (sahibi de kilitler): ya uygulama rolüne politika yazılır ya da RLS açılmaz. Tek kiracılı projede koruma rol yetkileriyledir (bkz. [tenancy.md](tenancy.md)).

✗

```text
uyarı  [MG] migrations/versions/0001_orders_add.py: RLS politikalı tabloda FORCE ROW LEVEL SECURITY yok: orders. FORCE olmadan tablo sahibi RLS'yi aşar (uyarı)
uyarı  [MG] migrations/versions/0001_orders_add.py: downgrade yok ya da boş: göç geri alınabilmeli; geri alınamıyorsa nedenini raise NotImplementedError("...") ile yaz (uyarı)
```

✓

```python
def upgrade():
    op.execute("ALTER TABLE orders ENABLE ROW LEVEL SECURITY; ALTER TABLE orders FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY orders_tenant ON orders USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)")

def downgrade():
    op.execute("DROP POLICY orders_tenant ON orders")
    op.execute("ALTER TABLE orders NO FORCE ROW LEVEL SECURITY; ALTER TABLE orders DISABLE ROW LEVEL SECURITY")
```

Geri alınamayan göç nedenini yazar: `raise NotImplementedError("veri silinir")` boş sayılmaz.

### PG: üretim açılış denetimi

**Ne denetler.** `config/settings.py` içindeki `Settings` sınıfında adı `_secret`, `_key`, `_keys`, `_token` ya da `_password` ile biten bir alan varsa üç şey birlikte olmalı: `Settings`'te `app_env` alanı, `config/checks.py` içinde `production_problems` işlevi ve `bootstrap.py` ya da `main.py`'de `ensure_production` çağrısı. Yalnız alan adları yazılır, değer yazılmaz. Yalnız `config/settings.py`'deki `Settings` izlenir (başka dosyada tanımlanıp oradan dışa aktarılan sınıf görülmez). Eşlemeli (`layout: mapped`) projede uyarıdır; kapalı yerleşimde hatadır.

**Neden.** Üretim, geliştirme varsayılanı (`"dev-secret"`), boş ya da kısa bir sırla sessizce açılabilir; oturum imzası ya da API anahtarı tahmin edilebilir olur. Kapı açılışta durdurur; hata metni yalnız ayar adını taşır.

**Kapı ne yapar (şablon `config/checks.py`).** `app_env` küçük harfe çevrilip boşluğu atılarak okunur.

| `app_env` | Davranış |
|---|---|
| `development` (varsayılan) | Hiçbir şey denetlenmez |
| `staging` | Sorun varsa kayda uyarı yazılır, süreç açılır |
| `production` | Sorun varsa `SettingsError`, süreç açılmaz |
| başka (`prod`, yazım hatası) | `SettingsError`: bilinmeyen ortam |

Sorunlar: sır boş (`None` dahil), geliştirme varsayılanı değişmemiş, 32 karakterden kısa, yer tutucu (`change-me`, `example`, `dev-...`, 6 ve üzeri art arda `x`), iki sır aynı değerde.

```text
HATA   [PG] src/app/config/settings.py: sır alanları (session_secret) var ama üretim açılış denetimi eksik: Settings.app_env, config/checks.py production_problems ve bootstrap ya da main'de ensure_production çağrısı gerekir. Şablon: standards/backend/template/src/config/checks.py (uyarı)
```

```text
SettingsError: production ayarları güvenli değil: SESSION_SECRET: geliştirme varsayılanı değişmemiş; API_KEY: boş
```

**Düzeltme.** Şablonu (`config/checks.py`) projeye alın, `Settings`'e `app_env: str = "development"` ekleyin ve `bootstrap.start()` içinde `settings` yüklendikten sonra `ensure_production(settings)` çağırın. Yeni projeler bunu iskeletle birlikte alır. Sır alanını `field(default=..., repr=False)` ile tanımlayın: dataclass `repr`'i aksi hâlde değeri yazar. `arch/system.yaml` süreç kaydında `secrets: [session_secret]` varsa `ensure_production(settings, {"session_secret"})` yalnız o alanları denetler; `production_problems` de aynı `only` kümesini alır. Liste yoksa bütün sır alanları denetlenir. `debug` sır değildir; ona `DG` bakar.

### DG: debug

**Ne denetler.** `config/settings.py` içindeki `Settings` sınıfında `debug` alanı varsa `config/checks.py` içindeki `production_problems` gövdesi `debug` adını anmalı. Alan yoksa `DG` yoktur. Eşlemeli (`layout: mapped`) projede uyarıdır; kapalı yerleşimde hatadır. `verbose` ve `reload` bu kurala girmez.

**Neden.** Üretimde açık debug yığını ve iç durumu dışarı yazar. Sır kapısı bu alana bakmaz.

**Kapı ne yapar.** `development`'ta bakılmaz. `staging`'te `debug` açıksa kayda uyarı yazılır, süreç açılır. `production`'da `SettingsError`. Açık sayılanlar: `True` ve `"1"`, `"true"`, `"yes"`, `"on"`. İleti `DEBUG: production'da kapalı olmalı`. `only` sır listesi bu bakışı atlamaz.

```text
HATA   [DG] src/app/config/settings.py: Settings.debug var ama config/checks.py production_problems bu ada bakmıyor. Şablon: standards/backend/template/src/config/checks.py (uyarı)
```

**Düzeltme.** Şablondaki `production_problems` gövdesini alın ya da aynı bakışı yazın. Alanı kullanmıyorsanız `Settings`'ten silin.

### EX: sessiz geniş yakalama

**Ne denetler.** Kaynak ağacında `except Exception`, `except BaseException` (demet içinde olsa da) ya da çıplak `except:` varken gövdede (1) `raise` ve (2) `.debug/.info/.warning/.error/.exception/.critical/.log` çağrısı yok ve (3) `except` satırında `# noqa: BLE001` yok. Üçünden biri varsa uyarı çıkmaz. Dar yakalama (`except OSError`) denetlenmez.

**Neden.** Geniş yakalama hatayı sessizce yutarsa arıza görünmez olur: sağlık ucu "hazır" der, iş başarılı sayılır. Bilinçli yutmak serbesttir ama nedeni satırda yazılır; okuyan ve inceleyen niyeti görür.

```text
uyarı  [EX] src/app/features/admin/system/service.py: satır 62: geniş yakalama hatayı yutuyor; kaydet, yeniden fırlat ya da satıra `# noqa: BLE001 — <gerekçe>` yaz (uyarı)
```

**Düzeltme.** Hatayı kaydedin (`logger.exception(...)`), yeniden fırlatın (`raise X from e`) ya da bilinçli yutuyorsanız: `except Exception:   # noqa: BLE001 — hangi hata olursa olsun hazır değil` (şablon `surfaces/http/server.py`). Worker'da (`worker/**`) aynı yutma **EW** hatasıdır; `# noqa: BLE001` muaf değildir. `done()` yalnız başarıda; istisnada kaydet ve `queue.fail` yoksa yeniden fırlat.

```text
HATA   [EW] src/app/worker/app.py: satır 24: worker geniş yakalama hatayı yutamaz; kaydet ve yeniden fırlat ya da iş kaydını failed yap (noqa muaf değil)
```

### PH: zayıf parola özeti

**Ne denetler.** `lib/**` içinde `hash_password` / `verify_password` fonksiyonu veya `PasswordHasher` sınıfı gövdesinde `hashlib.md5` / `sha1` / `sha256` veya tuzsuz `hexdigest` çağrısı.

**Neden.** Tuzsuz SHA-256 parola özeti kırılır. Argon2 veya bcrypt gerekir (`architecture.yaml` `lib.external`). Standart kütüphane özeti yetmez.

```text
HATA   [PH] src/app/lib/credentials/hashing.py: hash_password: tuzsuz hashlib.md5/sha1/sha256 parola özeti; argon2 veya bcrypt kullan
```

**Düzeltme.** `argon2.PasswordHasher` (veya bcrypt) çağırın; algoritmayı `arch/contracts/credentials.yaml` ile bağlayın (`# contract: credentials.algorithm`).

### CT: sözleşme bağı

**Ne denetler.** `arch/contracts/<ad>.yaml` varsa (uygulamanın kendi `arch/contracts/` klasörü ve depo kökündeki ürün düzeyi olan): koddaki `# contract: <ad>.<kural>` (TypeScript'te `// contract: …`) bağları sözleşmenin `rules` satırlarıyla uyuşmalı. **Hata:** sözleşme dosyası okunamıyor ya da `rules` eşleme değil, dosyadaki `contract:` adı dosya adından farklı, bağdaki kimlik sözleşmede yok, aynı satırdaki sabitin değeri kuraldan farklı (`LIMIT = 2000  # contract: feed.members.limit`); `lib/credentials`, `lib/passwords`, `lib/pricing`, `lib/tenancy` veya `lib/money` varken `arch/contracts/<ad>.yaml` yok. **Uyarı:** uygulamanın kendi sözleşmesindeki bir kuralın kodda bağı yok. Sözleşme yoksa (hassas lib dışında) denetim yoktur. Kimlik en az bir noktalıdır (`<ad>.<kural>`), noktasız yorum (`# contract: C2 service`) bağ sayılmaz; kod değeri literal değilse (`Field(500)`, `None`) değer karşılaştırılmaz, kimlik yine denetlenir. Frontend (TypeScript) uygulamalarında da çalışır. Aynı kimlik uygulamanın ve kökün sözleşmesinde varsa hata.

**Neden.** Dış bir sistemin kuralı (satır sınırı, durum sayısı, tarih biçimi) çoğu zaman düzyazı belgede, karar kaydında ve kodda ayrı ayrı yaşar ve sessizce ayrışır. Kural tek yerde (kimlikli, makinece okunur) durur; kod ona bağlanır; değişiklik insan onayı ister.

```text
hata  [CT] src/app/config/limits.py: satır 2: feed.members.limit kodda 500, sözleşmede 2000: sözleşmeyi (insan onayıyla) ya da kodu düzelt
```

**Düzeltme.** Kural gerçekten değiştiyse sözleşmeyi güncelleyin (`arch/contracts/` değişikliği `nightshift close`'da insan onayı ister); kod yanlışsa sabiti düzeltin; kimlik yanlışsa yazımı. `nightshift layout verify`, bu bağı feature'dan ulaşılabilen bir modülde görürse kimliği anan bir test ister (`sözleşme` satırı).

### OB: kuyruk ve outbox iskeleti

**Ne denetler.** Backend, eşlemesiz projede veri paketi envanterdeyse kuyruk ve outbox dosyalarına bakar. SQL: `infra/database/queue.py`, `publisher.py`, `repos/outbox.py`, `repos/jobs.py`, `repos/processed.py`. NoSQL: `infra/store/outbox.py`, `leases.py`. Eksik dosya **uyarıdır**; `layout init` bunları yazar.

**Düzeltme.** Yeni projede `nightshift layout init`. Var olan projede dosyaları `standards/backend/profiles/sql/` ya da `nosql/` şablonundan ekleyin.

### DB: veritabanı motoru

**Ne denetler.** `infra/` altında ve göç kökünün `env.py`'sinde (`migrations/env.py`) `create_engine`, `create_async_engine`, `engine_from_config` ya da `async_engine_from_config` çağrısı sabit `hide_parameters=True` olmadan yapılıyor (`hide_parameters=False` ya da bir değişken de uyarılır; açık anahtar olmadan `**seçenekler` ile verilen çağrı denetlenmez).

**Neden.** SQLAlchemy hata metnine ve INFO kaydına SQL parametrelerini yazar. Tekil anahtar çakışması gibi sıradan bir hata, e-posta gibi kişisel veriyi kayda taşır. SQL iskeletinin `infra/database/engine.py` dosyası bunu ve `pool_pre_ping=True`'yu varsayılan açar.

```text
uyarı  [DB] src/app/infra/database/engine.py: create_engine hide_parameters=True olmadan: hata ve kayıt SQL parametrelerini (kişisel veri) taşır, satır 5 (uyarı)
```

### UY: eşlemeli yerleşim

**Ne denetler.** Standart yerleşimde olmayan bir projede (`layout: mapped` ve `map:` satırları) kaç dosya standart dışı konumda, kaç dosya eşlenmemiş; ayrıca eşleme çakışmaları. Uyum sayısıdır, hata değildir. Biçim: `eşlemeli yerleşim: N dosya standart dışı konumda, M dosya eşlenmemiş (uyarı)`. Eşlemeli yerleşimde paket şekli kuralları (zorunlu `__init__`, paket kökünden import, kayıt listeleri) çalışmaz; bağımlılık ve sahiplik kuralları çalışır. Eşleme için bkz. [arch-files.md](../arch-files.md).

### RS: dış kaynak kaydı

**Ne denetler.** Yalnız kaynak kaydı varsa (`arch/system.yaml` `resources` bölümü, yoksa `arch/resources.yaml`), kaydı kodla, örnek ortam dosyasıyla ve karar kaydıyla; hangi alanın nasıl denetlendiği [arch-files.md](../arch-files.md#archresourcesyaml) tablosunda. Bozuk kayıt (eşleme değil, yinelenen anahtar ya da kaynak, bilinmeyen alan, geçersiz `status`) da RS'dir.

**Neden.** Terk edilen sağlayıcının paketi kodda kalır, bağlantı anahtarı dağıtımda eksik kalır ve çalışma anında ortaya çıkar; "bu proje dışarıda kimle konuşuyor" sorusu beş dosya okunarak cevaplanır. Kayıt isteğe bağlı olduğu için uyarıdır.

```text
uyarı  [RS] arch/resources.yaml: authsaas kaldırıldı ama infra/authsaas paketi duruyor: paketi ve kullanımlarını sil (uyarı)
uyarı  [RS] arch/resources.yaml: mailer: bağlantı anahtarı örnek ortam dosyasında yok: MAIL_TOKEN (uyarı)
uyarı  [RS] src/app/infra/storage: hiçbir kaynağa bağlı değil: arch/resources.yaml'a kaynağını yaz (via: storage) (uyarı)
```

✓ Her dış kaynak bir satır, `via` ile paketine bağlı; `nightshift layout system` zinciri ve sapmaları gösterir.

### SY: kök mimari

**Ne denetler.** `arch/system.yaml` varsa: okunabilir mi, yalnız `apps`, `processes`, `resources` ve `deploy` bölümleri mi var, aynı bilgi eski yerde de duruyor mu (`arch/resources.yaml`, `architecture.yaml` `deploy:` bloğu), `providers` ortamları `deploy.environments`'ta mı; uygulama standardı geçerli mi, süreç bilinen uygulamayı ve süreci mi anıyor, veritabanı kaynağının türü profille uyumlu mu (hata). Uyarı: uygulama klasörü yok, süreç envanterde, `planned`'da ya da kaynak kökünde olmayan kodu çalıştırıyor, süreç `arch/runtime.yaml` kanıtıyla uyuşmuyor. Ayrıntı [arch-files.md](../arch-files.md#archsystemyaml).

**Neden.** Aynı bilgi iki dosyada durursa biri bayatlar ve hangisinin geçerli olduğu bilinmez.

```text
HATA   [SY] arch/resources.yaml: arch/system.yaml varken dış kaynaklar orada durur; bu dosya iki kaynak demektir: nightshift layout migrate
```

✓ `nightshift layout migrate` eski yerleri taşır.

### DC: karar kimliği

**Ne denetler.** `arch/decisions.yaml`: `id` yazılmışsa biçimi `D-0001` mi, aynı kimlik iki kararda mı (hata); `superseded_by` kayıttaki bir kararın kimliği ya da konusu mu, `resources` alanındaki adlar kaynak kaydında mı (uyarı; kaynak kaydı yoksa ya da okunamıyorsa denetlenmez). Hata taban listesine girmez. Ayrıntı [arch-files.md](../arch-files.md#archdecisionsyaml).

**Neden.** Başvurular kimlikle yapılır; iki kararda aynı kimlik ya da boşa giden bağ, işe hangi kararın alıntılanacağını belirsizleştirir.

```text
HATA   [DC] arch/decisions.yaml: D-0003 iki kararda: kimlik ve e-posta; birine yeni kimlik ver (sıradaki: D-0008)
```

✓ Kimliği düzelt (insan onayıyla); eksik kimlikleri `nightshift layout migrate` verir.

### RQ: gereksinimler

**Ne denetler.** `arch/requirements.yaml` varsa; `architecture.yaml` yokken de (şekillendirme kurulumdan önce; git deposu gerekir) koşar, o zaman `arch/data.yaml` biçimi de denetlenir ama özellik adı denetlenmez. Yalnız yapısal alanlardan çıkar, `does` cümlesinden çıkarım yapmaz.
- Biçim: bilinen anahtarlar, `FR-0001` ve `R-0001` kimlikleri tekil, `phase` `P<n>`, `scope` `own | assigned | all`, `trigger` yalnız `system` aktöründe ve `event:` ya da `schedule:` ile; `reads`, `writes` ve `uses` üçü de boş olamaz (hata).
- Başvurular: aktör `actors`'ta, kural `rules`'ta, `uses` kaynak kaydında (kayıt varsa), `feature` envanterde ya da `planned`'da (manifest varsa), akışın `satisfies` ile andığı FR dosyada (hata).
- `arch/data.yaml` varsa: `reads`/`writes`'taki varlık, `varlık.alan` ve durum geçişi `varlık.alan=değer` planda olmalı (değer enum'un değerlerinden); alanı planlı her varlığı en az bir FR yazmalı; ref hedefini ilk yazan FR'nin fazı ref'in doğduğu fazdan sonra olamaz (zorunlu ref varlıkla doğar, `null: true` ref onu açıkça yazan FR'nin fazında); `pii` alanlı varlığın onaylı `subject: retention:<varlık>` kararı olmalı ve `pii` alana (varlık anılmışsa varlığa) dokunan FR'de `scope` olmalı; `user.role` enum'u varsa `system` dışındaki her aktörün hesabını açan FR olmalı (ilk değer `user`'ı yazan FR'yle açılır) (hata).
- Uyarı: hiçbir FR'nin `rules`'ında anılmayan kural (göreve ulaşmaz); enum'un ilk değeri dışında hiçbir FR'nin `writes` ile ulaşmadığı değer; FR'nin `feature`'ı yazdığı varlığın sahibi değil (meşru olabilir: sahibin servisiyle yazar); alanı olmayan ya da `shared` varlığı hiçbir FR yazmıyor (kademeli benimseme).

Hata taban listesine girmez. Ayrıntı [arch-files.md](../arch-files.md#archrequirementsyaml).

**Neden.** Gereksinimler planın sözleşmesidir: anılan her şey bir dosyada planlı olmalı; aksi hâlde ajan eksiği uydurur.

```text
HATA   [RQ] arch/requirements.yaml: FR-0004: writes 'application.status=won': 'won' application.status değerlerinde yok (draft, submitted)
HATA   [RQ] arch/requirements.yaml: student: kişisel veri var ama onaylı saklama kararı yok (arch/decisions.yaml subject: retention:student)
uyarı  [RQ] arch/requirements.yaml: application.status: hiçbir FR'nin ulaşmadığı değer: rejected (ilk değer varsayılan sayılır) (uyarı)
```

✓ FR'yi, varlığı ya da kararı düzelt (insan onayıyla).

### MN: test ile gereksinim

**Ne denetler.** Akış `satisfies` ile bir FR'ye bağlıysa ve dalın testi dosyada bulunuyorsa, FR'nin `does` cümlesindeki en az dört harfli bir sözcük testin adında ya da gövdesinde geçmeli. Geçmiyorsa uyarıdır. Testi yazılmamış dal bu kurala girmez (`verify` söyler). RQ `does` cümlesinden çıkarım yapmaz.

```text
uyarı  [MN] tests/test_submit.py: FR-0001 (applications.applications.submit ok): test test_submit FR cümlesiyle örtüşmüyor (başvuruyu, gönderir) (uyarı)
```

**Düzeltme.** Testin adını ya da bir iddiayı FR'nin fiiliyle örtüştür. FR cümlesi yanlışsa onu düzelt (insan onayıyla).

### DM: planlı veri modeli

**Ne denetler.** `arch/data.yaml` varsa: biçimi (bilinen anahtarlar, kaba tipler `id, text, int, decimal, bool, date, datetime, enum, json, ref`, ref hedefi bir varlık mı, enum `values` taşıyor mu, feature envanterde ya da `planned`'da mı, bir modül adı iki varlıkta mı) ve sahipliğin `architecture.yaml` `owns`'ta da durup durmadığı (hata). Standart yerleşimde planı sql profilinde `infra/*/models/*.py` model sınıflarıyla, nosql profilinde `infra/store/collections/*.py` belgeleri ve `infra/store/indexes.py` tekillikleriyle kıyaslar (nosql'de `on_delete` kıyaslanmaz): kodda olup planda olmayan tablo ya da alan, tip, null, unique, ref hedefi, on_delete ya da enum değeri farkı hatadır; planlı ama kodda olmayan tablo ya da alan uyarıdır (fazı henüz gelmemiş olabilir). Birincil anahtar ve `tenant_id` planda yazılmaz; alanı olmayan varlık yalnız sahiplik içindir, kıyasa girmez. Kod yalnız standardın yazım biçiminden okunur (`Mapped[...]` + `mapped_column(...)`, `ForeignKey(..., ondelete=)`, `Enum(<sınıf>)`, `__table_args__` içindeki `UniqueConstraint`); klasik `Column`, tanınmayan tip, okunamayan ya da kendisi tablo olan taban sınıfı, çözülemeyen enum tahmin edilmez, "okunamadı" uyarısıdır. sql profilinde `arch/architecture.yaml` `tests.env.migrate` tanımlı ve `alembic check` koşmuyorsa uyarı verir: model değişip göç yazılmadıysa faz kapısı fark etmez. Hata taban listesine girmez. Bütün liste: `nightshift layout data-diff`; ayrıntı [arch-files.md](../arch-files.md#archdatayaml).

**Neden.** Plan sözleşmedir, kod gerçektir: fark ajanın sözüyle değil araçla bulunur. Kasıtlı sapmanın tek yolu planı kararla değiştirmektir; "farkı kabul et" listesi yoktur.

```text
HATA   [DM] arch/data.yaml: application.status: enum değerleri farklı (planda fazla: accepted) (kodda üye adları kıyaslanır: SQLAlchemy Enum adı saklar)
HATA   [DM] arch/data.yaml: application.extra: kodda var, planda yok (infra/database/models/application.py): data.yaml'a ekle (kararla) ya da koddan çıkar
uyarı  [DM] arch/data.yaml: student.name: planlı, kodda alan yok (infra/database/models/student.py) (uyarı)
```

✓ Kodu plana göre düzelt ya da planı kararla değiştir (insan onayı); sahiplik iki yerdeyse `nightshift layout migrate`.

### P0–P11: dağıtım

`nightshift layout check` `deploy/` klasörünü de denetler (P0 senaryo bloğu yok, P1 zorunlu dosya yok, P2 yer, P3 bildirilmemiş ortam, P4 depoda sır dosyası, P5 seed, P6 betik adı, P7 `Dockerfile.<x>`, P8 doldurulmamış iskelet, P9 geçersiz blok, P10 SQL projesinde iki veritabanı rolü ve göç adresi, P11 kodla uyum: kodun okuduğu ortam değişkeni `.env.example`'da yok ya da kodda iş/zamanlanmış iş var ama compose'da worker süreci yok). Bu kodlar taban listesine girmez; ayrıntı [../deploy/overview.md](../deploy/overview.md)'de.

---

## Taban listesi

Var olan bir projeyi nightshift'e bağlarken eski kodda yüzlerce ihlal olabilir. **Taban listesi** (`arch/baseline.json`) bilinen eski hataları dondurur: `nightshift layout check` onları saymaz ama özet satırında sayısını söyler; yeni hata ise sayılır.

```bash
nightshift layout baseline              # mevcut hataları tabana yazar (yalnız küçülür)
nightshift layout baseline --list       # yazmadan: kural ve pakete göre sayılar
nightshift layout baseline --list --details    # her kaydı tek tek
nightshift layout baseline --accept-growth     # listeyi büyütür (insan kararı)
```

**Kim çalıştırır.** İnsan (ya da `/nightshift:discover` akışı). Ajanlar listeyi okuyabilir (`--list`) ama yazamaz; writer'ın kuralı: "Taban listesi (`nightshift layout baseline`) senin değil.". İş worktree'sindeyken ana dizindeki taban listesi de geçerlidir: tabanı büyütmek ana dizinde verilen insan kararıdır ve iş dalındaki eski kopya onu görmezden gelmez.

Gerçek bir koşudan:

```text
$ nightshift layout baseline
arch/baseline.json: 3 ihlal (önce 0)

$ nightshift layout check
layout: 0 hata, 0 uyarı · tabanda 3 eski hata (nightshift layout baseline --list)

$ nightshift layout baseline --list --details
arch/baseline.json: 3 eski hata (check bunları saymaz; düzeldikçe liste küçülür)
  kural: A1 1, A2 1, A3 1
  paket:
    features/identity                2
    api/routes.py                    1
  kayıtlar:
    [A1] src/app/api/routes.py: 'api' bir katman değil (katmanlar)
    [A2] src/app/features/identity/utils.py: yasak dosya adı 'utils': torba ad
    [A3] src/app/features/identity/utils.py: features/identity kökünde bu dosya olmaz (izinliler)
```

Yeni bir ihlal eklenince:

```text
$ nightshift layout baseline
nightshift layout: taban listesi yalnız küçülür; 2 yeni ihlal var (önce düzelt). Büyütmek insan kararıdır: --accept-growth
```

Çıkış kodu 2'dir. Eski bir hata düzeltilince BL uyarısı çıkar ve `nightshift layout baseline` listeyi küçültür.

Kurallar:

- Yalnız **hatalar** tabana girer; uyarılar ve dağıtım (P) hataları girmez.
- Anahtar `[kural, yol, ileti]`'dir; yol kaynak köküne göredir (`features/identity/utils.py`). İletideki satır numaraları (`:31`, `satır 7`, `(satır 1)`; C6 ve B0 dahil) ve izinli dosya listeleri anahtara girmez; böylece satır kayması ya da standart genişlemesi eski hatayı "yeni" yapmaz.
- Yazma anında (`guard_scope`) tabandaki bir eski ihlalin dosyası düzenlenebilir; yeni yanlış yer yine kapalıdır.
- Taban listesi geçiş aracıdır: amaç boşalmasıdır.

## İstisna mekanizmaları

Satır içi istisna (örneğin `# noqa` ya da `# nightshift:ignore` yorumu) **yoktur**. Kuralın dışına çıkmanın yolları `arch/architecture.yaml`'dadır ve hepsi insan onayı ister:

| Alan | Neyi gevşetir | Zorunlu alan |
|---|---|---|
| `exceptions: [{from, to, why}]` | Yalnız import yönü kuralları B1/B2/B3 ve L1 saflık (dosya ya da klasör, modül ya da ad); LK, L3, B4 ve diğerlerini susturmaz | `from`, `to`, `why` |
| `lib.external: [{module, why}]` | L2 dış paket izin listesi | `module`, `why` |
| `confine: {paket: [yol]}` | B4 için ek SDK hapsi | – |
| `context: [Tip]` | C2 için ek bağlam tipi | – |
| `allow_files: [desen]` | A1, A3 ve profil şekli A4 (A2 ve profilin yasak yolları hariç) | – |
| `owns: {feature: [veri]}` | O1 veri sahipliği (kural değil, tanım) | – |
| taban listesi | Eski hataları dondurur | – |

`why` taşımayan istisna `architecture.yaml`'ı okunamaz yapar. İstisna eklemek ya da envanteri değiştirmek `nightshift close`'ta insan onayı gerektirir; kalıcı karar `arch/decisions.yaml`'a yazılır.

## Kırıcı API değişikliği

`nightshift close` ayrıca kırıcı API değişikliğini onaya bağlar (`*Out`'tan alan çıkması ya da tip değişmesi; `*In`'e varsayılansız alan eklenmesi, `*In`'den alan çıkması, varsayılanın kalkması, tipin daralması). Tabanda kendi tanımı dışında kaynakta hiç geçmeyen sınıf (scaffold yer tutucusu) yayınlanmamıştır, sayılmaz. Bu `nightshift layout check`'in bir kodu değildir; ayrıntı [contracts.md](contracts.md)'de.
