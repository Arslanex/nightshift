# Backend katmanları: her katmanın mimarisi ve kuralları

crew'un backend standardını katman katman anlatır. Kaynak metin `standards/backend/README.md` ve
`standards/backend/core.yaml`'dır; bu belge onları okumayı kolaylaştırır, yeni kural koymaz.

Kural etiketleri:
- **[A1]**, **[B2]**… — `crew layout check` zorlar; iş kapanışında ve CI'da hata (ya da belirtildiyse uyarı) verir.
- **[inceleme]** — makine yakalamaz; inceleyici ajan diff'te arar.
- **[tarif]** — standardın önerdiği tek yol; sapmak `arch/decisions.yaml`'a yazılan bir karardır.

---

## 0. Bütün resim

```
src/app/
├── main.py        süreç girişi (hangi yüzeyler, worker)
├── bootstrap.py   bileşim kökü: Container'ı bir kez kurar
├── core/          ortak teknik tipler
├── config/        ayarlar
├── infra/<ad>/    dış sistem
├── lib/<ad>/      saf karar
├── features/<ad>/ iş akışı
├── interface/     dışarının başlattığı girişler (http çekirdeği + yüzeyler)
└── worker/        bizim başlattığımız işler (kuyruk, saat)
```

| Katman | Import edebilir | Kod |
|---|---|---|
| core | — | B1 |
| config | core | B1 |
| lib | core | B1 |
| infra | core, config | B1 |
| features | core, config, infra, lib | B1 |
| bootstrap | core, config, infra, features | B1 |
| interface | core, config, features, bootstrap | B1 |
| worker | core, config, features, bootstrap | B1 |

Bütün katmanlar için ortak kurallar:
- Kökte yalnız `__init__.py`, `bootstrap.py`, `main.py` durur; listede olmayan dosya ya da klasör açılamaz **[A1]**.
- `infra`, `lib`, `features`, `interface` katmanlarında her şey pakettir; katman kökünde `.py` olmaz **[A1]**.
- Paket `__init__.py`'si ilk satırda amaç yazar ve `__all__` ile dışa açık yüzeyi listeler (infra, lib, features) **[D0–D2]**.
- Yasak adlar: klasör `helpers, utils, util, common, misc, tools, managers, mappers, dto, dtos`; dosya `utils, util, common, misc, tools, manager, mapper(s), dto`; `*_service, *_manager, *_helper(s), *_utils, *_mapper, *_dto` kalıpları; modül dosyası `auth.py`, `core.py`, `security.py` olamaz (paket adı olabilir; işleyici klasörleri hariç) **[A2]**.
- Dış kütüphaneler hapsedilir: `httpx, requests, aiohttp, openai, anthropic, stripe, sendgrid, postmarker, resend, twilio` yalnız `infra`'da; SQL'de `sqlalchemy, asyncpg, psycopg, alembic` yalnız `infra/database`'te; NoSQL'de `pymongo, motor, beanie` yalnız `infra/store`'da; `redis`, `boto3` yalnız `infra`'da **[B4]**.
- Yeni paket elle açılmaz: `crew layout scaffold <katman> <ad> [--kind ...]` **[tarif]**.

---

## 1. core

**Amaç:** her katmanın kullandığı teknik tipler. İş kavramı değildir.

```
core/
├── __init__.py
├── errors.py      AppError: bütün iş hatalarının tabanı (code taşır)
├── actor.py       Actor(id, tenant_id, roles), Actor.system(): isteği ya da işi başlatan kimlik
└── events.py      Event: feature'lar arası olay zarfı
```

- Hiçbir katmanı import etmez **[B1]**.
- Yalnız genel teknik tip: kimlik, sayfa (`Page`, `PageRequest`), aktör, hata tabanı. Bir iş kavramı sırf iki feature kullanıyor diye buraya taşınmaz **[inceleme]**.
- `Actor`'a alan eklemek (ör. `scopes`) mimari karardır **[tarif]**. İnsan olmayan başlatıcı için `Actor.system(tenant_id)`.

## 2. config

**Amaç:** ayarlar. `config/settings.py` içinde `Settings` (frozen dataclass ya da pydantic-settings).

