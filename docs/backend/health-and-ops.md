# İşletme: sağlık uçları, loglama ve veritabanı göçleri

Bu belge canlı bir backend'in işletme tarafını anlatır: `/health/live` ve `/health/ready` uçları ve 503 davranışı (`READY_TIMEOUT`, `Container.OPTIONAL`), düzgün kapanma ve eşzamanlılık, loglama kuralları ve veritabanı göçlerinin kuralları (MG uyarısı dahil). Servisi bir orkestratörün (Docker Compose, Kubernetes) arkasında çalıştıracak, log ve metrik kuracak ya da göç yazacak geliştirici okumalıdır. Dağıtım dosyaları için [../deploy/overview.md](../deploy/overview.md), kiracı ayrımı ve RLS göçleri için [tenancy.md](tenancy.md), kural kodları için [rules.md](rules.md) belgelerine bakın.

## Sağlık uçları

`interface/http/server.py` iki uç açar. İskelette gelirler, akış değildirler (akış dosyası yazılmaz).

| Uç | Soru | Bağımlılık denetler mi | Orkestratör ne yapar |
|---|---|---|---|
| `GET /health/live` | Süreç ayakta mı? | Hayır | Yanıt vermezse süreci yeniden başlatır |
| `GET /health/ready` | Trafik alabilir mi? | Evet (`Container.ready()`) | `503` verirse trafiği o kopyaya yönlendirmez |

İkisini ayırmanın nedeni: veritabanı bir an erişilemezse süreci yeniden başlatmak durumu düzeltmez, yalnız trafiği o kopyadan çekmek gerekir. `live` bu yüzden bağımlılığa bakmaz.

### /health/ready nasıl karar verir

`ready`, `Container.ready()` çağırır. Bu metot her dış bağımlılık için `ad -> ulaşılabilir mi` sözlüğü döner ve her denetim kısa zaman aşımıyla yapılmalıdır. İskelet (`bootstrap.py`):

```python
@dataclass
class Container:
    settings: Settings
    OPTIONAL: ClassVar[frozenset[str]] = frozenset()

    async def ready(self) -> dict[str, bool]:
        """ad -> ulaşılabilir mi. İstemci eklendikçe buraya satır eklenir."""
        return {}
```

İstemci eklenince metoda bir satır eklenir:

```python
async def ready(self) -> dict[str, bool]:
    return {
        "database": await self.db.ping(),
        "email": await self.email.ping(),
    }
```

Karar kuralı:

1. Bütün bağımlılıklar `True` ise `200`, gövdede `{"ok": true, "checks": {...}}`.
2. `Container.OPTIONAL` içinde **olmayan** bir bağımlılık `False` ise `503`.
3. `OPTIONAL` içindeki bağımlılıklar raporlanır ama durumu etkilemez (`200`).
4. `Container.ready()` istisna fırlatırsa ya da `READY_TIMEOUT` içinde bitmezse `503` ve `{"ok": false, "checks": {"ready": false}}`. Önceden bu durum `500` ya da sonsuz bekleme idi; asılı bir denetim artık orkestratörü bekletmez.

`READY_TIMEOUT` `interface/http/server.py` içinde bir modül sabitidir (varsayılan `2.0` saniye); hazırlık denetiminin toplam üst süresidir. `Container.OPTIONAL`, `bootstrap.py` içinde sınıf düzeyinde bir `frozenset`'tir:

```python
class Container:
    OPTIONAL: ClassVar[frozenset[str]] = frozenset({"email"})
```

`OPTIONAL` yokluğu trafiği durdurmayan bağımlılıklar içindir (ör. e-posta sağlayıcısı): onu kullanan iş bağımlılık yokken kendi hatasını döner ya da kuyrukta bekler, ama kullanıcı isteklerinin geri kalanı çalışır. **Veritabanı her zaman kritiktir**, hiçbir zaman `OPTIONAL`'a konmaz.

