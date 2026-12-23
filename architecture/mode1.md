# Mode 1 — küçük ve sade ürün

Mode 1, bülten sitesi gibi tek ürünlü ve az işli projeler içindir. Hedef iki tanedir: işi az dosyayla ayakta tutmak ve ürün büyüdüğünde yeniden yazmadan Mode 2'ye geçebilmek.

Bu yüzden Mode 1 **sınırları korur, dolambacı atar**:

- Korunan: kim kimi import eder, dışarıdan ne girer ve dışarıya ne çıkar, veritabanına kim dokunur.
- Atılan: tek uygulaması olan ara katman, "ileride lazım olur" diye açılan klasör, birkaç satır için ayrı dosya.

Örnek ürün işleri:

- Ziyaretçi yayınlanmış bültenleri listeler ve okur
- Ziyaretçi e-posta ile abone olur, isterse çıkar
- Editör bülten yazar ve yayınlar
- Yayınlanan bülten abonelere gider

Bülten sitesi örnektir; küçük içerik sitesi veya dar bir iç araç da Mode 1'dir. Yeni bir ihtiyaç gelince [Ne zaman ne eklenir](#ne-zaman-ne-eklenir) tablosuna bakılır. Tabloda tetikleyicisi oluşmamış parça yazılmaz.

## Ağaç

```
backend/
├── src/app/
│   ├── main.py                  # tek kurulum yeri: ayar, engine, mailer, uygulama
│   ├── config/
│   │   └── settings.py
│   ├── core/
│   │   ├── ids.py               # new_id()
│   │   ├── clock.py             # utcnow()
│   │   ├── errors.py            # AppError
│   │   └── schema.py            # InModel, OutModel
│   ├── domain/
│   │   ├── issue.py             # Issue, Delivery, kuralları ve hataları
│   │   ├── subscriber.py        # Subscriber, kuralları ve hataları
│   │   └── ports.py             # UnitOfWork, repo'lar, Mailer
│   ├── infra/
│   │   ├── database/
│   │   │   ├── engine.py        # engine ve session fabrikası
│   │   │   ├── models.py        # tablo satırları, domain çevirisi
│   │   │   ├── repos.py         # repo'lar
│   │   │   ├── uow.py           # SqlUnitOfWork
│   │   │   └── migrations/
│   │   └── email/
│   │       └── smtp.py
│   ├── features/
│   │   ├── issues/
│   │   │   ├── service.py
│   │   │   └── schema.py
│   │   └── subscribers/
│   │       ├── service.py
│   │       └── schema.py
│   └── interface/
│       └── http/
│           ├── deps.py          # istek başına UoW, editör koruması
│           ├── errors.py        # AppError → HTTP cevabı
│           └── api/             # JSON API: feature başına bir router dosyası
│               ├── issues.py
│               └── subscribers.py
└── tests/
    ├── rules/                   # saf kural testleri
    └── api/                     # gerçek PostgreSQL ile uçtan uca
```

Klasör adları Mode 2 ve Mode 3 ile aynıdır. Fark dosya sayısındadır: Mode 1'de bir dosya, bölünmesi için bir neden doğana kadar tek kalır.

## Kim kimi import eder

| Katman | Import edebilir |
|---|---|
| `main.py` | Hepsi. Somut nesneleri kuran tek yer burasıdır. |
| `interface` | `features`, `core`; `deps.py` ayrıca tip için `domain/ports.py` |
| `features` | `domain`, `core` |
| `infra` | `domain`, `core` |
| `domain` | `core` |
| `core`, `config` | Uygulamadan hiçbir şey |

Bu tablodan çıkan sonuçlar:

- `infra`'yı yalnız `main.py` import eder. Feature ve interface veritabanını ve maili `domain/ports.py` içindeki arayüzle görür.
- `config`'i yalnız `main.py` import eder. Ayar diğer katmanlara parametre olarak gelir.
- Feature başka feature import etmez. İki kaydı birleştiren iş, ilgili use case içinde UoW üzerinden yapılır.

Çalışma zamanında çağrı yönü şöyledir; bu bir import şeması değildir:

```
HTTP isteği → interface → feature servisi → UoW ve repo → veritabanı
```

## Parça nereye gider

Yeni kod yazmadan önce "bu parça ne?" diye sorulur. İlk uyan satır geçerlidir.

| Parça | Nereye gider |
|---|---|
| Ortam değişkeni, adres, anahtar, klasör yolu | `config/settings.py` |
| Hiçbir iş kavramına ait olmayan araç: kimlik, saat, temel hata | `core/` |
| İş kaydı, durumu, kuralı ve o kuralın hatası | `domain/<kayıt>.py` |
| Saklama veya dış servis arayüzü | `domain/ports.py` |
| Tablo, sorgu, SMTP, dış kütüphane çağrısı | `infra/<teknoloji>/` |
| Kullanıcının başlattığı iş | `features/<ad>/service.py` |
| Dışarıdan gelen ve dışarıya giden veri biçimi | `features/<ad>/schema.py` |
| Yol, HTTP durumu, kimlik kontrolü | `interface/http/api/` |
| Somut nesnelerin kurulması | `main.py` |

Açılmayan adlar: `utils.py`, `helpers/`, `common/`, `shared/`, `lib/`, `*_service.py`. Yardımcı fonksiyon, kullanıldığı dosyada `_ad()` olarak durur. İkinci bir dosya aynı yardımcıya ihtiyaç duyarsa yardımcı ait olduğu katmana taşınır.

