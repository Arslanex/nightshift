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
│   ├── ports.py                 # dış servis sözleşmesi: Mailer
│   ├── config/
│   │   └── settings.py
│   ├── core/
│   │   ├── ids.py               # new_id()
│   │   ├── clock.py             # utcnow()
│   │   ├── errors.py            # AppError
│   │   └── schema.py            # InModel, OutModel
│   ├── domain/                  # kayıt başına dosya: model sınıfı ve altında depo sınıfı
│   │   ├── issue.py             # Issue, durumu, kuralı, hatası; IssueRepository
│   │   ├── subscriber.py        # Subscriber, durumu; SubscriberRepository
│   │   └── delivery.py          # Delivery, durumu; DeliveryRepository
│   ├── infra/
│   │   ├── database/
│   │   │   ├── engine.py        # engine ve session fabrikası
│   │   │   ├── base.py          # Base ve Repository: modellerin ve depoların ortak tabanı
│   │   │   └── uow.py           # UnitOfWork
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
├── migrations/                  # şema geçmişi; uygulama kodu değil
└── tests/
    ├── rules/                   # veritabanısız kural testleri
    └── api/                     # gerçek PostgreSQL ile uçtan uca
```

Klasör adları Mode 2 ve Mode 3 ile aynıdır. Fark dosya sayısındadır: Mode 1'de bir dosya, bölünmesi için bir neden doğana kadar tek kalır.

## Kim kimi import eder

| Katman | Import edebilir |
|---|---|
| `main.py` | Hepsi. Somut nesneleri kuran tek yer burasıdır. |
| `interface` | `features`, `core`, `ports`; tip için `infra/database/uow.py` içindeki `UnitOfWork` |
| `features` | `domain`, `core`, `ports`; tip için `infra/database/uow.py` içindeki `UnitOfWork` |
| `infra` | `domain`, `core`, `ports` |
| `domain` | `core`; `infra`'dan yalnız `infra/database/base.py`; SQLAlchemy (model sınıfında sütun tanımı, depo sınıfında sorgu) |
| `ports` | `core` |
| `core`, `config` | Uygulamadan hiçbir şey |

Bu tablodan çıkan sonuçlar:

- `infra`'yı `main.py` kurar. Feature ve interface oradan yalnız `UnitOfWork` sınıfını tip olarak alır; depolara onun üzerinden ulaşır. Maili `ports.py` içindeki sözleşmeyle görür.
- Veritabanı için sözleşme yazılmaz. Sözleşme, ikinci bir uygulaması olan şey içindir: mailin testte sahtesi vardır, veritabanının yoktur; testler gerçek PostgreSQL ile koşar.
- `config`'i yalnız `main.py` import eder. Ayar diğer katmanlara parametre olarak gelir.
- `domain`, `infra`'dan yalnız `infra/database/base.py` dosyasını import eder. Yukarı giden tek izinli import budur.
- `features` ve `interface` `*Repository` import etmez; depoya `uow.<ad>` ile erişir.
- Feature başka feature import etmez. İki kaydı birleştiren iş, ilgili use case içinde UoW üzerinden yapılır.

Çalışma zamanında çağrı yönü şöyledir; bu bir import şeması değildir:

```
HTTP isteği → interface → feature servisi → UoW ve depo → veritabanı
```

## Parça nereye gider

Yeni kod yazmadan önce "bu parça ne?" diye sorulur. İlk uyan satır geçerlidir.

| Parça | Nereye gider |
|---|---|
| Ortam değişkeni, adres, anahtar, klasör yolu | `config/settings.py` |
| Hiçbir iş kavramına ait olmayan araç: kimlik, saat, temel hata | `core/` |
| İş kaydı: alanları, durumu, kuralı ve o kuralın hatası | `domain/<kayıt>.py` |
| Tablo olmayan değer (para, aralık) | `domain/` altında saf sınıf |
| Dış servis sözleşmesi | `ports.py` |
| Tabloya özel sorgu | `domain/<kayıt>.py` içindeki depo sınıfı |
| SMTP, dış kütüphane çağrısı | `infra/<teknoloji>/` |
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

- `Settings` süreç başında bir kez, `main.py` içinde kurulur. `config`'i yalnız `main.py` import eder. Tek istisna migration sürecinin giriş noktasıdır: `migrations/env.py`, `main.py` gibi ayarı kendisi okur.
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
- Dış sistem sözleşmesi `core`'a konmaz; `ports.py`'dedir.

**Örnek.**

- İyi: servis kaydın kimliğini `new_id()`, zamanını `utcnow()` ile verir; test saati sabitleyebilir.
- Kötü: `core/helpers.py`. Adı olmayan şeyin yeri de yoktur.

### 3. `domain` — kayıt ve kural

**Nedir.** Ürünün ne olduğunu anlatan katmandır: kayıtlar, durumları ve kuralları. Kayıt tek model sınıfıdır: tablo modelidir, alanları bir kez yazılır, kuralı onun metodudur. Ayrı bir tablo sınıfı ve iki sınıf arasında çeviri yoktur. Aynı dosyada, model sınıfının altında depo sınıfı durur: `<Kayıt>Repository(Repository[Kayıt])`. Sınır dosyada değil sınıftadır: model sorgu yazmaz, depo kural yazmaz.

**Ne zaman dokunulur.**

- Yeni bir kayıt veya kayda yeni bir alan gelince
- Bir durum geçişi veya kural değişince
- Yeni bir sorgu gerekince (depo sınıfı)

**İçinde ne durur.**

| Dosya | İçerik |
|---|---|
| `issue.py` | `Issue` (`id`, `title`, `body`, `status`: `draft` / `published`, `published_at`), `IssueStatus`, `publish()`, `IssueAlreadyPublished`; `IssueRepository` |
| `subscriber.py` | `Subscriber` (`id`, `email`, `status`: `active` / `unsubscribed`, `unsubscribe_token`, `created_at`), `SubscriberStatus`, modelde metot yok; `SubscriberRepository` |
| `delivery.py` | `Delivery` (`issue_id`, `subscriber_id`, `status`: `pending` / `sent`, `sent_at`), `DeliveryStatus`, modelde metot yok; `DeliveryRepository` |

Bir kaydın üç görünümü vardır ve her birinin tek bir sorusu vardır:

| Tip | Soru | Yeri |
|---|---|---|
| `CreateDraftIn` | Dışarıdan ne geldi? | `features/issues/schema.py` |
| `Issue` | Bülten nedir, hangi durumdadır, tabloda nasıl durur? | `domain/issue.py` |
| `IssueOut` | Dışarıya hangi alanlar çıkar? | `features/issues/schema.py` |

Out, kaydın kopyası değildir; dışarıya verilen sözleşmedir ve bilerek daha dardır.

```python
class Issue(Base):
    __tablename__ = "issues"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ...

    def publish(self, now: datetime) -> None:
        if self.status != IssueStatus.DRAFT:
            raise IssueAlreadyPublished()
        self.status = IssueStatus.PUBLISHED
        self.published_at = now


