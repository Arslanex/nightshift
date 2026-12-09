# core ve config katmanları

Bu belge backend standardının en alttaki iki katmanını anlatır: her katmanın kullandığı genel teknik tipleri taşıyan `core/` ve ayarları taşıyan `config/`. Bir tipi nereye koyacağından emin olmayan ya da "iki feature bunu kullanıyor, `core`'a mı taşıyayım?" diye soran geliştirici okumalıdır. Genel resim için [overview.md](overview.md), kural kodları için [rules.md](rules.md).

## core: amaç

`core/` her katmanın kullandığı **teknik** tipleri taşır: iş hatalarının tabanı, isteği ya da işi başlatan kimlik, feature'lar arası olay zarfı. İş kavramı değildir. `core` hiçbir katmanı import etmez (B1); bütün katmanlar onu import edebilir.

### İçine ne girer, ne girmez

| Girer | Girmez |
|---|---|
| Hata tabanı (`AppError`) | Bir feature'a özgü hata kodu (`OrdersErrorCode`: feature'ın `errors.py`'sinde) |
| Aktör (`Actor`): kim çağırıyor | Kullanıcı kaydı, hesap modeli (kimlik feature'ının işi) |
| Olay zarfı (`Event`) | Belirli bir olayın payload'ı (sahip feature'ın `schema.py`'sinde) |
| Genel teknik tip: kimlik, sayfa (`Page`, `PageRequest`) | Fiyat, iade, plan gibi iş kavramları (`lib`) |

Bir iş kavramı sırf iki feature kullanıyor diye `core`'a taşınmaz. İki ayrı alanın `lib` paketi aynı kavrama ihtiyaç duyuyorsa her paket kavramı kendi dilinde tanımlar ve feature çevirir; kavram gerçekten tek alanınsa iki paket birleşir. Hangisi olduğu kullanıcının verdiği mimari karardır (`arch/decisions.yaml`). Bu denetimi makine yapmaz; reviewer diff'te arar.

## Dosya düzeni

`core/` için standart dosya kümesi tanımlı değildir (A3 uygulanmaz), ama ad kuralları (A2) geçerlidir. İskeletle gelenler (`standards/backend/template/src/core/`):

```text
core/
├── __init__.py      tek cümlelik amaç
├── errors.py        AppError: bütün iş hatalarının tabanı (code taşır)
├── actor.py         Actor(id, tenant_id, roles), Actor.system(): isteği ya da işi başlatan kimlik
└── events.py        Event: feature'lar arası olay zarfı
```

Dosya adı olarak `core.py`, `auth.py`, `security.py` kullanılamaz (A2, "kategori adı"); `utils.py`, `common.py` gibi torba adlar da yasaktır.

## Sözleşmeler

### AppError

```python
class AppError(Exception):
    def __init__(self, code: str):
        super().__init__(str(code))
        self.code = getattr(code, "value", code)
```

Her feature kendi hata sınıfını bundan türetir ve kodu bir `Enum` ile verir: `raise OrdersError(Code.not_found)`. `code` istemciye döner; hata kodunun HTTP durumuna çevrilmesi `interface/http/errors.py` `STATUS` tablosunun işidir (bkz. [interface.md](interface.md)). `AppError` HTTP durumu taşımaz.

### Actor

```python
@dataclass(frozen=True)
class Actor:
    id: str
    tenant_id: str | None = None          # tek kiracılı projede her zaman None
    roles: frozenset[str] = field(default_factory=frozenset)

    def has(self, role: str) -> bool: ...
    @classmethod
    def system(cls, tenant_id: str | None = None) -> "Actor": ...   # id="system", roles={"system"}
```

- Aktör isteği ya da işi başlatan kimliktir. Kimliğin sahibi olan feature'ın `caller` bağımlılığı (`interface/http/deps.py`) aktörü kurar; servisler onu bağlam olarak alır.
- İnsan olmayan başlatıcı (zamanlanmış iş, olay tüketicisi, göç) için `Actor.system(tenant_id)` kullanılır. Kiracılı veriye dokunan iş kiracıyı açıkça verir; kiracısız sistem aktörü kiracı verisi göremez.
- `Actor`'a alan eklemek (örneğin `scopes`) mimari karardır; `arch/decisions.yaml`'a yazılır.
- Kiracının istekten değil aktörden geldiği ve veri katmanında zorlandığı: [tenancy.md](tenancy.md).

### Event

`core/events.py` feature'lar arası olay zarfıdır: `type`, `occurred_at`, `payload`, `tenant_id`, `version`, `correlation_id`, `causation_id`, `id`. `payload` yalnız kimlik ve düz değer taşır; model taşımaz. Olay adı `<sahip feature>.<geçmiş zaman>` biçimindedir (`payments.paid`). Yayımlama, teslim ve yeniden deneme kuralları [events.md](events.md)'de.

## config

`config/` ayarları taşır; iskelette `config/settings.py` içinde `Settings` (frozen dataclass ya da pydantic-settings) bulunur.

```text
config/
├── __init__.py      "Ayarlar: ortamdan okunan değerler; yalnız core import eder."
└── settings.py      Settings
```

Kurallar:

- `config` yalnız `core` import eder (B1).
- Ortamdan okuma burada yapılır. Başka katman `os.environ` okumaz: `lib`'de bu L1 hatasıdır; diğer katmanlarda makine denetlemez, reviewer arar.
- Değerler `.env`'den gelir; gizli değer koda yazılmaz (reviewer denetler).
- Bağlantı havuzu boyutu, sorgu zaman aşımı, `WORKER_CONCURRENCY`, model adları ve fiyatlar gibi çalışma ayarları buradadır; `infra` ve `worker` bunları okur.
- `Settings` nesnesini `bootstrap.build()` bir kez kurar; katmanlar onu kurucudan alır.

## Örnekler

✗ `core`'a iş kavramı taşımak ve bir katmanı import etmek:

```python
# core/pricing.py
from app.features.billing import BillingService      # ✗ B1: core hiçbir katmanı import etmez

class Price: ...                                      # ✗ fiyat iş kavramıdır: lib'de durur (inceleme)
```

✓ Genel teknik tip `core`'da, iş kavramı `lib`'de:

```python
# core/errors.py
class AppError(Exception): ...

# lib/pricing/types.py  — fiyat bir iş kavramıdır
class Price(BaseModel): ...
```

✗ Ortamı doğrudan okumak:

```python
# lib/pricing/engine.py
import os
RATE = float(os.environ["RATE"])        # ✗ L1 (ortam)
```

✓ Ayarı `config`'ten alıp argümanla vermek:

```python
# config/settings.py
@dataclass(frozen=True)
class Settings:
    rate: float = float(os.environ.get("RATE", "1"))

# features/billing/service.py
price = quote(items, rate=self.settings.rate)    # lib'e değer argümanla gider
```

## İlgili kural kodları

| Kod | Konu |
|---|---|
| B1 | `core` hiçbir katmanı, `config` yalnız `core`'u import eder |
| A1 | Kökte yalnız `__init__.py`, `bootstrap.py`, `main.py` durur |
| A2 | Yasak ad ve kategori adı |
| L1 | `lib`'de ortam okunmaz |

Hepsinin ayrıntısı [rules.md](rules.md)'de.