## Katmanlar

Her katman aynı altı soruyla anlatılır: nedir, ne zaman dokunulur, içinde ne durur, yeni parça nasıl eklenir, kuralları nedir, iyi ve kötü örnek nedir. Aynı kalıp Mode 2 ve Mode 3'te de kullanılır.

### 1. `config` — ayarlar

**Nedir.** Ortam değişkeninin okunduğu tek yerdir.

**Ne zaman dokunulur.** Ortama göre değişen bir değer gerekince: adres, anahtar, süre, klasör yolu.

**İçinde ne durur.** `settings.py` içinde tek bir `Settings` sınıfı. Başlangıç alanları: `database_url`, SMTP ayarları, `from_email`, `editor_token`, `site_url`, log seviyesi.

Ortam dosyası tektir ve proje kökündedir (`<proje>/.env`); `backend/` altında `.env` olmaz. Bir ayarın tek adı vardır: alan öneksiz ve küçük harfli, ortam anahtarı `APP_` önekli ve büyük harflidir (`database_url` ↔ `APP_DATABASE_URL`). Eşleme `Settings` içinde bir kez tanımlanır (`env_prefix="APP_"`). Kök `.env` kuralları: [deploy.md](deploy.md).

**Nasıl eklenir.**

1. Alan, tipi ve varsayılanıyla `Settings`'e yazılır.
2. Aynı ad, `APP_` önekiyle kök `.env.example` dosyasına örnek değerle eklenir.
3. `main.py` değeri okur ve ihtiyacı olan adaptöre parametre olarak verir.

**Kurallar.**

- `Settings` süreç başında bir kez, `main.py` içinde kurulur. `config`'i yalnız `main.py` import eder. Tek istisna migration sürecinin giriş noktasıdır: `infra/database/migrations/env.py`, `main.py` gibi ayarı kendisi okur.
- `config` uygulamadan hiçbir şey import etmez; bu bir sözleşmeyle denetlenir.
- Koda gömülü adres, anahtar veya klasör yolu olmaz.
- Secret'ın varsayılanı olmaz; eksikse uygulama açılmaz. Secret loglanmaz.

**Örnek.**

- İyi: gönderen adresi `from_email` ayarından gelir; `main.py` onu `SmtpMailer`'a verir.
- Kötü: `smtp.py` içinde `os.environ["SMTP_HOST"]` okuması.

### 2. `core` — kavramsız araçlar

**Nedir.** Hiçbir iş kavramına ait olmayan, her katmanın kullanabildiği küçük yapı taşlarıdır.

**Ne zaman dokunulur.** Nadiren. Yeni bir araç ancak en az iki katman aynı kavramsız ihtiyacı duyunca eklenir.

**İçinde ne durur.**

| Dosya | İçerik |
|---|---|
| `ids.py` | `new_id()` |
| `clock.py` | `utcnow()` |
| `errors.py` | `AppError(code, kind)` |
| `schema.py` | `InModel`, `OutModel` |

**Nasıl eklenir.**

1. Parçanın bir iş kavramına ait olup olmadığına bakılır. Bülten veya abone içeriyorsa `core`'a girmez; `domain`'e gider.
2. Kavramsızsa ve iki katman kullanıyorsa ilgili dosyaya eklenir.

**Kurallar.**

- `AppError` iki alan taşır: `code` (hatanın adı, örneğin `issue_not_found`) ve `kind`. `kind` dört değerden biridir: `invalid`, `unauthorized`, `not_found`, `conflict`. Bütün iş hataları ondan türer.
- Framework import etmez. Tek istisna `schema.py`'dir; Pydantic'i yalnız o dosya görür.
- Dış sistem arayüzü `core`'a konmaz; `domain/ports.py`'dedir.

**Örnek.**

- İyi: servis kaydın kimliğini `new_id()`, zamanını `utcnow()` ile verir; test saati sabitleyebilir.
- Kötü: `core/helpers.py`. Adı olmayan şeyin yeri de yoktur.

### 3. `domain` — kayıt ve kural

**Nedir.** Ürünün ne olduğunu anlatan katmandır: kayıtlar, durumları, kuralları ve dış dünyadan beklenen arayüzler. Saf Python'dur; I/O yapmaz.

**Ne zaman dokunulur.**

- Yeni bir kayıt veya kayda yeni bir alan gelince
- Bir durum geçişi veya kural değişince
- Yeni bir saklama sorgusu veya dış servis gerekince (port eklenir)

**İçinde ne durur.**

| Dosya | İçerik |
|---|---|
| `issue.py` | `Issue` (`id`, `title`, `body`, `status`: `draft` / `published`, `published_at`), `Delivery` (`issue_id`, `subscriber_id`, `status`: `pending` / `sent`, `sent_at`) |
| `subscriber.py` | `Subscriber` (`id`, `email`, `status`: `active` / `unsubscribed`, `unsubscribe_token`, `created_at`) |
| `ports.py` | `UnitOfWork`, repo arayüzleri, `Mailer` |

Bir kaydın dört görünümü vardır ve her birinin tek bir sorusu vardır:

| Tip | Soru | Yeri |
|---|---|---|
| `CreateDraftIn` | Dışarıdan ne geldi? | `features/issues/schema.py` |
| `Issue` | Sistemde bülten nedir, hangi durumdadır? | `domain/issue.py` |
| `IssueOut` | Dışarıya hangi alanlar çıkar? | `features/issues/schema.py` |
| `IssueRow` | Tabloda nasıl durur? | `infra/database/models.py` |