class IssueRepository(Repository[Issue]):
    model = Issue

    async def list_published(self, limit: int, offset: int) -> list[Issue]:
        return await self.list(
            Issue.status == IssueStatus.PUBLISHED,
            order_by=(Issue.published_at.desc(), Issue.id),
            limit=limit,
            offset=offset,
        )
```

`Base` ve `Repository`, `infra/database/base.py` dosyasından gelir.

**Bir şey ne zaman domain kuralıdır.** Üçü birden doğruysa:

- Kayıt kaydedilmeden de "doğru" ya da "yanlış" denebiliyorsa
- Aynı kural birden çok uçta geçerliyse
- İhlali kullanıcıya ayrı bir hata olarak dönüyorsa

Domain'e girmeyenler: girdi biçimi (uzunluk, e-posta; In'in işidir), sorgu ve liste (aynı dosyadaki depo sınıfının işidir), transaction ve dış servis (servisin ve `infra`'nın işidir), işin adım sırası (servisin işidir).

**Nasıl eklenir.**

1. Kayıt `domain/<kayıt>.py` içine `Base`'den türeyen sınıf olarak yazılır; altına `Repository[Kayıt]`'tan türeyen depo sınıfı eklenir. Tablosu migration ile açılır.
2. Kural kaydın metodu olur, kaydı yerinde değiştirir, ihlalde hata fırlatır: `issue.publish(now)`. Kuralın hatası aynı dosyada tanımlanır.
3. Kural için `tests/rules/test_<kayıt>.py` yazılır. Kayıt veritabanı olmadan kurulur: `Issue(id="1", status="draft", ...)`.

**Kurallar.**

- `infra`'dan yalnız `infra/database/base.py` dosyasını import eder. Oturum açmaz; `relationship` ve `sqlalchemy.ext` kullanmaz. FastAPI ve Pydantic import etmez.
- Model sınıfı sütun tanımı ve kural taşır. Sorgu yazmaz; async metodu yoktur.
- Depo sınıfı sorgu yazar. Kural yazmaz; hata fırlatmaz.
- Her model sınıfının aynı dosyada depo sınıfı vardır.
- Kayıtlar birbirini kimlikle gösterir. İç içe nesne taşımaz.
- Hata fırlatmayan metot yazılmaz. Yalnız bir alan atanacaksa servis atar: `subscriber.status = SubscriberStatus.UNSUBSCRIBED`.
- Kuralı olmayan kayıt yalnız alan taşır; davranış uydurulmaz.
- Kayıt ikinci bir sınıfta yeniden tanımlanmaz. Depo sınıfı kaydın kopyası değildir; alan taşımaz.
- Metodu olan her kaydın `tests/rules/` altında testi vardır.

Örnek kurallar: yalnız taslak yayınlanır; taslak, ziyaretçiye "yok" olarak döner.

**Örnek.**

- İyi: `issue.publish(now)` taslak değilse `IssueAlreadyPublished` fırlatır.
- Kötü: `issues/service.py` içinde `if issue.status == "published": raise ...`. Kural servise sızmıştır.
- Kötü: `Subscriber.unsubscribe()` içinde yalnız `self.status = ...`. Hiçbir şeyi yasaklamıyor; kural değil, törendir.
- Kötü: `IssueRow` ve `Issue` diye iki sınıf ve aralarında `to_domain`. Aynı alanlar iki kez yazılmıştır.

### 4. `infra` — dış teknoloji

**Nedir.** Veritabanına ve dış servislere dokunan katmandır: model ve depoların ortak tabanı, transaction ve `ports.py` içindeki sözleşmelerin gerçek uygulamaları. Kayda özel depo sınıfı burada değil, `domain/<kayıt>.py` içindedir.

**Ne zaman dokunulur.**

- Yeni bir sorgu gerekince
- Yeni tablo veya sütun için migration yazılınca
- Yeni bir dış sistem kullanılınca

**İçinde ne durur.**

| Klasör | İçerik |
|---|---|
| `database/` | `engine.py`, `base.py` (`Base`, `Repository`), `uow.py` (`UnitOfWork`) |
| `email/` | `SmtpMailer` |

Depoların ortak tabanı her tabloda aynı olan işi bir kez yazar:

| Metot | İşi |
|---|---|
| `get(key)` | Kimlikle getirir; yoksa `None` |
| `add(record)` | Yeni kaydı ekler |
| `delete(record)` | Kaydı siler |
| `first(*where)`, `list(*where, order_by, limit, offset)` | Koşula uyan ilk kayıt, koşula uyan kayıtlar |
| `count(*where)`, `exists(*where)` | Sayı, var mı |

Depo sınıfı tabandan türer, kaydın dosyasında model sınıfının altında durur ve yalnız kendi tablosuna özel sorguyu yazar (örnek: [`domain`](#3-domain--kayıt-ve-kural) bölümündeki `IssueRepository`). `uow.py` depoları `app.domain.<kayıt>` dosyalarından import eder ve bağlar.

"Kaydet" metodu yoktur. Depodan okunan kaydın alanı değişince `uow.commit()` değişikliği yazar.

**Nasıl eklenir.**

1. Sorgu, `domain/<kayıt>.py` içindeki depo sınıfının metodu olarak yazılır. Tabandaki metot yetiyorsa yeni metot yazılmaz.
2. Yeni kayıt için depo sınıfı modelin altına eklenir ve `uow.py` içinde `UnitOfWork`'e alan olarak bağlanır.
3. Tablo veya sütun değişikliği migration ile yapılır. Değişmezler kısıt olarak yazılır.
4. Dış servis için sözleşme `ports.py`'ye, gerçek uygulaması `infra/<teknoloji>/` altına yazılır; `main.py` kurar.

**Kurallar.**

- İş kararı vermez.
- Her depo `Repository[Kayıt]`'tan türer. Taban, tek tablonun ihtiyacıyla büyütülmez.
- Koşul ve sıralama yalnız depoda yazılır. Servis adı olan depo metodunu çağırır.
- Depo commit etmez. Commit'i yalnız UoW yapar.
- Depo ham veritabanı hatasını servise çıkarmaz; kısıt ihlalini anlamlı bir sonuca çevirir (`add_if_new` kayıt varsa `False` döner).
- Veritabanı için soyut sınıf yazılmaz.
- Adaptör ayarı parametre olarak alır; `config` import etmez.
- Aynı dış sistem için ikinci istemci yazılmaz.
- Senkron ve ağır kütüphane çağrısı olay döngüsünü bloklamaz.

**Örnek.**

- İyi: `SmtpMailer.send(to, subject, body)`. Kime gideceğine servis karar vermiştir.
- İyi: `deliveries.list_pending(limit)` bülteni ve aboneyi tek sorguda getirir; döngüde kayıt başına sorgu atılmaz.
- Kötü: serviste `uow.issues.list(Issue.status == "published")`. Koşul depo dışına çıkmıştır.
- Kötü: `IssueRepository(ABC)` ve onu uygulayan ikinci bir sınıf. İkinci uygulaması olmayan sözleşmedir.
- Kötü: `SubscriberRepository` içinde "çıkmış aboneye gönderme" kararı. Depo yalnız istenen sorguyu çalıştırır.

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
        issue.publish(utcnow())  # kural; kaydı yerinde değiştirir
        await uow.deliveries.create_for_active_subscribers(issue.id)
        await uow.commit()       # değişen kaydı yazar
    return IssueOut.model_validate(issue)
```

