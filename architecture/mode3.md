# Mode 3 — çok kiracılı SaaS

Mode 3, aynı ürünün birçok kuruma aynı sistem üzerinden hizmet ettiği uygulamalar içindir: tek adres, tek API, tek veritabanı. Her müşteri kurum bir tenant'tır ve bir tenant diğerinin verisini göremez.

Mode 2'nin klasör adları, import yönü ve kuralları aynen korunur. Eklenen dört şeydir: tenant ve üyelik, veritabanında satır düzeyi güvenlik (RLS), tenant bağlamında çalışan arka plan işi, izolasyon testleri.

Mode 2'den farkı kurum sayısıdır. Mode 2'de bütün veri tek kuruma aittir. Mode 3'te aynı tablolarda birçok kurumun verisi durur.

Trafik Mode 3'ü tanımlamaz. Az trafikli bir SaaS da Mode 3'tür, çünkü asıl sınır tenant izolasyonudur.

Mode 3'te üç şey bozulur. Bu belgenin kuralları ve denetimleri bu üçünü tutmak içindir:

1. **Bir tenant diğerinin verisini görür veya değiştirir.** Tek bir unutulmuş süzgeç yeter. Bu yüzden izolasyon tek bir kontrole bırakılmaz.
2. **Yetki dağılır veya atlanır.** Tenant'ın üyesi olmak, tenant içindeki her kaydı görmeye yetmez.
3. **Feature'lar birbirine girer.** Bir feature diğerinin servisini çağırmaya başlar, kurallar kopyalanır.

Örnek ürün işleri:

- Kullanıcı kaydolur, kurumunu açar ve ilk yöneticisi olur
- Yönetici, e-postayla üye davet eder ve rol verir
- Üye, kendi kurumunun kişilerini ve fırsatlarını yönetir
- Birden fazla kuruma üye olan kullanıcı, çalışacağı kurumu seçer
- Görev hatırlatması her kurum için ayrı çalışır