**Nasıl eklenir.**

1. Kayıt `domain/<kayıt>.py` içine frozen dataclass olarak yazılır.
2. Kural kaydın metodu olur ve yeni kayıt döner: `issue.publish(now)`. Kuralın hatası aynı dosyada tanımlanır.
3. Saklama ihtiyacı `ports.py` içinde repo arayüzüne metot olarak eklenir.
4. Kural için `tests/rules/` altına test yazılır.

**Kurallar.**

- SQLAlchemy, FastAPI ve Pydantic import etmez.
- Kayıtlar birbirini kimlikle gösterir. İç içe nesne taşımaz.
- Kural, ait olduğu kaydın dosyasında durur.
- Kuralı olmayan kayıt yalnız alan taşır; davranış uydurulmaz.
- `ports.py` bütün arayüzleri tutar.

Örnek kurallar: yalnız taslak yayınlanır; taslak, ziyaretçiye "yok" olarak döner; çıkmış aboneye bülten gitmez.

**Örnek.**

- İyi: `issue.publish(now)` taslak değilse `IssueAlreadyPublished` fırlatır.
- Kötü: `issues/service.py` içinde `if issue.status == "published": raise ...`. Kural servise sızmıştır.

### 4. `infra` — dış teknoloji

**Nedir.** `domain/ports.py` içindeki arayüzlerin gerçek uygulamalarıdır: veritabanı ve e-posta.

**Ne zaman dokunulur.**

- Yeni tablo, sütun veya sorgu gerekince
- Yeni bir dış sistem kullanılınca

**İçinde ne durur.**

| Klasör | İçerik |
|---|---|
| `database/` | `engine.py`, `models.py` (tablo satırları ve çevirisi), `repos.py`, `uow.py`, `migrations/` |
| `email/` | `SmtpMailer` |

**Nasıl eklenir.**

1. İhtiyaç önce `domain/ports.py` içinde arayüz olarak tanımlanır.
2. Adaptör yazılır ve portu açıkça uygular: `class SqlIssueRepository(IssueRepository)`.
3. Tablo gerekiyorsa model, `from_domain` / `to_domain` çevirisi ve migration eklenir. Değişmezler kısıt olarak yazılır.
4. `main.py` adaptörü kurar.

**Kurallar.**

- İş kararı vermez.
- Repo domain kaydı alır ve domain kaydı döner. Tablo satırı `infra` dışına çıkmaz.
- Repo commit etmez. Commit'i yalnız UoW yapar.
- Repo, kısıt ihlalini domain hatasına çevirir.
- Adaptör ayarı parametre olarak alır; `config` import etmez.
- Aynı dış sistem için ikinci istemci yazılmaz.
- Senkron ve ağır kütüphane çağrısı olay döngüsünü bloklamaz.

**Örnek.**

- İyi: `SmtpMailer.send(to, subject, body)`. Kime gideceğine servis karar vermiştir.
- Kötü: repo metodunun `IssueRow` dönmesi. Servis tablo yapısına bağlanır.
- Kötü: `SqlSubscriberRepository` içinde "çıkmış aboneye gönderme" kararı. Kural domain'dedir; repo yalnız istenen sorguyu çalıştırır.

### 5. `features` — kullanım senaryoları

**Nedir.** Kullanıcının başlattığı her iş burada bir use case fonksiyonudur. Use case sırayı yönetir: yükle, kuralı uygula, kaydet, sonucu dön.

**Ne zaman dokunulur.**

- Ürüne yeni bir iş eklenince
- Var olan bir işin sırası veya girdisi, çıktısı değişince

**İçinde ne durur.** Feature başına iki dosya: `service.py` (use case'ler ve yalnız bu feature'a ait hatalar) ve `schema.py` (In ve Out).

| Feature | Use case'ler |
|---|---|
| `issues` | `list_published`, `get_published`, `create_draft`, `publish`, `send_pending` |
| `subscribers` | `subscribe`, `unsubscribe` |

Bir use case şöyle okunur:

```python
async def publish(issue_id: str, uow: UnitOfWork) -> IssueOut:
    async with uow:
        issue = await uow.issues.get(issue_id)
        if issue is None:
            raise IssueNotFound()
        published = issue.publish(utcnow())
        await uow.issues.save(published)
        await uow.deliveries.create_for_active_subscribers(published.id)
        await uow.commit()
    return IssueOut.model_validate(published)
```

**Nasıl eklenir.**

1. Gereken kural `domain`'de var mı bakılır; yoksa önce orası yazılır.
2. In ve Out `schema.py`'ye eklenir.
3. Use case `service.py`'ye yazılır.
4. Route eklenir.
5. Testler yazılır.

**Kurallar.**

- Servis en çok bir In alır. Yol parametresi ayrı argümandır; gövdesi olmayan iş In almaz.
- Servis bağımlılığını parametre olarak alır: UoW ve gerekiyorsa `Mailer`. Kendisi nesne kurmaz.
- Servis domain kaydıyla çalışır, Out döner. Tablo satırı ve HTTP durumu görmez.
- Kimliği ve zamanı servis verir: `new_id()`, `utcnow()`.
- Commit kararını servis verir. `uow.commit()` çağrılmadan çıkılırsa değişiklik geri alınır. Okuyan use case commit etmez.
- Feature başka feature'ı import etmez. İki kaydı birleştiren iş, ilgili use case içinde UoW üzerinden yapılır.