**Nasıl eklenir.**

1. İşin bir domain kuralı var mı bakılır; varsa önce kaydın metodu olarak yazılır. Kural yoksa domain'e dokunulmaz.
2. In ve Out `schema.py`'ye eklenir.
3. Use case `service.py`'ye yazılır.
4. Route eklenir.
5. Testler yazılır.

**Kurallar.**

- Servis en çok bir In alır. Yol parametresi ayrı argümandır; gövdesi olmayan iş In almaz.
- Servis bağımlılığını parametre olarak alır: UoW ve gerekiyorsa `Mailer`. Kendisi nesne kurmaz.
- Servis kayıtla çalışır, Out döner. Sorgu yazmaz ve HTTP durumu görmez. Koşul gerektiğinde adı olan depo metodunu çağırır.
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

1. **Tek transaction, tek karar.** Bir use case bir UoW açar. Commit'i servis verir, depo vermez.
2. **Değişmez veritabanında da tutulur.** Uygulama kuralı yarışa açıktır; kısıt son sözü söyler.
   - `subscribers.email` tekildir. Yeniden abone olan kişinin satırı `active` yapılır; ikinci satır açılmaz.
   - `deliveries (issue_id, subscriber_id)` tekildir.
   - Depo, kısıt ihlalini anlamlı bir sonuca çevirir (`subscribers.add_if_new` adres kayıtlıysa `False` döner). Ham veritabanı hatası servise çıkmaz.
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
| **Kayda alan eklemek** (bültene özet) | `domain/issue.py` → migration → `features/issues/schema.py` | In'e ve Out'a ekleme ayrı karardır. `interface` değişmez. |
| **Var olan feature'a yeni iş** (yayını geri çek) | `domain/issue.py` (kural) → `schema.py` → `service.py` → `interface/http/api/issues.py` → testler | Durum değişikliği kendi use case'idir. |
| **Yeni feature** (bültenlere etiket) | `domain/tag.py` (model ve depo) → `uow.py`, migration → `features/tags/` → router, `main.py` → testler | Önce sorulur: bu, var olan bir feature'ın kaydı üzerinde bir iş mi? |
| **Yeni dış servis** (kapak görseli saklama) | `ports.py` → `infra/storage/` → `config/settings.py`, `.env.example` → `main.py` → use case'e parametre | Kütüphane yalnız `infra/storage/` içinde import edilir. |
| **Listeye süzgeç eklemek** | `schema.py` → `domain/issue.py` (depo metoduna parametre) → `service.py` | Süzme sorguda yapılır, bellekte değil. |
| **Elle çalışan iş** (bekleyen gönderimi yeniden dene) | Use case zaten var (`send_pending`) → `interface/cli/` açılır | Komut veritabanına doğrudan yazmaz; use case'i çağırır. |
| **Kullanıcı ve rol gerekiyor** | — | Mode 2'ye geçilir. |