- Yalnız `core` import eder **[B1]**.
- Ortamdan okuma burada yapılır; başka katman `os.environ` okumaz (lib'de hata **[L1]**, diğerlerinde **[inceleme]**).
- Değerler `.env`'den gelir; gizli değer koda yazılmaz **[inceleme]**.

---

## 3. infra — dış sistem

**Amaç:** dışarıya açılan her şey: veritabanı, nesne deposu, önbellek, e-posta/SMS sağlayıcısı, LLM, ödeme sağlayıcısı. **İş kuralı yoktur.**

Türler (`crew layout scaffold infra <ad> --kind ...`):

```
infra/<ad>/                    --kind client
├── __init__.py                amaç + __all__ = ["XClient"]
└── client.py                  XClient: yalnız dış sisteme açılan istemci

infra/database/                SQL profili (zorunlu paket)
├── __init__.py                __all__ = ["UnitOfWork", "make_engine", "rls_problems"]
├── engine.py                  bağlantı (URL ortamdan)
├── rls.py                     rls_problems(): RLS ön koşulları (rol, FORCE, kiracı sütunu)
├── uow.py                     UnitOfWork: tek işlem sınırı, depolar tipli alanlar, commit burada
├── base.py                    tablo tabanı
├── notify.py                  (isteğe bağlı) pg-notify: canlı bildirim, worker uyandırma
├── models/<ad>.py             tablolar
├── repos/<ad>.py              depolar (outbox.py dahil)
└── migrations/                alembic env.py + versions/

infra/store/                   NoSQL profili (zorunlu paket)
├── client.py, indexes.py, tenant.py   (zorunlu)
├── outbox.py, leases.py               (isteğe bağlı)
├── collections/<ad>.py        belge şemaları
└── repos/<ad>.py              depolar
```

Kurallar:
- Yalnız `core`, `config` import eder **[B1]**.
- Her infra paketini bir feature, worker ya da başka infra paketi kullanmalı. Kullanıcısı yoksa uyarı; yalnız `bootstrap` kullanıyorsa hata (sağlayıcı yüzeye sızmış demektir) **[B5]**.
- Modül düzeyinde istemci kurulmaz, `global` yok, singleton yok; nesneyi `bootstrap` kurar, sınıf kurucudan alır **[C6]**.
- Profil şekli: `infra/database` ya da `infra/store` yalnız yukarıdaki dosyaları taşır **[A4]**. NoSQL'de `migrations/`, `models/` yasak **[A4]**.

**Depo (repo) sözleşmesi** — `infra/<veri>/repos/<ad>.py`:
- Sınıf adı `*Repo` **[C4]**.
- Model alır, model döner; `dict`, `Any`, `**kwargs` yok **[C4]**.
- `add/save/insert/upsert` tek bir model alır; modeli servis kurar, depo yalnız kaydeder. Kısmi güncelleme adıyla yazılır: `set_status(id, status)` **[C4]**.
- NoSQL'de taban depo (`tenant.py`) her sorguya kiracı anahtarını ekler **[tarif]**.

**UnitOfWork (SQL):**
- Depolar `UnitOfWork`'ün tipli alanlarıdır (`self.orders: OrdersRepo = OrdersRepo(self.session)`); tipsiz alan akış analizinde görünmez **[tarif]**.
- `with UnitOfWork(...) as uow:` → `uow.orders.add(...)` → `uow.commit()`.
- Yavaş dış çağrı sırasında transaction açık tutulmaz: kilit → yükle → dış çağrı → kaydet **[inceleme]**.

**Göç (SQL):**
- Yalnız `infra/database/migrations/versions/`; ad `<sıra>_<feature>_<ne>.py` **[tarif]**.
- Bir göç yalnız tek feature'ın tablosuna dokunur (sahiplik `arch/architecture.yaml` `owns`) **[tarif]**.
- `downgrade` yazılır; yoksa ya da boşsa **[MG uyarı]**; sütun silme/yeniden adlandırma iki sürümde yapılır **[tarif]**.

**LLM** **[tarif]**: istemci `infra/llm`; model seçimi, zaman aşımı, yeniden deneme, hız sınırı, token/maliyet kaydı (feature, model, token, maliyet, kiracı) orada. Kiracının kullanım hakkı (plan) iş kuralıdır: sahibi feature çağrıdan önce hakkı ayırır, sonra gerçek maliyeti düşer; `infra/llm` plan bilmez. Motor LLM'i yalnız kendi portundan görür; çağrı transaction dışında.

**Önbellek** **[tarif]**: istemci `infra/cache`; yalnız feature servisi kullanır; anahtar sahibin adıyla başlar; her anahtarın süre sınırı (TTL) var.

---

## 4. lib — saf karar

**Amaç:** projenin iş kararlarını veren kod. **Hiçbir somut I/O yapmaz.** Kararın sahibi lib'dir; feature o kararın işleticisidir (yükler, lib'e verir, sonucu kaydeder).