Gerçek davranış (iskelet sunucusuyla, `Container.ready()` farklı durumlar döndürülerek):

```
hepsi ayakta           -> 200 {"ok":true,"checks":{"database":true,"email":true}}
database yok           -> 503 {"ok":false,"checks":{"database":false,"email":true}}
email yok, OPTIONAL    -> 200 {"ok":true,"checks":{"database":true,"email":false}}
email yok, kritik      -> 503 {"ok":false,"checks":{"database":true,"email":false}}
asılı                  -> 503 {"ok":false,"checks":{"ready":false}}
hata                   -> 503 {"ok":false,"checks":{"ready":false}}
live                   -> 200 {"ok":true}
```

Kullanım: konteyner sağlık denetimi `ready`'ye, yeniden başlatma kararı `live`'a bakar; Compose'da `healthcheck`, ters vekilin arkasında `depends_on: condition: service_healthy` (ayrıntı [../deploy/overview.md](../deploy/overview.md)).

## Kapanma ve eşzamanlılık

İskelet `python -m app.main worker` girişini getirir: SIGTERM/SIGINT yeni iş almayı keser, eldeki `drain` turu biter. Kira SQL'de `jobs.lease_until`, NoSQL'de `leases.py` iledir. `WORKER_CONCURRENCY` tariftir; tek süreç varsayılanı bir iştir.