## Ne zaman ne eklenir

Parça, tetikleyicisi gerçekleşince eklenir. Eşikler varsayılandır; proje kendi sayısını yazabilir.

| Parça | Tetikleyici |
|---|---|
| Feature'da `errors.py` | `service.py` içindeki hata sınıfı beşi geçince |
| Feature'da `rules.py` | Yalnız o feature'a ait saf karar ikinci kez kullanılınca |
| Depo için sözleşme ve sahte depo | API testleri yerelde bir dakikayı geçince; o güne kadar yazılmaz |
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

- **`tests/rules/`** — domain kuralları. Kayıt bellekte kurulur; veritabanı ve ağ yok.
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
| Model ve depo sınıfı ayrımı, depoya `UnitOfWork` üzerinden erişim, kuralın testi | Ayrıştırma (`ast`) | `backend/scripts/check_domain.py` |
| Migration geçmişi tek uçlu | `alembic heads` | `backend/scripts/check.sh` |
| Her feature için geçerli sözleşme: fazla alan reddi, hata biçimi, gizli alan | Test | `tests/api/test_contract.py` |
| Bir Out'un alan listesi | Test | `tests/api/test_<feature>.py` |
| Editör koruması, taslağın görünmemesi, tekrar gönderilmeme | Test | `tests/api/` |
| Domain kuralları | Test | `tests/rules/` |
| Veritabanı değişmezleri | Kısıt | `migrations/` |