```
lib/<ad>/                      --kind pure
├── __init__.py                amaç + __all__
├── types.py                   ortak tipler
└── <konu>.py                  konu başına modül (refunds.py, windows.py…)

lib/<ad>/                      --kind engine
├── __init__.py                __all__: cephe, config, portlar, sonuç tipleri
├── engine.py                  cephe: tek orkestratör
├── config.py                  ayarlar (frozen)
├── ports.py                   Protocol'ler: yalnız çalışmanın ortasındaki dış iş
├── types.py                   girdi ve sonuç tipleri
├── testing.py                 port test çiftleri (FixedClock…); yalnız testler kullanır
├── text.py                    aşamaların ortak saf kodu (isteğe bağlı)
└── <aşama>/                   alt paket = aşama; __init__.py aşamanın kapısı
```

Kurallar:
- Yalnız `core` import eder **[B1]**; lib paketleri birbirini import etmez **[B2]**.
- Somut I/O yok: saat (`datetime.now`, `time.time`), rastgelelik (`random`, `secrets`, `uuid4`), ortam, dosya, süreç, ağ — takma adlar çözülerek aranır **[L1]**. Gerekçeli istisna insan onayıyla `architecture.yaml` `exceptions`'a yazılır.
- Dış paket yalnız izin listesinden: standart kütüphane + `pydantic`, `regex`… + projenin gerekçeyle eklediği **[L2]**.
- Başka katman lib'i yalnız paket kökünden import eder: `from app.lib.pricing import PricingEngine` **[L3]**.
- Motor: aşamalar kapıdan kullanılır, `engine.py`'yi ve kökü import etmez; kök yardımcısı aşama import etmez **[L4]**. Döngü yok **[LY uyarı]**.
- `testing.py`'yi üretim kodu import etmez, `__all__`'da yer almaz **[LK]**.
- Cephe tek orkestratördür; motor durumsuzdur (çağrının verisi alanda saklanmaz); port yalnız çalışmanın ortasındaki dış iş içindir (LLM, ilerleme, saat) **[inceleme]**.
- Açık fonksiyonlar tiplidir; `dict`/`Any` yalnız `_özel` fonksiyonlarda **[C2L uyarı]**. Modül 400 kod satırını geçerse **[SZ uyarı]**.
- lib tipi interface'e ulaşmaz; dış sözleşme feature'ın `*Out`'udur **[LT uyarı]**.
- Zaman aşımı, yeniden deneme ve sağlayıcı hatasının çevirisi portun uygulamasında (`adapters.py`); port ya sonuç döner ya da `ports.py`'deki tek istisnayı fırlatır **[inceleme]**.
- lib log yazmaz (`logging` import edilmez **[L1]**), önbellek bilmez; kararını sonuç tipinde döner. Hata: kendi istisna sınıfı; hata koduna çeviri feature'da **[tarif]**.

---

## 5. features — iş akışı

**Amaç:** transaction, kilit, yetki, kaydetme. Bir isteğin "ne yapılacağı" burada okunur.

```
features/<ad>/                 --kind flat
├── __init__.py                amaç + __all__ = ["XService", ...]
├── schema.py                  yalnız *In ve *Out (Enum serbest: olay adları dahil)
├── service.py                 XService (kullanıcı), XAdminService (operatör), aynı dosyada
├── errors.py                  XErrorCode (Enum): hata kodları; HTTP durumu yok
├── helpers.py                 yalnız iki yerde kullanılan fonksiyon
├── runner.py                  XRunner: worker'ın koştuğu iş (isteğe bağlı)
└── <kavram>/                  alt paket: service.py, schema.py, errors.py, helpers.py,
                               runner.py, loading.py, saving.py

features/<ad>/                 --kind engine (lib motorunu kullanan feature)
├── wiring.py                  motoru ve bağımlılıklarını kurar (bootstrap bunu çağırır)
├── adapters.py                motor portlarının gerçek uygulamaları
└── <ad>/service.py            kilit → UoW-1 yükle → motor → UoW-2 kaydet
```