**Örnek.**

- İyi: `publish`, abonelerin gönderim satırlarını `uow.deliveries` ile yazar; `subscribers` servisini çağırmaz.
- Kötü: `publish` içinde mail döngüsü. Dış çağrı açık transaction içinde bekler; yarıda kalırsa kime gittiği bilinmez.

### 6. `interface` — dış kapı

**Nedir.** İsteği alır, servisi çağırır, cevabı döner. İş yapmaz.

**Ne zaman dokunulur.**

- Bir use case'in dışarıya açılması gerekince
- Hata cevabının biçimi veya korumanın yolu değişince

**İçinde ne durur.** Mode 1'de tek arayüz türü vardır: JSON API (`interface/http/api/`). Diğer türlerin yeri bellidir ve tetikleyicisi oluşunca açılır: komut `interface/cli/`, dış sistemden gelen çağrı `interface/http/webhooks/`, canlı bağlantı `interface/http/ws/`. Kuralları [mode2.md](mode2.md) içindeki `interface` bölümündedir.

Uçlar:

| Uç | Kim | In | Başarı | Use case |
|---|---|---|---|---|
| `GET /issues` | Herkes | `limit`, `offset` | 200 `IssueListOut` | `list_published` |
| `GET /issues/{id}` | Herkes | — | 200 `IssueOut` | `get_published` |
| `POST /issues` | Editör | `CreateDraftIn` | 201 `IssueOut` | `create_draft` |
| `POST /issues/{id}/publish` | Editör | — | 200 `IssueOut` | `publish`, ardından `send_pending` |
| `POST /subscribers` | Herkes | `SubscribeIn` | 204 | `subscribe` |
| `POST /subscribers/unsubscribe` | Belirteç sahibi | `UnsubscribeIn` | 204 | `unsubscribe` |

**Nasıl eklenir.**

1. Yöntem, yol, In ve Out belirlenir.
2. Route, feature'ın router dosyasına eklenir; `response_model` bildirilir.
3. Route yalnız UoW'yu alır, use case'i çağırır, sonucu döner.
4. Uç editöre aitse editör router'ına eklenir.

**Kurallar.**

- Route, feature'ın In tipini alır ve Out tipini döner.
- Route içinde sorgu, iş kuralı veya mail döngüsü olmaz.
- HTTP durumu yalnız burada seçilir. `errors.py`, `AppError.kind` değerini duruma çevirir. Yeni bir hata eklemek `interface`'e dokunmayı gerektirmez.
- `deps.py`, `main.py`'nin `app.state` üzerine koyduğu fabrikadan istek başına UoW üretir.
- Editör uçları router düzeyinde korunur: `APIRouter(dependencies=[Depends(require_editor)])`. Tek tek route'a bırakılmaz; unutulan route açık kalmasın.
- Kapı `infra` import etmez.

**Örnek.**

- İyi: route üç satırdır: UoW'yu alır, `issues.publish`'i çağırır, sonucu döner.
- Kötü: route içinde `raise HTTPException(404)` ile "bülten yok" kararı. Kararı use case verir, durumu `errors.py` seçer.

### 7. `main.py` — kurulum ve giriş

**Nedir.** Somut nesnelerin kurulduğu ve sürecin başladığı tek yerdir. Mode 2'de kurulum `bootstrap.py`'ye ayrılır.

**Ne zaman dokunulur.** Yeni bir adaptör veya router eklenince.

**İçinde ne durur.** `create_app(settings=None, mailer=None)`: `Settings` okunur, engine ve mailer bir kez oluşturulur, UoW fabrikası `app.state` üzerine konur, router'lar eklenir. Süreç `uvicorn app.main:create_app --factory` ile başlar.

`create_app()` çağrıldığında hiçbir bağlantı açılmaz; veritabanı bağlantısı ilk sorguda kurulur. Böylece API sözleşmesi (`create_app().openapi()`) sunucu ve veritabanı olmadan üretilebilir; ön yüzün tipleri buradan gelir.

**Nasıl eklenir.** Adaptör burada ayarıyla birlikte kurulur ve ihtiyacı olan kapıya `app.state` üzerinden verilir.

**Kurallar.**

- `infra` ve `config`'i yalnız `main.py` import eder.
- `settings` verilmezse ortamdan okunur. Test aynı fabrikayı kendi ayarı ve sahte mailer ile çağırır.
- İstek verisi süreç ömürlü nesnede tutulmaz. UoW her istek için yeniden üretilir.
- Başlangıçta (uygulamanın `lifespan` adımında) `send_pending` bir kez çalışır; yarıda kalmış gönderim böylece tamamlanır. Çalışamazsa loglanır ve satırlar `pending` kalır.

**Örnek.**

- İyi: SMTP yerine başka bir sağlayıcıya geçilir; değişen yerler `infra/email/` ve `main.py` içindeki tek satırdır.
- Kötü: `service.py` içinde `SmtpMailer(...)` kurulması.

## In ve Out

Dış dünya ile uygulama arasındaki her veri bir In veya Out tipinden geçer. İkisi de `features/<ad>/schema.py` içinde durur ve `core/schema.py` içindeki tabandan türer:

```python
class InModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

class OutModel(BaseModel):
    model_config = ConfigDict(frozen=True, from_attributes=True)
```

Adlandırma:

| Tip | Biçim | Örnek |
|---|---|---|
| Girdi | `<Fiil><Kayıt>In` | `CreateDraftIn`, `SubscribeIn`, `UnsubscribeIn` |
| Tek kayıt çıktısı | `<Kayıt>Out` | `IssueOut` |
| Liste çıktısı | `<Kayıt>ListOut` | `IssueListOut` |

### In

- Yalnız istemcinin verebileceği alanları taşır. Kimlik, durum, zaman ve belirteç In'de olmaz; bunları servis verir.
- Tanımadığı alanı reddeder (`extra="forbid"`). Fazladan gelen `status` veya `id` sessizce yutulmaz.
- Her metin alanının üst sınırı vardır. Sınırsız metin kabul edilmez.
- Biçim ve normalizasyon In'de yapılır: e-posta biçimi, küçük harfe çevirme, boşluk kırpma. Servise temiz değer gelir.
- Var olan veriye bağlı kontrol In'de yapılmaz: "bu bülten taslak mı", "bu adres kayıtlı mı" servis ve domain işidir.
- Yol parametresi In'e girmez.

### Out

- Alanları tek tek yazılır. Domain kaydı veya tablo satırı doğrudan dönülmez; yeni eklenen bir alan kendiliğinden dışarı çıkmaz.
- Domain kaydından `IssueOut.model_validate(issue)` ile üretilir. Elle alan kopyalanmaz.
- Kimlik string'dir. Zaman UTC ve ISO 8601 biçimindedir. Durum, küçük harfli sabit bir değerdir (`draft`, `published`).
- Liste, çıplak dizi değil nesnedir: `{"items": [...]}`. Böylece ileride alan eklemek sözleşmeyi bozmaz.
- Liste ucu sınırsız dönmez: `limit` varsayılanı 20, üst sınırı 100'dür; `offset` ile ilerlenir.
- Gövdesi olmayan başarı 204 döner; boş nesne uydurulmaz.

### Hata cevabı

Bütün hatalar aynı biçimde döner:

```json
{"code": "issue_not_found", "message": "Bülten bulunamadı."}
```

| `kind` | HTTP | Örnek `code` |
|---|---|---|
| `invalid` | 422 | `validation_error` |
| `unauthorized` | 401 | `editor_token_invalid` |
| `not_found` | 404 | `issue_not_found` |
| `conflict` | 409 | `issue_already_published` |
| beklenmeyen hata | 500 | `internal_error` |

- In doğrulama hatası da bu biçime çevrilir ve hatalı alanları ekler: `"fields": [{"field": "email", "message": "..."}]`. FastAPI'nin varsayılan 422 gövdesi dışarı çıkmaz.
- Beklenmeyen hatanın ayrıntısı loglanır; cevaba yazılmaz.
- `code` istemcinin dallandığı sabittir, değiştirilmez. `message` insan içindir, değişebilir.

## Veri kuralları

1. **Tek transaction, tek karar.** Bir use case bir UoW açar. Commit'i servis verir, repo vermez.
2. **Değişmez veritabanında da tutulur.** Uygulama kuralı yarışa açıktır; kısıt son sözü söyler.
   - `subscribers.email` tekildir. Yeniden abone olan kişinin satırı `active` yapılır; ikinci satır açılmaz.
   - `deliveries (issue_id, subscriber_id)` tekildir.
   - Repo, kısıt ihlalini domain hatasına çevirir (`SubscriberEmailTaken`). Ham veritabanı hatası servise çıkmaz.
3. **Yan etkinin kaydı, asıl değişiklikle aynı transaction'da yazılır.** `publish`, bülteni yayınlarken her aktif abone için bir `Delivery` satırı bırakır ve birlikte commit eder. Mail bu satırlardan gönderilir.
4. **Dış çağrı açık transaction içinde bekletilmez.** Mail gönderilir, sonra kısa bir transaction ile satır `sent` yapılır.
5. **Şema yalnız migration ile değişir.** Tablo elle veya uygulama başlarken oluşturulmaz.

### Gönderim

`send_pending` bekleyen `Delivery` satırlarını sırayla alır, maili gönderir, satırı `sent` yapar. Yeniden çalıştırılabilir: `sent` olan satıra tekrar gönderilmez.

- `publish` ucu cevabı hemen döner; gönderim cevaptan sonra aynı süreçte çalışır (FastAPI `BackgroundTasks`).
- Süreç gönderim sırasında durursa kalan satırlar `pending` kalır ve bir sonraki başlangıçta gönderilir.

Bilinen sınırlar:

- Gönderim ile işaretleme arasında süreç durursa o tek abone aynı maili ikinci kez alabilir.
- Uygulama tek süreçle çalışır ve gönderim aynı anda bir kez yürür. İkinci süreç açılırsa aynı satır iki kez gönderilebilir. O gün `workers/` açılır ve satırlar `FOR UPDATE SKIP LOCKED` ile sahiplenilir.

## Güven sınırı

- Dışarıdan gelen her veri In şemasında doğrulanır ve normalize edilir.
- Abone olma ucu, adres zaten kayıtlı olsa da aynı cevabı döner. Aksi halde uç, bir adresin abone olup olmadığını herkese söyler.
- Editör uçları `editor_token` ayarıyla korunur. Belirteç `Authorization: Bearer <belirteç>` başlığıyla gelir; karşılaştırma `secrets.compare_digest` ile yapılır. Kullanıcı tablosu ve rol yoktur.
- Abonelikten çıkış e-posta adresiyle değil, aboneye özel rastgele `unsubscribe_token` ile yapılır. Aksi halde herkes herkesi çıkarabilir.
- Out şeması yalnız gösterilecek alanı taşır. Abone e-postası ve belirteç herkese açık cevapta yer almaz.
- Taslak bülten ziyaretçiye "bulunamadı" olarak döner; varlığı belli edilmez.