Makineyle denetlenemeyenler incelemede bakılır:

- Depo veya adaptör iş kararı veriyor mu?
- Hata fırlatmayan bir metot domain'e yazılmış mı? Bir kayıt başka adla yeniden tanımlanmış mı?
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
    "features",
    "infra",
    "domain | ports",
    "core",
]
# Model ve depo sınıfları ortak tabanlarını infra/database/base.py dosyasından alır; yukarı giden tek izinli import.
ignored_imports = ["app.domain.* -> app.infra.database.base"]

[[tool.importlinter.contracts]]
name = "Feature'lar birbirini görmez"
type = "independence"
modules = ["app.features.*"]

[[tool.importlinter.contracts]]
name = "config yalnız main'den okunur"
type = "forbidden"
source_modules = ["app.interface", "app.features", "app.infra", "app.domain", "app.ports", "app.core"]
forbidden_modules = ["app.config"]
allow_indirect_imports = true

[[tool.importlinter.contracts]]
name = "features yalnız veritabanını görür; dış servis ports üzerinden gelir"
type = "forbidden"
source_modules = ["app.features"]
forbidden_modules = ["app.infra.email", "app.infra.database.engine"]
allow_indirect_imports = true

[[tool.importlinter.contracts]]
name = "interface infra'dan yalnız UnitOfWork tipini alır"
type = "forbidden"
source_modules = ["app.interface"]
forbidden_modules = ["app.infra.email", "app.infra.database.engine", "app.infra.database.base"]
allow_indirect_imports = true

[[tool.importlinter.contracts]]
name = "config uygulamadan hiçbir şey görmez"
type = "forbidden"
source_modules = ["app.config"]
forbidden_modules = ["app.main", "app.interface", "app.features", "app.infra", "app.domain", "app.ports", "app.core"]

[[tool.importlinter.contracts]]
name = "domain ve ports web çatısını görmez"
type = "forbidden"
source_modules = ["app.domain", "app.ports"]
forbidden_modules = ["fastapi", "pydantic"]

[[tool.importlinter.contracts]]
name = "ports veritabanı kütüphanesi görmez"
type = "forbidden"
source_modules = ["app.ports"]
forbidden_modules = ["sqlalchemy"]

