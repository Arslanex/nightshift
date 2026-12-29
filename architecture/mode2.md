# Mode 2 — tek kurum, çok özellik

Mode 2, CRM gibi tek bir kurumun kullandığı, giriş yapan kullanıcıları, rolleri ve birçok özelliği olan uygulamalar içindir. Üyelikli site, yönetim paneli ve iç operasyon aracı da Mode 2'dir.

Mode 1'in klasör adları ve import yönü aynen korunur. Eklenen dört şeydir: kullanıcı ve yetki, daha çok feature, arka plan işi, birden fazla arayüz türü.

Mode 3'ten farkı kiracıdır. Mode 2'de bütün veri tek kuruma aittir; `tenant_id`, üyelik ve RLS yoktur. İkinci kurum aynı kuruluma girecekse Mode 3'e geçilir.

Mode 2'de iki şey bozulur. Bu belgenin kuralları ve denetimleri bu ikisini tutmak içindir:

1. **Yetki dağılır veya atlanır.** Giriş yapmış olmak, bu kaydı görmeye yetmez.
2. **Feature'lar birbirine girer.** Bir feature diğerinin servisini çağırmaya başlar, kurallar kopyalanır.

Örnek ürün işleri:

- Kullanıcı giriş yapar
- Satışçı kişi ve fırsat kaydı açar, fırsatın aşamasını değiştirir
- Görev atanır; vadesi gelince hatırlatma gider
- Müdür bütün fırsatların özetini görür
- Yönetici kullanıcı açar ve rol verir

Trafik Mode 2'yi tanımlamaz. Yeni bir ihtiyaç gelince [Ne zaman ne eklenir](#ne-zaman-ne-eklenir) tablosuna bakılır; tetikleyicisi oluşmamış parça yazılmaz.

## Ağaç

```
backend/
├── src/app/
│   ├── main.py                  # tek giriş noktası: HTTP uygulaması, worker, komutlar
│   ├── bootstrap.py             # tek kurulum yeri: ayar, engine, mailer, hasher
│   ├── ports.py                 # dış servis sözleşmeleri: Mailer, PasswordHasher
│   ├── config/settings.py
│   ├── core/                    # ids, clock, errors, schema, actor
│   ├── domain/
│   │   ├── user.py  attempt.py  contact.py  deal.py  task.py  job.py   # model sınıfı (tablo, alan, kural) ve depo sınıfı
│   │   └── access.py            # bütün yetki kuralları
│   ├── infra/
│   │   ├── database/            # engine, uow, base (Base ve Repository)
│   │   ├── email/
│   │   └── security/            # parola özeti
│   ├── features/
│   │   ├── auth/  users/  contacts/  deals/  tasks/  reports/
│   │   │   └── service.py, schema.py
│   ├── interface/
│   │   ├── http/
│   │   │   ├── deps.py  errors.py
│   │   │   ├── api/             # JSON API: feature başına bir router dosyası
│   │   │   ├── webhooks/        # (ihtiyaç doğunca) dış sistemden gelen çağrılar
│   │   │   └── ws/              # (ihtiyaç doğunca) WebSocket bağlantıları
│   │   └── cli/                 # elle çalışan komutlar
│   ├── workers/                 # loop, handlers
│   └── modules/                 # (ihtiyaç doğunca) yetenek paketleri
├── migrations/                  # şema geçmişi; uygulama kodu değil
└── tests/
    ├── rules/
    ├── api/
    ├── workers/
    └── cli/
```

`(ihtiyaç doğunca)` işaretli klasörler ilk sürümde yoktur; yerleri bellidir, tetikleyicisi oluşunca açılır.