## Bir isteğin yolu

Ziyaretçi bülten okur:

```
GET /issues/abc
  → interface/http/api/issues.py
    → issues.get_published
      → uow.issues.get
      → yoksa veya taslaksa IssueNotFound → 404
      → IssueOut
```

Editör yayınlar:

```
POST /issues/abc/publish
  → require_editor
  → issues.publish
    → issue.publish(now)                    kural: yalnız taslak yayınlanır
    → kaydet + aktif abonelere Delivery     aynı transaction
    → commit
  → IssueOut döner
  → cevaptan sonra issues.send_pending
```

Ziyaretçi abone olur:

```
POST /subscribers  {email}
  → subscribers.subscribe
    → e-postayı normalize et
    → kayıt yoksa oluştur; çıkmışsa yeniden aktif yap
    → zaten aktifse hiçbir şey değişmez
    → her durumda 204
```

## Senaryolar: hangi iş hangi dosyalara dokunur

Sık gelen işlerin dokunduğu yerler, yazılma sırasıyla. Listede olmayan bir katmana dokunmak gerekiyorsa önce durup neden gerektiği sorulur. Her iş `scripts/check.sh` ile biter.

| Senaryo | Dokunulan yerler, sırayla | Dikkat |
|---|---|---|
| **Kayda alan eklemek** (bültene özet) | `domain/issue.py` → `infra/database/models.py` ve çevirisi → migration → `features/issues/schema.py` | In'e ve Out'a ekleme ayrı karardır. `interface` değişmez. |
| **Var olan feature'a yeni iş** (yayını geri çek) | `domain/issue.py` (kural) → `schema.py` → `service.py` → `interface/http/api/issues.py` → testler | Durum değişikliği kendi use case'idir. |
| **Yeni feature** (bültenlere etiket) | `domain/tag.py`, `domain/ports.py` → `models.py`, `repos.py`, `uow.py`, migration → `features/tags/` → router, `main.py` → testler | Önce sorulur: bu, var olan bir feature'ın kaydı üzerinde bir iş mi? |
| **Yeni dış servis** (kapak görseli saklama) | `domain/ports.py` → `infra/storage/` → `config/settings.py`, `.env.example` → `main.py` → use case'e parametre | Kütüphane yalnız `infra/storage/` içinde import edilir. |
| **Listeye süzgeç eklemek** | `schema.py` → `domain/ports.py` ve `repos.py` (parametre) | Süzme sorguda yapılır, bellekte değil. |
| **Elle çalışan iş** (bekleyen gönderimi yeniden dene) | Use case zaten var (`send_pending`) → `interface/cli/` açılır | Komut veritabanına doğrudan yazmaz; use case'i çağırır. |
| **Kullanıcı ve rol gerekiyor** | — | Mode 2'ye geçilir. |

## Ne zaman ne eklenir

Parça, tetikleyicisi gerçekleşince eklenir. Eşikler varsayılandır; proje kendi sayısını yazabilir.

| Parça | Tetikleyici |
|---|---|
| Feature'da `errors.py` | `service.py` içindeki hata sınıfı beşi geçince |
| Feature'da `rules.py` | Yalnız o feature'a ait saf karar ikinci kez kullanılınca |
| `models.py`, `repos.py` yerine kayıt başına dosya | Dosya 300 satırı geçince |
| Sahte UoW ve ayrı servis testleri | API testleri yerelde bir dakikayı geçince |
| `infra/<teknoloji>/` | Yeni bir dış sistem ilk kez kullanılınca: dosya saklama, dış API |
| `interface/cli/` | Bir işi HTTP dışında elle çalıştırmak gerekince. Komut `python -m app.main <komut>` ile çalışır. |
| `interface/http/webhooks/` | Bir dış sistem bizi çağırınca |
| `interface/http/ws/` | Ekranın yenilemeden güncellenmesi gerekince |
| `workers/` | Zamanlanmış iş gerekince, gönderim API sürecini yavaşlatınca veya ikinci süreç açılınca |
| `modules/` | [mode2.md](mode2.md) içindeki `modules` bölümünün dört koşulu sağlanınca |
| Mode 2 | Giriş yapan kullanıcılar ve roller gelince |

Mode 1'de hiç yer almayanlar: tenant, RLS, ayrı kuyruk veya cache teknolojisi.

Mode 2'ye geçişte klasör adları ve import yönü değişmez. Yapılacakların listesi [mode2.md](mode2.md) içindeki "Mode 1'den gelirken" tablosundadır.

## Test

İki katman yeter:

- **`tests/rules/`** — saf domain kuralları. Veritabanı ve ağ yok.
- **`tests/api/`** — `create_app` ile kurulan uygulamaya HTTP üzerinden, gerçek PostgreSQL ve sahte mailer ile. SQLite kullanılmaz; kısıtlar ve sorgular aynı davranmaz.

Her zaman yazılan testler:

- Taslak bülten listede ve tekil okumada görünmez
- Yayınlanmış bülten ikinci kez yayınlanamaz
- Aynı e-posta ikinci kez abone olunca ikinci satır açılmaz ve cevap değişmez; çıkan abone yeniden aktif olur
- In, tanımadığı alanı ve sınırı aşan metni 422 ile reddeder
- Herkese açık cevaplarda abone e-postası ve belirteç yer almaz
- Editör belirteci olmadan editör uçları 401 döner
- Yayın, yalnız aktif aboneler için `Delivery` üretir
- `send_pending` ikinci kez çalışınca gönderilmiş satıra tekrar göndermez
- Yanlış belirteçle abonelikten çıkılamaz

## Denetim

Kurallar okunarak değil, çalıştırılarak denetlenir. İkisi de CI'da koşar; biri kırılırsa değişiklik birleştirilmez.

Her kuralın denetlendiği bir yer vardır:

| Kural türü | Nasıl denetlenir | Nerede durur |
|---|---|---|
| Import yönü, feature izolasyonu, framework yasağı | `import-linter` sözleşmesi | `backend/pyproject.toml` |
| Açılmayan adlar, ortam değişkeni, HTTP durumu, şema tabanı, commit yeri | Metin araması | `backend/scripts/check.sh` |
| Migration geçmişi tek uçlu | `alembic heads` | `backend/scripts/check.sh` |
| Her feature için geçerli sözleşme: fazla alan reddi, hata biçimi, gizli alan | Test | `tests/api/test_contract.py` |
| Bir Out'un alan listesi | Test | `tests/api/test_<feature>.py` |
| Editör koruması, taslağın görünmemesi, tekrar gönderilmeme | Test | `tests/api/` |
| Domain kuralları | Test | `tests/rules/` |
| Veritabanı değişmezleri | Kısıt | `infra/database/migrations/` |

Makineyle denetlenemeyenler incelemede bakılır:

- Repo veya adaptör iş kararı veriyor mu?
- Kural, ait olduğu kaydın dosyasında mı?
- Out'a eklenen her alan bilerek mi eklendi?
- Dış çağrı açık transaction içinde mi bekliyor?
- Tetikleyicisi oluşmamış bir dosya veya klasör açılmış mı?

Import yönü `import-linter` ile, `backend/pyproject.toml` içinde:

```toml
[tool.importlinter]
root_package = "app"
include_external_packages = true

[[tool.importlinter.contracts]]
name = "Katman yönü"
type = "layers"
containers = ["app"]
layers = [
    "main",
    "interface",
    "features | infra",
    "domain",
    "core",
]

[[tool.importlinter.contracts]]
name = "Feature'lar birbirini görmez"
type = "independence"
modules = ["app.features.*"]

[[tool.importlinter.contracts]]
name = "infra ve config yalnız main'den kurulur"
type = "forbidden"
source_modules = ["app.interface", "app.features", "app.domain", "app.core"]
forbidden_modules = ["app.infra", "app.config"]

[[tool.importlinter.contracts]]
name = "infra config görmez"
type = "forbidden"
source_modules = ["app.infra"]
forbidden_modules = ["app.config"]

[[tool.importlinter.contracts]]
name = "config uygulamadan hiçbir şey görmez"
type = "forbidden"
source_modules = ["app.config"]
forbidden_modules = ["app.main", "app.interface", "app.features", "app.infra", "app.domain", "app.core"]

[[tool.importlinter.contracts]]
name = "domain framework görmez"
type = "forbidden"
source_modules = ["app.domain"]
forbidden_modules = ["sqlalchemy", "fastapi", "pydantic"]

[[tool.importlinter.contracts]]
name = "core yalnız şema tabanı için pydantic görür"
type = "forbidden"
source_modules = ["app.core"]
forbidden_modules = ["sqlalchemy", "fastapi"]

[[tool.importlinter.contracts]]
name = "features ve interface veritabanı kütüphanesi görmez"
type = "forbidden"
source_modules = ["app.features", "app.interface"]
forbidden_modules = ["sqlalchemy"]
```

Çalıştırma: `lint-imports`.

Bütün denetimler tek dosyadadır: `backend/scripts/check.sh`. Yazan kişi veya ajan işi bitirmeden önce bunu çalıştırır; CI aynı dosyayı çağırır. Ayrı bir CI kuralı yazılmaz.

Betik üç biçimde çalışır:

| Komut | Ne yapar |
|---|---|
| `scripts/check.sh` | Tam denetim: import sözleşmeleri, yapı aramaları, migration geçmişi, bütün testler |
| `scripts/check.sh --static` | Yalnız mimari denetim; veritabanı gerekmez, bir saniyenin altında |
| `scripts/check.sh <test...>` | Mimari denetim ve yalnız verilen testler |

Betiğin kendisi iskelettedir: `templates/mode1/backend/scripts/check.sh`. Yapı aramaları şunlardır: ortam değişkeni `config` dışında okunmaz; açılmayan adlar yoktur; HTTP durumu `interface` dışında seçilmez; şema ortak tabandan türer; commit UoW ve servis dışında çağrılmaz; `backend/` altında `.env` yoktur; migration geçmişi tek uçludur (`alembic heads`).


Yapı aramaları yalnız `grep` ve `find` kullanır. Bir arama çalışamazsa (örneğin dizin yoksa) sessizce geçmez, hata sayılır. Aramalar metne bakar: yorum satırındaki bir eşleşme de ihlal sayılır.