[[tool.importlinter.contracts]]
name = "core yalnız şema tabanı için pydantic görür"
type = "forbidden"
source_modules = ["app.core"]
forbidden_modules = ["sqlalchemy", "fastapi"]

[[tool.importlinter.contracts]]
name = "sorgu yalnız depoda yazılır"
type = "forbidden"
source_modules = ["app.features", "app.interface"]
forbidden_modules = ["sqlalchemy"]
allow_indirect_imports = true
```

Çalıştırma: `lint-imports`.

Bütün denetimler tek dosyadadır: `backend/scripts/check.sh`. Yazan kişi veya ajan işi bitirmeden önce bunu çalıştırır; CI aynı dosyayı çağırır. Ayrı bir CI kuralı yazılmaz.

Betik üç biçimde çalışır:

| Komut | Ne yapar |
|---|---|
| `scripts/check.sh` | Tam denetim: import sözleşmeleri, yapı aramaları, migration geçmişi, bütün testler, kayıt sınıfı ile migration uyumu |
| `scripts/check.sh --static` | Yalnız mimari denetim; veritabanı gerekmez, bir saniyenin altında |
| `scripts/check.sh <test...>` | Mimari denetim ve yalnız verilen testler |

Betiğin kendisi iskelettedir: `templates/mode1/backend/scripts/check.sh`. `domain/` sınıflarını ayrıştırarak denetleyen `scripts/check_domain.py` dosyasını da o çağırır. Yapı denetimleri şunlardır:

| Kural | Nasıl yakalanır |
|---|---|
| Ortam değişkeni `config` dışında okunmaz | `os.environ`, `getenv` araması |
| Açılmayan adlar yoktur | `utils.py`, `helpers`, `common`, `shared`, `lib`, `*_service.py` |
| HTTP durumu `interface` dışında seçilmez | `HTTPException`, `status_code` araması |
| Şema ortak tabandan türer | `features` ve `interface` içinde `BaseModel` araması |
| Commit yalnız serviste verilir | Taban (`infra/database/base.py`), `interface` ve `domain` içinde `.commit(` araması |
| Kayıt tek model sınıfıdır | `from_domain`, `to_domain` adları yasak; `__tablename__` yalnız `domain/` içinde |
| Veritabanı için sözleşme yazılmaz | Soyut sınıf yalnız `ports.py` içinde; `ports.py` içinde `Repository` ve `UnitOfWork` adı yasak |
| Her depo tabandan türer | `check_domain.py`: adı `Repository` ile biten her `domain/` sınıfı `Repository[...]`'tan türer |
| Her modelin deposu vardır | `check_domain.py`: `__tablename__` taşıyan her sınıf için aynı dosyada `Repository[Kayıt]` sınıfı aranır |
| Model sorgu yazmaz | `check_domain.py`: depo sınıfı dışında `select`, `insert`, `update`, `delete` çağrısı ve modelde async metot yasak |
| Depo kural yazmaz | `check_domain.py`: depo sınıfında `raise` yasak |
| Depoya `UnitOfWork` üzerinden erişilir | `check_domain.py`: `features` ve `interface` içinde `*Repository` adı yasak |
| `domain`, `infra`'dan yalnız tabanı alır | `domain/` içinde `app.infra` içeren her satır `from app.infra.database.base import` olmalı |
| `domain` ilişki ve oturum eklentisi kullanmaz | `domain/` içinde `sqlalchemy.ext`, `relationship(` araması |
| Koşul yalnız depoda yazılır | `features` ve `interface` içinde depo çağrısında `==` araması |
| `features` ve `interface`, `infra`'dan yalnız `UnitOfWork` alır | `app.infra` içeren her import satırı denetlenir |
| Kuralın testi vardır | `check_domain.py`: model sınıfında metot varsa `tests/rules/test_<kayıt>.py` aranır |
| `backend/` altında `.env` yoktur | Dosya araması |
| Migration geçmişi tek uçludur | `alembic heads` |

Gece çalışan ajan ayrıca ortak taban dosyasını değiştiremez: `infra/database/base.py`. Taban, tek bir tablonun ihtiyacıyla büyütülmez; gerçekten gerekiyorsa plan aşamasında kişiyle birlikte değiştirilir.

Makinenin göremediği ve faz sonu incelemesinin baktığı: hata fırlatmayan metot domain'e yazılmış mı; bir kayıt başka adla yeniden tanımlanmış mı; iş kararı depoya gömülmüş mü.


Yapı aramaları `grep` ve `find` kullanır. Bir arama çalışamazsa (örneğin dizin yoksa) sessizce geçmez, hata sayılır. Aramalar metne bakar: yorum satırındaki bir eşleşme de ihlal sayılır. `check_domain.py` ise dosyayı ayrıştırır.

Yeni bir kural eklenince önce bu tabloya ve betiğe yazılır. Makineyle denetlenemeyen kural, incelemede bakılacaklar listesine eklenir; belgede öylece bırakılmaz.

---

Mode 1'in özü: az dosya, tek kurulum yeri, tek model sınıflı kayıt, sınırda şema, veritabanında kısıt, yan etkinin kaydı aynı transaction'da. Tetikleyicisi oluşmayan parça yazılmaz; oluşan parça tablodaki yerine eklenir.

---

## Örnek dosya ağacı

Bülten sitesinin ilk çalışan sürümünde `backend/` altı şöyle görünür. Yukarıdaki [Ağaç](#ağaç) bölümünün dosya dosya açılmış halidir; burada olmayan dosya, tetikleyicisi oluşmadan açılmaz.

```
backend/
├── pyproject.toml                       # bağımlılıklar, import-linter sözleşmeleri, test ayarı
├── alembic.ini                          # migration aracının ayarı
├── scripts/
│   ├── check.sh                         # bütün mimari denetimler ve testler; tek komut
│   └── check_domain.py                  # domain/ sınıf sınırlarını ayrıştırarak denetler
├── Dockerfile
│
├── migrations/
│   ├── env.py           # migration sürecinin giriş noktası; ayarı kendisi okur
│   └── versions/
│       └── 0001_init.py # issues, subscribers, deliveries ve tekillik kısıtları
├── src/
│   └── app/
│       ├── __init__.py
│       ├── main.py                      # create_app(settings=None, mailer=None); engine, mailer, router'lar
│       ├── ports.py                     # Mailer: dış servis sözleşmesi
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
│       │   ├── issue.py                 # Issue, IssueStatus, publish(), IssueAlreadyPublished; IssueRepository
│       │   ├── subscriber.py            # Subscriber, SubscriberStatus; SubscriberRepository
│       │   └── delivery.py              # Delivery, DeliveryStatus; DeliveryRepository
│       │
│       ├── infra/
│       │   ├── __init__.py
│       │   ├── database/
│       │   │   ├── __init__.py
│       │   │   ├── engine.py            # make_engine(url), session fabrikası
│       │   │   ├── base.py              # Base; Repository[M]: get, add, delete, first, list, count, exists
│       │   │   └── uow.py               # UnitOfWork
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
    │   └── test_issue.py                # yalnız taslak yayınlanır
    └── api/
        ├── test_issues.py               # taslak görünmez, editör koruması, liste sınırı
        ├── test_subscribers.py          # aynı cevap, tek satır, belirteçle çıkış
        ├── test_delivery.py             # yalnız aktif aboneye, tekrar çalışınca tekrar göndermez
        ├── test_uow.py                  # iç içe açılamaz; iptal edilen istekte bağlantı havuza döner
        └── test_contract.py             # her feature için geçerli: fazla alan reddi, hata biçimi, gizli alan yok
```

Sayım: `__init__.py` ve migration dosyaları hariç 22 uygulama dosyası, 7 test dosyası.

Bu ağacın çalışan hali `templates/mode1/backend/` altındadır; bu belgedeki kod örnekleri oradan alınır. Ortam dosyası (`.env`, `.env.example`) `backend/` altında değil, proje kökündedir.

Bu ağaçta bilerek olmayanlar: `workers/`, `modules/`, `interface/cli/`, `interface/http/webhooks/`, `interface/http/ws/`, `bootstrap.py`, `infra/storage/`, feature içinde `deps.py`, `errors.py`, `rules.py`, `ports.py`; ayrı tablo modeli (`models.py`), depo ve UoW sözleşmesi, sahte depo. Her birinin tetikleyicisi [Ne zaman ne eklenir](#ne-zaman-ne-eklenir) tablosundadır.