Dosya dosya açılmış hali belgenin sonundadır: [Örnek dosya ağacı](#örnek-dosya-ağacı).

## Kim kimi import eder

| Katman | Import edebilir |
|---|---|
| `main.py` | Hepsi. Somut nesneleri `bootstrap` ile kurar. |
| `bootstrap.py` | `config`, `infra`, `domain`, `ports`, `core` |
| `interface`, `workers` | `features`, `core`, `ports`; tip için `infra/database/uow.py` içindeki UoW sınıfı |
| `features` | `domain`, `core`, `ports`; tip için `infra/database/uow.py` içindeki UoW sınıfı; varsa `modules` paket kökü |
| `infra` | `domain`, `core`, `ports`; varsa `modules/<ad>/ports.py` |
| `modules` (varsa) | `domain`, `core` |
| `domain`, `ports` | `core`; `domain` ayrıca `infra/database/base.py` ve SQLAlchemy (model sınıfında sütun tanımı, depo sınıfında sorgu) |
| `core`, `config` | Uygulamadan hiçbir şey |

Bu tablodan çıkan sonuçlar:

- `config`'i yalnız `bootstrap.py` ve migration girişi okur. `infra`'nın UoW dışındaki her şeyini yalnız `bootstrap.py` import eder.
- `domain`, `infra`'dan yalnız `infra/database/base.py` dosyasını import eder.
- `features`, `interface` ve `workers` `*Repository` import etmez; depoya `uow.<ad>` ile erişir.
- Veritabanı için sözleşme yazılmaz: repo'lar ve `UnitOfWork` somut sınıftır. Maili ve parola özetini diğer katmanlar `ports.py` içindeki arayüzle görür.
- `features`, `interface` ve `workers` SQLAlchemy import etmez; sorgu ve koşul yalnız repo'da yazılır.
- `bootstrap`'ı yalnız `main.py` import eder. Bağımlılık diğer katmanlara parametre olarak gelir.
- Feature başka feature import etmez. `interface` ile `workers` birbirini import etmez.

Çalışma zamanında çağrı yönü şöyledir; bu bir import şeması değildir:

```
HTTP isteği → interface/http ─┐
komut       → interface/cli  ─┼→ feature servisi → UoW ve repo → veritabanı
iş kaydı    → workers        ─┘
```

## Parça nereye gider

İlk uyan satır geçerlidir.

| Parça | Nereye gider |
|---|---|
| Ortam değişkeni, adres, anahtar, süre | `config/settings.py` |
| Kavramsız araç; işlemi yapan kullanıcının bağlamı (`Actor`) | `core/` |
| İş kaydı (tablosu ve alanlarıyla), durumu, geçiş kuralı ve o kuralın hatası | `domain/<kayıt>.py` |
| Tablo olmayan değer (`StageTotal`) | `domain/` içinde düz sınıf |
| "Kim neyi görebilir, kim neyi yapabilir" | `domain/access.py` |
| Dış servis arayüzü (`Mailer`, `PasswordHasher`) | `ports.py` |
| Sorgu ve koşul | `domain/<kayıt>.py` içindeki depo sınıfı |
| SMTP, parola özeti, dış kütüphane | `infra/<teknoloji>/` |
| Kullanıcının veya sistemin başlattığı iş | `features/<ad>/service.py` |
| Dışarıdan gelen ve dışarıya giden veri biçimi | `features/<ad>/schema.py` |
| Yol, HTTP durumu, oturumun çözülmesi | `interface/http/api/` |
| Dış sistemin bize yaptığı çağrı | `interface/http/webhooks/` |
| Açık kalan canlı bağlantı | `interface/http/ws/` |
| Elle çalıştırılan komut | `interface/cli/` |
| İş kaydını alıp use case'e veren döngü | `workers/` |
| Somut nesnelerin kurulması | `bootstrap.py` |

Açılmayan adlar: `utils.py`, `helpers/`, `common/`, `shared/`, `lib/`, `*_service.py`. Yardımcı fonksiyon, kullanıldığı dosyada `_ad()` olarak durur. İkinci bir dosya aynı yardımcıya ihtiyaç duyarsa yardımcı ait olduğu katmana taşınır.

## Katmanlar

Her katman aynı altı soruyla anlatılır: nedir, ne zaman dokunulur, içinde ne durur, yeni parça nasıl eklenir, kuralları nedir, iyi ve kötü örnek nedir.

### 1. `config` — ayarlar

**Nedir.** Ortam değişkeninin okunduğu tek yerdir. Uygulamanın geri kalanı ayarı buradan, parametre olarak alır.

**Ne zaman dokunulur.**

- Ortama göre değişen bir değer gerekince: adres, anahtar, süre, sınır
- Kodda sabit yazılmış bir değerin canlıda farklı olması gerekince

**İçinde ne durur.** `settings.py` içinde tek bir `Settings` sınıfı. Başlangıç alanları: `database_url`, SMTP ayarları, `from_email`, `session_hours`, `worker_poll_seconds`, log seviyesi.

**Nasıl eklenir.**

1. Alan, tipi ve varsayılanıyla `Settings`'e yazılır.
2. Aynı ad `.env.example` dosyasına örnek değerle eklenir.
3. `bootstrap.py` değeri okur ve ihtiyacı olan adaptöre veya giriş noktasına parametre olarak verir.

**Kurallar.**

- `Settings` süreç başında bir kez, `bootstrap.py` içinde kurulur.
- `config`'i yalnız `bootstrap.py` import eder. Başka hiçbir katmanda `os.environ` okunmaz.
- Secret'ın varsayılanı olmaz; eksikse uygulama açılmaz. Secret loglanmaz.

**Örnek.**

- İyi: oturum süresi `session_hours` ayarından gelir; `bootstrap` onu `auth.login`'i çağıran kapıya verir.
- Kötü: `auth/service.py` içinde `timedelta(hours=8)` sabiti veya `os.environ["SESSION_HOURS"]` okuması.

### 2. `core` — kavramsız araçlar

**Nedir.** Hiçbir iş kavramına ait olmayan, her katmanın kullanabildiği küçük yapı taşlarıdır.

**Ne zaman dokunulur.** Nadiren. Yeni bir araç ancak en az iki katman aynı kavramsız ihtiyacı duyunca eklenir. Yeni bir ürün kavramı için ilk bakılacak yer burası değildir.

**İçinde ne durur.**

| Dosya | İçerik |
|---|---|
| `ids.py` | `new_id()` |
| `clock.py` | `utcnow()` |
| `errors.py` | `AppError(code, kind)` ve genel hatalar: `Forbidden`, `Unauthorized`, `StaleRecord` |
| `schema.py` | `InModel`, `OutModel` |
| `actor.py` | `Actor(user_id, role)`, `Actor.system()` |

**Nasıl eklenir.**

1. Parçanın bir iş kavramına ait olup olmadığına bakılır. Kişi, fırsat, görev veya rol içeriyorsa `core`'a girmez; `domain`'e gider.
2. Kavramsızsa ve iki katman kullanıyorsa ilgili dosyaya eklenir.
3. Çağıranlar `core`'dan import eder; kopyası yazılmaz.

**Kurallar.**

- `AppError.kind` altı değerden biridir: `invalid`, `unauthorized`, `forbidden`, `not_found`, `conflict`, `throttled`.
- `Actor` değişmezdir. Rolün ne anlama geldiği `core`'da yazmaz; `domain/access.py`'dedir.
- Framework import etmez. Tek istisna `schema.py`'dir; Pydantic'i yalnız o dosya görür.
- Dış sistem arayüzü `core`'a konmaz; `ports.py`'dedir.

**Örnek.**

- İyi: servis kaydın kimliğini `new_id()`, zamanını `utcnow()` ile verir; test saati sabitleyebilir.
- Kötü: `core/permissions.py` içinde `is_manager(actor)`. Rol bir iş kavramıdır.
- Kötü: `core/helpers.py`. Adı olmayan şeyin yeri de yoktur.

### 3. `domain` — kayıt, kural, yetki

**Nedir.** Ürünün ne olduğunu anlatan katmandır: kayıtlar, durumları, geçiş kuralları ve yetki kuralları. Kayıt tek model sınıfıdır: tablosu, alanları ve kuralı aynı yerde durur; alanlar bir kez yazılır. Aynı dosyada, model sınıfının altında depo sınıfı durur: `<Kayıt>Repository(Repository[Kayıt])`. Model sınıfı I/O yapmaz; sorgu yalnız depo sınıfındadır.

**Ne zaman dokunulur.**

- Yeni bir kayıt veya kayda yeni bir alan gelince
- Bir durum geçişi veya değişmez değişince
- "Kim neyi görebilir, kim neyi yapabilir" değişince
- Yeni bir sorgu gerekince (depo sınıfı)

**İçinde ne durur.**

| Dosya | İçerik |
|---|---|
| `user.py` | `User` (`id`, `email`, `role`, `active`, `password_hash`), `Role` (`sales`, `manager`, `admin`), `Session`; `UserRepository`, `SessionRepository` |
| `contact.py` | `Contact` (`id`, `name`, `email`, `owner_id`, `archived_at`, `version`); `ContactRepository` |
| `deal.py` | `Deal` (`id`, `contact_id`, `owner_id`, `stage`, `amount`, `currency`, `version`), `Stage`, geçiş tablosu, `StageTotal`; `DealRepository` |
| `task.py` | `Task` (`id`, `title`, `assignee_id`, `due_at`, `done_at`, `reminded_at`, `version`); `TaskRepository` |
| `job.py` | `Job` (`id`, `kind`, `payload`, `run_at`, `status`, `attempts`, `locked_until`); `JobRepository` |
| `access.py` | Bütün yetki fonksiyonları |

Bir kayıt şöyle okunur:

```python
class Deal(Base):
    __tablename__ = "deals"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    contact_id: Mapped[str] = mapped_column(String(32))
    owner_id: Mapped[str] = mapped_column(String(32))
    stage: Mapped[str] = mapped_column(String(16))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    version: Mapped[int] = mapped_column(Integer)

    __mapper_args__ = {"version_id_col": version}

    def move_to(self, stage: Stage, now: datetime) -> None:
        if stage not in _ALLOWED[Stage(self.stage)]:
            raise StageTransitionNotAllowed()
        self.stage = stage
```

**Nasıl eklenir.**

1. Kayıt `domain/<kayıt>.py` içine `Base`'den türeyen tek model sınıfı olarak yazılır; alanları sütun tanımıdır. Durumu varsa enum aynı dosyadadır. Model sınıfının altına `Repository[Kayıt]`'tan türeyen depo sınıfı eklenir.
2. Geçiş kuralı kaydın metodu olur ve kaydı yerinde değiştirir; yeni kayıt dönmez: `deal.move_to(stage, now)`. İhlalde kuralın hatasını fırlatır; hata aynı dosyada tanımlanır.
3. Tablo olmayan değer (`StageTotal`) aynı klasöre düz sınıf olarak yazılır.
4. Yetki kuralı `access.py` içine saf fonksiyon olarak eklenir.
5. Kural ve yetki için `tests/rules/` altına test yazılır. Metodu olan her `domain/<kayıt>.py` için `tests/rules/test_<kayıt>.py` zorunludur.

**Kurallar.**

- `core`'u, SQLAlchemy'yi ve `infra`'dan yalnız `infra/database/base.py` dosyasını import eder. Oturum açmaz; `relationship` ve `sqlalchemy.ext` kullanmaz. FastAPI ve Pydantic import etmez.
- Model sınıfı sütun tanımı ve kural taşır. Sorgu yazmaz; async metodu yoktur.
- Depo sınıfı sorgu yazar. Kural ve yetki yazmaz; hata fırlatmaz.
- Her model sınıfının aynı dosyada depo sınıfı vardır.
- Ayrı tablo modeli ve çeviri yoktur; `__tablename__` yalnız `domain/` içinde yazılır.
- Hata fırlatmayan metot domain'e yazılmaz. Yalnız alan atanacaksa servis atar.
- Kayıtlar birbirini kimlikle gösterir: `Deal.contact_id`. İç içe nesne taşımaz.
- İzinli geçişler kaydın dosyasında tek bir tabloda durur.
- Para `Decimal` ve para birimiyle tutulur; `float` kullanılmaz.
- İki feature'ın kullandığı kural buraya iner; feature'da kopyalanmaz.
- Kuralı olmayan kayıt yalnız alan taşır; davranış uydurulmaz.
- `version` sütunu SQLAlchemy'nin `version_id_col` desteğiyle tutulur.
- `access.py` saf fonksiyonlardan oluşur; aynı kayıt sınıflarını okur.

**Örnek.**

- İyi: `deal.move_to(Stage.WON, now)` izinli geçişi tablodan okur, izinsizse `StageTransitionNotAllowed` fırlatır; izinliyse kaydın aşamasını yerinde değiştirir.
- İyi: `reports` tutarı `Deal` üzerinden okur; kendi kopya tipini yazmaz.
- Kötü: `deals/service.py` içinde `if deal.stage == "won" and data.stage == "lost": raise ...`. Geçiş kuralı servise sızmıştır; ikinci bir feature aynı kuralı kopyalar.
- Kötü: `Deal.contact: Contact` alanı (`relationship`). Kayıt iç içe nesne taşıyınca her okuma iki sorgu olur ve neyin yüklendiği belirsizleşir.
- Kötü: `contact.rename(name)` gibi yalnız alan atayan metot. Hata fırlatmıyorsa kural değildir; alanı servis atar.

### 4. `infra` — dış teknoloji

**Nedir.** Dış teknolojiyle konuşan katmandır: veritabanı (ortak taban ve transaction), e-posta, parola özeti. E-posta ve parola özeti `ports.py` içindeki arayüzlerin gerçek uygulamalarıdır; veritabanı için sözleşme yazılmaz, repo'lar ve `UnitOfWork` somut sınıftır. Kayda özel depo sınıfı burada değil, `domain/<kayıt>.py` içindedir.

**Ne zaman dokunulur.**

- Yeni tablo, sütun veya sorgu gerekince
- Yeni bir dış sistem kullanılınca
- Bir teknoloji başkasıyla değiştirilince

**İçinde ne durur.**

| Klasör | İçerik |
|---|---|
| `database/` | `engine.py`, `uow.py` (`UnitOfWork`), `base.py` (`Base`, `Repository[M]`) |
| `email/` | `SmtpMailer` |
| `security/` | `Argon2PasswordHasher` |

Bir repo `domain/<kayıt>.py` içinde, model sınıfının altında şöyle okunur:

```python
class DealRepository(Repository[Deal]):
    model = Deal

    async def list_scoped(
        self, owner_id: str | None, stage: Stage | None, limit: int, offset: int
    ) -> list[Deal]:
        where = []
        if owner_id is not None:
            where.append(Deal.owner_id == owner_id)
        if stage is not None:
            where.append(Deal.stage == stage)
        return await self.list(*where, order_by=(Deal.id,), limit=limit, offset=offset)
```

**Nasıl eklenir.** Yeni bir kayıt için:

1. Kayıt `domain/<kayıt>.py` içinde yazılmıştır; ayrı tablo modeli ve çeviri yazılmaz. Migration eklenir; değişmezler kısıt olarak yazılır.
2. Repo, aynı dosyada model sınıfının altına `Repository[M]` tabanından türeyerek yazılır: `class DealRepository(Repository[Deal])`. `model = Deal` verir ve yalnız tabloya özel sorguyu ekler. Her model sınıfının depo sınıfı olur, sorgusu olmasa da.
3. Yeni repo `uow.py` içinde `app.domain.<kayıt>` dosyasından import edilir ve `UnitOfWork`'e alan olarak eklenir.

Yeni bir dış servis için:

1. İhtiyaç önce `ports.py` içinde arayüz olarak tanımlanır.
2. Adaptör, teknolojinin adını taşıyan klasöre yazılır ve portu açıkça uygular: `class SmtpMailer(Mailer)`.
3. `bootstrap.py` adaptörü kurar.
4. Testte dış servis için sahte uygulama verilir; veritabanı gerçektir.

**Kurallar.**

- İş ve yetki kararı vermez.
- Veritabanı için sözleşme yazılmaz. Repo ve `UnitOfWork` arayüzü yoktur; ikisi de somut sınıftır.
- Her repo `Repository[M]` tabanından türer. Taban `get`, `add`, `delete`, `first`, `list`, `count`, `exists` verir; tek tablonun ihtiyacıyla büyütülmez.
- Repo kaydı `domain` sınıfıyla alır ve döner. Ayrı tablo modeli ve çeviri yoktur.
- `save` yoktur. Oturumdan okunan kaydın alanı değişince `uow.commit()` onu yazar. Yeni kayıt `uow.<repo>.add(kayıt)` ile eklenir.
- Koşul yalnız repo'da yazılır. Servis adı olan repo metodunu çağırır.
- Her kaydın repo'su kendi kayıt dosyasındadır.
- Repo commit etmez. Commit'i yalnız UoW yapar.
- Repo hata fırlatmaz; kural model sınıfında, karar serviste durur.
- Repo kısıt ihlalini yakalar ve çağırana bildirir. Aynı anda yapılan yazmada flush `StaleDataError` verir; `UnitOfWork.commit()` bunu `StaleRecord`'a çevirir.
- Liste sorgusu kapsamı parametre olarak alır. Kimin neyi göreceğine repo karar vermez.
- Adaptör ayarı parametre olarak alır; `config` import etmez.
- Aynı dış sistem için ikinci istemci yazılmaz.
- Parola düz metin saklanmaz ve loglanmaz; özet Argon2id ile alınır.

**Örnek.**

- İyi: `DealRepository.list_scoped(owner_id, stage, limit, offset)`. Kapsamı çağıran verir, repo uygular.
- İyi: `SmtpMailer.send(to, subject, body)`. Kime gideceğine servis karar vermiştir.
- Kötü: `DealRepository.list_for(actor)` içinde `if actor.role == "manager"`. Yetki kararı sorguya gömülmüştür; kural değişince bulunamaz.
- Kötü: servis içinde `uow.deals.list(Deal.owner_id == actor.user_id)`. Koşul repo dışında yazılmıştır; servis adı olan repo metodunu çağırır.
- Kötü: yalnız fırsat tablosunun ihtiyacı olan bir sorgunun `Repository` tabanına eklenmesi.

### 5. `features` — kullanım senaryoları

**Nedir.** Kullanıcının veya sistemin başlattığı her iş burada bir use case fonksiyonudur. Use case sırayı yönetir: yükle, yetkiyi sor, kuralı uygula, kaydet, sonucu dön.

**Ne zaman dokunulur.**

- Ürüne yeni bir iş eklenince
- Var olan bir işin sırası veya girdisi, çıktısı değişince

**İçinde ne durur.** Feature başına iki dosya: `service.py` (use case'ler ve yalnız bu feature'a ait hatalar) ve `schema.py` (In ve Out). Kaydın "bulunamadı" hatası `domain/<kayıt>.py` içindedir; başka feature'lar da onu kullanır.

| Feature | Use case'ler |
|---|---|
| `auth` | `login`, `logout`, `resolve_session`, `current`, `change_password`, `forgot_password`, `send_password_link`, `reset_by_link`, `delete_expired` |
| `users` | `create`, `set_role`, `deactivate`, `activate`, `reset_password`, `recover_password`, `list_users` |
| `contacts` | `create`, `update`, `archive`, `get`, `list` |
| `deals` | `create`, `change_stage`, `reassign`, `get`, `list` |
| `tasks` | `create`, `assign`, `complete`, `list`, `send_due_reminders` |
| `reports` | `pipeline` |

Bir use case şöyle okunur:

```python
async def change_stage(
    deal_id: str, data: ChangeStageIn, actor: Actor, uow: UnitOfWork
) -> DealOut:
    async with uow:
        deal = await uow.deals.get(deal_id)
        if deal is None or not access.can_view_deal(actor, deal):
            raise DealNotFound()
        if not access.can_change_deal(actor, deal):
            raise Forbidden()
        if deal.version != data.version:
            raise StaleRecord()
        deal.move_to(data.stage, utcnow())
        await uow.commit()
    return DealOut.model_validate(deal)
```

`UnitOfWork`, `infra/database/uow.py` içindeki somut sınıftır; servis onu yalnız tip için import eder. Kayıt oturumdan okunduğu için ayrıca kaydedilmez: kural kaydı yerinde değiştirir, `uow.commit()` yazar.

**Nasıl eklenir.** Yeni bir use case için:

1. Gereken kural ve yetki fonksiyonu `domain`'de var mı bakılır; yoksa önce orası yazılır.
2. In ve Out `schema.py`'ye eklenir.
3. Use case `service.py`'ye yazılır: `actor` alır, ilk iş yetkiyi sorar.
4. Kapı eklenir: router, komut veya handler.
5. Testler yazılır: başarılı yol, 403, 404 ve varsa 409.

Yeni bir feature için önce şu sorulur: bu iş var olan bir feature'ın kaydı üzerinde mi? Öyleyse yeni feature değil, o feature'a yeni use case'tir.

**Kurallar.**

- Kayda dokunan her use case `actor` alır ve ilk iş yetkiyi kontrol eder. İstisnalar adıyla bellidir: `auth.login` ve `auth.resolve_session`.
- Servis en çok bir In alır. Yol parametresi ayrı argümandır.
- Servis bağımlılığını parametre olarak alır: UoW ve gerekiyorsa `Mailer` veya `PasswordHasher`. Kendisi nesne kurmaz.
- Servis kayıtla çalışır, Out döner. Sorgu yazmaz ve HTTP durumu görmez.
- Servis SQLAlchemy import etmez ve `==` içeren sorgu koşulu kurmaz; adı olan repo metodunu çağırır. `infra`'dan yalnız UoW sınıfını import eder.
- Var olan kaydı değiştiren servis, istemcinin gönderdiği sürümü karşılaştırır: `if deal.version != data.version: raise StaleRecord()`.
- Commit kararını servis verir. Okuyan use case commit etmez.
- Feature başka feature'ı, bir `service.py` başka bir `service.py`'yi import etmez.
- Feature büyüyünce alt alanlara bölünür: [Feature içinde bölünme](#feature-içinde-bölünme). Kardeş `deal_service.py` açılmaz.
- Yönetim işlemi, verinin sahibi feature'da durur. Ayrı bir `admin` feature'ı başka feature'ın kaydına yazmaz.

**Örnek.**

- İyi: `tasks.assign` görevi ve atanacak kullanıcıyı yükler, `access.can_assign_task`'ı sorar, `task.assign(user_id)` ile kuralı uygular (tamamlanmış görev atanmaz), commit eder.
- İyi: `reports.pipeline` yalnız okur; fırsatın aşamasını değiştirmez ve commit etmez.
- Kötü: `deals.create` içinden `tasks.service.create(...)` çağrısı. İki servis iki ayrı yetki ve commit kararı taşır.
- Kötü: `deals.update(data: dict)`. Girdi In'den geçmemiştir; hangi alanın değişebileceği belli değildir.
- Kötü: yetki kontrolünün kayıt yüklendikten ve değiştirildikten sonra yapılması.

### 6. `interface` — dış kapılar

**Nedir.** Dışarıdan gelen her şey buradan girer. Kapı işi alır, kimliği çözer, use case'i çağırır, cevabı döner. İş ve yetki kararı vermez.

**Ne zaman dokunulur.**

- Bir use case'in dışarıya açılması gerekince: yeni uç veya yeni komut
- Dış bir sistem bizi çağırmaya başlayınca
- Hata cevabının biçimi veya kimliğin taşınma yolu değişince

İş kuralı değişince `interface` değişmez; `domain` veya `features` değişir.

**İçinde ne durur.** Dört arayüz türü vardır. Her birinin kendi klasörü, kendi karşı tarafı ve kendi kimlik yöntemi vardır:

| Tür | Klasör | Karşı taraf | Kimlik | Ne zaman açılır |
|---|---|---|---|---|
| JSON API | `interface/http/api/` | Ön yüz, istemci | Oturum çerezi → `Actor` | Baştan |
| Komut | `interface/cli/` | Sunucuya erişimi olan kişi | Kabuk erişimi; `Actor.system()` | Baştan; ilk kullanıcı böyle açılır |
| Webhook | `interface/http/webhooks/` | Dış sistem (ödeme, mail sağlayıcı) | İmza doğrulaması | Bir dış sistem bizi çağırınca |
| WebSocket | `interface/http/ws/` | Açık kalan istemci bağlantısı | Bağlanırken oturum çerezi → `Actor` | Ekranın yenilemeden güncellenmesi gerekince |

**Nasıl eklenir.** Yeni bir API ucu için:

1. Yöntem, yol, In ve Out belirlenir; In ve Out feature'ın `schema.py` dosyasındadır.
2. Route, feature'ın router dosyasına eklenir; `response_model` bildirilir.
3. Route yalnız şunu yapar: `actor` ve `uow` alır, use case'i çağırır, sonucu döner.
4. Uç açık olacaksa `deps.py` içindeki açık uç listesine eklenir. Eklenmezse kapalıdır.
5. API testi yazılır: oturumsuz 401, yetkisiz 403, başarılı cevap.

**Kurallar.** Dört tür için de geçerlidir:

- Kapı içinde sorgu, iş kuralı veya rol karşılaştırması olmaz.
- Giren veri feature'ın In tipine, çıkan veri Out tipine karşılık gelir. Komut argümanı ve WebSocket mesajı da In'den geçer.
- Kapı `infra`'dan yalnız UoW sınıfını tip için import eder; `bootstrap` ve modül içi import etmez. İhtiyacı olan nesne ona parametre olarak gelir.
- Kapılar birbirini import etmez. Ortak olan şey use case'tir.

**`http/api/`**

- Feature başına bir router dosyası vardır.
- Kimlik zorunluluğu uygulama düzeyindedir: `FastAPI(dependencies=[Depends(require_session)])`. Router yazan kişinin bir şey eklemesi gerekmez; yeni uç kendiliğinden kapalıdır. Açık uçlar `deps.py` içindeki `OPEN_ROUTES` listesinde durur: `POST /auth/login`, `/auth/forgot-password`, `/auth/reset-password`.
- `/openapi.json`, `/docs` ve `/redoc` kapalıdır; bu denetimin dışında kalırlardı. Ön yüz tipleri `create_app().openapi()` ile üretilir.
- `require_session`, oturum çerezini `auth.resolve_session`'a verir ve `Actor` alır; route onu `CurrentActor` ile okur. Çerez yoksa veya geçersizse istek servise ulaşmaz.
- HTTP durumu yalnız `http/errors.py` içinde seçilir; `AppError.kind` değerini duruma çevirir.
- Uzun iş istekte bekletilmez; use case iş kaydı bırakır, worker alır.

**`cli/`**

- Komut argümanı ayrıştırır, In kurar, use case'i çağırır, sonucu yazar. Başarısızlıkta sıfırdan farklı çıkış kodu döner.
- Komut `python -m app.main <komut>` ile çalışır. `main.py` komutu bulur ve ihtiyacı olan nesneleri parametre olarak verir.
- Komut use case'i `Actor.system()` ile çağırır. Veritabanına doğrudan yazan komut yazılmaz.
- Başlangıç komutu: `create-user`. Uygulamada kendiliğinden yönetici oluşmaz; ilk kullanıcı bu komutla açılır.

**`http/webhooks/`** (ihtiyaç doğunca)

- Karşı tarafın oturumu yoktur. İsteğin gerçekliği ham gövde üzerinden imza ile doğrulanır; imzasız veya hatalı imzalı istek 401 döner.
- İmza anahtarı ayardan gelir. Doğrulayıcı `infra/security/` içindedir ve bir port ile görülür.
- Olay kimliği tekil olarak kaydedilir. Aynı olay ikinci kez gelirse uygulanmaz ve başarı dönülür.
- Uç hızlı döner: olayı doğrular, aynı transaction'da iş kaydı bırakır, 2xx döner. İşi worker yapar.
- Use case `Actor.system()` ile çağrılır.
- Webhook uçları kapalı uç taramasının dışındadır; kendi testleri vardır: imzasız istek reddedilir, tekrar gelen olay bir kez uygulanır.

**`http/ws/`** (ihtiyaç doğunca)

- Kimlik bağlanırken çözülür: oturum çerezi → `Actor`. Kimliği olmayan bağlantı kabul edilmez.
- Bağlantı isteğinin `Origin` başlığı izinli adres listesiyle karşılaştırılır. Tarayıcı çerezi başka siteden açılan bağlantıya da ekler.
- Gelen her mesaj bir In'den, giden her mesaj bir Out'tan geçer.
- İstemcinin dinlemek istediği her kayıt için `domain/access.py` sorulur. Bağlanmış olmak, her kaydı dinlemeye yetmez.
- Oturum sona erince veya kullanıcı devre dışı kalınca bağlantı kapatılır.
- Bilinen sınır: bağlantı listesi süreç belleğindedir, tek API süreci varsayılır. İkinci süreç açılırsa süreçler arası yayın gerekir.

**Örnek.**

- İyi: route üç satırdır. `CurrentActor` ve `Uow`, `deps.py` içinde tanımlı bağımlılık takma adlarıdır.

  ```python
  @router.post("/deals/{deal_id}/stage", response_model=DealOut)
  async def change_stage(deal_id: str, data: ChangeStageIn, actor: CurrentActor, uow: Uow):
      return await deals.change_stage(deal_id, data, actor, uow)
  ```

- İyi: satışçı başkasının fırsatını isteyince cevap 404'tür. Kararı use case vermiş, durumu `errors.py` seçmiştir.
- Kötü: route içinde `if actor.role != "manager": raise HTTPException(403)`. Yetki kapıya sızmıştır; aynı use case'i çağıran komut ve worker korumasız kalır.
- Kötü: route'un `GET /deals` sonucunu kendisi süzmesi veya sıralaması.

### 7. `workers` — arka plan

**Nedir.** HTTP isteğinin dışında çalışan işleri yürütür. Worker da bir kapıdır: iş kaydını alır, use case'i çağırır.

**Ne zaman dokunulur.**

- İş, isteğin içinde bekletilemeyecek kadar uzunsa: dışa aktarma, toplu mail
- İşin belirli bir zamanda veya aralıkla çalışması gerekiyorsa: hatırlatma, günlük özet
- Dış çağrının başarısız olunca yeniden denenmesi gerekiyorsa

İş kısaysa ve yeniden deneme gerekmiyorsa worker'a taşınmaz; use case içinde biter.

**İçinde ne durur.** İki dosya: `loop.py` iş kaydını sahiplenir ve çalıştırır; `handlers.py` işin türünü bir use case'e bağlar ve zamanlanmış işlerin listesini (`SCHEDULE`) tutar. Her `JobKind` için bir handler olduğunu test denetler.

**Nasıl eklenir.** Yeni bir arka plan işi için:

1. İşi yapan use case feature'a yazılır. Tekrar çalışınca aynı yan etkiyi ikinci kez üretmeyecek biçimde yazılır.
2. İşi başlatan use case, asıl değişiklikle aynı transaction'da `Job(kind, payload)` bırakır.
3. `handlers.py` içine `kind` → use case satırı eklenir.
4. Zamanlanmış işse `handlers.py` içindeki `SCHEDULE` listesine use case ve aralığı eklenir; `Job` bırakılmaz.
5. Handler testi yazılır: iki kez çalıştırılır, yan etki bir kez oluşur.

**Kurallar.**

- Worker iş kuralı yazmaz; yalnız use case çağırır.
- Worker use case'i `Actor.system()` ile çağırır. Sistemin neyi yapabileceği `domain/access.py`'de yazılıdır; yetki atlanmaz.
- Her handler tekrar çalışmaya dayanıklıdır.
- `payload` yalnız kimlik taşır; kaydın kopyasını taşımaz. Handler güncel kaydı kendisi yükler.

Ayrıntı: [Arka plan işleri](#arka-plan-işleri).

**Örnek.**

- İyi: `tasks.send_due_reminders` vadesi gelmiş ve `reminded_at` alanı boş görevleri alır; her birinde maili gönderir, alanı yazar, commit eder.
- İyi: büyük dışa aktarma isteği `Job("export_deals", {"export_id": ...})` bırakır ve 202 döner; dosyayı worker üretir.
- Kötü: handler'ın içinde sorgu ve mail döngüsü yazılması. Aynı iş API'den tetiklenmek istenince kopyalanır.
- Kötü: `payload` içinde görevin başlığı ve atanan kişinin e-postası. İş çalışana kadar kayıt değişmiş olabilir.

### 8. `bootstrap.py` ve `main.py` — kurulum ve giriş

**Nedir.** `bootstrap.py` somut nesnelerin kurulduğu tek yerdir. `main.py` süreçlerin başladığı tek yerdir.

**Ne zaman dokunulur.**

- Yeni bir adaptör eklenince veya biri başkasıyla değiştirilince
- Yeni bir router, komut veya süreç türü eklenince

**İçinde ne durur.** `bootstrap.py` süreç ömürlü nesneleri bir kez kurar ve değişmez bir `Runtime` nesnesinde döner: `Settings`, engine, UoW fabrikası, mailer, parola özetleyici.

`main.py` üç süreci başlatır:

| Süreç | Nasıl başlar | Ne yapar |
|---|---|---|
| HTTP | `uvicorn app.main:create_app --factory` | `Runtime`'ı `app.state` üzerine koyar, router'ları ekler |
| Worker | `python -m app.main worker` | `workers/loop.py`'yi çalıştırır |
| Komut | `python -m app.main create-user ...` | `interface/cli/` içindeki komutu çalıştırır |

**Nasıl eklenir.** Yeni bir adaptör için:

1. Adaptör `bootstrap.py` içinde ayarıyla birlikte kurulur ve `Runtime`'a alan olarak eklenir.
2. `main.py` (veya `http/deps.py`) onu `Runtime`'dan alır ve ihtiyacı olan use case'e parametre olarak verir.
3. `tests/conftest.py` içindeki test `Runtime`'ına sahte karşılığı eklenir.

**Kurallar.**

- `config`'i ve `infra`'nın UoW dışındaki her şeyini yalnız `bootstrap.py`, `bootstrap`'ı yalnız `main.py` import eder.
- `Runtime` servise geçirilmez. Servis yalnız ihtiyacı olan nesneyi alır.
- `create_app(runtime=None)`: `runtime` verilmezse `bootstrap` ile kurulur. Test, sahte mailer taşıyan bir `Runtime` verir.
- İstek verisi süreç ömürlü nesnede tutulmaz. UoW her istek ve her iş için yeniden üretilir.

**Örnek.**

- İyi: SMTP yerine başka bir mail sağlayıcısına geçilir; değişen yerler `infra/email/` ve `bootstrap.py` içindeki tek satırdır.
- Kötü: `deals.change_stage(deal_id, data, actor, runtime)`. Servis her şeye erişir; neye bağlı olduğu imzasından okunamaz.
- Kötü: `service.py` içinde `SmtpMailer(...)` kurulması.

## Yetki

Yetki üç soruya ayrılır ve her birinin tek bir yeri vardır:

| Soru | Yeri | Başarısızsa |
|---|---|---|
| Bu istek kimden geliyor? | `interface/` içindeki kapı; API'de `http/deps.py` → `auth.resolve_session` | 401 |
| Bu rol bu işi yapabilir mi? | `domain/access.py` | 403 |
| Bu kullanıcı bu kaydı görebilir mi? | `domain/access.py` | 404 |

Kurallar:

- Bütün yetki kuralları `domain/access.py` içinde saf fonksiyon olarak durur. Dosya, uygulamanın yetki tablosudur; tek bakışta okunur.

  ```python
  def can_view_deal(actor: Actor, deal: Deal) -> bool:
      return actor.role in _SEES_ALL or deal.owner_id == actor.user_id

  def deal_scope(actor: Actor) -> str | None:
      """Liste sorgusunun sahip süzgeci. None: hepsi."""
      return None if actor.role in _SEES_ALL else actor.user_id
  ```

- `actor.role` yalnız `access.py` içinde okunur. Servis, route ve worker rol karşılaştırmaz; `access` fonksiyonunu çağırır.
- Kullanıcının göremeyeceği kayıt "bulunamadı" olarak döner. Varlığı belli edilmez.
- Liste, sorguda süzülür. Servis kapsamı `access.deal_scope(actor)` ile alır ve repo'ya verir. Kayıtlar belleğe çekilip Python'da süzülmez; sayfalama bozulur ve veri sızar.
- Sahiplik ve rol alanı In'den gelmez; `actor`'dan gelir. Başkası adına işlem ayrı bir use case'tir (`deals.reassign`) ve kendi yetki kuralı vardır.
- Kullanıcı devre dışı bırakılınca oturumları aynı transaction'da silinir.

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
| Girdi | `<Fiil><Kayıt>In` | `CreateDealIn`, `ChangeStageIn`, `LoginIn` |
| Liste süzgeci | `List<Kayıt>In` | `ListDealsIn` |
| Tek kayıt çıktısı | `<Kayıt>Out` | `DealOut` |
| Liste çıktısı | `<Kayıt>ListOut` | `DealListOut` |

### In

- Yalnız istemcinin verebileceği alanları taşır. Kimlik, zaman, sahiplik ve rol In'de olmaz; servis ve `actor` verir.
- Tanımadığı alanı reddeder. Fazladan gelen `owner_id` veya `role` sessizce yutulmaz.
- Her metin alanının üst sınırı vardır. Parola alanının da üst sınırı vardır.
- Biçim ve normalizasyon In'de yapılır. Var olan veriye bağlı kontrol servis ve domain işidir.
- Durum değişikliği genel güncellemeyle yapılmaz. `UpdateDealIn` aşama alanı taşımaz; aşama `ChangeStageIn` ile değişir.
- Kısmi güncelleme In'i yalnız değiştirilebilir alanları taşır. Gönderilmeyen alan değişmez.
- Var olan kaydı değiştiren In, istemcinin gördüğü `version` değerini taşır.
- Liste süzgeci de bir In'dir: `limit`, `offset`, izinli süzme alanları ve izinli sıralama alanları. İstemci serbest alan adı gönderemez.

### Out

- Alanları tek tek yazılır. Domain kaydı doğrudan dönülmez.
- Domain kaydından `DealOut.model_validate(deal)` ile üretilir.
- Farklı kitle farklı alan görüyorsa ayrı Out tipi yazılır. Tek tipte koşullu alan gizlenmez.
- `password_hash`, `token_hash` ve iş kaydının iç alanları hiçbir Out'ta yer almaz.
- Değiştirilebilir kaydın Out'u `version` taşır.
- Kimlik string'dir. Zaman UTC ve ISO 8601 biçimindedir. Para, ondalık string ve para birimi olarak döner: `"amount": "1250.00", "currency": "TRY"`.
- Liste nesnedir: `{"items": [...], "total": 42}`. `limit` varsayılanı 20, üst sınırı 100'dür.
- Gövdesi olmayan başarı 204 döner.

### Hata cevabı

Bütün hatalar aynı biçimde döner: `{"code": "deal_not_found", "message": "..."}`.

| `kind` | HTTP | Örnek `code` |
|---|---|---|
| `invalid` | 422 | `validation_error`, `stage_transition_not_allowed` |
| `unauthorized` | 401 | `session_invalid` |
| `forbidden` | 403 | `forbidden` |
| `not_found` | 404 | `deal_not_found` |
| `conflict` | 409 | `stale_record`, `email_taken`, `last_admin` |
| `throttled` | 429 | `too_many_attempts` |
| beklenmeyen hata | 500 | `internal_error` |

- In doğrulama hatası da bu biçime çevrilir ve hatalı alanları ekler: `"fields": [{"field": "amount", "message": "..."}]`.
- Giriş hatası tek bir `code` döner. E-postanın kayıtlı olup olmadığı cevaptan anlaşılmaz.
- Beklenmeyen hatanın ayrıntısı loglanır; cevaba yazılmaz.
- `code` istemcinin dallandığı sabittir, değiştirilmez.

## Veri kuralları

1. **Tek transaction, tek karar.** Bir use case bir UoW açar. Commit'i servis verir, repo vermez. `commit()` çağrılmadan çıkılırsa değişiklik geri alınır.
2. **Değişmez veritabanında da tutulur.** Tekillik (`users.email`), yabancı anahtar ve boş olamayan alan kısıt olarak yazılır. Uygulama kuralı yarışa açıktır; kısıt son sözü söyler.
3. **Eşzamanlı değişiklik sessizce ezilmez.** Değiştirilebilir kayıt `version` taşır; sütun SQLAlchemy'nin `version_id_col` desteğiyle tutulur. Servis istemcinin gönderdiği sürümü kayıttakiyle karşılaştırır; farklıysa `StaleRecord` fırlatır. Aynı anda yapılan yazmada flush `StaleDataError` verir, `UnitOfWork.commit()` bunu `StaleRecord`'a çevirir. İki kullanıcı aynı fırsatın aşamasını aynı anda değiştirirse ikincisi 409 alır ve geçiş kuralı atlanmaz.
4. **Bağlı kayıt silinmez.** Başka kaydın gösterdiği kayıt arşivlenir (`archived_at`). Yabancı anahtar silmeyi engeller. Arşivlenmiş kişiye yeni fırsat bağlanmaz.
5. **Özet veritabanında toplanır.** Rapor için kayıtlar belleğe çekilip Python'da toplanmaz. Repo toplamı sorguyla alır ve küçük bir değer nesnesi döner (`StageTotal`); o, `domain/` altında tablo olmayan düz sınıftır.
6. **Yan etkinin kaydı, asıl değişiklikle aynı transaction'da yazılır.** Mail veya uzun iş gerektiren use case, aynı UoW içinde bir `Job` satırı bırakır.
7. **Dış çağrı açık transaction içinde bekletilmez.**
8. **Şema yalnız migration ile değişir** ve migration geçmişi tek uçludur. İki değişiklik aynı anda migration eklerse birleştirmeden önce sıraya konur.

## Arka plan işleri

İlk kuyruk bir Postgres tablosudur (`jobs`). Ayrı kuyruk teknolojisi, ölçülen yük bunu isteyene kadar seçilmez.

Akış:

1. Use case, asıl değişiklikle aynı transaction'da `Job(kind, payload, run_at)` bırakır.
2. Worker zamanı gelen işi sahiplenir: `FOR UPDATE SKIP LOCKED` ile satırı seçer, `locked_until` alanını ileri bir zamana yazar ve hemen commit eder. Satır kilidi iş süresince tutulmaz.
3. `handlers.py`, `kind` değerine karşılık gelen use case'i `Actor.system()` ile çağırır.
4. `attempts`, iş başlamadan artar; süreci düşüren iş sonsuza kadar yeniden alınmaz. İş bitince satır `done` yapılır; hata olursa `run_at` ileri alınır. Beş denemeden sonra satır `failed` olur ve loglanır; `retry-failed-jobs` komutu yeniden sıraya koyar. Hatanın yalnız türü yazılır, metni yazılmaz.
5. Worker ölürse `locked_until` süresi dolan iş yeniden sahiplenilir. Takılan iş bu sürenin yarısında kesilir. Geç kalan worker, işi başkası aldıysa sonucunu yazmaz (`attempts` karşılaştırılır).
6. Durdurma sinyali gelen worker elindeki işi bitirip kapanır.

Bundan çıkan zorunluluk: teslim en az bir kezdir. Her handler aynı işin ikinci kez gelmesine dayanmalıdır. Örnek: `tasks.send_due_reminders` gönderdiği görevin `reminded_at` alanını yazar ve dolu olanı atlar.

Zamanlanmış iş ayrı bir araç gerektirmez. `handlers.py` içinde kısa bir liste (`SCHEDULE`) durur: hangi use case hangi aralıkla çağrılır. Worker her açılışta listeyi bir kez çalıştırır.

Zamanlanmış iş kısa sürer: tek worker o sırada başka iş almaz ve tur, iş süresinin sınırında kesilir. Çok kaydı gezen iş kendi turuna süre koyar ve hata vereni sona atar.

Bilinen sınır: tek worker süreci varsayılır. İkinci süreç açılırsa iş kayıtları güvenle paylaşılır, ama zamanlanmış işler iki kez tetiklenir. O gün zamanlayıcı bir veritabanı kilidiyle tek sürece indirilir.

## Feature'lar arası iş

Feature başka feature'ı import etmez. Birden fazla kaydı ilgilendiren iş şu sırayla çözülür; ilk uyan geçerlidir:

1. **Okuma gerekiyorsa** diğer kaydın repo'su UoW üzerinden kullanılır. `reports`, `uow.deals` ile okur.
2. **Diğer kayda yazmak gerekiyorsa** domain kaydı ve repo kullanılır. Fırsat kapanınca takip görevi açılacaksa `deals` servisi `Task` kaydını kurar ve `uow.tasks.add` ile yazar. `tasks` servisi çağrılmaz.
3. **Aynı kural iki feature'da gerekiyorsa** kural domain'e iner.
4. **Kendi adımları olan bir yetenek gerekiyorsa** `modules/` açılır.

`features/common` veya `features/shared` açılmaz.

## Feature içinde bölünme

Bir feature tek `service.py` ile başlar. Şu iki durumdan biri olunca alt alanlara bölünür:

- `service.py` 300 satırı geçer
- Feature içinde, kendi kayıtları ve kendi use case'leri olan ikinci bir kavram oluşur

Örnek ödemedir. `billing` tek bir feature'dır, ama abonelik, tahsilat, kredi ve fatura ayrı kavramlardır:

```
features/billing/
├── __init__.py
├── schema.py                # alt alanların ortak tipleri: MoneyOut
├── charging.py              # ortak adım: sağlayıcıdan tahsilat
│
├── subscriptions/
│   ├── __init__.py
│   ├── service.py           # start, change_plan, cancel, renew
│   └── schema.py
├── payments/
│   ├── __init__.py
│   ├── service.py           # pay, refund, handle_provider_event
│   └── schema.py
├── credits/
│   ├── __init__.py
│   ├── service.py           # top_up, balance, history
│   └── schema.py
└── invoices/
    ├── __init__.py
    ├── service.py           # issue, get, list
    └── schema.py
```

Bölünen yalnız kullanım senaryolarıdır. Kayıtlar ve sorgular zaten kayıt başına ayrıdır ve yerleri değişmez:

| Parça | Yeri |
|---|---|
| `Subscription`, `Payment`, `CreditAccount`, `Invoice`, `Plan` | `domain/` içinde kayıt başına dosya |
| "Bu plan bu özelliğe izin verir mi", "bakiye yeter mi" | İlgili domain kaydının kuralı: `plan.allows()`, `account.spend()` |
| Repo'lar | Kayıtla aynı dosyada, `domain/` içinde |
| Ödeme sağlayıcısı istemcisi | `infra/payments/`; portu `ports.py` içinde |
| Router'lar | `interface/http/api/billing/` altında alt alan başına dosya |
| Testler | `tests/api/billing/` altında alt alan başına dosya |

Kurallar:

1. **Alt alan feature değildir.** Aynı iş alanının parçasıdır. `billing` dışarıdan tek feature olarak görünür ve diğer feature'larla ilişkisi değişmez: hiçbir feature onu import etmez.
2. **Alt alan bir feature gibi yazılır.** `service.py` ve `schema.py` ile başlar; `errors.py` ve `rules.py` aynı tetikleyicilerle eklenir. Her alt alanın bütün dosyalara sahip olması gerekmez.
3. **Alt alan yalnız yukarı bakar.** Feature kökündeki ortak dosyaları import eder; kardeş alt alanı import etmez. Kök, alt alanı import etmez.
4. **Kökte `service.py` kalmaz.** Bölünen feature'ın kökü yalnız ortak dosya tutar. Ortak dosya, taşıdığı kavramın adını alır (`charging.py`); `common.py`, `utils.py`, `public.py` açılmaz.
5. **Tek seviye.** Alt alanın altında alt alan açılmaz. O noktaya gelen alan ayrı feature olmaya adaydır.
6. **İki alt alanı ilgilendiren iş, işi başlatan alt alanda durur.** Abonelik yenilenirken tahsilat ve fatura gerekir: `subscriptions.renew` kökteki `charging`'i çağırır, `Invoice` kaydını domain ile kurar ve `uow.invoices.add` ile yazar. `invoices` servisini çağırmaz.

### Alt alan mı, ayrı feature mı?

| Soru | Alt alan | Ayrı feature |
|---|---|---|
| Aynı kayıtlar üzerinde mi çalışıyor? | Evet, kayıtlar birbirine bağlı | Kendi kayıtları var, diğerine yalnız kimlikle bağlı |
| Kökteki ortak dosyaları kullanıyor mu? | Evet | Hayır |
| Değişiklikler birlikte mi geliyor? | Çoğu zaman | Nadiren |
| Yetki kuralları ortak mı? | Evet | Kendi rolleri ve kuralları var |

Cevapların çoğu sağ sütundaysa alt alan değil, yeni feature açılır.

### Başka feature bu alanı kullanacaksa

Feature'lar birbirini import etmez; bunun için `public.py` da açılmaz. Başka bir feature'ın ödeme kavramlarına ihtiyacı olursa [Feature'lar arası iş](#featurelar-arası-iş) sırası uygulanır: kural domain'dedir, kayıt UoW ile okunur ve yazılır.

Örnek: kullanıcı ücretli bir değerlendirme başlatır. Hak kontrolü, kredinin düşülmesi ve değerlendirme kaydı tek transaction'dadır; ya hepsi olur ya hiçbiri.

```python
# features/evaluations/service.py
async def start(data: StartEvaluationIn, actor: Actor, uow: UnitOfWork) -> EvaluationOut:
    async with uow:
        plan = await uow.plans.for_user(actor.user_id)
        if not plan.allows("evaluation"):
            raise Forbidden()
        account = await uow.credits.get(actor.user_id)
        account.spend(EVALUATION_COST, utcnow())   # yetmezse InsufficientCredit; kaydı yerinde değiştirir
        evaluation = Evaluation.start(new_id(), actor.user_id, data.subject, utcnow())
        uow.evaluations.add(evaluation)
        await uow.commit()
    return EvaluationOut.model_validate(evaluation)
```

`billing` servisi çağrılsaydı, kredinin hangi transaction'da düştüğü ve hatada kimin geri aldığı belirsiz kalırdı.

Aynı sıra (hak kontrolü, kredi düşme, kayıt) ikinci bir feature'da da gerekirse kopyalanmaz; kendi adımları olan bir yetenek olarak `modules/` altına çıkar.

### Dış ödeme çağrısı

Ödeme, "dış çağrı açık transaction içinde bekletilmez" kuralının en sık çiğnendiği yerdir. Sıra şöyledir:

1. `payments.pay`, `Payment` kaydını `pending` olarak yazar ve commit eder.
2. Sağlayıcıyı çağırır. Ödeme kaydının kimliğini tekrar anahtarı olarak gönderir; aynı çağrı iki kez giderse sağlayıcı iki kez tahsil etmez.
3. Dönen sonucu kısa bir transaction ile kayda işler.
4. Kesin sonuç sağlayıcının webhook'undan gelir. `payments.handle_provider_event`, olay kimliğine göre olayı bir kez uygular.

Süreç 2. ve 3. adım arasında durursa kayıt `pending` kalır; webhook veya zamanlanmış bir mutabakat işi tamamlar. Para tutarı hiçbir zaman istemcinin gönderdiği gövdeden alınmaz; plandan veya kayıttan okunur.

## `modules` — yetenek paketi

Mode 2'de baştan açılmaz. Şunların hepsi varsa açılır:

- İş, tek bir adaptör çağrısından uzun bir yetenektir
- Kendi adımları vardır
- Kendi portları veya kendi tipleri vardır
- Feature'dan ayrı test edilebilir

Açılmayan durumlar: tek mail gönderimi, tek dosya yazma, tek feature'ın küçük kuralı, kayıt ekleme ve listeleme. Örnek modüller: sesi yazıya çevirme, belge ayrıştırma, birden fazla feature'ın kullandığı fiyat hesabı.

Biçimi:

```
modules/transcription/
├── __init__.py     # dışarıya açılan tek yüzey; __all__ ile belirtilir
├── pipeline.py     # yeteneğin adımları
├── ports.py        # yalnız bu modülün dış arayüzleri
└── types.py        # yalnız bu modülün tipleri
```

Kurallar:

- Feature yalnız paket kökünü import eder; iç dosyayı import etmez.
- Modül `domain` ve `core` kullanır. `infra`, `config`, `features`, `interface`, `workers` ve başka modül kullanmaz.
- Modül dışarıyı kendi `ports.py` dosyasıyla görür. `infra` bu portu açıkça uygular ve modülden yalnız `ports.py` dosyasını import eder.
- Adaptörü `bootstrap` kurar, servis parametre olarak alır ve modüle verir. Modül ayar okumaz.
- Paylaşılan kayıt domain'de kalır; modül kopyasını üretmez.
- Yetki ve "bu kullanıcı bunu yapabilir mi" modüle girmez; feature'da kalır.
- Modül başka modülü çağırmaz. İki yetenek birlikte gerekiyorsa sırayı feature yazar.
- `modules/common` açılmaz. `interface` ve `workers` modülü doğrudan çağırmaz.

## Güven sınırı

- Oturum belirteci rastgele üretilir; veritabanında yalnız özeti saklanır. Özet, `domain/user.py` içindeki saf `token_hash()` fonksiyonuyla alınır. İstemciye `HttpOnly`, `Secure`, `SameSite=Strict` çerezle verilir. HTTPS'siz iç ağ kurulumunda `cookie_secure` kapatılır; o kurulumda çerez ağda okunabilir.
- Yeni parola en az 15 karakterdir ve yaygın parola listesinde olmaz; karakter türü kuralı yoktur. Çerezin adı HTTPS'te `__Host-session`'dır. Neyin karşılandığı ve neyin iskelette olmadığı: [standartlar.md](standartlar.md).
- Oturumun süresi vardır (`session_hours`). Çıkış ve devre dışı bırakma oturumu siler.
- Parola Argon2id ile, olay döngüsünün dışında özetlenir. Düz parola saklanmaz, loglanmaz, hiçbir Out'ta yer almaz. In'de boşlukları kırpılmaz (`core/schema.py` içindeki `Password` ve `NewPassword` tipleri).
- Girişte adres yok, parola yanlış ve hesap kapalı aynı cevabı verir; adres yokken de özet hesaplanır, süre adresi ele vermez.
- Son etkin yönetici kaldırılamaz. Yönetici sayısını değiştiren işler yönetici satırlarını kilitler; iki yönetici aynı anda birbirini kaldıramaz.
- Giriş denemeleri adres başına sınırlanır: 15 dakikada 10. Deneme, parolaya bakılmadan önce tek sorguda sayılır; aynı anda gelen istekler sınırı aşamaz. Açık oturumla şu anki parolayı denemek de aynı sınıra bağlıdır. Sınırlar `domain/attempt.py` içinde adıyla durur; dışarıya e-posta gönderen veya parola deneyen her yeni iş oraya bir satır ekler. Bilinen sınır: başkasının adresini bilen kişi o adresin girişini 15 dakika durdurabilir.
- Yetki, kilit alındıktan sonra yeniden okunur (`_lock_admins`): yetkisi alınırken sırada bekleyen istek geçmez.
- Ön yüz her istekte ekranda kimi gösterdiğini söyler (`X-Acting-As`). Çerezdeki oturum başka pencerede değiştiyse arka uç işi yapmaz ve `session_changed` döner; ekran yenilenir. Yetki bu başlıktan okunmaz.
- Yeniden giriş, tarayıcıdaki önceki oturumu bitirir.
- Veritabanının saklayamadığı değer (NUL karakteri, aşırı büyük sayı) 500 değil 422'dir; bunu `UnitOfWork` çevirir.
- **Parolamı unuttum:** adres kayıtlı olsun olmasın aynı kayıt yazılır ve aynı cevap döner; kim olduğuna worker bakar. Bağlantı bir saat geçerlidir, bir kez kullanılır, aynı adrese beş dakikada bir gönderilir. Yeni istek eldeki bağlantıyı düşürmez; biri kullanılınca hepsi silinir. Belirteç adresin `#` sonrasındadır; sunucuya ve erişim kayıtlarına gitmez. Veritabanında yalnız özeti durur.
- Aynı transaction'da önce okuyup sonra kilitlemek yerine kilit ilk okumada alınır (`lock_by_email`). Araya giren değişiklik yine de çakışma çıkarırsa `UnitOfWork` onu `StaleRecord` yapar.
- Yöneticinin verdiği yeni parola eski oturumları kapatır ve giriş kilidini kaldırır; kapalı hesabı açmaz. Yöneticinin kendisi giremiyorsa sunucuda `reset-password` komutu çalıştırılır.
- Dışarıdan gelen her veri In şemasında doğrulanır.
- Kimliği olmayan istek servise ulaşmaz. Kimliği olan istek, yetki kontrolünden geçmeden kayda ulaşmaz.

## Bir isteğin yolu

Satışçı fırsat aşaması değiştirir:

```
POST /deals/abc/stage  {stage, version}
  → require_session                         çerez → auth.resolve_session → Actor
  → deals.change_stage
    → uow.deals.get
    → access.can_view_deal    değilse DealNotFound → 404
    → access.can_change_deal  değilse Forbidden    → 403
    → deal.version == version değilse StaleRecord  → 409
    → deal.move_to            izinsiz geçişse      → 422
    → commit                  aynı anda yazılmışsa → 409
  → DealOut
```

Müdür özet ister:

```
GET /reports/pipeline
  → require_session
  → reports.pipeline
    → access.can_view_reports  değilse Forbidden → 403
    → uow.deals.totals_by_stage                    toplam sorguda alınır
  → PipelineOut
```

Görev hatırlatması:

```
workers/loop.py  (her 5 dakikada)
  → tasks.send_due_reminders(Actor.system())
    → vadesi gelmiş, hatırlatılmamış görevler
    → her biri için: mail gönder, reminded_at yaz, commit
```

## Senaryolar: hangi iş hangi dosyalara dokunur

Sık gelen işlerin dokunduğu yerler, yazılma sırasıyla. Listede olmayan bir katmana dokunmak gerekiyorsa önce durup neden gerektiği sorulur. Her iş `scripts/check.sh` ile biter.

| Senaryo | Dokunulan yerler, sırayla | Dikkat |
|---|---|---|
| **Kayda alan eklemek** (fırsata beklenen kapanış tarihi) | `domain/deal.py` → migration → `features/deals/schema.py` | Alan bir kez, kayıt sınıfına yazılır. In'e ve Out'a ekleme ayrı karardır; alan kendiliğinden dışarı açılmaz. `interface` değişmez. |
| **Var olan feature'a yeni iş** (fırsatı kaybedildi olarak işaretle, nedeniyle) | `domain/deal.py` (kural) → `domain/access.py` (yetki) → `schema.py` (In) → `service.py` → `interface/http/api/deals.py` → testler | Durum değişikliği genel güncellemeye eklenmez; kendi use case'i ve In'i olur. |
| **Yeni feature** (kayıtlara not düşme) | `domain/note.py` (model ve depo), `domain/access.py` → `uow.py`, migration → `features/notes/` → `interface/http/api/notes.py`, `main.py` (router) → testler | Önce sorulur: bu, var olan bir feature'ın kaydı üzerinde bir iş mi? Öyleyse yeni feature açılmaz. |
| **Yetkiyi değiştirmek veya rol eklemek** (salt okuyan destek rolü) | `domain/user.py` (`Role`) → `domain/access.py` → `tests/rules/test_access.py` | Başka dosya değişmemelidir. Servise veya route'a dokunmak gerekiyorsa rol bir yere sızmıştır. |
| **Yeni dış servis** (SMS ile hatırlatma) | `ports.py` (`SmsSender`) → `infra/sms/` → `config/settings.py`, `.env.example` → `bootstrap.py` → use case'e parametre → `tests/conftest.py` (sahte) | Sağlayıcının kütüphanesi yalnız `infra/sms/` içinde import edilir. |
| **Uzun iş** (fırsatları dosyaya aktarma) | `features/exports/service.py` (`request`, `build`) → `Job` bırakma → `workers/handlers.py` → gerekiyorsa `infra/storage/` → handler testi | İstek 202 ve bir kimlik döner; sonuç ayrı bir uçtan alınır. |
| **Zamanlanmış iş** (haftalık özet maili) | Use case (`reports.send_weekly`) → `workers/handlers.py` listesi (`SCHEDULE`) → handler testi | Use case hangi haftanın gönderildiğini kaydeder; iki kez tetiklenirse iki kez göndermez. |
| **Yeni özet veya rapor** (satışçı başına kazanılan tutar) | `domain/deal.py` (küçük değer nesnesi, depoda toplayan sorgu) → `domain/access.py` → `features/reports/` → router | Toplam sorguda alınır. Kayıtlar belleğe çekilip döngüyle toplanmaz. |
| **Başka feature'ın kaydına yazmak** (fırsat kazanılınca takip görevi açılsın) | `features/deals/service.py` içinde `Task` kaydını domain ile kur, `uow.tasks.add` ile yaz | `tasks` servisi çağrılmaz. Görev oluşturma kuralı `domain/task.py`'de olduğu için kopyalanmaz. |
| **Listeye süzgeç veya sıralama eklemek** (aşamaya göre süz) | `schema.py` (`ListDealsIn` izinli alan) → `domain/deal.py` (depo metoduna parametre) → gerekiyorsa indeks için migration | İstemci serbest alan adı gönderemez; izinli alanlar In'de sayılır. Kapsam süzgeci (`access.deal_scope`) her zaman ayrıca uygulanır. |
| **Elle çalışan iş** (kullanıcının parolasını sıfırla) | Use case (`users.reset_password`) → `interface/cli/users.py` → `interface/cli/app.py` (komut listesi) → `tests/cli/` | Komut veritabanına doğrudan yazmaz; use case'i çağırır. |
| **Kaydı silme isteği** (kişiyi sil) | `domain/contact.py` (`archive()`) → `contacts.archive` use case | Bağlı kaydı olan kayıt silinmez, arşivlenir. Listeler arşivlenmişi varsayılan olarak göstermez. |
| **Dış sistem bizi çağırıyor** (ödeme sonucu) | `interface/http/webhooks/` → olayı işleyen use case → `Job` → handler | İmza ve olay kimliği kontrolü kapıdadır; işin kendisi use case'tedir. |
| **Canlı güncelleme** (pano yenilemeden güncellensin) | `interface/http/ws/` → dinleme isteği için `domain/access.py` | Değişikliği yapan yine API use case'idir; WebSocket yalnız haber verir. |

## Ne zaman ne eklenir

Parça, tetikleyicisi gerçekleşince eklenir. Eşikler varsayılandır; proje kendi sayısını yazabilir.

| Parça | Tetikleyici |
|---|---|
| Feature'da `errors.py` | `service.py` içindeki hata sınıfı beşi geçince |
| Feature'da `rules.py` | Yalnız o feature'a ait saf karar ikinci kez kullanılınca |
| Feature'da alt alan | `service.py` 300 satırı geçince veya feature içinde kendi kayıtları olan ikinci bir kavram oluşunca |
| `domain/access/` ve `ports/` paketi | İlgili dosya 300 satırı geçince |
| Repo için sözleşme ve sahte repo | API testleri yerelde üç dakikayı geçince; o güne kadar yazılmaz |
| `infra/storage/` | Dosya saklanınca |
| `interface/http/webhooks/` | Bir dış sistem bizi çağırınca |
| `interface/http/ws/` | Ekranın yenilemeden güncellenmesi gerekince |
| `workers/` | Ürün zamanlanmış iş veya istek dışı mail isteyince. Örnek üründe baştan vardır. |
| `modules/` | Yukarıdaki dört koşulun hepsi sağlanınca |
| Değişiklik geçmişi tablosu | "Kim neyi ne zaman değiştirdi" bir ürün ihtiyacı olunca |
| İkinci worker süreci | Bekleyen iş, tek süreçle eritilemeyince |
| Ayrı kuyruk veya cache teknolojisi | `jobs` tablosu ölçülen yükü taşımayınca |
| Mode 3 | İkinci bir kurum aynı kuruluma girecekse |

Mode 2'de hiç yer almayanlar: `tenant_id`, üyelik, RLS.

## Mode 1'den gelirken

Klasör adları ve import yönü değişmez. Yapılacaklar:

| Mode 1 | Mode 2 |
|---|---|
| `main.py` hem kurar hem uygulamayı açar | Kurulum `bootstrap.py`'ye taşınır; `main.py` worker ve komutları da başlatır |
| Yalnız `interface/http/api/` | `interface/cli/` eklenir |
| `editor_token` ayarı | `User`, `Session`, `Actor`, `infra/security/`, `features/auth` ve `features/users` |
| Yetki yok | `domain/access.py`; her use case `actor` alır |
| Cevaptan sonra aynı süreçte gönderim | `jobs` tablosu ve `workers/` |
| Kayıtlarda `version` yok | Değiştirilebilir kayıtlara `version` eklenir |
| `AppError.kind` dört tür | `forbidden` eklenir |
| `create_app(settings=None, mailer=None)` | `create_app(runtime=None)` |
| Liste `{"items": [...]}` | `total` eklenir |
| Kısa katman kalıbı | Aynı altı soru; `workers` ve `bootstrap.py` katmanları eklenir |

Feature kalıbı (`service.py`, `schema.py`), In/Out standardı, UoW ve veri kuralları aynen kalır.

## Test

Dört katman:

- **`tests/rules/`** — domain kuralları ve yetki tablosu. Kayıt bellekte kurulur, kuralı çağrılır; veritabanı ve ağ yok. Metodu olan her `domain/<kayıt>.py` için `tests/rules/test_<kayıt>.py` zorunludur.
- **`tests/api/`** — `create_app(runtime)` ile kurulan uygulamaya HTTP üzerinden, gerçek PostgreSQL ve sahte mailer ile. SQLite kullanılmaz.
- **`tests/workers/`** — handler'lar gerçek PostgreSQL ve sahte mailer ile.
- **`tests/cli/`** — komutlar gerçek PostgreSQL ile; çıkış kodu ve yazılan kayıt kontrol edilir.

Her zaman yazılan testler:

- **Yetki tablosu:** `access.py` içindeki her fonksiyon, her rol için bir satır
- **Kapalı uç taraması:** OpenAPI şemasındaki bütün uçlar gezilir (`app.routes` eklenen router'ları açmaz); açık uç listesinde olmayan her biri oturumsuz 401 döner. Yeni eklenen korumasız route bu testi kırar.
- Satışçı başka satışçının kaydını tekil okumada 404 alır ve listede görmez
- Yetkisiz rol 403 alır
- İzinsiz aşama geçişi reddedilir
- Eski `version` ile güncelleme 409 döner; aynı anda yapılan iki yazmadan ikincisi 409 alır
- In, tanımadığı alanı reddeder; `owner_id` ve `role` gövdeden kabul edilmez
- Hiçbir cevapta `password_hash` ve `token_hash` yer almaz
- Devre dışı bırakılan kullanıcının oturumu geçersizdir
- Her handler iki kez çalıştırılır; yan etki bir kez oluşur
- Sahiplenilmiş ama süresi dolmuş iş yeniden alınır

## Denetim

Kurallar okunarak değil, çalıştırılarak denetlenir. Hepsi CI'da koşar; biri kırılırsa değişiklik birleştirilmez.

Her kuralın denetlendiği bir yer vardır:

| Kural türü | Nasıl denetlenir | Nerede durur |
|---|---|---|
| Import yönü, feature izolasyonu, framework yasağı | `import-linter` sözleşmesi | `backend/pyproject.toml` |
| Açılmayan adlar, ortam değişkeni, HTTP durumu, şema tabanı, rolün okunduğu yer, commit yeri, servisin servisi import etmesi | Metin araması | `backend/scripts/check.sh` |
| Kayıt tek model sınıfı: `from_domain`, `to_domain` adları yasak; `__tablename__` yalnız `domain/` içinde | Metin araması | `backend/scripts/check.sh` |
| Veritabanı için sözleşme yok: soyut sınıf (`ABC`, `abstractmethod`, `Protocol`) yalnız `ports.py` ve `modules/<ad>/ports.py` içinde; `ports.py` içinde `Repository` ve `UnitOfWork` adı yasak | Metin araması | `backend/scripts/check.sh` |
| Her modelin aynı dosyada depo sınıfı var; depo `Repository[...]`'tan türer | Ayrıştırma | `backend/scripts/check_domain.py` |
| Model sorgu yazmaz ve async metodu yok; depo `raise` etmez; `features` ve `interface` `*Repository` kullanmaz | Ayrıştırma | `backend/scripts/check_domain.py` |
| `domain/`, `infra`'dan yalnız `infra/database/base.py` alır; `sqlalchemy.ext` ve `relationship(` yasak | Metin araması | `backend/scripts/check.sh` |
| `features`, `interface` ve `workers` `infra`'dan yalnız UoW sınıfını import eder; repo dışında koşul yazılmaz | Metin araması | `backend/scripts/check.sh` |
| `features`, `interface` ve `workers` SQLAlchemy import etmez | `import-linter` sözleşmesi | `backend/pyproject.toml` |
| Metodu olan her model için `tests/rules/test_<kayıt>.py` var | Ayrıştırma | `backend/scripts/check_domain.py` |
| Migration geçmişi tek uçlu | `alembic heads` | `backend/scripts/check.sh` |
| Korumasız uç kalmaması | Test: bütün route'lar gezilir | `tests/api/test_routes_closed.py` |
| Yetki tablosu: her fonksiyon, her rol | Test | `tests/rules/test_access.py` |
| In/Out sözleşmesi, gizli alan, hata biçimi | Test | `tests/api/test_contract.py` |
| Kapsam (404), rol (403), sürüm çakışması (409) | Test | `tests/api/` |
| Handler'ın tekrara dayanıklılığı, işin yeniden sahiplenilmesi | Test | `tests/workers/` |
| Tekillik, yabancı anahtar, boş olamayan alan | Kısıt | `migrations/` |

Ortak taban korunur: gece ajanı `infra/database/base.py` dosyasını değiştiremez.

Makineyle denetlenemeyenler incelemede bakılır:

- Kayda dokunan her use case `actor` alıyor ve ilk iş yetkiyi kontrol ediyor mu?
- Liste sorguda mı süzülüyor, yoksa bellekte mi?
- Repo veya adaptör iş ya da yetki kararı veriyor mu; yetki kararı sorguya gömülmüş mü?
- Hata fırlatmayan metot domain'e yazılmış mı?
- Taban repo (`Repository`) tek tablonun ihtiyacıyla büyümüş mü?
- Bir feature, başka feature'ın kuralını kopyalamış mı?
- Bölünmüş feature'da kökte `service.py` kalmış mı; alt alanın altında alt alan açılmış mı?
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
    "bootstrap",
    "interface | workers",
    "features",
    "infra",
    "(modules)",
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
name = "config yalnız bootstrap'tan okunur"
type = "forbidden"
source_modules = ["app.interface", "app.workers", "app.features", "app.infra", "app.domain", "app.ports", "app.core"]
forbidden_modules = ["app.config"]
allow_indirect_imports = true

[[tool.importlinter.contracts]]
name = "features yalnız veritabanını görür; dış servis ports üzerinden gelir"
type = "forbidden"
source_modules = ["app.features"]
forbidden_modules = ["app.infra.email", "app.infra.security", "app.infra.database.engine"]
allow_indirect_imports = true

[[tool.importlinter.contracts]]
name = "interface ve workers infra'dan yalnız UnitOfWork tipini alır"
type = "forbidden"
source_modules = ["app.interface", "app.workers"]
forbidden_modules = ["app.infra.email", "app.infra.security", "app.infra.database.engine", "app.infra.database.base"]
allow_indirect_imports = true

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
name = "sorgu yalnız repo'da yazılır"
type = "forbidden"
source_modules = ["app.features", "app.interface", "app.workers"]
forbidden_modules = ["sqlalchemy"]
allow_indirect_imports = true
```

`domain` SQLAlchemy'yi import eder: model sınıfı sütun tanımı, depo sınıfı sorgu yazar. Bu sınıf sınırını `check_domain.py`, `relationship` ve `sqlalchemy.ext` yasağını `check.sh` tutar. `features`, `interface` ve `workers` için `infra` yasağı bütün pakete yazılmaz, çünkü UoW sınıfı tip için import edilir; "yalnız UoW" kuralını da `check.sh` tutar.

Bir feature alt alanlara bölününce o feature için bir sözleşme eklenir; alt alanlar adlarıyla yazılır, çünkü kökteki ortak dosyalar bağımsızlık dışında kalmalıdır:

```toml
[[tool.importlinter.contracts]]
name = "billing alt alanları birbirini görmez"
type = "independence"
modules = [
    "app.features.billing.subscriptions",
    "app.features.billing.payments",
    "app.features.billing.credits",
    "app.features.billing.invoices",
]
```

`modules/` açılınca iki sözleşme eklenir: modüller arası `independence` ve `app.modules` kaynağından `app.config` yasağı. Modülün `infra`'yı görmemesini katman sözleşmesi zaten sağlar.

Çalıştırma: `lint-imports`.

Bütün denetimler tek dosyadadır: `backend/scripts/check.sh`. Yazan kişi veya ajan işi bitirmeden önce bunu çalıştırır; CI aynı dosyayı çağırır. Ayrı bir CI kuralı yazılmaz.

```bash
#!/usr/bin/env bash
# Mimari denetim: tek komut. Yerelde ve CI'da aynı dosya çalışır.
set -euo pipefail
cd "$(dirname "$0")/.."

fail=0
none() {  # arama sonuç dönerse kural ihlalidir
  local ad="$1"; shift
  local rc=0
  "$@" || rc=$?
  case "$rc" in
    0) echo "İHLAL: $ad"; fail=1 ;;
    1) ;;
    *) echo "HATA: '$ad' denetimi çalışmadı"; fail=1 ;;
  esac
}
py() { grep -rnE --include='*.py' "$@"; }

lint-imports

# domain/ sınıf sınırları: model ve depo ayrımı, depoya UoW ile erişim, kuralın testi
python scripts/check_domain.py || fail=1

none "ortam değişkeni config dışında okunuyor" \
  py "os\.environ|getenv" src/app --exclude-dir=config
none "açılmayan ad kullanılmış" \
  bash -c 'find src/app \( -name utils.py -o -name helpers.py -o -name "*_service.py" \
    -o -type d \( -name helpers -o -name common -o -name shared -o -name lib \) \) | grep .'
none "HTTP durumu interface dışında seçiliyor" \
  py "HTTPException|status_code" src/app/features src/app/domain src/app/workers
none "şema ortak tabandan türemiyor" \
  py "BaseModel" src/app/features src/app/interface
none "rol access.py dışında okunuyor" \
  py "actor\.role" src/app --exclude=access.py
none "commit UoW ve servis dışında çağrılıyor" \
  py "\.commit\(" src/app/infra/database/base.py src/app/interface src/app/domain
none "servis başka servisi import ediyor" \
  py '^[[:space:]]*(from|import)[[:space:]].*[^a-zA-Z_]service([^a-zA-Z_]|$)' src/app/features
none "infra modülün port dışı dosyasını görüyor" \
  bash -c 'grep -rnE --include="*.py" "from app\.modules" src/app/infra | grep -vE "\.ports import"'
none "kayıt ikinci bir sınıfa kopyalanıyor (kayıt tek sınıftır: domain/<kayıt>.py)" \
  py "from_domain|to_domain" src/app
none "tablo domain dışında tanımlanmış" \
  py "__tablename__" src/app --exclude-dir=domain
none "veritabanı için sözleşme yazılmış (soyut sınıf yalnız ports.py içinde, yalnız dış servis için)" \
  bash -c 'grep -rnE --include="*.py" "\bABC\b|abstractmethod|\bProtocol\b" src/app \
    | grep -vE "^src/app/(ports|modules/[a-z_]+/ports)\.py:" | grep .'
none "ports.py içinde repo ya da UnitOfWork sözleşmesi var" \
  py "Repository|UnitOfWork" src/app/ports.py
none "domain infra'dan taban dışında bir şey alıyor" \
  bash -c 'grep -rnE --include="*.py" "app\.infra" src/app/domain | grep -v "from app\.infra\.database\.base import " | grep .'
none "domain ilişki ya da oturum eklentisi kullanıyor" \
  py "sqlalchemy\.ext|relationship\(" src/app/domain
none "koşul repo dışında yazılmış (servis adı olan repo metodunu çağırır)" \
  py "\.(list|first|count|exists)\([^)]*(==|!=|\.in_\(|\.is_\()" src/app/features src/app/interface src/app/workers
none "features, interface ya da workers, infra'dan UnitOfWork dışında bir şey alıyor" \
  bash -c 'grep -rnE --include="*.py" "app\.infra" src/app/features src/app/interface src/app/workers \
    | grep -v "from app\.infra\.database\.uow import UnitOfWork$" | grep .'

if [ "$(alembic heads | wc -l)" -ne 1 ]; then
  echo "İHLAL: migration geçmişi tek uçlu değil"; fail=1
fi

[ "$fail" -eq 0 ] || exit 1
pytest
```

Aramalar `grep` ve `find` kullanır. Bir arama çalışamazsa (örneğin dizin yoksa) sessizce geçmez, hata sayılır.

`scripts/check_domain.py` `domain/` dosyalarını ayrıştırır ve şunları denetler: her model sınıfının aynı dosyada `Repository[Kayıt]` sınıfı var; adı `Repository` ile biten sınıf tabandan türer; sorgu yalnız depo sınıfında; modelde async metot yok; depoda `raise` yok; metodu olan modelin `tests/rules/test_<kayıt>.py` testi var; `features` ve `interface` içinde `*Repository` adı yok. Mode 2'de betiğin taradığı klasörlere `workers/` da eklenir.

Yeni bir kural eklenince önce bu tabloya ve betiğe yazılır. Makineyle denetlenemeyen kural, incelemede bakılacaklar listesine eklenir; belgede öylece bırakılmaz.

---

Mode 2'nin özü: tek kurum, çok özellik, tek kurulum yeri, tek yetki dosyası, paylaşılan domain, tek model sınıfı olarak yazılan sürüm kontrollü kayıt, yan etkinin kaydı aynı transaction'da. Feature'lar birbirini görmez; ortak olan domain'e iner. Tetikleyicisi oluşmayan parça yazılmaz.

---

## Ön yüz

Mode 1 ön yüzünün ([mode1-frontend.md](mode1-frontend.md)) kuralları geçerlidir. Farklar:

- **Oturum:** `features/auth/session.tsx` içindeki `SessionProvider` kimin girdiğini tutar. Çerezi JavaScript görmez. Girmemiş kişi hangi adresi açarsa açsın giriş sayfasını görür; girince o adreste kalır.
- **`app` katmanı `features`'ı import edebilir.** Router oturumu oradan alır. Feature oturumu okumaz; sayfa `useSession()` ile okur ve prop olarak geçer.
- **Rol yorumlanmaz.** Ne gösterileceği `SessionOut` içindeki `can_...` alanlarından okunur; onları `domain/access.py` üretir. Bu yalnız görünümdür, yetkiyi arka uç denetler.
- **Oturum düşerse** `api/client.ts` haber verir ve giriş sayfası gelir.
- **Sürüm:** değiştiren form son `version` değerini gönderir; `stale_record` kullanıcıya söylenir ve yazdığı silinmez.
- **Testler** sayfayı tek başına değil `openApp(yol, rol, cevaplar)` ile router ve oturumla birlikte açar.

## İskeletin durumu

Çalışan hali `templates/mode2/` altındadır; Mode 1 iskeletinin üstüne biner ve yalnız farkını taşır (`overlay.json`). Bugün olan: `auth`, `users`, `contacts`, `jobs` tablosu ve `workers/`; `create-user`, `reset-password` ve `retry-failed-jobs` komutları. Müşteri sunucusuna kurulum eki `templates/mode2-onprem/` altındadır; anlatımı [deploy.md](deploy.md). `deals`, `tasks` ve `reports` bu belgenin örnekleridir; iskelette yoktur.

## Örnek dosya ağacı

CRM örneğinin ilk çalışan sürümünde `backend/` altı şöyle görünür. Burada olmayan dosya, tetikleyicisi oluşmadan açılmaz.

```
backend/
├── pyproject.toml                       # bağımlılıklar, import-linter sözleşmeleri, test ayarı
├── alembic.ini
├── scripts/
│   ├── check.sh                         # bütün mimari denetimler ve testler; tek komut
│   └── check_domain.py                  # domain/ sınıf sınırlarını ayrıştırarak denetler
├── .env.example
│
├── migrations/
│   ├── env.py
│   └── versions/
│       └── 0001_init.py
├── src/
│   └── app/
│       ├── __init__.py
│       ├── main.py                      # create_app(runtime=None); worker ve komut başlatma
│       ├── bootstrap.py                 # build_runtime(settings) → Runtime
│       ├── ports.py                     # dış servis sözleşmeleri: Mailer, PasswordHasher
│       │
│       ├── config/
│       │   ├── __init__.py
│       │   └── settings.py              # database_url, smtp_*, from_email, session_hours,
│       │                                # worker_poll_seconds, log_level
│       │
│       ├── core/
│       │   ├── __init__.py
│       │   ├── ids.py                   # new_id()
│       │   ├── clock.py                 # utcnow()
│       │   ├── errors.py                # AppError(code, kind), Forbidden, Unauthorized, StaleRecord
│       │   ├── schema.py                # InModel, OutModel
│       │   └── actor.py                 # Actor(user_id, role), Actor.system()
│       │
│       ├── domain/
│       │   ├── __init__.py
│       │   ├── user.py                  # User, Role, Session, token_hash(); UserRepository, SessionRepository
│       │   ├── contact.py               # Contact, archive(): arşivlenmiş kayıt yeniden arşivlenmez;
│       │   │                            # ContactRepository
│       │   ├── deal.py                  # Deal, Stage, geçiş tablosu, move_to(), StageTotal;
│       │   │                            # DealRepository: list_scoped(owner_id, ...), totals_by_stage
│       │   ├── task.py                  # Task, assign(), complete(): tamamlanmış görev atanmaz, ikinci kez tamamlanmaz;
│       │   │                            # TaskRepository
│       │   ├── job.py                   # Job, JobStatus; JobRepository: claim(now, lease), mark_done, mark_failed
│       │   └── access.py                # can_view_deal, can_change_deal, deal_scope,
│       │                                # can_manage_users, can_view_reports, ...
│       │
│       ├── infra/
│       │   ├── __init__.py
│       │   ├── database/
│       │   │   ├── __init__.py
│       │   │   ├── engine.py            # make_engine(url), session fabrikası
│       │   │   ├── uow.py               # UnitOfWork: repo'lar, commit(), sürüm çakışması → StaleRecord
│       │   │   └── base.py              # Base; Repository[M]: get, add, delete, first, list, count, exists
│       │   ├── email/
│       │   │   ├── __init__.py
│       │   │   └── smtp.py              # SmtpMailer
│       │   └── security/
│       │       ├── __init__.py
│       │       └── passwords.py         # Argon2PasswordHasher
│       │
│       ├── features/
│       │   ├── __init__.py
│       │   ├── auth/
│       │   │   ├── __init__.py
│       │   │   ├── schema.py            # LoginIn, SessionOut
│       │   │   └── service.py           # login, logout, resolve_session
│       │   ├── users/
│       │   │   ├── __init__.py
│       │   │   ├── schema.py            # CreateUserIn, SetRoleIn, UserOut, UserListOut
│       │   │   └── service.py           # create, set_role, deactivate, list
│       │   ├── contacts/
│       │   │   ├── __init__.py
│       │   │   ├── schema.py            # CreateContactIn, UpdateContactIn, ListContactsIn,
│       │   │   │                        # ContactOut, ContactListOut
│       │   │   └── service.py           # create, update, archive, get, list
│       │   ├── deals/
│       │   │   ├── __init__.py
│       │   │   ├── schema.py            # CreateDealIn, ChangeStageIn, ReassignDealIn,
│       │   │   │                        # ListDealsIn, DealOut, DealListOut
│       │   │   └── service.py           # create, change_stage, reassign, get, list
│       │   ├── tasks/
│       │   │   ├── __init__.py
│       │   │   ├── schema.py            # CreateTaskIn, AssignTaskIn, ListTasksIn, TaskOut, TaskListOut
│       │   │   └── service.py           # create, assign, complete, list, send_due_reminders
│       │   └── reports/
│       │       ├── __init__.py
│       │       ├── schema.py            # PipelineOut
│       │       └── service.py           # pipeline
│       │
│       ├── interface/
│       │   ├── __init__.py
│       │   ├── http/
│       │   │   ├── __init__.py
│       │   │   ├── deps.py              # get_uow, require_session, açık uç listesi
│       │   │   ├── errors.py            # AppError.kind → HTTP durumu; doğrulama hatası çevirisi
│       │   │   └── api/
│       │   │       ├── __init__.py
│       │   │       ├── auth.py
│       │   │       ├── users.py
│       │   │       ├── contacts.py
│       │   │       ├── deals.py
│       │   │       ├── tasks.py
│       │   │       └── reports.py
│       │   └── cli/
│       │       ├── __init__.py
│       │       ├── app.py               # komut listesi ve argüman ayrıştırma
│       │       └── users.py             # create-user
│       │
│       └── workers/
│           ├── __init__.py
│           ├── loop.py                  # işi sahiplen, çalıştır, işaretle
│           └── handlers.py              # kind → use case
│
└── tests/
    ├── conftest.py                      # test veritabanı, Runtime (sahte mailer), istemci, kullanıcı üreticileri
    ├── rules/
    │   ├── test_access.py               # yetki tablosu: her fonksiyon, her rol
    │   ├── test_user.py                 # token_hash()
    │   ├── test_contact.py              # archive()
    │   ├── test_deal.py                 # aşama geçişleri
    │   └── test_task.py
    ├── api/
    │   ├── test_routes_closed.py        # açık uç listesi dışındaki her route oturumsuz 401
    │   ├── test_contract.py             # fazla alan reddi, hata biçimi, cevapta gizli alan yok
    │   ├── test_auth.py
    │   ├── test_users.py
    │   ├── test_contacts.py
    │   ├── test_deals.py                # kapsam, 403/404, sürüm çakışması
    │   ├── test_tasks.py
    │   └── test_reports.py
    ├── workers/
    │   ├── test_loop.py                 # sahiplenme, süresi dolan işin yeniden alınması, deneme sınırı
    │   └── test_handlers.py             # her handler iki kez; yan etki bir kez
    └── cli/
        └── test_users.py                # create-user: kayıt oluşur, hatalı girdide çıkış kodu
```

Sayım: `__init__.py` ve migration dosyaları hariç 44 uygulama dosyası, 17 test dosyası.

### İhtiyaç doğunca eklenenler

Aşağıdakiler ilk sürümde yoktur. Tetikleyicisi oluşunca tam olarak bu yerlere ve bu dosya adlarıyla eklenir. Örnekler: ödeme sağlayıcısından gelen webhook, canlı fırsat panosu, sesi yazıya çeviren modül, dosya saklama.

```
backend/src/app/
├── interface/
│   └── http/
│       ├── webhooks/
│       │   ├── __init__.py
│       │   ├── deps.py                  # imza doğrulama, olay kimliğinin tekilliği
│       │   └── payments.py              # POST /webhooks/payments → iş kaydı bırakır
│       └── ws/
│           ├── __init__.py
│           ├── deps.py                  # bağlanırken Actor, Origin kontrolü
│           ├── hub.py                   # açık bağlantılar ve abonelikler (süreç belleği)
│           └── deals.py                 # /ws/deals: In mesajı → use case, Out mesajı → istemci
│
├── modules/
│   └── transcription/
│       ├── __init__.py                  # dışarıya açılan tek yüzey: transcribe(); __all__
│       ├── pipeline.py                  # adımlar: indir, parçala, çevir, birleştir
│       ├── ports.py                     # AudioDownloader, Transcriber
│       ├── types.py                     # Transcript, Segment
│       └── errors.py                    # TranscriptionFailed
│
├── infra/
│   ├── security/
│   │   └── signatures.py                # webhook imza doğrulayıcı
│   ├── storage/
│   │   └── local.py                     # dosya saklama adaptörü
│   └── transcription/
│       └── whisper.py                   # modules/transcription/ports.py portlarını uygular
│
└── features/
    └── recordings/                      # modülü çağıran senaryo
        ├── schema.py
        └── service.py                   # transcribe_recording: yetki, modül çağrısı, kaydetme

backend/tests/
├── api/
│   ├── test_webhooks.py                 # imzasız istek 401; tekrar gelen olay bir kez uygulanır
│   └── test_ws.py                       # kimliksiz bağlantı reddi; görülemeyen kayıt dinlenemez
└── modules/
    └── test_transcription.py            # sahte portlarla, tek başına
```

Bu ağaçlarda hiç olmayanlar: feature içinde `deps.py`, `errors.py`, `rules.py`, `ports.py`; repo için sözleşme ve sahte repo. Ayrı tablo modeli ve çevirisi hiç açılmaz; kayıt tek sınıftır. Diğerlerinin tetikleyicisi [Ne zaman ne eklenir](#ne-zaman-ne-eklenir) tablosundadır.