Kökte izinli dosyalar: `__init__, errors, wiring, adapters, helpers, service, schema, runner`; alt pakette: `__init__, service, schema, errors, helpers, runner, loading, saving` **[A3]**. Feature'da `base.py` yok **[A2]**.

**Veri akışı** (her feature aynı okunur):
```
yüzey ──XIn──▶ servis ──model──▶ depo
                 │  ▲               │
                 │  └────model──────┘
                 ├──hazır veri──▶ lib ──sonuç tipi──▶ servis
                 └──XOut──▶ yüzey
```

Kurallar:
- Import: `core, config, infra, lib` **[B1]**. Feature'lar envanter sırasıyla dizilir: soldaki yalnız sağındakileri, yalnız paket kökünden import eder **[B3]**.
- `schema.py`: yalnız `*In`/`*Out` (Enum ve `_özel` taban hariç); DTO, ara nesne, eşleyici yok **[C3]**.
- Servis açık metodu `*In` + düz kimlik + bağlam (`*Actor`, `*Context`, `*Page`, `PageRequest`, SQL'de `UnitOfWork`, projenin `context:` tipleri) alır; en çok 3 düz değer; yalnız `*Out`, düz değer ya da `None` döner. Model ve dict sızmaz **[C2]**.
- SQL'de feature `session.add/execute/commit…` çağırmaz; veritabanına yalnız depo ile **[C1]**.
- Model yalnız kalıcılık modelidir (ayrı domain modeli yok): servisten dışarı çıkmaz **[C2]**, lib'e girmez **[L1]**; `XOut` elle yazılır, modelden genel çeviriyle (`model_validate(model)`) türetilmez; iş kararı tembel yükleme ya da ORM olayına dayanmaz **[inceleme]**.
- Feature içinde `Protocol` tanımlanmaz; port lib motorunundur **[C5]**.
- Modül düzeyinde istemci, `global`, singleton yok **[C6]**.
- Başka feature'ın verisine (tablosuna, deposuna) doğrudan erişilmez; o feature'ın servisi çağrılır **[O1]**.
- Akış tek metotta okunur: yükle → karar → modeli kur → depoya ver → `Out` dön; başka dosyaya saklanmaz. `loading.py`/`saving.py` yalnız depodan okur/yazar, karar vermez, yalnız aynı alt paketin servisi çağırır **[inceleme]**.
- `helpers.py`'deki fonksiyonun en az iki kullanıcısı olmalı; tek kullanıcılıysa yerinde `_ad()` **[HP uyarı]**.
- `service.py` 400 kod satırını geçerse **[SZ uyarı]**. Çare sırası: saf kararı lib'e taşı → `loading/saving`'e böl → kavram alt paketi aç. Kardeş `ticket_service.py` açılamaz **[A2]**.
- Feature içindeki servisler döngü kurmaz **[CY uyarı]**.
- Alt paket üç nedenle açılır: kavramsal ayrışma, ayrı yaşam döngüsü, boyut. "Admin tarafı" tek başına neden değildir **[inceleme]**.
- Admin işlemi verinin sahibi feature'dadır (`XAdminService`). Admin sınıfı güvenlik sınırı değildir: yetki servis metodunda `Actor`'dan da doğrulanır **[inceleme]**.

**Feature'lar arası olay** **[tarif]**:
- Ters yönlü tepki import ile değil olayla kurulur.
- Yayımlayan servis aynı transaction'da `OutboxRepo.add(...)` yapar; olay adı `<sahip>.<geçmiş zaman>` (`payments.paid`), sahibin `schema.py`'sinde Enum.
- Worker'ın `outbox` zamanlanmış işi bekleyen olayları `KINDS`'a iş olarak koyar; iş, dinleyen feature'ın runner'ını çağırır.
- Zarf `core/events.py` `Event` (id, type, version, occurred_at, tenant_id, correlation_id, causation_id, payload); payload'dan alan çıkınca `version` artar.
- Teslim en az bir kezdir: dinleyen, etkisiyle aynı transaction'da `processed_events(event_id, consumer)` yazar; tekrar gelen olay hiçbir şey yapmaz.
- Yeniden deneme: 5 deneme, üstel bekleme; sonra `failed` (ölü mektup, `cli` ile yeniden kuyruğa; `event_actions` kaydı, neden zorunlu); `done` satırlar 7 gün sonra silinir, `processed_events` en uzun yeniden oynatma süresinden (varsayılan 30 gün) uzun tutulur. Dış sisteme giden etki olay kimliğini tekrar anahtarı olarak verir.

**Kimlik ve kiracı** **[tarif]**:
- Kimliğin sahibi tek feature (`identity`, `accounts`…); `authenticate(token) -> ActorOut` orada.
- Kiracı istekten değil aktörden gelir; veri katmanında zorlanır (RLS ya da taban depo); servis kiracı süzgecini elle yazmaz.
- SQL'de kiracı `UnitOfWork` her transaction başında `set_config('app.tenant_id', :t, true)` ile kurar; oturum düzeyi `SET app.…` ve `set_config(..., false)` yasak **[C1]**. RLS politikası: `tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid`. Kiracı başlığı interface'te okunmaz: `"x-tenant…"` dizgesi ya da `x_tenant…: … Header()` parametresi **[C1]**. İçerik kuralları yorum ve docstring'e bakmaz.
- RLS ön koşulu: uygulama rolü superuser, `BYPASSRLS` ya da tablo sahibi değildir; her RLS tablosu `FORCE` alır (göçte yoksa **[MG uyarı]**). `infra/database/rls.py` `rls_problems(conn)` bütünleşik testte boş dönmelidir **[tarif]**.
- İnsan olmayan başlatıcı `Actor.system(tenant_id)`; kiracılar arası işlem `cross_tenant` yetkisi ister **[tarif]**.

---

## 6. interface — dışarının başlattığı girişler

**Amaç:** girdiyi al, servisi çağır, sonucu dön. Başka iş yapmaz.

```
interface/
├── http/                      taşıma çekirdeği (yüzey değil, rota taşımaz)
│   ├── __init__.py            Surface, build
│   ├── server.py              build(): yüzeyleri önekleriyle bağlar; MIDDLEWARE (her istek); /health/live, /health/ready
│   ├── errors.py              STATUS: hata kodu → HTTP durumu; tek gövde {"error": kod}
│   ├── deps.py                Depends: container, caller (arayan kişi), rol, kota
│   └── middleware/<ad>.py     çekirdek zinciri (request_id, erişim kaydı, gövde sınırı)
├── api/                       tarayıcı, mobil, frontend          PREFIX=/v1
├── admin/                     iç ekip paneli                     PREFIX=/admin
├── webhooks/                  ödeme/git/e-posta sağlayıcısı      POST /webhooks/{provider}
├── realtime/                  açık bağlantılı istemci            WebSocket /realtime/{channel}
├── mcp/                       yapay zekâ ajanı                   GET /mcp, POST /mcp/{tool}
├── events/                    başka servis / mesaj aracı         dispatch(topic, yük)
└── cli/                       operatör                           run(argv)
```

**Her yüzey aynı şekildedir** (başka dosya ya da klasör açılamaz **[A4]**):
```
interface/<yüzey>/
├── __init__.py                amaç; dışa yalnız surface (events: dispatch, cli: run)
├── app.py                     PREFIX, MIDDLEWARE = [...], HANDLERS = [...]; tek giriş
├── middleware/<ad>.py         yalnız bu yüzeyin zinciri (cli'de yok)
└── <işleyiciler>/<ad>.py      ince: girdi al, servisi çağır, dön
```

| Yüzey | İşleyici klasörü | Dosya adı | Kayıt | Akış girişi örneği |
|---|---|---|---|---|
| api | `routes/` | feature | `router` + `HANDLERS` | `POST /v1/orders` |
| admin | `routes/` | feature | `router` + `HANDLERS` | `GET /admin/users` |
| webhooks | `providers/` | sağlayıcı | `EVENTS` | `webhook stripe paid` |
| realtime | `channels/` | feature | `CHANNELS` | `ws progress` |
| mcp | `handlers/` | feature | `TOOLS` | `tool fetch` |
| events | `topics/` | feature | `TOPICS` | `event media.removed` |
| cli | `commands/` | feature | `COMMANDS` | `cli orders.resend` |

Kurallar:
- Import: `core, config, features, bootstrap` **[B1]**; `infra` ve `lib` import edilemez.
- Yüzeyler birbirini import etmez; yalnız `interface/http`'yi kullanır; `http` hiçbir yüzeyi bilmez (birleştirme `main.py`'de) **[B2]**.
- İşleyici dosyasının adı feature adıdır (webhooks'ta sağlayıcı) **[S1]**; `HANDLERS`'ta kayıtlı olmalı **[S3]**; ara katman dosyası `MIDDLEWARE`'de kayıtlı olmalı **[S2]**.
- İşleyici klasöründe `try` yok; hata `AppError` olarak yukarı çıkar **[C1]**.
- HTTP'den giren (api, admin, webhooks, realtime, mcp) her akışın hata kodu `http/errors.py` `STATUS`'ta olmalı **[F8]**.
- Yol tek kaynaktan: yüzey `PREFIX` + router `prefix` + uç yolu; akış dosyası tam yolu yazar **[verify]**.
- Dış sözleşme `*In`/`*Out`'tur. `*Out`'tan alan çıkarmak ya da tip değiştirmek, `*In`'e varsayılansız alan eklemek ya da `*In`'den alan çıkarmak kırıcıdır: `crew close` insan onayı ister; kalıcı çözüm `/v2` yüzeyi **[crew close]**.
- İstek doğrulama hatası da aynı gövde: `{"error": "validation", "fields": [...]}` (çekirdek `errors.py`) **[tarif]**.
- `app.py`, `http/errors.py`, `http/deps.py` ortak kayıt dosyalarıdır: her görev satır ekler, var olanı değiştirmez; birleşmede satırlar toplanır **[crew close]**.

**Ara katman üç seviye:**

| Seviye | Yeri | Ne için | Örnek |
|---|---|---|---|
| Çekirdek | `http/server.py` `MIDDLEWARE` + `http/middleware/` | her HTTP isteği | request_id, erişim kaydı, gövde boyu |
| Yüzey | `<yüzey>/app.py` `MIDDLEWARE` + `<yüzey>/middleware/` | o yüzeyin kimliği ve korumaları | api: cors, oturum, kiracı, hız sınırı; webhooks: replay, dedupe; mcp: ajan anahtarı, bütçe; admin: sso, rol, denetim |
| Uç | `http/deps.py` (`Depends`) | tek uca özel koşul | caller, rol, kota, sahiplik |

Sıra listede yazandır, dıştan içe; çekirdek önce, yüzey sonra.

**Kimlik zinciri** **[tarif]**: `infra/<sağlayıcı>` jetonu doğrular → kimlik feature'ının servisi kuralı koyar → `deps.py` `caller` yalnız servisi çağırır → rota `Depends(caller)` ile `Actor` alır. Uç gövdesi servis çağırmıyorsa giriş denetimi `Depends` fonksiyonunu izler.

**Yüzey seçimi** **[tarif]**:

| Giriş | Yüzey |
|---|---|
| Stripe HTTP ile olay gönderiyor | webhooks |
| İç servis Kafka/SQS'e olay bırakıyor | events |
| Kendi feature'ımızın olayı | worker (outbox), yüzey değil |
| Operatör elle yeniden gönderim | cli |
| Yapay zekâ ajanı veri istiyor | mcp |

**Hata çevrimi:** HTTP yüzeyleri `STATUS`; cli `app.py`'de çıkış kodu; events kendi zincirinde yeniden deneme kararı.

---

## 7. worker — bizim başlattığımız işler

**Amaç:** kuyruktaki işi (`job`) ve zamanlanmış işi (`schedule`) koşmak. Yalnız feature servisi ya da runner'ı çağırır.

```
worker/
├── __init__.py
├── app.py                     RUNTIME = [...]; handler_for(kind): KINDS'tan bulur, zincirle sarar
├── kinds.py                   KINDS = {"tür": lambda c, ref: c.<feature>.<metot>(ref)}   (zorunlu)
├── schedules.py               SCHEDULES = {"ad": ("cron", lambda c: c.<feature>.<metot>())}
└── runtime/<ad>.py            zincir: wrap(işleyici) -> işleyici (yeniden deneme, zaman aşımı, kiracı bağlamı)
```

Kurallar:
- Import: `core, config, features, bootstrap` **[B1]**; motoru ve altyapıyı doğrudan çağırmaz.
- Şekil yalnız yukarıdaki dosyalar **[A4]**; zincir dosyası `RUNTIME`'da kayıtlı olmalı **[S2]**.
- Akış girişleri: `job <tür>` `KINDS`'ta, `schedule <ad>` `SCHEDULES`'ta bulunmalı ve servisi çağırmalı **[verify]**.
- `kinds.py`, `schedules.py` ortak kayıt dosyalarıdır (yalnız satır eklenir) **[crew close]**.
- Kuyruk arka ucu proje kararıdır (SQL: `SKIP LOCKED` tablo; NoSQL: `leases.py` ile kira; ya da redis/kütüphane); `crew layout facts` bunu `arch/runtime.yaml`'a kanıtıyla yazar.
- Her iş kiracıyı ve istek kimliğini taşır; zincir işi koşmadan önce bağlamı kurar **[tarif]**.
- Geçici hata yeniden denenir, kalıcı iş hatası denenmez ve işaretlenir **[tarif]**.
- SIGTERM'de yeni iş almayı bırakır, elindeki işi bitirir; aynı anda en çok `WORKER_CONCURRENCY` iş; her iş yeniden koşulabilir olmalı (kira bitince tekrar alınır) **[tarif]**.
- Uzun iş: uç `202` + iş kimliği döner, sonuç sahibi feature'ın tablosuna yazılır; canlı itme `notify.py` ile **[tarif]**.
- E-posta/SMS/push her zaman worker işidir (outbox'tan); transaction içinde dış çağrı yok **[tarif]**.

---

## 8. bootstrap ve main

**bootstrap.py** — bileşim kökü:
- `Container` dataclass'ı: süreç ömürlü istemciler ve servisler, her alan kendi satırında.
- `build(settings)`: istemcileri kurar, servislere kurucudan verir; engine türü feature için o feature'ın `wiring.py`'sini çağırır (lib'i doğrudan import etmez).
- Import: `core, config, infra, features` **[B1]**. Ortak kayıt dosyası (yalnız satır eklenir).
- Metrik ve iz kurulumu burada **[tarif]**.
- `Container.ready()`: her dış bağımlılık için ulaşılabilir mi; `/health/ready` bunu döner. Kritik biri yoksa, hata ya da süre aşımında 503; `Container.OPTIONAL`'dakiler (ör. e-posta) raporlanır, durdurmaz **[tarif]**.

**main.py** — süreç girişi:
- `SURFACES = {"api": api.surface, ...}`; `python -m app.main http [yüzey…]`, `worker`, `cli`.
- Küçükken bütün HTTP yüzeyleri tek süreçte; büyüyünce yüzey başına süreç. Kod değişmez, yalnız dağıtım.
- İş mantığı yok **[inceleme]**. Ortak kayıt dosyası.

---

## 9. Testler

- Kaynak ağacının aynası: `tests/<grup>/<katman>/<paket>/` (grup: `unit`, `integration`, `e2e`, `smoke`…); her klasörde `__init__.py` **[T1 uyarı]**.
- Her akış dalının testi akış dosyasında adıyla yazılır; `crew layout verify --run` koşar.
- lib port test çiftleri `lib/<ad>/testing.py`'den alınır.

## 10. Akış dosyası ile katmanların bağı

Her giriş (`POST /v1/orders`, `job download`, `webhook stripe paid`…) bir akıştır: `arch/flows/<feature>/<kavram>.yaml`.

```yaml
create:
  entry: POST /v1/orders                     # interface: rota bulunmalı ve servisi çağırmalı
  service: OrdersService.create              # features: metot bulunmalı
  steps:                                      # kod sırasıyla; her adım bir pakete gider
    - {call: "OrdersRepo.add", uses: "infra/database:orders"}
    - {check: "total <= 0", raises: "invalid_total"}
  outcomes:                                   # her dal bir test
    ok:      {returns: OrderOut, writes: [orders], test: test_create_order}
    invalid: {error: invalid_total, test: test_create_rejects_zero}
```

`verify` her akış için: giriş kodda mı, servis kodda mı, adımların paketleri kodda mı, adımlar kodda aynı sırada mı, her hata dalı kodda atılıyor mu (çağrılan başka feature'ın attığı dahil), her dalın testi var mı ve geçiyor mu. Niyet değişikliği (dal, hata kodu, giriş, test, yeni paket) insan onayı ister; açıklama ve adımları koda eşitleme (`crew layout draft --sync`) istemez.