Yeni bir kural eklenince önce bu tabloya ve betiğe yazılır. Makineyle denetlenemeyen kural, incelemede bakılacaklar listesine eklenir; belgede öylece bırakılmaz.

---

Mode 1'in özü: az dosya, tek kurulum yeri, saf domain, sınırda şema, veritabanında kısıt, yan etkinin kaydı aynı transaction'da. Tetikleyicisi oluşmayan parça yazılmaz; oluşan parça tablodaki yerine eklenir.

---

## Örnek dosya ağacı

Bülten sitesinin ilk çalışan sürümünde `backend/` altı şöyle görünür. Yukarıdaki [Ağaç](#ağaç) bölümünün dosya dosya açılmış halidir; burada olmayan dosya, tetikleyicisi oluşmadan açılmaz.

```
backend/
├── pyproject.toml                       # bağımlılıklar, import-linter sözleşmeleri, test ayarı
├── alembic.ini                          # migration aracının ayarı
├── scripts/
│   └── check.sh                         # bütün mimari denetimler ve testler; tek komut
├── Dockerfile
│
├── src/
│   └── app/
│       ├── __init__.py
│       ├── main.py                      # create_app(settings=None, mailer=None); engine, mailer, router'lar
│       │
│       ├── config/
│       │   ├── __init__.py
│       │   └── settings.py              # Settings: database_url, smtp_*, from_email, editor_token, log_level
│       │
│       ├── core/
│       │   ├── __init__.py
│       │   ├── ids.py                   # new_id()
│       │   ├── clock.py                 # utcnow()
│       │   ├── errors.py                # AppError(code, kind)
│       │   └── schema.py                # InModel, OutModel
│       │
│       ├── domain/
│       │   ├── __init__.py
│       │   ├── issue.py                 # Issue, IssueStatus, Delivery, DeliveryStatus,
│       │   │                            # Issue.publish(), IssueAlreadyPublished
│       │   ├── subscriber.py            # Subscriber, SubscriberStatus, SubscriberEmailTaken
│       │   └── ports.py                 # UnitOfWork, IssueRepository, SubscriberRepository,
│       │                                # DeliveryRepository, Mailer
│       │
│       ├── infra/
│       │   ├── __init__.py
│       │   ├── database/
│       │   │   ├── __init__.py
│       │   │   ├── engine.py            # make_engine(url), session fabrikası
│       │   │   ├── models.py            # IssueRow, SubscriberRow, DeliveryRow; from_domain / to_domain
│       │   │   ├── repos.py             # SqlIssueRepository, SqlSubscriberRepository, SqlDeliveryRepository
│       │   │   ├── uow.py               # SqlUnitOfWork
│       │   │   └── migrations/
│       │   │       ├── env.py           # migration sürecinin giriş noktası; ayarı kendisi okur
│       │   │       └── versions/
│       │   │           └── 0001_init.py # issues, subscribers, deliveries ve tekillik kısıtları
│       │   └── email/
│       │       ├── __init__.py
│       │       └── smtp.py              # SmtpMailer
│       │
│       ├── features/
│       │   ├── __init__.py
│       │   ├── issues/
│       │   │   ├── __init__.py
│       │   │   ├── schema.py            # CreateDraftIn, IssueOut, IssueListOut
│       │   │   └── service.py           # list_published, get_published, create_draft,
│       │   │                            # publish, send_pending; IssueNotFound
│       │   └── subscribers/
│       │       ├── __init__.py
│       │       ├── schema.py            # SubscribeIn, UnsubscribeIn
│       │       └── service.py           # subscribe, unsubscribe
│       │
│       └── interface/
│           ├── __init__.py
│           └── http/
│               ├── __init__.py
│               ├── deps.py              # get_uow, require_editor
│               ├── errors.py            # AppError.kind → HTTP durumu; doğrulama hatası çevirisi
│               └── api/
│                   ├── __init__.py
│                   ├── issues.py        # herkese açık router ve editör router'ı
│                   └── subscribers.py   # abone ol, çık
│
└── tests/
    ├── conftest.py                      # test veritabanı, create_app, FakeMailer, HTTP istemcisi
    ├── rules/
    │   ├── test_issue.py                # yalnız taslak yayınlanır
    │   └── test_subscriber.py           # çıkan abone yeniden aktif olur
    └── api/
        ├── test_issues.py               # taslak görünmez, editör koruması, liste sınırı
        ├── test_subscribers.py          # aynı cevap, tek satır, belirteçle çıkış
        ├── test_delivery.py             # yalnız aktif aboneye, tekrar çalışınca tekrar göndermez
        └── test_contract.py             # her feature için geçerli: fazla alan reddi, hata biçimi, gizli alan yok
```

Sayım: `__init__.py` ve migration dosyaları hariç 22 uygulama dosyası, 7 test dosyası.

Bu ağacın çalışan hali `templates/mode1/backend/` altındadır; bu belgedeki kod örnekleri oradan alınır. Ortam dosyası (`.env`, `.env.example`) `backend/` altında değil, proje kökündedir.

Bu ağaçta bilerek olmayanlar: `workers/`, `modules/`, `interface/cli/`, `interface/http/webhooks/`, `interface/http/ws/`, `bootstrap.py`, `infra/storage/`, feature içinde `deps.py`, `errors.py`, `rules.py`, `ports.py`. Her birinin tetikleyicisi [Ne zaman ne eklenir](#ne-zaman-ne-eklenir) tablosundadır.