- **HTTP süreci** SIGTERM alınca yeni isteği keser, süren isteklerin bitmesini bekler (uvicorn varsayılanı).
- **Worker** SIGTERM'de yeni iş almayı bırakır, elindeki işi bitirir ya da süre dolunca bırakır. Bırakılan iş kira süresi bitince yeniden alınır; bu yüzden her iş yeniden koşulabilir (idempotent) olmalıdır. Orkestratörün durdurma süresi (`stop_grace_period`) en uzun işten kısa olmamalıdır; uzun iş parçalanır.
- **Eşzamanlılık:** worker aynı anda en çok `WORKER_CONCURRENCY` iş koşar (ayar `config`'te). Kuyruk büyürse süreç sayısı artırılır; tek süreçte sınırsız iş açılmaz.
- **Havuz ve zaman aşımı:** bağlantı havuzu boyutu ve sorgu zaman aşımı `config`'tedir, `infra/database/engine.py` bunları okur. Transaction'ın üst süresi `statement_timeout` ile sınırlanır.
- **Uzun iş:** uç `202` + iş kimliği döner; sonuç işin sahibi feature'ın tablosuna yazılır. Ayrıntı [saas-patterns.md](saas-patterns.md).

## Loglama

Kurallar kısadır ve çoğu inceleyici ajan tarafından aranır; makinenin yakaladığı tek şey lib katmanındaki `logging`'tir.

| Kural | Denetim |
|---|---|
| Modül düzeyinde `logger = logging.getLogger(__name__)` serbesttir (istemci sayılmaz, C6'ya takılmaz). | — |
| `lib` log yazmaz: `logging` import edilemez. Karar sonuç tipinde döner, feature loglar. | L1 (hata) |
| Gizli değer ve kişisel veri (parola, jeton, e-posta gövdesi, kart) loga yazılmaz. | İnceleme |
| İstek kimliği (`X-Request-ID`) çekirdek ara katmanda üretilir ve yanıta yazılır; log bağlamına konur. | Tarif |
| Worker işi, kimliği kuyruğa koyandan taşır (zincir bağlamı kurar). | Tarif |
| Metrik ve iz kurulumu `bootstrap.py`'dedir; `infra` istemcileri ve worker zinciri ölçer. Servise ölçüm kodu serpiştirilmez. | Tarif |

✗ Kötü: lib kararını log yazarak bildiriyor; gizli değer loga düşüyor.

```python
# lib/pricing/discounts.py
import logging                                         # L1: lib log yazmaz
logging.warning("indirim reddedildi: %s", coupon_code)
```

```python
# features/identity/service.py
logger.info("giriş denemesi email=%s parola=%s", data.email, data.password)   # parola loga yazılmaz
```

✓ İyi: lib kararı sonuç tipinde döner; feature gerekeni loglar ve kimlik taşıyan alanı yazar.

```python
# lib/pricing/discounts.py
def apply(coupon: Coupon, total: int) -> DiscountResult:       # sonuç tipinde: reddedildi + neden
    ...

# features/identity/service.py
logger = logging.getLogger(__name__)
...
logger.info("giriş reddedildi user_id=%s neden=%s", row.id, "bad_credentials")
```

İskeletin `http/middleware/request_id.py` dosyası gelen `X-Request-ID` başlığını korur, yoksa üretir ve yanıta yazar. Bu kimliği log satırlarına bağlamak (ör. `contextvars` ile bir log filtresi) projenin işidir; iskelet yalnız kimliği üretir ve yanıta koyar.

## Veritabanı göçleri

Göçler (şema değişiklikleri, `alembic`) yalnız SQL profilinde vardır. NoSQL profilinde `migrations/` yasaktır; indeksler `indexes.py` tek kaydındadır.

### Yer ve ad

- Yer: `src` ve `tests` ile aynı seviyedeki `migrations/` (`env.py`, `versions/`). Yanındaki `alembic.ini` (kaynak kökünden proje köküne doğru aranır; monorepo'da `backend/alembic.ini`) `script_location = %(here)s/migrations` ve `prepend_sys_path = %(here)s/src` taşır; `env.py` uygulamanın modellerini bu yolla içe alır. `layout init backend --profile sql` `alembic.ini`'yi yazar, klasörü ilk veri görevi `alembic init migrations` ile açar. `alembic.ini` yoksa da `migrations/versions/` okunur. Dosya adı `<sıra>_<feature>_<ne>.py`: `0007_orders_add_status.py`. Alembic `env.py` ve `versions/` birlikte göç kökündedir.
- Göç, modeli değiştiren görevin içinde yazılır.
- Göç klasörü yoksa ilk veri görevi `alembic init migrations` koşar (`alembic.ini` korunur) ve `env.py`'yi düzenler: bağlantı adresi `os.environ["MIGRATION_DATABASE_URL"]`'den (tablo sahibi rol), `target_metadata` uygulamanın tablo tabanından (`from app.infra.database.base import Base`); motor `hide_parameters=True` ile kurulur (`check` DB uyarısı `env.py`'de de bakar).
- Bir göç yalnız tek feature'ın tablolarına dokunur (sahiplik `arch/architecture.yaml` `owns` alanındadır). İki feature'ı etkileyen değişiklik iki göçtür. Bu kural bir tariftir: `check` denetlemez, inceleyici arar.
- Eski yer `infra/database/migrations/` hâlâ okunur, ama `check` MG uyarısı verir ("göçler kaynak paketinin içinde"); `nightshift layout migrate` klasörü `migrations/`'a taşır ve `alembic.ini`'yi yeni yere gösterir. Kaynak kökünün başka yerinde göç dosyası tutulmaz.

### Model ile göçün ayrışması (`alembic check`)

Model değişip göç yazılmadıysa testler geçebilir, yayında şema eksik kalır. Faz kapısı bunu yakalamak için ortam kapısının göç adımını `alembic check` ile bitirir: `tests.env.migrate: "alembic upgrade head && alembic downgrade -1 && alembic upgrade head && alembic check"`. `alembic check` (1.9+) modelleri kapı veritabanıyla (faz kapısında kaldırılan, yayındaki değil) autogenerate üzerinden kıyaslar; fark varsa sıfır dışı çıkar ve faz arşivlenmez. `tests.env.migrate` tanımlı ama `alembic check` koşmuyorsa `nightshift layout check` DM uyarısı verir. nightshift veritabanına kendisi bağlanmaz.

Sınırlar: `env.py`'de `target_metadata` bütün modelleri içe almalıdır (`alembic init` `None` bırakır; yukarıdaki ilk veri görevi tabanı bağlar). Autogenerate enum değer değişikliğini, CHECK kısıtını, `server_default`'u ve RLS politikasını görmez: bunlar göçte elle yazılır ve testle doğrulanır. nosql profilinde göç yoktur; indeks kaydını uygulama açılışta kurar.

### Geri alma ve MG uyarısı

Her göçün `downgrade` fonksiyonu yazılır. Yoksa ya da gövdesi boşsa (yalnız `pass`, ya da yalnız docstring) `nightshift layout check` MG uyarısı verir (uyarıdır, işi durdurmaz):

```python
# versions/0002_orders_drop_note.py
def upgrade() -> None:
    op.execute("alter table orders drop column note")


def downgrade() -> None:
    pass
```

```
uyarı  [MG] migrations/versions/0002_orders_drop_note.py: downgrade yok ya da boş: göç geri alınabilmeli; geri alınamıyorsa nedenini raise NotImplementedError("...") ile yaz (uyarı)
```

Düzeltme: geri alınabiliyorsa gerçek karşıtı yazın (`alter table orders add column note text`). Geri alınamıyorsa (silinen verinin geri gelmemesi gibi) nedenini açıkça söyleyin; bu boş sayılmaz ve uyarı kalkar:

```python
def downgrade() -> None:
    raise NotImplementedError("silinen sütunun verisi geri gelmez")
```

MG'nin ikinci denetimi RLS ile ilgilidir: bir göç dosyasında `ENABLE ROW LEVEL SECURITY` sayısı `FORCE ROW LEVEL SECURITY` sayısından fazlaysa uyarır. Ayrıntı ve düzeltme [tenancy.md](tenancy.md) içinde.

### Kesintisiz dağıtım: sütun silmek ve yeniden adlandırmak iki adımdır

Dağıtım sırasında eski ve yeni kod bir süre birlikte çalışır. Sütunu tek adımda silen göç, hâlâ çalışan eski kodu kırar.

1. **Sürüm N:** kod hem eski hem yeni sütunla çalışır (yeni sütun eklenir, yazma ikisine gider, okuma yenisine). Göç yalnız sütun ekler.
2. **Sürüm N+1:** eski sütunu hiçbir kod kullanmıyorsa göç eski sütunu siler.

Yeniden adlandırma aynıdır: yeni adı ekle, veriyi taşı, kodu geçir, eskisini sonraki sürümde kaldır.

### Veri göçü ayrıdır

Satırları dönüştürmek (veri göçü) şema göçünden ayrı bir iştir. Büyük tabloda tek `update` transaction'ı kilit tutar ve uzun sürer; bunun yerine worker işiyle parça parça yapılır (her parça yeniden koşulabilir olmalı). Kiracılı tabloda veri göçü kiracıyı kendisi kurar; bkz. [tenancy.md](tenancy.md).

## Kontrol listesi

- [ ] `Container.ready()` her dış bağımlılığı kısa zaman aşımıyla deniyor; veritabanı `OPTIONAL`'da değil.
- [ ] Konteyner sağlık denetimi `ready`'de, yeniden başlatma `live`'da.
- [ ] Worker işleri yeniden koşulabilir; `stop_grace_period` en uzun işten kısa değil.
- [ ] `lib`'de `logging` yok; gizli değer ve kişisel veri loga yazılmıyor.
- [ ] Göç adı `<sıra>_<feature>_<ne>.py`, tek feature, `downgrade` dolu (ya da `NotImplementedError` ve neden).
- [ ] Sütun silme/yeniden adlandırma iki sürümde.

İlgili: [events.md](events.md), [saas-patterns.md](saas-patterns.md), [infra.md](infra.md), [rules.md](rules.md).