Örnek, Mode 2'deki CRM'in birçok kuruma satılan halidir. Yeni bir ihtiyaç gelince [Ne zaman ne eklenir](#ne-zaman-ne-eklenir) tablosuna bakılır; tetikleyicisi oluşmamış parça yazılmaz. Faturalama da böyledir: ürün ücretlendirilince eklenir.

## Ağaç

```
backend/
├── src/app/
│   ├── main.py                  # tek giriş noktası: HTTP uygulaması, worker, komutlar
│   ├── bootstrap.py             # tek kurulum yeri: ayar, engine, UoW fabrikaları, mailer, hasher
│   ├── config/settings.py
│   ├── core/                    # ids, clock, errors, schema, actor, log
│   ├── domain/
│   │   ├── tenant.py  user.py  membership.py
│   │   ├── contact.py  deal.py  task.py  job.py
│   │   ├── access.py            # bütün yetki kuralları
│   │   └── ports.py             # UnitOfWork, PlatformUnitOfWork, repo'lar, Mailer, PasswordHasher
│   ├── infra/
│   │   ├── database/            # engine, uow (tenant kapsamını yazar), models/, repos/, migrations/
│   │   ├── email/
│   │   └── security/            # parola özeti
│   ├── features/
│   │   ├── auth/  tenants/  members/            # platform işleri
│   │   ├── contacts/  deals/  tasks/  reports/  # ürün işleri
│   │   │   └── service.py, schema.py
│   ├── interface/
│   │   ├── http/
│   │   │   ├── deps.py  errors.py  middleware.py
│   │   │   ├── api/             # JSON API: feature başına bir router dosyası
│   │   │   ├── webhooks/        # (ihtiyaç doğunca) dış sistemden gelen çağrılar
│   │   │   └── ws/              # (ihtiyaç doğunca) WebSocket bağlantıları
│   │   └── cli/                 # işletme komutları
│   ├── workers/                 # loop, handlers
│   └── modules/                 # (ihtiyaç doğunca) yetenek paketleri
└── tests/
    ├── rules/
    ├── isolation/               # tenant izolasyonu: katalog, rol, veritabanı, API
    ├── api/
    ├── workers/
    └── cli/
```

`(ihtiyaç doğunca)` işaretli klasörler ilk sürümde yoktur; yerleri bellidir, tetikleyicisi oluşunca açılır.

Dosya dosya açılmış hali belgenin sonundadır: [Örnek dosya ağacı](#örnek-dosya-ağacı).

## Kim kimi import eder

Mode 2 ile aynıdır.

| Katman | Import edebilir |
|---|---|
| `main.py` | Hepsi. Somut nesneleri `bootstrap` ile kurar. |
| `bootstrap.py` | `config`, `infra`, `domain`, `core` |
| `interface`, `workers` | `features`, `core`; tip için `domain/ports.py` |
| `features` | `domain`, `core`; varsa `modules` paket kökü |
| `infra` | `domain`, `core`; varsa `modules/<ad>/ports.py` |
| `modules` (varsa) | `domain`, `core` |
| `domain` | `core` |
| `core`, `config` | Uygulamadan hiçbir şey |

Bu tablodan çıkan sonuçlar:

- `infra` ve `config`'i yalnız `bootstrap.py` import eder. Diğer katmanlar veritabanını, maili ve parola özetini `domain/ports.py` içindeki arayüzle görür.
- `bootstrap`'ı yalnız `main.py` import eder. Bağımlılık diğer katmanlara parametre olarak gelir.
- Feature başka feature import etmez. `interface` ile `workers` birbirini import etmez.

Çalışma zamanında çağrı yönü şöyledir; bu bir import şeması değildir:

```
HTTP isteği → interface/http ─┐
komut       → interface/cli  ─┼→ kimlik ve tenant → feature servisi → tenant kapsamlı UoW → RLS → veritabanı
iş kaydı    → workers        ─┘
```

## Parça nereye gider

İlk uyan satır geçerlidir.

| Parça | Nereye gider |
|---|---|
| Ortam değişkeni, adres, anahtar, süre | `config/settings.py` |
| Kavramsız araç; işlemi yapanın bağlamı (`Actor`: kullanıcı, tenant, rol) | `core/` |
| Kurum, üyelik, davet kaydı ve kuralları | `domain/tenant.py`, `domain/membership.py` |
| İş kaydı, durumu, geçiş kuralı ve o kuralın hatası | `domain/<kayıt>.py` |
| "Kim neyi görebilir, kim neyi yapabilir" | `domain/access.py` |
| Saklama veya dış servis arayüzü | `domain/ports.py` |
| Tenant kapsamının veritabanına yazılması | `infra/database/uow.py` |
| RLS politikası, tablo, kısıt | `infra/database/migrations/` |
| Tablo satırı, sorgu, SMTP, parola özeti, dış kütüphane | `infra/<teknoloji>/` |
| Kullanıcının veya sistemin başlattığı iş | `features/<ad>/service.py` |
| Dışarıdan gelen ve dışarıya giden veri biçimi | `features/<ad>/schema.py` |
| Yol, HTTP durumu, oturumun ve tenant'ın çözülmesi | `interface/http/` |
| Dış sistemin bize yaptığı çağrı | `interface/http/webhooks/` |
| Açık kalan canlı bağlantı | `interface/http/ws/` |
| İşletme komutu (kurumu askıya al) | `interface/cli/` |
| İş kaydını alıp tenant bağlamında use case'e veren döngü | `workers/` |
| Somut nesnelerin kurulması | `bootstrap.py` |

Açılmayan adlar: `utils.py`, `helpers/`, `common/`, `shared/`, `lib/`, `*_service.py`. Ayrı bir `authorization` feature'ı da açılmaz; yetki `domain/access.py`'dedir.

## Tenant izolasyonu

Mode 3'ün merkezi bu bölümdür. İzolasyon üç kapıyla sağlanır. Her kapının tek bir yeri vardır ve biri eksikse izolasyon tamamlanmış sayılmaz.

| Kapı | Soru | Yeri | Başarısızsa |
|---|---|---|---|
| 1. Kimlik ve üyelik | Bu istek kimden geliyor ve bu kurumun üyesi mi? | `interface/` içindeki kapı → `auth.resolve_actor` | 401, 403 |
| 2. Uygulama yetkisi | Bu rol bu işi yapabilir, bu kaydı görebilir mi? | `domain/access.py` | 403, 404 |
| 3. Veritabanı | Bu satır bu tenant'ın mı? | RLS politikası; kapsamı `infra/database/uow.py` yazar | Satır yokmuş gibi döner; yazma reddedilir |

Üçüncü kapı, ilk ikisinde yapılan hatayı keser: servis yetki kontrolünü unutsa veya sorgu süzgeci eksik yazılsa bile veritabanı başka tenant'ın satırını vermez.

### Tenant nereden gelir

- Aktif tenant oturumda durur. Kullanıcı kurum seçince (`auth.switch_tenant`) üyeliği kontrol edilir ve oturuma yazılır. Girişte kullanıcının tek üyeliği varsa o kurum seçili gelir; birden fazlaysa oturum tenant'sız başlar.
- Her istekte kapı, oturumu ve o tenant'taki üyeliği yeniden okur ve `Actor(user_id, tenant_id, role)` üretir. Üyeliği kaldırılan kullanıcı bir sonraki istekte dışarıda kalır.
- Tenant kimliği istek gövdesinden, sorgu parametresinden veya başlıktan alınmaz. İstemcinin tenant'ı belirlediği tek yer `auth.switch_tenant`'tır ve orada üyelik kontrol edilir.
- Arka plan işinde tenant, iş kaydının `tenant_id` alanından gelir.
- Webhook'ta tenant, bizim kaydımızdan bulunur (sağlayıcının müşteri kimliği → tenant). Gelen gövdedeki serbest bir alandan alınmaz.

### İki tür tablo

Her tablo bu iki türden biridir; üçüncü tür yoktur.

| Tür | Tablolar | Koruma |
|---|---|---|
| **Tenant tablosu** | `contacts`, `deals`, `tasks` ve ürüne eklenen her iş tablosu | `tenant_id` zorunlu; RLS açık ve zorlanmış; politika var |
| **Platform tablosu** | `users`, `sessions`, `tenants`, `memberships`, `invitations`, `jobs` | RLS yok. Tenant bilinmeden okunmaları gerekir. |

Platform tablolarının listesi kapalıdır ve `tests/isolation/test_rls_catalog.py` içinde adıyla yazılıdır. Listede olmayan her tablo RLS taşımak zorundadır; test bunu veritabanı kataloğundan okur. Yeni bir tabloyu platform listesine eklemek incelemede ayrıca sorulan bir karardır.

Platform tablolarında üçüncü kapı yoktur. Bunun için iki kural vardır:

- Platform tablosunun repo'sunda parametresiz liste metodu olmaz. Her metot bir anahtar alır: `user_id`, `token_hash` veya `tenant_id`.
- Tenant içinden kullanılan platform repo'su (`uow.members`, `uow.invitations`) tenant kimliğini çağrıdan değil, UoW kurulurken alır. Servis başka tenant'ın kimliğini veremez.

### Tenant tablosunun kuralları

Her tenant tablosu, tabloyu oluşturan migration içinde şunlarla birlikte gelir:

```sql
CREATE TABLE deals (
    id         uuid PRIMARY KEY,
    tenant_id  uuid NOT NULL REFERENCES tenants (id),
    contact_id uuid NOT NULL,
    -- ...
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, contact_id) REFERENCES contacts (tenant_id, id)
);

ALTER TABLE deals ENABLE ROW LEVEL SECURITY;
ALTER TABLE deals FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON deals
    USING      (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
```

1. **`tenant_id` boş olamaz** ve `tenants` tablosunu gösterir.
2. **RLS hem açılır hem zorlanır.** `FORCE` olmadan tablonun sahibi rol politikayı aşar.
3. **Politika hem okumayı hem yazmayı kapsar.** `WITH CHECK`, bir tenant'ın başka tenant adına satır yazmasını reddeder.
4. **Kapsam yoksa sonuç boştur.** Ayar hiç yazılmamışsa `current_setting(..., true)` `NULL`, aynı bağlantıda daha önce yazılıp transaction bitmişse boş metin döner. `NULLIF` ikisini de "hiçbir satır" yapar. `NULLIF` olmadan ikinci durumda sorgu hata verir.
5. **Tenant tabloları arası yabancı anahtar bileşiktir:** `(tenant_id, contact_id) → contacts (tenant_id, id)`. Yabancı anahtar kontrolü RLS'i aşar; tek sütunlu anahtar, bir tenant'ın kaydının başka tenant'ın kaydına bağlanmasına izin verir.
6. **Tekillik tenant başınadır:** `UNIQUE (tenant_id, email)`. Tekillik kontrolü de RLS'i aşar; tenant'lar arası tekil bir alan, başka tenant'ta o değerin var olduğunu hata mesajıyla sızdırır.
7. **İndeksler `tenant_id` ile başlar.**
8. **Tenant tablosu üzerine görünüm (view) yazılmaz.** Görünüm varsayılan olarak sahibinin yetkisiyle çalışır ve politikayı aşabilir.

### Veritabanı rolleri

| Rol | Kim kullanır | Yetkisi |
|---|---|---|
| Sahip rol | Yalnız migration | Tabloların sahibidir; şemayı değiştirir |
| Çalışma rolü | API, worker, komutlar, testler | Yalnız satır okur ve yazar. Tablo sahibi değildir, süper kullanıcı değildir, `BYPASSRLS` taşımaz. |

- Uygulama süreci yalnız çalışma rolünün adresini (`database_url`) alır. Sahip rolün parolası uygulamanın ortamında bulunmaz; migration adımına dağıtım sırasında dışarıdan verilir.
- Çalışma rolü tablo sahibi olmadığı için RLS'i kapatamaz ve politikayı değiştiremez.
- Testler de çalışma rolüyle bağlanır. Süper kullanıcıyla koşan izolasyon testi her zaman geçer ve hiçbir şey kanıtlamaz.

### Kapsamı kim yazar

Tenant kapsamı tek bir yerde yazılır: `infra/database/uow.py`. UoW açılırken, transaction'ın ilk işi olarak:

```python
await session.execute(
    text("select set_config('app.tenant_id', :tenant_id, true)"),
    {"tenant_id": self._tenant_id},
)
```

- Üçüncü argüman `true` olduğu için ayar yalnız o transaction boyunca geçerlidir. Bağlantı havuza dönünce bir sonraki isteğe taşınmaz.
- Ayar oturum düzeyinde (`false` ile veya düz `SET` ile) yazılmaz; havuzdaki bağlantı bir sonraki tenant'a önceki tenant'ın kapsamıyla gider.
- Bir UoW tek transaction'dır. Commit'ten sonra aynı UoW ile sorgu yapılmaz; yeni transaction kapsamsız başlar ve boş sonuç döner.
- Servis, repo ve kapı bu ayarı yazmaz, okumaz ve adını bilmez.

İki UoW türü vardır ve ikisi de `domain/ports.py` içinde tanımlıdır:

| Tür | Kapsam | Kim alır | Neye erişir |
|---|---|---|---|
| `UnitOfWork` | Bir tenant | Tenant içindeki bütün use case'ler | Tenant tabloları; o tenant'a bağlı platform repo'ları (`tenant`, `members`, `invitations`); `jobs.add` |
| `PlatformUnitOfWork` | Yok | Tenant bilinmeden çalışan az sayıda use case | Yalnız platform tabloları. Tenant tablosu repo'su taşımaz. |

`PlatformUnitOfWork` alabilen use case'ler sayılıdır: `features/auth`, `features/tenants` ve `features/members` içindekiler. Onu üretip verenler de sayılıdır: `interface/http/deps.py`, `interface/cli/` ve `workers/loop.py`. Liste `scripts/check.sh` içinde denetlenir.

Servis UoW'yu kendisi kurmaz ve tenant seçmez. Kapı, `Actor`'daki tenant ile kurulmuş UoW'yu verir:

```
get_actor  →  Actor(user_id, tenant_id, role)
get_uow    →  runtime.uow_for(actor.tenant_id)
```

### RLS'in kapsamadığı yerler

RLS yalnız veritabanı satırını korur. Aşağıdakiler ayrıca kurala bağlıdır:

| Yer | Kural |
|---|---|
| Platform tabloları | Yukarıdaki iki repo kuralı; API izolasyon testi |
| Dosya saklama | Yol tenant kimliğiyle başlar. Dosya yalnız use case üzerinden verilir; tahmin edilebilir açık adres olmaz. |
| Cache | Anahtar tenant kimliğiyle başlar. |
| Arama dizini, dış servis | Her kayıt tenant kimliğiyle yazılır ve her sorgu onunla süzülür. |
| Log | Her satır `tenant_id` taşır. Bir tenant'ın verisi başka tenant'ın göreceği hata mesajına yazılmaz. |
| WebSocket yayını | Abonelik tenant'a göre tutulur. Yayın tenant sınırını geçmez. |
| Arka plan işi | Bir transaction tek tenant'a aittir. Bütün tenant'ları tek transaction'da gezen iş yazılmaz. |

### Tenant'lar arası iş

Bütün tenant'ları ilgilendiren iş yalnız iki yerden başlar: `workers/loop.py` içindeki zamanlanmış işler ve `interface/cli/` içindeki işletme komutları. İkisi de `PlatformUnitOfWork` ile tenant listesini okur ve her tenant için ayrı bir iş kaydı bırakır. İşin kendisi o tenant'ın kapsamında çalışır.

Tenant sınırını geçen HTTP ucu yoktur. Platform çalışanının müşteri verisine bakması ayrı bir ihtiyaçtır ve tetikleyicisi [Ne zaman ne eklenir](#ne-zaman-ne-eklenir) tablosundadır.

## Katmanlar

Her katman aynı altı soruyla anlatılır: nedir, ne zaman dokunulur, içinde ne durur, yeni parça nasıl eklenir, kuralları nedir, iyi ve kötü örnek nedir.

### 1. `config` — ayarlar

**Nedir.** Ortam değişkeninin okunduğu tek yerdir. Uygulamanın geri kalanı ayarı buradan, parametre olarak alır.

**Ne zaman dokunulur.**

- Ortama göre değişen bir değer gerekince: adres, anahtar, süre, sınır
- Kodda sabit yazılmış bir değerin canlıda farklı olması gerekince

**İçinde ne durur.** `settings.py` içinde tek bir `Settings` sınıfı. Başlangıç alanları: `database_url` (çalışma rolü), SMTP ayarları, `from_email`, `app_url` (maildeki bağlantılar için), `session_hours`, `invitation_hours`, `worker_poll_seconds`, log seviyesi.

**Nasıl eklenir.**

1. Alan, tipi ve varsayılanıyla `Settings`'e yazılır.
2. Aynı ad `.env.example` dosyasına örnek değerle eklenir.
3. `bootstrap.py` değeri okur ve ihtiyacı olan adaptöre veya giriş noktasına parametre olarak verir.

**Kurallar.**

- `Settings` süreç başında bir kez, `bootstrap.py` içinde kurulur.
- `config`'i yalnız `bootstrap.py` import eder. Başka hiçbir katmanda `os.environ` okunmaz.
- Secret'ın varsayılanı olmaz; eksikse uygulama açılmaz. Secret loglanmaz.
- Sahip rolün adresi `Settings`'te yer almaz.
- Tenant'a özel ayar (kurumun adı, planı, sınırı) ayar değil veridir; `tenants` tablosunda durur.

**Örnek.**

- İyi: davetin geçerlilik süresi `invitation_hours` ayarından gelir.
- Kötü: `Settings` içinde `BIG_CUSTOMER_TENANT_ID` ve kodda ona göre dallanma. Bir kuruma özel davranış ayarla değil, o kurumun kaydındaki bir alanla tanımlanır.

### 2. `core` — kavramsız araçlar

**Nedir.** Hiçbir iş kavramına ait olmayan, her katmanın kullanabildiği küçük yapı taşlarıdır. Mode 3'te işlemi yapanın bağlamı tenant'ı da taşır.

**Ne zaman dokunulur.** Nadiren. Yeni bir araç ancak en az iki katman aynı kavramsız ihtiyacı duyunca eklenir.

**İçinde ne durur.**

| Dosya | İçerik |
|---|---|
| `ids.py` | `new_id()` |
| `clock.py` | `utcnow()` |
| `errors.py` | `AppError(code, kind)` ve genel hatalar: `Forbidden`, `Unauthorized`, `StaleRecord` |
| `schema.py` | `InModel`, `OutModel` |
| `actor.py` | `Actor(user_id, tenant_id, role)`, `Actor.system(tenant_id)` |
| `log.py` | Log kurulumu ve log bağlamı: `request_id`, `tenant_id`, `user_id` |

**Nasıl eklenir.**

1. Parçanın bir iş kavramına ait olup olmadığına bakılır. Kurum, üyelik, kişi, fırsat veya rol içeriyorsa `core`'a girmez; `domain`'e gider.
2. Kavramsızsa ve iki katman kullanıyorsa ilgili dosyaya eklenir.

**Kurallar.**

- `AppError.kind` beş değerden biridir: `invalid`, `unauthorized`, `forbidden`, `not_found`, `conflict`.
- `Actor` değişmezdir ve her zaman bir tenant taşır. Tenant'ı olmayan kimlik `Actor` değildir; yalnız `user_id`'dir.
- `Actor` yalnız kapıda üretilir: oturum ve üyelik doğrulandıktan sonra. Servis `Actor` kurmaz.
- `Actor.system(tenant_id)` yalnız `workers` ve `interface/cli` içinde üretilir.
- `Tenant` kaydının kendisi `domain`'dedir. `core` yalnız kimliğini taşır.
- Log bağlamı yalnız log satırını zenginleştirir. Yetki ve sorgu kapsamı ondan okunmaz; `ContextVar` yalnız `core/log.py` içinde kullanılır.
- Framework import etmez. Tek istisna `schema.py`'dir; Pydantic'i yalnız o dosya görür.

**Örnek.**

- İyi: servis yeni kaydın tenant'ını `actor.tenant_id`'den alır.
- Kötü: `core/tenant.py` içinde `current_tenant()` ve servislerin tenant'ı oradan okuması. Kapsam gizli bir yerden geldiğinde worker'da ve testte önceki işin tenant'ı kalabilir; hangi fonksiyonun tenant'a bağlı olduğu imzadan okunamaz.
- Kötü: `Actor(user_id, tenant_id=None, role)`. Tenant'ı boş olabilen bir `Actor`, her serviste unutulabilecek bir kontrol demektir.

### 3. `domain` — kayıt, kural, yetki

**Nedir.** Ürünün ne olduğunu anlatan katmandır: kayıtlar, durumları, geçiş kuralları, yetki kuralları ve dış dünyadan beklenen arayüzler. Saf Python'dur; I/O yapmaz.

**Ne zaman dokunulur.**

- Yeni bir kayıt veya kayda yeni bir alan gelince
- Bir durum geçişi veya değişmez değişince
- "Kim neyi görebilir, kim neyi yapabilir" değişince
- Yeni bir saklama sorgusu veya dış servis gerekince (port eklenir)

**İçinde ne durur.**

| Dosya | İçerik |
|---|---|
| `tenant.py` | `Tenant` (`id`, `name`, `status`: `active` / `suspended` / `closed`) |
| `user.py` | `User` (`id`, `email`, `name`, `password_hash`, `active`, `email_verified_at`), `Session` (`id`, `user_id`, `tenant_id`, `token_hash`, `expires_at`) |
| `membership.py` | `Membership` (`id`, `tenant_id`, `user_id`, `role`, `version`), `Role` (`sales`, `manager`, `admin`), `Invitation` (`id`, `tenant_id`, `email`, `role`, `token_hash`, `expires_at`, `accepted_at`) |
| `contact.py` | `Contact` (`id`, `tenant_id`, `name`, `email`, `owner_id`, `archived_at`, `version`) |
| `deal.py` | `Deal` (`id`, `tenant_id`, `contact_id`, `owner_id`, `stage`, `amount`, `currency`, `version`), `Stage`, geçiş tablosu, `StageTotal` |
| `task.py` | `Task` (`id`, `tenant_id`, `title`, `assignee_id`, `due_at`, `done_at`, `reminded_at`, `version`) |
| `job.py` | `Job` (`id`, `tenant_id`, `kind`, `payload`, `run_at`, `status`, `attempts`, `locked_until`, `dedupe_key`) |
| `access.py` | Bütün yetki fonksiyonları |
| `ports.py` | `UnitOfWork`, `PlatformUnitOfWork`, repo arayüzleri, `Mailer`, `PasswordHasher` |

Kullanıcı tenant'a ait değildir; bir kişi birden fazla kurumun üyesi olabilir. Rol kullanıcıda değil üyelikte durur: aynı kişi bir kurumda yönetici, diğerinde satışçı olabilir.

**Nasıl eklenir.**

1. Kayıt `domain/<kayıt>.py` içine frozen dataclass olarak yazılır. Tenant'a aitse `tenant_id` alanı taşır.
2. Geçiş kuralı kaydın metodu olur ve yeni kayıt döner. Kuralın hatası aynı dosyada tanımlanır.
3. Saklama ihtiyacı `ports.py` içinde repo arayüzüne metot olarak eklenir; repo `UnitOfWork`'e alan olarak eklenir.
4. Yetki kuralı `access.py` içine saf fonksiyon olarak eklenir.
5. Kural ve yetki için `tests/rules/` altına test yazılır.

**Kurallar.**

- SQLAlchemy, FastAPI ve Pydantic import etmez.
- `tenant_id` kaydın parçasıdır; yalnız veritabanı sütunu değildir. Kaydı kuran fonksiyon onu zorunlu parametre olarak alır.
- Kayıtlar birbirini kimlikle gösterir. İç içe nesne taşımaz.
- İzinli geçişler kaydın dosyasında tek bir tabloda durur.
- Para `Decimal` ve para birimiyle tutulur; `float` kullanılmaz.
- İki feature'ın kullandığı kural buraya iner; feature'da kopyalanmaz.
- Kurumun son yöneticisi çıkarılamaz ve rolü düşürülemez. Kural `membership.py` içindedir.
- Askıdaki veya kapalı kurumda iş yapılamaz. Kontrol kapıda `auth.resolve_actor` içinde bir kez yapılır; her serviste tekrarlanmaz.
- `ports.py` bütün arayüzleri tutar. RLS domain kuralının yerine geçmez; ikisi birlikte durur.

**Örnek.**

- İyi: `Deal.open(new_id(), actor.tenant_id, ...)` tenant'ı zorunlu alır; tenant'sız fırsat kurulamaz.
- İyi: `membership.change_role(role, admin_count)` son yöneticinin rolünü düşürmeyi reddeder.
- Kötü: `Deal` kaydında `tenant_id` olmaması ve tenant'ın yalnız tabloda durması. `access.py` kaydın hangi kuruma ait olduğunu göremez; ikinci kapı çalışamaz.
- Kötü: `User.role`. Rol kullanıcıya yazılırsa kişi her kurumda aynı yetkiyi taşır.

### 4. `infra` — dış teknoloji

**Nedir.** `domain/ports.py` içindeki arayüzlerin gerçek uygulamalarıdır: veritabanı, e-posta, parola özeti. Tenant kapsamını veritabanına yazan yer de burasıdır.

**Ne zaman dokunulur.**

- Yeni tablo, sütun veya sorgu gerekince
- Yeni bir dış sistem kullanılınca
- Bir teknoloji başkasıyla değiştirilince

**İçinde ne durur.**

| Klasör | İçerik |
|---|---|
| `database/` | `engine.py`, `uow.py` (`SqlUnitOfWork`, `SqlPlatformUnitOfWork`), `models/`, `repos/`, `migrations/` |
| `email/` | `SmtpMailer` |
| `security/` | `Argon2PasswordHasher` |

**Nasıl eklenir.** Yeni bir tenant tablosu için:

1. Repo arayüzü `domain/ports.py` içine yazılır.
2. Model ve `from_domain` / `to_domain` çevirisi `models/<kayıt>.py` içine, repo `repos/<kayıt>.py` içine yazılır.
3. Migration yazılır. Aynı migration içinde `tenant_id`, bileşik yabancı anahtarlar, tenant başına tekillik, RLS'in açılması ve zorlanması, politika ve çalışma rolüne okuma-yazma yetkisi yer alır.
4. Repo `SqlUnitOfWork`'e alan olarak eklenir.
5. `tests/isolation/` çalıştırılır. Katalog testi yeni tabloyu kendiliğinden kapsar; veritabanı izolasyon testine tablo için bir satır eklenir.

**Kurallar.**

- İş ve yetki kararı vermez.
- Repo domain kaydı alır ve domain kaydı döner. Tablo satırı `infra` dışına çıkmaz.
- Repo commit etmez. Commit'i yalnız UoW yapar.
- `app.tenant_id` ayarı yalnız `uow.py` içinde yazılır. Repo ayarı yazmaz ve okumaz.
- Tenant tablosunun repo'su sorguya tenant süzgeci eklemez; süzgeç RLS'tir. Yazarken `tenant_id`'yi domain kaydından alır.
- Repo, kısıt ihlalini ve sürüm çakışmasını domain hatasına çevirir. RLS'in reddettiği yazma domain hatasına çevrilmez; bir programlama hatasıdır ve 500 olarak loglanır.
- Platform tablosunun repo'sunda parametresiz liste metodu olmaz.
- Liste sorgusu tenant içindeki kapsamı (`owner_id`) parametre olarak alır. Kimin neyi göreceğine repo karar vermez.
- Adaptör ayarı parametre olarak alır; `config` import etmez.
- Parola düz metin saklanmaz ve loglanmaz; özet Argon2id ile alınır.

**Örnek.**

- İyi: `SqlDealRepository.list(owner_id, stage, limit, offset)` tenant parametresi almaz; UoW kapsamı yazmıştır, politika süzer.
- İyi: `SqlMembershipRepository`, UoW kurulurken aldığı tenant kimliğiyle süzer; `list()` yalnız o kurumun üyelerini döner.
- Kötü: repo içinde `session.execute(text("SET app.tenant_id = ..."))`. Kapsam ikinci bir yerde yazılınca hangisinin geçerli olduğu bilinemez; oturum düzeyinde yazılırsa bir sonraki isteğe sızar.
- Kötü: "rapor yavaş" diye sahip rolle açılmış ikinci bir bağlantı. O bağlantıda hiçbir politika çalışmaz.

### 5. `features` — kullanım senaryoları

**Nedir.** Kullanıcının veya sistemin başlattığı her iş burada bir use case fonksiyonudur. Use case sırayı yönetir: yükle, yetkiyi sor, kuralı uygula, kaydet, sonucu dön.

**Ne zaman dokunulur.**

- Ürüne yeni bir iş eklenince
- Var olan bir işin sırası veya girdisi, çıktısı değişince

**İçinde ne durur.** Feature başına iki dosya: `service.py` ve `schema.py`. İki tür feature vardır:

| Tür | Feature | Use case'ler | UoW |
|---|---|---|---|
| Platform | `auth` | `register`, `verify_email`, `login`, `logout`, `resolve_user`, `resolve_actor`, `switch_tenant` | `PlatformUnitOfWork` |
| Platform | `tenants` | `create`, `list_mine`, `suspend`, `resume` | `PlatformUnitOfWork` |
| | | `get`, `rename` | `UnitOfWork` |
| Platform | `members` | `accept_invitation` | `PlatformUnitOfWork` |
| | | `invite`, `list`, `set_role`, `remove` | `UnitOfWork` |
| Ürün | `contacts` | `create`, `update`, `archive`, `get`, `list` | `UnitOfWork` |
| Ürün | `deals` | `create`, `change_stage`, `reassign`, `get`, `list` | `UnitOfWork` |
| Ürün | `tasks` | `create`, `assign`, `complete`, `list`, `send_due_reminders` | `UnitOfWork` |
| Ürün | `reports` | `pipeline` | `UnitOfWork` |

Tenant içinde çalışan bir use case şöyle okunur:

```python
async def change_stage(
    deal_id: str, data: ChangeStageIn, actor: Actor, uow: UnitOfWork
) -> DealOut:
    async with uow:
        deal = await uow.deals.get(deal_id)      # başka tenant'ın kaydı buraya ulaşmaz
        if deal is None or not access.can_view_deal(actor, deal):
            raise DealNotFound()
        if not access.can_change_deal(actor, deal):
            raise Forbidden()
        moved = deal.move_to(data.stage, utcnow())
        saved = await uow.deals.save(moved, expected_version=data.version)
        await uow.commit()
    return DealOut.model_validate(saved)
```

Mode 2'deki use case ile aynıdır. Tenant için tek satır eklenmemiştir: kapsamı kapı kurmuş, `access` kaydın tenant'ını kontrol etmiş, veritabanı süzmüştür.

Tenant bilinmeden çalışan use case `Actor` almaz; `user_id` ve `PlatformUnitOfWork` alır:

```python
async def accept_invitation(
    data: AcceptInvitationIn, user_id: str, uow: PlatformUnitOfWork
) -> MembershipOut:
    async with uow:
        user = await uow.users.get(user_id)
        invitation = await uow.invitations.by_token_hash(token_hash(data.token))
        if invitation is None or not invitation.usable_by(user.email, utcnow()):
            raise InvitationInvalid()
        membership = Membership.join(new_id(), invitation.tenant_id, user.id, invitation.role)
        await uow.memberships.add(membership)
        await uow.invitations.save(invitation.accept(utcnow()))
        await uow.commit()
    return MembershipOut.model_validate(membership)
```

**Nasıl eklenir.** Yeni bir use case için:

1. İşin tenant içinde mi, tenant bilinmeden mi çalıştığı belirlenir. Tenant içindeyse `actor` ve `UnitOfWork` alır. Tenant bilinmeden çalışması gerekiyorsa bunun nedeni yazılır; izinli listeye eklemek ayrı bir karardır.
2. Gereken kural ve yetki fonksiyonu `domain`'de var mı bakılır; yoksa önce orası yazılır.
3. In ve Out `schema.py`'ye eklenir.
4. Use case `service.py`'ye yazılır: ilk iş yetkiyi sorar.
5. Kapı eklenir: router, komut veya handler.
6. Testler yazılır: başarılı yol, 403, 404, varsa 409 ve başka tenant'tan erişim.

**Kurallar.**

- Tenant içindeki her use case `actor` alır ve ilk iş yetkiyi kontrol eder.
- Yeni kaydın tenant'ı `actor.tenant_id`'den gelir; In'den gelmez.
- Servis tenant seçmez ve UoW kurmaz. Kendisine verilen UoW ile çalışır.
- `PlatformUnitOfWork` yalnız `auth`, `tenants` ve `members` içinde kullanılır. Ürün feature'ı onu alamaz.
- Servis en çok bir In alır. Yol parametresi ayrı argümandır.
- Servis bağımlılığını parametre olarak alır. Kendisi nesne kurmaz.
- Servis domain kaydıyla çalışır, Out döner. Tablo satırı ve HTTP durumu görmez.
- Commit kararını servis verir. Okuyan use case commit etmez.
- RLS var diye yetki kontrolü atlanmaz. RLS tenant'ı ayırır; tenant içinde kimin neyi göreceğini ayırmaz.
- Feature başka feature'ı, bir `service.py` başka bir `service.py`'yi import etmez.
- Feature büyüyünce alt alanlara bölünür: [Feature içinde bölünme](#feature-içinde-bölünme).
- Yönetim işlemi, verinin sahibi feature'da durur.

**Örnek.**

- İyi: `members.invite` yalnız `access.can_manage_members` geçerse davet açar ve mail için aynı transaction'da iş kaydı bırakır.
- İyi: `tasks.send_due_reminders(actor, uow, mailer)` tek tenant için çalışır; bütün tenant'ları gezmek worker'ın işidir.
- Kötü: `deals.list(tenant_id: str, ...)`. Tenant'ı parametre olarak alan servis, yanlış tenant'la çağrılabilir. Tenant `actor`'dadır ve UoW ona göre kurulmuştur.
- Kötü: `reports.pipeline` içinde `PlatformUnitOfWork` ile "bütün kurumların toplamı". Ürün feature'ı tenant sınırını geçmez.
- Kötü: "RLS zaten süzüyor" diye `access.can_view_deal` çağrısının atlanması. Aynı kurumdaki satışçı başka satışçının fırsatını görür.

### 6. `interface` — dış kapılar

**Nedir.** Dışarıdan gelen her şey buradan girer. Kapı işi alır, kimliği ve tenant'ı çözer, tenant kapsamlı UoW'yu hazırlar, use case'i çağırır, cevabı döner. İş ve yetki kararı vermez.

**Ne zaman dokunulur.**

- Bir use case'in dışarıya açılması gerekince
- Dış bir sistem bizi çağırmaya başlayınca
- Hata cevabının biçimi veya kimliğin taşınma yolu değişince

**İçinde ne durur.** Dört arayüz türü vardır:

| Tür | Klasör | Karşı taraf | Kimlik ve tenant | Ne zaman açılır |
|---|---|---|---|---|
| JSON API | `interface/http/api/` | Ön yüz, istemci | Oturum çerezi → üyelik → `Actor` | Baştan |
| Komut | `interface/cli/` | Platformu işleten kişi | Kabuk erişimi; tenant komut argümanıdır | Baştan |
| Webhook | `interface/http/webhooks/` | Dış sistem | İmza; tenant bizim kaydımızdan bulunur | Bir dış sistem bizi çağırınca |
| WebSocket | `interface/http/ws/` | Açık kalan istemci bağlantısı | Bağlanırken oturum çerezi → `Actor` | Ekranın yenilemeden güncellenmesi gerekince |

API uçları üç düzeydedir ve her ucun düzeyi bellidir:

| Düzey | Ne ister | Uçlar | UoW |
|---|---|---|---|
| Açık | Hiçbir şey | `POST /auth/register`, `POST /auth/verify`, `POST /auth/login` | `PlatformUnitOfWork` |
| Kullanıcı | Geçerli oturum | `POST /auth/logout`, `POST /auth/switch-tenant`, `GET /tenants/mine`, `POST /tenants`, `POST /invitations/accept` | `PlatformUnitOfWork` |
| Tenant | Oturum, seçili tenant, geçerli üyelik, aktif kurum | Geri kalan her şey | `UnitOfWork` |

Varsayılan düzey tenant'tır. Açık ve kullanıcı düzeyindeki uçlar `deps.py` içinde iki listede adıyla durur; listede olmayan uç tenant düzeyindedir.

**Nasıl eklenir.** Yeni bir API ucu için:

1. Yöntem, yol, In ve Out belirlenir.
2. Route, feature'ın router dosyasına eklenir; `response_model` bildirilir.
3. Route yalnız şunu yapar: `actor` ve `uow` alır, use case'i çağırır, sonucu döner.
4. Uç tenant düzeyinde değilse `deps.py` içindeki ilgili listeye eklenir. Eklenmezse tenant düzeyindedir.
5. API testi yazılır: oturumsuz 401, tenant seçilmemiş 403, yetkisiz 403, başka tenant'ın kaydı 404, başarılı cevap.

**Kurallar.** Dört tür için de geçerlidir:

- Kapı içinde sorgu, iş kuralı veya rol karşılaştırması olmaz.
- Tenant, yoldan, sorgu parametresinden, başlıktan veya gövdeden okunmaz.
- Kapı `Actor`'ı ve UoW'yu birlikte hazırlar; UoW her zaman `actor.tenant_id` ile kurulur. Servise farklı tenant'lı bir `Actor` ve UoW verilemez.
- Giren veri feature'ın In tipine, çıkan veri Out tipine karşılık gelir.
- Kapı `infra`, `bootstrap` ve modül içi import etmez.
- Kapılar birbirini import etmez.

**`http/api/`**

- Feature başına bir router dosyası vardır.
- `get_user`, oturum çerezini `auth.resolve_user`'a verir ve `user_id` alır.
- `get_actor`, oturum çerezini `auth.resolve_actor`'a verir. Use case tek sorguda oturumu, üyeliği ve kurumun durumunu okur ve `Actor` döner. Tenant seçilmemişse, üyelik yoksa veya kurum askıdaysa istek servise ulaşmaz.
- `get_uow`, `get_actor`'a bağlıdır ve o tenant'ın UoW'sunu verir.
- `middleware.py` her isteğe bir `request_id` verir ve log bağlamını kurar. Kimlik ve tenant çözmez; o iş `deps.py`'dedir.
- HTTP durumu yalnız `http/errors.py` içinde seçilir.
- Uzun iş istekte bekletilmez; use case iş kaydı bırakır, worker alır.

**`cli/`**

- Komutlar platformu işleten kişi içindir: `suspend-tenant`, `resume-tenant`.
- Komut `python -m app.main <komut>` ile çalışır.
- Tenant içinde iş yapan komut, tenant'ı argüman olarak alır, `Actor.system(tenant_id)` üretir ve o tenant'ın UoW'su ile use case'i çağırır.
- Veritabanına doğrudan yazan komut yazılmaz. Komut da çalışma rolüyle bağlanır.
- Çalıştırılan her komut, argümanlarıyla loglanır.

**`http/webhooks/`** (ihtiyaç doğunca)

- İsteğin gerçekliği ham gövde üzerinden imza ile doğrulanır; imzasız veya hatalı imzalı istek 401 döner.
- Olay kimliği tekil olarak kaydedilir (`webhook_events`, platform tablosu). Aynı olay ikinci kez gelirse uygulanmaz ve başarı dönülür.
- Tenant, sağlayıcının gönderdiği müşteri kimliği bizim kaydımızda aranarak bulunur. Bulunamazsa olay kaydedilir ve işlenmez.
- Uç hızlı döner: olayı doğrular, tenant'ı bulur, `tenant_id` taşıyan iş kaydı bırakır, 2xx döner.

**`http/ws/`** (ihtiyaç doğunca)

- Kimlik ve tenant bağlanırken çözülür. Kimliği veya tenant'ı olmayan bağlantı kabul edilmez.
- Bağlantı isteğinin `Origin` başlığı izinli adres listesiyle karşılaştırılır.
- Abonelikler tenant'a göre tutulur; yayın yalnız aynı tenant'ın bağlantılarına gider.
- İstemcinin dinlemek istediği her kayıt için `domain/access.py` sorulur.
- Oturum sona erince, üyelik kalkınca veya kullanıcı tenant değiştirince bağlantı kapatılır.

**Örnek.**

- İyi: route üç satırdır ve Mode 2 ile aynıdır. Tenant, `ActorDep` ve `UowDep` içinde çözülmüştür.

  ```python
  @router.post("/deals/{deal_id}/stage", response_model=DealOut)
  async def change_stage(deal_id: str, data: ChangeStageIn, actor: ActorDep, uow: UowDep):
      return await deals.change_stage(deal_id, data, actor, uow)
  ```

- İyi: A kurumunun üyesi B kurumuna ait bir fırsatın kimliğini isteyince cevap 404'tür. Var olmayan kayıtla aynı cevaptır.
- Kötü: `X-Tenant-ID` başlığını okuyup tenant sayan bağımlılık. İstemci başlığa istediği kurumu yazar.
- Kötü: `GET /tenants/{tenant_id}/deals` yolundaki kimliğin üyelik kontrolü yapılmadan kullanılması. Tenant yola konmaz; oturumdan gelir.

### 7. `workers` — arka plan

**Nedir.** HTTP isteğinin dışında çalışan işleri yürütür. Worker da bir kapıdır: iş kaydını alır, o işin tenant'ı için bağlamı kurar, use case'i çağırır.

**Ne zaman dokunulur.**

- İş, isteğin içinde bekletilemeyecek kadar uzunsa
- İşin belirli bir zamanda veya aralıkla çalışması gerekiyorsa
- Dış çağrının başarısız olunca yeniden denenmesi gerekiyorsa

**İçinde ne durur.** İki dosya: `loop.py` iş kaydını sahiplenir ve zamanlanmış işlerin listesini tutar; `handlers.py` işin türünü bir use case'e bağlar.

**Nasıl eklenir.** Yeni bir arka plan işi için:

1. İşi yapan use case feature'a yazılır; tek tenant için çalışır ve tekrar çalışmaya dayanıklıdır.
2. İşi başlatan use case, asıl değişiklikle aynı transaction'da `Job(tenant_id, kind, payload)` bırakır.
3. `handlers.py` içine `kind` → use case satırı eklenir.
4. Zamanlanmış işse `loop.py` içindeki listeye iş türü ve aralığı eklenir. Zamanı gelince worker her aktif tenant için bir iş kaydı bırakır.
5. Handler testi yazılır: iki kez çalıştırılır, yan etki bir kez oluşur; A tenant'ının işi B tenant'ının kaydına dokunmaz.

**Kurallar.**

- Worker iş kuralı yazmaz; yalnız use case çağırır.
- `loop.py` iş kaydını `PlatformUnitOfWork` ile sahiplenir. Handler'a o işin tenant'ı için kurulmuş `UnitOfWork` ve `Actor.system(job.tenant_id)` verilir. Handler tenant seçmez.
- Bir transaction tek tenant'a aittir. Bir tenant'taki hata diğer tenant'ın işini durdurmaz.
- Her handler tekrar çalışmaya dayanıklıdır.
- `payload` yalnız kimlik taşır; kaydın kopyasını taşımaz.
- Askıdaki veya kapalı kurumun işi çalıştırılmaz; iş kaydı bekletilir.

Ayrıntı: [Arka plan işleri](#arka-plan-işleri).

**Örnek.**

- İyi: hatırlatma zamanı gelince worker her aktif kurum için bir `send_due_reminders` işi bırakır; her iş kendi tenant kapsamında çalışır.
- Kötü: handler içinde "bütün tenant'ları gez, her biri için gönder" döngüsü tek transaction'da. Kapsam tek tenant'a yazılır; diğerleri boş döner veya döngü ortasında hata hepsini geri alır.
- Kötü: handler'ın tenant'ı `payload` içindeki bir alandan okuması. Tenant iş kaydının kendi alanıdır ve UoW ona göre kurulmuştur.

### 8. `bootstrap.py` ve `main.py` — kurulum ve giriş

**Nedir.** `bootstrap.py` somut nesnelerin kurulduğu tek yerdir. `main.py` süreçlerin başladığı tek yerdir.

**Ne zaman dokunulur.**

- Yeni bir adaptör eklenince veya biri başkasıyla değiştirilince
- Yeni bir router, komut veya süreç türü eklenince

**İçinde ne durur.** `bootstrap.py` süreç ömürlü nesneleri bir kez kurar ve değişmez bir `Runtime` nesnesinde döner: `Settings`, engine, `uow_for(tenant_id)`, `platform_uow()`, mailer, parola özetleyici.

`main.py` üç süreci başlatır:

| Süreç | Nasıl başlar | Ne yapar |
|---|---|---|
| HTTP | `uvicorn app.main:create_app --factory` | `Runtime`'ı `app.state` üzerine koyar, router'ları ekler |
| Worker | `python -m app.main worker` | `workers/loop.py`'yi çalıştırır |
| Komut | `python -m app.main suspend-tenant ...` | `interface/cli/` içindeki komutu çalıştırır |

**Nasıl eklenir.** Yeni bir adaptör için:

1. Adaptör `bootstrap.py` içinde ayarıyla birlikte kurulur ve `Runtime`'a alan olarak eklenir.
2. `main.py` (veya `http/deps.py`) onu `Runtime`'dan alır ve ihtiyacı olan use case'e parametre olarak verir.
3. `tests/conftest.py` içindeki test `Runtime`'ına sahte karşılığı eklenir.

**Kurallar.**

- `infra` ve `config`'i yalnız `bootstrap.py`, `bootstrap`'ı yalnız `main.py` import eder.
- `Runtime` servise geçirilmez. Servis yalnız ihtiyacı olan nesneyi alır.
- `create_app(runtime=None)`: `runtime` verilmezse `bootstrap` ile kurulur.
- Tek engine vardır ve çalışma rolüyle bağlanır. Sahip rolle ikinci bir engine kurulmaz.
- İstek verisi ve tenant, süreç ömürlü nesnede tutulmaz. UoW her istek ve her iş için yeniden üretilir.
- Tenant başına ayrı kurulan nesne (kurumun kendi mail hesabı gibi) süreç başında kurulmaz; tetikleyicisi oluşunca tenant kaydından okunarak istek sırasında üretilir.

**Örnek.**

- İyi: `runtime.uow_for(tenant_id)` her çağrıda yeni bir UoW döner; tenant UoW'nun içinde kalır.
- Kötü: `runtime.current_tenant = ...`. Süreç ömürlü nesneye yazılan tenant, aynı anda çalışan diğer isteğe sızar.

## Yetki

Yetki dört soruya ayrılır ve her birinin tek bir yeri vardır:

| Soru | Yeri | Başarısızsa |
|---|---|---|
| Bu istek kimden geliyor? | Kapı → `auth.resolve_user` / `auth.resolve_actor` | 401 |
| Bu kullanıcı bu kurumun üyesi mi, kurum aktif mi? | Kapı → `auth.resolve_actor` | 403 |
| Bu rol bu işi yapabilir mi? | `domain/access.py` | 403 |
| Bu kullanıcı bu kaydı görebilir mi? | `domain/access.py` ve RLS | 404 |

Kurallar:

- Bütün yetki kuralları `domain/access.py` içinde saf fonksiyon olarak durur. Kayıt alan her fonksiyon önce tenant'ı karşılaştırır:

  ```python
  def can_view_deal(actor: Actor, deal: Deal) -> bool:
      if deal.tenant_id != actor.tenant_id:
          return False
      return actor.role in _SEES_ALL or deal.owner_id == actor.user_id

  def deal_scope(actor: Actor) -> str | None:
      """Tenant içindeki sahip süzgeci. None: kurumun hepsi."""
      return None if actor.role in _SEES_ALL else actor.user_id
  ```

- `actor.role` yalnız `access.py` içinde okunur.
- Rol üyeliğe aittir. `Actor`'daki rol, o istekte okunan üyelikten gelir; oturumda saklanmaz.
- Kullanıcının göremeyeceği kayıt "bulunamadı" olarak döner. Başka tenant'ın kaydı ile var olmayan kayıt aynı cevabı verir.
- Liste, sorguda süzülür. Tenant'ı RLS, tenant içindeki kapsamı `access.deal_scope(actor)` belirler.
- Sahiplik, rol ve tenant In'den gelmez; `actor`'dan gelir.
- Atanan veya sahip yapılan kullanıcının o kurumun üyesi olduğu kontrol edilir. Başka kurumun kullanıcısına kayıt atanamaz.
- Üyelik kaldırılınca kullanıcının o tenant'ı gösteren oturumları aynı transaction'da tenant'sız hale getirilir.
- Sistemin (`Actor.system`) neyi yapabileceği de `access.py`'de yazılıdır; sistem de tenant sınırını geçemez.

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
| Girdi | `<Fiil><Kayıt>In` | `CreateDealIn`, `InviteMemberIn`, `SwitchTenantIn` |
| Liste süzgeci | `List<Kayıt>In` | `ListDealsIn` |
| Tek kayıt çıktısı | `<Kayıt>Out` | `DealOut`, `TenantOut`, `MembershipOut` |
| Liste çıktısı | `<Kayıt>ListOut` | `DealListOut` |

### In

- Yalnız istemcinin verebileceği alanları taşır. Kimlik, zaman, sahiplik, rol ve tenant In'de olmaz.
- `tenant_id` alanı taşıyan tek In `SwitchTenantIn`'dir. `features/auth/schema.py` dışındaki hiçbir şemada `tenant_id` geçmez.
- Tanımadığı alanı reddeder. Fazladan gelen `tenant_id`, `owner_id` veya `role` sessizce yutulmaz.
- Her metin alanının üst sınırı vardır.
- Biçim ve normalizasyon In'de yapılır. Var olan veriye bağlı kontrol servis ve domain işidir.
- Durum değişikliği genel güncellemeyle yapılmaz; kendi In'i ve use case'i olur.
- Var olan kaydı değiştiren In, istemcinin gördüğü `version` değerini taşır.
- Liste süzgeci de bir In'dir: `limit`, `offset`, izinli süzme ve sıralama alanları.
- Başka kayda işaret eden kimlik (`contact_id`, `assignee_id`) In'de gelebilir. Kaydın aynı tenant'ta olduğu veritabanında bileşik yabancı anahtarla, üyelik ise serviste kontrol edilir.

### Out

- Alanları tek tek yazılır. Domain kaydı veya tablo satırı doğrudan dönülmez.
- Domain kaydından `DealOut.model_validate(deal)` ile üretilir.
- Out `tenant_id` taşımaz. İstemci hangi kurumda olduğunu `GET /tenants/mine` ve oturumdan bilir.
- `password_hash`, `token_hash` ve iş kaydının iç alanları hiçbir Out'ta yer almaz.
- Üye listesi, kullanıcının yalnız o kurumda görünmesi gereken alanlarını döner (ad, e-posta, rol). Kullanıcının başka kurum üyelikleri hiçbir Out'ta yer almaz.
- Değiştirilebilir kaydın Out'u `version` taşır.
- Kimlik string'dir. Zaman UTC ve ISO 8601 biçimindedir. Para, ondalık string ve para birimi olarak döner.
- Liste nesnedir: `{"items": [...], "total": 42}`. `limit` varsayılanı 20, üst sınırı 100'dür.
- Gövdesi olmayan başarı 204 döner.

### Hata cevabı

Bütün hatalar aynı biçimde döner: `{"code": "deal_not_found", "message": "..."}`.

| `kind` | HTTP | Örnek `code` |
|---|---|---|
| `invalid` | 422 | `validation_error`, `stage_transition_not_allowed`, `invitation_invalid` |
| `unauthorized` | 401 | `session_invalid` |
| `forbidden` | 403 | `forbidden`, `tenant_not_selected`, `tenant_suspended` |
| `not_found` | 404 | `deal_not_found` |
| `conflict` | 409 | `stale_record`, `email_taken`, `last_admin` |
| beklenmeyen hata | 500 | `internal_error` |

- In doğrulama hatası da bu biçime çevrilir ve hatalı alanları ekler.
- Kayıt, giriş ve davet uçları bir e-postanın sistemde kayıtlı olup olmadığını belli etmez. `POST /auth/register` her zaman 202 döner; sonuç e-postayla bildirilir.
- Hata mesajı başka tenant'a ait bir değeri taşımaz. `email_taken` yalnız aynı kurum içindeki çakışmada döner.
- Beklenmeyen hatanın ayrıntısı loglanır; cevaba yazılmaz.
- `code` istemcinin dallandığı sabittir, değiştirilmez.

## Veri kuralları

1. **Her tablo ya tenant tablosudur ya da platform listesindedir.** Tenant tablosu [Tenant tablosunun kuralları](#tenant-tablosunun-kuralları)'na uyar.
2. **Tek transaction, tek tenant, tek karar.** Bir use case bir UoW açar. Commit'i servis verir, repo vermez. Commit'ten sonra aynı UoW kullanılmaz.
3. **Değişmez veritabanında da tutulur.** Tekillik, yabancı anahtar ve boş olamayan alan kısıt olarak yazılır. Tekillik tenant başınadır; yabancı anahtar bileşiktir. Kullanıcı e-postası (`users.email`) ve üyelik (`memberships (tenant_id, user_id)`) tekildir.
4. **Eşzamanlı değişiklik sessizce ezilmez.** Değiştirilebilir kayıt `version` taşır; satır değişmişse `StaleRecord` döner.
5. **Sayıma dayalı kural kilitle korunur.** "Son yönetici çıkarılamaz" veya "üye sınırı aşılamaz" gibi kurallar iki eşzamanlı istekte birlikte geçebilir. Servis sayımdan önce o kurumun `tenants` satırını kilitler (`uow.tenant.lock()`).
6. **Bağlı kayıt silinmez.** Başka kaydın gösterdiği kayıt arşivlenir.
7. **Özet veritabanında toplanır.** Rapor için kayıtlar belleğe çekilip toplanmaz.
8. **Yan etkinin kaydı, asıl değişiklikle aynı transaction'da yazılır.** Mail veya uzun iş gerektiren use case, aynı UoW içinde `tenant_id` taşıyan bir `Job` satırı bırakır.
9. **Dış çağrı açık transaction içinde bekletilmez.**
10. **Şema yalnız migration ile değişir** ve migration geçmişi tek uçludur. Migration sahip rolle çalışır; RLS'i kapatan, zorlamayı kaldıran veya çalışma rolüne `BYPASSRLS` veren migration yazılmaz.
11. **Tenant'ın verisi çıkarılabilir ve silinebilir.** Her tenant tablosu `tenant_id` taşıdığı için kurumun verisi tablo tablo bulunur. Kurum kapatılınca önce durumu `closed` olur; fiziksel silme ayrı bir komuttur ve tetikleyicisi vardır.

## Arka plan işleri

İlk kuyruk bir Postgres tablosudur (`jobs`). Platform tablosudur, çünkü worker bütün tenant'ların işini görmek zorundadır. Her iş kaydı `tenant_id` taşır; hiçbir tenant'a ait olmayan sistem işinde bu alan boştur.

Akış:

1. Use case, asıl değişiklikle aynı transaction'da `Job(tenant_id, kind, payload, run_at)` bırakır. `tenant_id` çağrıdan değil, UoW'nun kapsamından yazılır.
2. Worker zamanı gelen işi `PlatformUnitOfWork` ile sahiplenir: `FOR UPDATE SKIP LOCKED` ile satırı seçer, `locked_until` alanını ileri bir zamana yazar ve hemen commit eder.
3. Worker, işin tenant'ı için `runtime.uow_for(job.tenant_id)` ve `Actor.system(job.tenant_id)` üretir; `handlers.py` karşılık gelen use case'i bunlarla çağırır.
4. İş bitince satır `done` yapılır. Hata olursa `attempts` artar ve `run_at` ileri alınır. Beş denemeden sonra satır `failed` olur ve tenant kimliğiyle loglanır.
5. Worker ölürse `locked_until` süresi dolan iş yeniden sahiplenilir.

Teslim en az bir kezdir; her handler aynı işin ikinci kez gelmesine dayanmalıdır.

Zamanlanmış iş: `loop.py` içinde kısa bir liste durur (iş türü ve aralığı). Zamanı gelince worker aktif tenant'ları okur ve her biri için bir iş kaydı bırakır. İş kaydı `dedupe_key` taşır (`tür:tenant:dönem`) ve bu alan tekildir; aynı dönem için ikinci kayıt oluşmaz.

Bilinen sınırlar:

- Tek worker süreci varsayılır. İkinci süreç açılırsa iş kayıtları güvenle paylaşılır; `dedupe_key` zamanlanmış işin iki kez bırakılmasını da engeller.
- Sıra tenant'lar arasında adil değildir. Bir kurum çok sayıda iş bırakırsa diğerlerinin işi bekler. Tetikleyicisi oluşunca tenant başına eşzamanlı iş sınırı eklenir.

## Feature'lar arası iş

Feature başka feature'ı import etmez. Birden fazla kaydı ilgilendiren iş şu sırayla çözülür; ilk uyan geçerlidir:

1. **Okuma gerekiyorsa** diğer kaydın repo'su UoW üzerinden kullanılır.
2. **Diğer kayda yazmak gerekiyorsa** domain kaydı ve repo kullanılır. Diğer feature'ın servisi çağrılmaz.
3. **Aynı kural iki feature'da gerekiyorsa** kural domain'e iner.
4. **Kendi adımları olan bir yetenek gerekiyorsa** `modules/` açılır.

`features/common` veya `features/shared` açılmaz. Bu sıra tenant sınırını değiştirmez: bir use case yalnız kendi UoW'sunun tenant'ındaki kayıtlara ulaşır.

## Feature içinde bölünme

Kurallar Mode 2 ile aynıdır; ayrıntılı örnek [mode2.md](mode2.md#feature-içinde-bölünme) içindedir. Özet:

- Feature, `service.py` 300 satırı geçince veya içinde kendi kayıtları olan ikinci bir kavram oluşunca alt alanlara bölünür.
- Alt alan feature değildir; `service.py` ve `schema.py` ile yazılır, yalnız feature kökündeki ortak dosyayı import eder, kardeşini import etmez.
- Bölünen feature'ın kökünde `service.py` kalmaz. Tek seviye bölünür.
- `public.py` açılmaz; başka feature bu alanı [Feature'lar arası iş](#featurelar-arası-iş) sırasıyla kullanır.

Mode 3'te en sık bölünen feature faturalamadır. Eklenince şu kurallar geçerlidir:

- Abonelik, ödeme ve fatura kurumundur, kullanıcının değil. Tabloları tenant tablosudur.
- Plan tanımları (`plans`) bütün kurumlar için ortaktır ve platform tablosudur; salt okunur.
- "Bu plan bu özelliğe izin verir mi" ve "sınır aşıldı mı" domain kuralıdır (`plan.allows()`, `plan.limit()`); isteyen feature kendi transaction'ında sorar.
- Sınır sayımdan önce kurumun `tenants` satırı kilitlenir.
- Dış ödeme çağrısının sırası: kaydı `pending` yaz ve commit et, sağlayıcıyı tekrar anahtarıyla çağır, sonucu işle, kesin sonucu webhook'tan al. Tutar istemciden değil kayıttan okunur.
- Sağlayıcının müşteri kimliği kurum kaydına yazılır; webhook tenant'ı bu alandan bulur.

## `modules` — yetenek paketi

Baştan açılmaz. Şunların hepsi varsa açılır:

- İş, tek bir adaptör çağrısından uzun bir yetenektir
- Kendi adımları vardır
- Kendi portları veya kendi tipleri vardır
- Feature'dan ayrı test edilebilir

Biçimi:

```
modules/transcription/
├── __init__.py     # dışarıya açılan tek yüzey; __all__ ile belirtilir
├── pipeline.py     # yeteneğin adımları
├── ports.py        # yalnız bu modülün dış arayüzleri
└── types.py        # yalnız bu modülün tipleri
```

Kurallar:

- Feature yalnız paket kökünü import eder.
- Modül `domain` ve `core` kullanır. `infra`, `config`, `features`, `interface`, `workers` ve başka modül kullanmaz.
- Modül dışarıyı kendi `ports.py` dosyasıyla görür. `infra` bu portu açıkça uygular.
- Modül tenant'ı bilmez. Girdisini alır, sonucunu döner; kaydı kendi tenant kapsamındaki feature yazar.
- Modülün portu tenant'a bağlı bir kaynağa ulaşıyorsa (dosya, dış servis hesabı), adaptörü o tenant için feature'a hazır verilir. Modül tenant kimliğini gizli bir yerden okumaz.
- Yetki ve üyelik modüle girmez; feature'da kalır.
- Modül başka modülü çağırmaz. `modules/common` açılmaz. `interface` ve `workers` modülü doğrudan çağırmaz.

## Güven sınırı

- Oturum belirteci rastgele üretilir; veritabanında yalnız özeti saklanır. Özet, `domain/user.py` içindeki saf `token_hash()` fonksiyonuyla alınır. İstemciye `HttpOnly`, `Secure`, `SameSite` çerezle verilir.
- Oturumun süresi vardır. Çıkış ve kullanıcının devre dışı bırakılması oturumu siler.
- Aktif tenant oturumda durur ve yalnız `auth.switch_tenant` ile, üyelik kontrol edilerek değişir.
- Parola Argon2id ile özetlenir. Düz parola saklanmaz, loglanmaz, hiçbir Out'ta yer almaz.
- E-posta doğrulama ve davet belirteçleri rastgele üretilir, yalnız özetleri saklanır, süreleri vardır ve bir kez kullanılır.
- Davet, yalnız davet edilen e-postanın sahibi olan ve e-postası doğrulanmış kullanıcı tarafından kabul edilir.
- Başarısız giriş denemeleri sınırlanır; sayaç veritabanında tutulur.
- Dışarıdan gelen her veri In şemasında doğrulanır.
- Kimliği olmayan istek servise ulaşmaz. Tenant'ı çözülmemiş istek tenant verisine ulaşmaz. Yetki kontrolünden geçmeyen istek kayda ulaşmaz.
- Uygulama veritabanına yalnız çalışma rolüyle bağlanır.

## Bir isteğin yolu

A kurumunun satışçısı fırsat aşaması değiştirir:

```
POST /deals/abc/stage  {stage, version}
  → middleware                              request_id, log bağlamı
  → get_actor                               çerez → auth.resolve_actor
                                            oturum + üyelik + kurum durumu → Actor(user, A, sales)
  → get_uow                                 runtime.uow_for(A)
  → deals.change_stage
    → UoW açılır                            set_config('app.tenant_id', A, true)
    → uow.deals.get                         RLS: yalnız A'nın satırları
    → access.can_view_deal    değilse DealNotFound → 404
    → access.can_change_deal  değilse Forbidden    → 403
    → deal.move_to            izinsiz geçişse      → 422
    → save(expected_version)  satır değişmişse     → 409
    → commit
  → DealOut
```

A kurumunun üyesi B kurumunun fırsatını ister:

```
GET /deals/b-id
  → get_actor → Actor(user, A, ...)
  → deals.get
    → uow.deals.get(b-id)                   RLS satırı vermez → None
    → DealNotFound → 404                    var olmayan kayıtla aynı cevap
```

İki kuruma üye kullanıcı kurum değiştirir:

```
POST /auth/switch-tenant  {tenant_id: B}
  → get_user                                çerez → auth.resolve_user → user_id
  → auth.switch_tenant(data, user_id, platform_uow)
    → uow.memberships.get(user_id, B)       yoksa Forbidden → 403
    → oturumun tenant'ı B yapılır, commit
  → 204
```

Görev hatırlatması:

```
workers/loop.py  (her 5 dakikada)
  → platform_uow: aktif kurumlar okunur
  → her kurum için Job(tenant, "send_due_reminders", dedupe_key) bırakılır

workers/loop.py  (iş sahiplenilince)
  → uow_for(job.tenant_id), Actor.system(job.tenant_id)
  → tasks.send_due_reminders
    → o kurumun vadesi gelmiş, hatırlatılmamış görevleri
    → her biri için: mail gönder, reminded_at yaz, commit
```

## Senaryolar: hangi iş hangi dosyalara dokunur

Sık gelen işlerin dokunduğu yerler, yazılma sırasıyla. Listede olmayan bir katmana dokunmak gerekiyorsa önce durup neden gerektiği sorulur. Her iş `scripts/check.sh` ile biter.

| Senaryo | Dokunulan yerler, sırayla | Dikkat |
|---|---|---|
| **Yeni tenant tablosu ve feature** (kayıtlara not düşme) | `domain/note.py` (`tenant_id` ile), `domain/ports.py`, `domain/access.py` → `models/note.py`, `repos/note.py`, `uow.py` → migration (RLS, bileşik anahtar, tekillik) → `features/notes/` → router, `main.py` → testler, `tests/isolation/` satırı | RLS tabloyla aynı migration'da gelir. Katalog testi unutulanı yakalar. |
| **Kayda alan eklemek** | `domain/<kayıt>.py` → model ve çevirisi → migration → `schema.py` | In'e ve Out'a ekleme ayrı karardır. Tekil bir alansa tekillik tenant başınadır. |
| **Var olan feature'a yeni iş** | `domain/` (kural) → `domain/access.py` → `schema.py` → `service.py` → router → testler | Testlere "başka tenant'tan erişim 404" eklenir. |
| **Yetkiyi değiştirmek veya rol eklemek** | `domain/membership.py` (`Role`) → `domain/access.py` → `tests/rules/test_access.py` | Başka dosya değişmemelidir. |
| **Kuruma özel ayar** (kurumun para birimi) | `domain/tenant.py` → model, migration → `tenants.get` / `tenants.update` → okuyan use case `uow.tenant.get()` ile alır | Ayar `config`'e veya koda kurum kimliğiyle yazılmaz. |
| **Plan sınırı** (planda en çok 5 üye) | `domain/` (`plan.limit()`) → `members.invite` içinde kilit, sayım, kural | Sayımdan önce `tenants` satırı kilitlenir. |
| **Yeni dış servis** (SMS) | `domain/ports.py` → `infra/sms/` → `config`, `.env.example` → `bootstrap.py` → use case'e parametre → sahte | Kurumun kendi hesabı kullanılacaksa hesap bilgisi tenant kaydında şifreli durur; bu ayrı bir tetikleyicidir. |
| **Uzun iş** (fırsatları dosyaya aktarma) | `features/exports/` → `Job` → `workers/handlers.py` → `infra/storage/` → handler testi | Dosya yolu tenant kimliğiyle başlar; indirme use case üzerinden ve yetkiyle verilir. |
| **Zamanlanmış iş** (haftalık özet) | Tek tenant için use case → `workers/loop.py` listesi → handler testi | Worker her kurum için ayrı iş bırakır; use case bütün kurumları gezmez. |
| **Başka feature'ın kaydına yazmak** | İşi başlatan servis içinde domain kaydını kur, `uow.<repo>.add` ile yaz | Diğer servis çağrılmaz. |
| **Üyenin kurumdan çıkarılması** | `members.remove`: kilit, son yönetici kuralı, üyelik silme, oturumları tenant'sız yapma, kayıtların devri | Çıkarılan üyenin sahip olduğu kayıtlar sahipsiz bırakılmaz; devredilecek üye In'de gelir. |
| **Kurumu askıya alma** | `interface/cli/tenants.py` → `tenants.suspend` | Askıdaki kurumun üyeleri 403 `tenant_suspended` alır; işleri bekletilir; verisi durur. |
| **Parola sıfırlama** | `auth.request_password_reset`, `auth.reset_password` → açık uç listesi → testler | İstek ucu her zaman aynı cevabı döner. Sıfırlama bütün oturumları siler. |
| **Dış sistem bizi çağırıyor** | `interface/http/webhooks/` → tenant'ı bulan ve olayı işleyen use case → `Job` → handler | Tenant gövdeden değil, bizim kaydımızdan bulunur. |
| **Canlı güncelleme** | `interface/http/ws/` → dinleme için `domain/access.py` | Yayın tenant sınırını geçmez. |
| **Kurumun verisini dışa verme veya silme** | Komut → her tenant tablosu için tenant kapsamında okuma veya silme | Tablolar katalogdan sayılır; elle tutulan liste eksik kalır. |

## Ne zaman ne eklenir

Parça, tetikleyicisi gerçekleşince eklenir. Eşikler varsayılandır; proje kendi sayısını yazabilir.

| Parça | Tetikleyici |
|---|---|
| Feature'da `errors.py` | `service.py` içindeki hata sınıfı beşi geçince |
| Feature'da `rules.py` | Yalnız o feature'a ait saf karar ikinci kez kullanılınca |
| Feature'da alt alan | `service.py` 300 satırı geçince veya feature içinde ikinci bir kavram oluşunca |
| `domain/access/` ve `domain/ports/` paketi | İlgili dosya 300 satırı geçince |
| Sahte UoW ve ayrı servis testleri | API testleri yerelde üç dakikayı geçince |
| `features/billing/`, `infra/payments/`, `plans` tablosu | Ürün ücretlendirilince |
| Plan sınırları | İlk sınırlı plan satılınca |
| `interface/http/webhooks/` | Bir dış sistem bizi çağırınca |
| `interface/http/ws/` | Ekranın yenilemeden güncellenmesi gerekince |
| `infra/storage/` | Dosya saklanınca |
| `infra/cache/` | Ölçülen bir sorgu, indeksle çözülemeyince |
| `modules/` | Yukarıdaki dört koşulun hepsi sağlanınca |
| Tenant başına istek sınırı | Bir kurumun trafiği diğerlerini ölçülebilir biçimde yavaşlatınca |
| Tenant başına eşzamanlı iş sınırı | Bir kurumun işleri diğerlerinin işini ölçülebilir biçimde bekletince |
| Değişiklik geçmişi tablosu | "Kim neyi ne zaman değiştirdi" bir ürün ihtiyacı veya sözleşme şartı olunca |
| Platform çalışanının müşteri verisine erişimi | Destek ekibi müşteri adına bakmak zorunda kalınca. Süreli, kayıt altına alınan ve kurumun görebildiği bir erişim olarak tasarlanır. |
| Kurumun kendi adresi (alt alan adı) | Müşteri bunu isteyince. Adres yalnız giriş ekranını seçer; tenant yine oturumdan ve üyelikten gelir. |
| Kurumsal giriş (SSO) | Bir müşteri sözleşmede şart koşunca |
| Kurum verisinin fiziksel silinmesi | İlk silme talebi gelince veya yasal süre dolunca |
| Müşteriye ayrı veritabanı | Bir müşteri sözleşmede fiziksel ayrım şart koşunca. O müşteri için Mode 2 kurulumu açılır. |
| İkinci worker süreci | Bekleyen iş, tek süreçle eritilemeyince |
| Ayrı kuyruk teknolojisi | `jobs` tablosu ölçülen yükü taşımayınca |
| Okuma kopyası | Ölçülen okuma yükü tek veritabanını zorlayınca. Kopyada da aynı roller ve RLS geçerlidir. |

Yüksek trafik ayrı bir mimari mod değildir. Katmanlar ve tenant sınırı aynı kalır.

## Mode 2'den gelirken

Klasör adları ve import yönü değişmez. Yapılacaklar:

| Mode 2 | Mode 3 |
|---|---|
| Bütün veri tek kurumun | `Tenant` kaydı; her iş tablosuna `tenant_id` |
| `User.role` | `Membership(tenant_id, user_id, role)`; rol üyelikte |
| `Actor(user_id, role)` | `Actor(user_id, tenant_id, role)`; `Actor.system(tenant_id)` |
| Tek `UnitOfWork` | Tenant kapsamlı `UnitOfWork` ve `PlatformUnitOfWork` |
| Tek veritabanı rolü | Sahip rol (migration) ve çalışma rolü (uygulama) |
| Uygulama süzgeci | Uygulama yetkisi ve RLS |
| Tekillik ve yabancı anahtar | Tenant başına tekillik; bileşik yabancı anahtar |
| `features/users` | `features/tenants` ve `features/members` |
| İlk kullanıcı komutla açılır | Kullanıcı kendisi kaydolur ve kurumunu açar |
| Açık ve kapalı uç | Açık, kullanıcı ve tenant düzeyi |
| `Job` | `Job.tenant_id`; worker her işi kendi tenant'ında çalıştırır |
| Log | `core/log.py` ve `interface/http/middleware.py`; her satır `request_id`, `tenant_id`, `user_id` taşır |
| Zamanlanmış iş bir kez çalışır | Her kurum için ayrı iş kaydı |
| `tests/rules`, `api`, `workers`, `cli` | `tests/isolation/` eklenir; testler çalışma rolüyle bağlanır |

Var olan veriyi taşırken sıra şöyledir: `tenants` tablosu ve tek bir kurum kaydı açılır; her tabloya `tenant_id` boş olabilir olarak eklenir ve o kurumla doldurulur; sütun zorunlu yapılır; tekillik ve yabancı anahtarlar tenant'lı hale getirilir; en son RLS açılır ve zorlanır.

Feature kalıbı, In/Out standardı, yetkinin `access.py`'de durması, sürüm kontrolü ve iş kaydı aynen kalır.

## Test

Beş katman:

- **`tests/rules/`** — saf domain kuralları ve yetki tablosu. Veritabanı ve ağ yok.
- **`tests/isolation/`** — tenant izolasyonu. Gerçek PostgreSQL, çalışma rolü.
- **`tests/api/`** — `create_app(runtime)` ile kurulan uygulamaya HTTP üzerinden, gerçek PostgreSQL ve sahte mailer ile.
- **`tests/workers/`** — handler'lar gerçek PostgreSQL ve sahte mailer ile.
- **`tests/cli/`** — komutlar gerçek PostgreSQL ile.

Bütün testler çalışma rolüyle bağlanır ve SQLite kullanılmaz. Test verisi use case'ler veya tenant kapsamlı UoW ile yazılır. Test düzeneği her zaman en az iki kurum kurar.

İzolasyon testleri (`tests/isolation/`):

- **Katalog:** platform listesinde olmayan her tabloda RLS açık ve zorlanmıştır, en az bir politika vardır. Platform listesindeki her tablo gerçekten vardır.
- **Rol:** uygulamanın bağlandığı rol süper kullanıcı değildir, `BYPASSRLS` taşımaz ve hiçbir tablonun sahibi değildir.
- **Veritabanı**, her tenant tablosu için:
  - Kapsam yokken sıfır satır döner
  - A kapsamında yalnız A'nın satırları görünür
  - A kapsamında B adına satır yazılamaz
  - A kapsamında B'nin satırı güncellenemez ve silinemez
  - A'nın kaydı B'nin kaydına yabancı anahtarla bağlanamaz
- **Kapsamın sızmaması:** A kapsamında commit edilen bağlantı havuza döner; aynı bağlantıda kapsamsız sorgu sıfır satır döner.
- **API:** A kurumunun üyesi, B kurumunun her kayıt türü için tekil okuma, güncelleme ve silme isteğinde 404 alır; listelerde B'nin kaydını görmez.

Her zaman yazılan diğer testler:

- **Yetki tablosu:** `access.py` içindeki her fonksiyon, her rol için bir satır ve "başka kurumun kaydı" için bir satır
- **Uç düzeyi taraması:** bütün route'lar gezilir. Açık listede olmayan her biri oturumsuz 401 döner; kullanıcı listesinde de olmayan her biri tenant'sız oturumla 403 döner.
- Üyeliği kaldırılan kullanıcı bir sonraki istekte 403 alır
- Askıdaki kurumun üyesi 403 `tenant_suspended` alır
- Kurumun son yöneticisi çıkarılamaz; iki eşzamanlı istekte de
- Başka kurumun kullanıcısına kayıt atanamaz
- Davet yalnız davet edilen e-postanın sahibi tarafından, bir kez ve süresi içinde kabul edilir
- In, tanımadığı alanı reddeder; `tenant_id`, `owner_id` ve `role` gövdeden kabul edilmez
- Hiçbir cevapta `password_hash`, `token_hash` ve `tenant_id` yer almaz
- Kayıt ve giriş uçları e-postanın kayıtlı olup olmadığını belli etmez
- Eski `version` ile güncelleme 409 döner
- Her handler iki kez çalıştırılır; yan etki bir kez oluşur
- A kurumunun işi B kurumunun kaydına dokunmaz
- Zamanlanmış iş aynı dönem için bir kurumda bir kez bırakılır

## Denetim

Kurallar okunarak değil, çalıştırılarak denetlenir. Hepsi CI'da koşar; biri kırılırsa değişiklik birleştirilmez.

Her kuralın denetlendiği bir yer vardır:

| Kural türü | Nasıl denetlenir | Nerede durur |
|---|---|---|
| Import yönü, feature izolasyonu, framework yasağı | `import-linter` sözleşmesi | `backend/pyproject.toml` |
| Her tabloda RLS veya platform listesi | Test: veritabanı kataloğu okunur | `tests/isolation/test_rls_catalog.py` |
| Çalışma rolünün yetkisi | Test | `tests/isolation/test_db_role.py` |
| Okuma, yazma ve yabancı anahtar izolasyonu; kapsamın sızmaması | Test | `tests/isolation/test_tenant_tables.py` |
| API üzerinden tenant izolasyonu | Test | `tests/isolation/test_api_isolation.py` |
| Tenant ayarının tek yerde yazılması, `PlatformUnitOfWork` kullanan yerler, şemada `tenant_id`, `ContextVar`, RLS'i gevşeten migration | Metin araması | `backend/scripts/check.sh` |
| Açılmayan adlar, ortam değişkeni, HTTP durumu, şema tabanı, rolün okunduğu yer, commit yeri, servisin servisi import etmesi | Metin araması | `backend/scripts/check.sh` |
| Migration geçmişi tek uçlu | `alembic heads` | `backend/scripts/check.sh` |
| Uç düzeyleri: açık, kullanıcı, tenant | Test: bütün route'lar gezilir | `tests/api/test_routes_closed.py` |
| Yetki tablosu: her fonksiyon, her rol, başka kurum | Test | `tests/rules/test_access.py` |
| In/Out sözleşmesi, gizli alan, hata biçimi | Test | `tests/api/test_contract.py` |
| Handler'ın tekrara dayanıklılığı ve tenant bağlamı | Test | `tests/workers/` |
| Tekillik, bileşik yabancı anahtar, boş olamayan alan | Kısıt | `infra/database/migrations/` |

Makineyle denetlenemeyenler incelemede bakılır:

- Yeni tablo platform listesine eklendiyse, tenant bilinmeden okunması gerçekten gerekiyor mu?
- Yeni use case `PlatformUnitOfWork` alıyorsa nedeni yazılmış mı?
- Tenant tabloları arasındaki her yabancı anahtar bileşik mi; her tekillik tenant'lı mı?
- Tenant içindeki her use case `actor` alıyor ve ilk iş yetkiyi kontrol ediyor mu?
- Atanan veya sahip yapılan kullanıcının üyeliği kontrol ediliyor mu?
- Sayıma dayalı kuralda kurumun satırı kilitleniyor mu?
- Dosya yolu, cache anahtarı veya dış servis kaydı tenant kimliğiyle başlıyor mu?
- Hata mesajına veya loga başka kurumun verisi yazılıyor mu?
- Liste sorguda mı süzülüyor, yoksa bellekte mi?
- Bir feature, başka feature'ın kuralını kopyalamış mı?
- Dış çağrı açık transaction içinde mi bekliyor?
- Tetikleyicisi oluşmamış bir dosya veya klasör açılmış mı?

Import yönü `import-linter` ile, `backend/pyproject.toml` içinde. Sözleşmeler Mode 2 ile aynıdır:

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
    "domain",
    "core",
]

[[tool.importlinter.contracts]]
name = "Feature'lar birbirini görmez"
type = "independence"
modules = ["app.features.*"]

[[tool.importlinter.contracts]]
name = "infra ve config yalnız bootstrap'tan kurulur"
type = "forbidden"
source_modules = ["app.interface", "app.workers", "app.features", "app.domain", "app.core"]
forbidden_modules = ["app.infra", "app.config"]

[[tool.importlinter.contracts]]
name = "infra config görmez"
type = "forbidden"
source_modules = ["app.infra"]
forbidden_modules = ["app.config"]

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
name = "veritabanı kütüphanesi infra dışına çıkmaz"
type = "forbidden"
source_modules = ["app.features", "app.interface", "app.workers"]
forbidden_modules = ["sqlalchemy"]
```

Bir feature alt alanlara bölününce o feature için alt alanları adlarıyla sayan bir `independence` sözleşmesi eklenir. `modules/` açılınca iki sözleşme eklenir: modüller arası `independence` ve `app.modules` kaynağından `app.config` yasağı.

Çalıştırma: `lint-imports`.

Katalog denetiminin sorgusu şudur; sonuç boş olmalıdır:

```sql
SELECT c.relname
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relkind = 'r'
  AND c.relname <> ALL (:platform_tablolari)
  AND (NOT c.relrowsecurity
       OR NOT c.relforcerowsecurity
       OR NOT EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid));
```

Bütün denetimler tek dosyadadır: `backend/scripts/check.sh`. Yazan kişi veya ajan işi bitirmeden önce bunu çalıştırır; CI aynı dosyayı çağırır.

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

# Tenant izolasyonu
none "tenant ayarı uow.py dışında yazılıyor veya okunuyor" \
  py "set_config|app\.tenant_id|current_setting" src/app --exclude=uow.py --exclude-dir=migrations
none "PlatformUnitOfWork izinli feature'lar dışında kullanılıyor" \
  py "PlatformUnitOfWork" src/app/features \
    --exclude-dir=auth --exclude-dir=tenants --exclude-dir=members
none "PlatformUnitOfWork worker'da loop.py dışında kullanılıyor" \
  py "PlatformUnitOfWork|platform_uow" src/app/workers --exclude=loop.py
none "tenant_id auth dışındaki bir şemada geçiyor" \
  grep -rnE --include='schema.py' --exclude-dir=auth "tenant_id" src/app/features
none "ContextVar core/log.py dışında kullanılıyor" \
  py "ContextVar|contextvars" src/app --exclude=log.py
none "RLS'i gevşeten ifade var" \
  py -i "BYPASSRLS|DISABLE ROW LEVEL SECURITY|NO FORCE ROW LEVEL SECURITY" src/app

# Mode 2 ile ortak kurallar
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
  py "\.commit\(" src/app/infra/database/repos src/app/interface
none "servis başka servisi import ediyor" \
  py '^[[:space:]]*(from|import)[[:space:]].*[^a-zA-Z_]service([^a-zA-Z_]|$)' src/app/features
none "infra modülün port dışı dosyasını görüyor" \
  bash -c 'grep -rnE --include="*.py" "from app\.modules" src/app/infra | grep -vE "\.ports import"'

if [ "$(alembic heads | wc -l)" -ne 1 ]; then
  echo "İHLAL: migration geçmişi tek uçlu değil"; fail=1
fi

[ "$fail" -eq 0 ] || exit 1
pytest
```

Betik yalnız `grep` ve `find` kullanır. Bir arama çalışamazsa sessizce geçmez, hata sayılır.

`PlatformUnitOfWork` kullanabilen feature'ların listesi bu betikte durur. Listeye ad eklemek, o feature'a tenant sınırının dışında çalışma izni vermektir ve incelemede ayrıca sorulur.

Yeni bir kural eklenince önce bu tabloya ve betiğe yazılır. Makineyle denetlenemeyen kural, incelemede bakılacaklar listesine eklenir; belgede öylece bırakılmaz.

## Bilinen sınırlar

- **Platform tablolarında veritabanı kapısı yoktur.** `users`, `sessions`, `tenants`, `memberships`, `invitations` ve `jobs` RLS taşımaz. Koruma repo kuralları ve API izolasyon testidir. Liste bu yüzden kısa tutulur.
- **Liste sorgularında tenant süzgeci yalnız RLS'tir.** Repo ikinci bir süzgeç yazmaz. Bu yüzden katalog ve rol testleri zorunludur; biri kaldırılırsa izolasyonun kanıtı kalmaz.
- **Bütün kurumlar aynı veritabanını ve aynı worker'ı paylaşır.** Bir kurumun yükü diğerlerini etkileyebilir. Sınırlar ölçülünce eklenir.
- **Migration bütün kurumları aynı anda etkiler.** Kuruma göre aşamalı şema değişikliği yoktur.

---

Mode 3'ün özü: bir ürün, birçok kurum, üç kapı. Kimlik ve üyelik kapıda çözülür, yetki tek dosyada durur, veritabanı her satırı tenant'a göre süzer. Tenant kapsamı tek yerde yazılır ve servis onu seçemez. Her iş tek tenant'ın transaction'ında çalışır. Feature'lar birbirini görmez; tetikleyicisi oluşmayan parça yazılmaz.

---

## Örnek dosya ağacı

CRM SaaS örneğinin ilk çalışan sürümünde `backend/` altı şöyle görünür. Burada olmayan dosya, tetikleyicisi oluşmadan açılmaz.

```
backend/
├── pyproject.toml                       # bağımlılıklar, import-linter sözleşmeleri, test ayarı
├── alembic.ini
├── scripts/
│   └── check.sh                         # bütün mimari denetimler ve testler; tek komut
├── .env.example
│
├── src/
│   └── app/
│       ├── __init__.py
│       ├── main.py                      # create_app(runtime=None); worker ve komut başlatma
│       ├── bootstrap.py                 # build_runtime(settings) → Runtime
│       │
│       ├── config/
│       │   ├── __init__.py
│       │   └── settings.py              # database_url, smtp_*, from_email, app_url, session_hours,
│       │                                # invitation_hours, worker_poll_seconds, log_level
│       │
│       ├── core/
│       │   ├── __init__.py
│       │   ├── ids.py                   # new_id()
│       │   ├── clock.py                 # utcnow()
│       │   ├── errors.py                # AppError(code, kind), Forbidden, Unauthorized, StaleRecord
│       │   ├── schema.py                # InModel, OutModel
│       │   ├── actor.py                 # Actor(user_id, tenant_id, role), Actor.system(tenant_id)
│       │   └── log.py                   # log kurulumu; request_id, tenant_id, user_id bağlamı
│       │
│       ├── domain/
│       │   ├── __init__.py
│       │   ├── tenant.py                # Tenant, TenantStatus, suspend(), resume()
│       │   ├── user.py                  # User, Session, token_hash()
│       │   ├── membership.py            # Membership, Role, Invitation, son yönetici kuralı
│       │   ├── contact.py               # Contact, archive()
│       │   ├── deal.py                  # Deal, Stage, geçiş tablosu, move_to(), StageTotal
│       │   ├── task.py                  # Task, assign(), complete()
│       │   ├── job.py                   # Job, JobStatus
│       │   ├── access.py                # can_view_deal, can_change_deal, deal_scope,
│       │   │                            # can_manage_members, can_view_reports, ...
│       │   └── ports.py                 # UnitOfWork, PlatformUnitOfWork, *Repository,
│       │                                # Mailer, PasswordHasher
│       │
│       ├── infra/
│       │   ├── __init__.py
│       │   ├── database/
│       │   │   ├── __init__.py
│       │   │   ├── engine.py            # make_engine(url), session fabrikası
│       │   │   ├── uow.py               # SqlUnitOfWork (tenant kapsamını yazar),
│       │   │   │                        # SqlPlatformUnitOfWork
│       │   │   ├── models/
│       │   │   │   ├── __init__.py
│       │   │   │   ├── tenant.py        # platform tablosu
│       │   │   │   ├── user.py          # UserRow, SessionRow; platform tabloları
│       │   │   │   ├── membership.py    # MembershipRow, InvitationRow; platform tabloları
│       │   │   │   ├── job.py           # platform tablosu
│       │   │   │   ├── contact.py       # tenant tablosu
│       │   │   │   ├── deal.py          # tenant tablosu
│       │   │   │   └── task.py          # tenant tablosu
│       │   │   ├── repos/
│       │   │   │   ├── __init__.py
│       │   │   │   ├── tenant.py        # get, lock, list_active, save
│       │   │   │   ├── user.py          # by_email, get; oturum: by_token_hash, add, delete
│       │   │   │   ├── membership.py    # get(user_id, tenant_id), for_user, tenant'a bağlı list;
│       │   │   │   │                    # davet: by_token_hash, add, save
│       │   │   │   ├── job.py           # add, claim(now, lease), mark_done, mark_failed
│       │   │   │   ├── contact.py
│       │   │   │   ├── deal.py          # get, save(expected_version), list(owner_id), totals_by_stage
│       │   │   │   └── task.py
│       │   │   └── migrations/
│       │   │       ├── env.py
│       │   │       └── versions/
│       │   │           └── 0001_init.py # tablolar, kısıtlar, RLS, politikalar, çalışma rolü yetkileri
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
│       │   │   ├── schema.py            # RegisterIn, VerifyEmailIn, LoginIn, SwitchTenantIn, SessionOut
│       │   │   └── service.py           # register, verify_email, login, logout,
│       │   │                            # resolve_user, resolve_actor, switch_tenant
│       │   ├── tenants/
│       │   │   ├── __init__.py
│       │   │   ├── schema.py            # CreateTenantIn, RenameTenantIn, TenantOut, TenantListOut
│       │   │   └── service.py           # create, list_mine, get, rename, suspend, resume
│       │   ├── members/
│       │   │   ├── __init__.py
│       │   │   ├── schema.py            # InviteMemberIn, AcceptInvitationIn, SetRoleIn, RemoveMemberIn,
│       │   │   │                        # MembershipOut, MemberListOut
│       │   │   └── service.py           # invite, accept_invitation, list, set_role, remove
│       │   ├── contacts/
│       │   │   ├── __init__.py
│       │   │   ├── schema.py
│       │   │   └── service.py           # create, update, archive, get, list
│       │   ├── deals/
│       │   │   ├── __init__.py
│       │   │   ├── schema.py
│       │   │   └── service.py           # create, change_stage, reassign, get, list
│       │   ├── tasks/
│       │   │   ├── __init__.py
│       │   │   ├── schema.py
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
│       │   │   ├── deps.py              # get_user, get_actor, get_uow, get_platform_uow;
│       │   │   │                        # açık ve kullanıcı düzeyi uç listeleri
│       │   │   ├── errors.py            # AppError.kind → HTTP durumu; doğrulama hatası çevirisi
│       │   │   ├── middleware.py        # request_id, log bağlamı
│       │   │   └── api/
│       │   │       ├── __init__.py
│       │   │       ├── auth.py
│       │   │       ├── tenants.py
│       │   │       ├── members.py
│       │   │       ├── contacts.py
│       │   │       ├── deals.py
│       │   │       ├── tasks.py
│       │   │       └── reports.py
│       │   └── cli/
│       │       ├── __init__.py
│       │       ├── app.py               # komut listesi ve argüman ayrıştırma
│       │       └── tenants.py           # suspend-tenant, resume-tenant
│       │
│       └── workers/
│           ├── __init__.py
│           ├── loop.py                  # işi sahiplen, tenant bağlamını kur, çalıştır, işaretle;
│           │                            # zamanlanmış işleri kurum başına bırak
│           └── handlers.py              # kind → use case
│
└── tests/
    ├── conftest.py                      # çalışma rolüyle test veritabanı, Runtime (sahte mailer),
    │                                    # iki kurum ve üyeleri
    ├── rules/
    │   ├── test_access.py               # yetki tablosu: her fonksiyon, her rol, başka kurum
    │   ├── test_membership.py           # son yönetici, davetin kullanılabilirliği
    │   ├── test_deal.py                 # aşama geçişleri
    │   └── test_task.py
    ├── isolation/
    │   ├── test_rls_catalog.py          # platform tablosu listesi; diğer her tabloda zorlanmış RLS
    │   ├── test_db_role.py              # süper kullanıcı değil, BYPASSRLS yok, tablo sahibi değil
    │   ├── test_tenant_tables.py        # tablo başına: okuma, yazma, yabancı anahtar; kapsam sızmaz
    │   └── test_api_isolation.py        # A üyesi B'nin her kayıt türünde 404; listede yok
    ├── api/
    │   ├── test_routes_closed.py        # uç düzeyleri: açık, kullanıcı, tenant
    │   ├── test_contract.py             # fazla alan reddi, hata biçimi, cevapta gizli alan yok
    │   ├── test_auth.py                 # kayıt, doğrulama, giriş, kurum değiştirme
    │   ├── test_tenants.py
    │   ├── test_members.py              # davet, kabul, rol, çıkarma, son yönetici
    │   ├── test_contacts.py
    │   ├── test_deals.py
    │   ├── test_tasks.py
    │   └── test_reports.py
    ├── workers/
    │   ├── test_loop.py                 # sahiplenme, yeniden alma, kurum başına iş, dedupe
    │   └── test_handlers.py             # her handler iki kez; A'nın işi B'ye dokunmaz
    └── cli/
        └── test_tenants.py              # askıya alma: üyeler 403 alır, işler bekler
```

Sayım: `__init__.py` ve migration dosyaları hariç 64 uygulama dosyası, 21 test dosyası.

### İhtiyaç doğunca eklenenler

Aşağıdakiler ilk sürümde yoktur. Tetikleyicisi oluşunca tam olarak bu yerlere ve bu dosya adlarıyla eklenir. Örnek: ürün ücretlendirilir, ödeme sağlayıcısı webhook gönderir, dosya saklanır.

```
backend/src/app/
├── domain/
│   ├── plan.py                          # Plan, allows(), limit()
│   └── subscription.py                  # Subscription, Payment, Invoice
│
├── features/
│   └── billing/                         # alt alanlara bölünmüş feature
│       ├── schema.py
│       ├── charging.py
│       ├── subscriptions/               # service.py, schema.py
│       ├── payments/                    # service.py, schema.py
│       └── invoices/                    # service.py, schema.py
│
├── infra/
│   ├── payments/
│   │   └── provider.py                  # ödeme sağlayıcısı istemcisi
│   ├── security/
│   │   └── signatures.py                # webhook imza doğrulayıcı
│   ├── storage/
│   │   └── objects.py                   # dosya saklama; yol tenant kimliğiyle başlar
│   └── database/
│       ├── models/  repos/              # plan (platform, salt okunur), subscription, payment,
│       │                                # invoice (tenant), webhook_event (platform)
│       └── migrations/versions/
│
├── interface/
│   └── http/
│       ├── api/billing/                 # alt alan başına router dosyası
│       ├── webhooks/
│       │   ├── deps.py                  # imza doğrulama, olay kimliğinin tekilliği
│       │   └── payments.py              # tenant'ı kayıttan bulur, iş kaydı bırakır
│       └── ws/
│           ├── deps.py                  # bağlanırken Actor, Origin kontrolü
│           ├── hub.py                   # bağlantılar ve abonelikler, tenant'a göre
│           └── deals.py
│
└── modules/
    └── <yetenek>/                       # __init__.py, pipeline.py, ports.py, types.py

backend/tests/
├── api/
│   ├── billing/
│   ├── test_webhooks.py                 # imzasız 401; tekrar gelen olay bir kez; tenant kayıttan
│   └── test_ws.py                       # kimliksiz ret; yayın başka kuruma gitmez
├── isolation/                           # yeni tenant tabloları için satırlar
└── modules/
```

Faturalama eklenince `billing`, `scripts/check.sh` içindeki `PlatformUnitOfWork` izinli listesine eklenir, çünkü webhook olayı tenant bilinmeden gelir. `webhook_events` ve `plans` de platform tablosu listesine eklenir.

Bu ağaçlarda hiç olmayanlar: feature içinde `deps.py`, `errors.py`, `rules.py`, `ports.py`; ayrı `authorization` feature'ı; `bootstrap/` klasörü; `core/tenant.py`; sahte UoW. Bunların tetikleyicisi [Ne zaman ne eklenir](#ne-zaman-ne-eklenir) tablosundadır veya hiç açılmazlar.
