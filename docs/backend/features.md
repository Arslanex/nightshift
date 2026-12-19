# features katmanı: iş akışı

Bu belge `features/` katmanını anlatır: transaction, kilit, yetki ve kaydetme akışının yazıldığı yer. Bir isteğin "ne yapılacağı" burada okunur. Servis, şema ve hata kodu yazan her geliştirici okumalıdır. Genel resim için [overview.md](overview.md), kural kodları için [rules.md](rules.md).

## Amaç

Bir feature, bir iş alanının akışını taşır (siparişler, faturalama, kimlik). Veri tek yönde ve tek biçimde akar; her feature aynı okunur:

```text
yüzey ──XIn──▶ servis ──model──▶ depo
                 │  ▲               │
                 │  └────model──────┘
                 ├──hazır veri──▶ lib ──sonuç tipi──▶ servis
                 └──XOut──▶ yüzey
```

- Yüzey (`interface/<yüzey>/…`) servise bir `*In` verir.
- Servis depodan model yükler, kararı `lib`'e (ya da `_özel` fonksiyona) verir, modeli kurar, depoya verir.
- Servis yüzeye yalnız `*Out` (ya da düz değer ya da `None`) döner.

Feature `core`, `config`, `infra` ve `lib` import eder (B1). `interface` feature'ı çağırır; feature `interface`'i bilmez.

### İçine ne girer, ne girmez

| Girer | Girmez |
|---|---|
| Transaction, kilit, yetki, kaydetme akışı | Saf karar (hesaplama, kural): `lib`'e |
| Depoyu ve lib'i çağıran servis metodu | SDK, SQL, oturum çağrısı: `infra`'ya (SQL'de `session.add/execute/commit` yasak) |
| `*In` / `*Out` şemaları, hata kodları | HTTP durumu, yol, istek nesnesi: `interface`'e |
| Kendi verisinin yöneticisi (`XAdminService`) | Başka feature'ın tablosuna ya da deposuna doğrudan erişim |
| Olay yayımlamak (outbox) ve dinlemek (runner) | Başka feature'ı olay yerine import ile tetiklemek (ters yönde) |

## Paket türleri

`nightshift layout scaffold features <ad> [--kind flat|engine|identity] [--position first|last]` ile açılır. `layout init` `identity`'yi hazır getirir.

```text
features/orders/               --kind flat
├── __init__.py                amaç + __all__ = ["OrdersService", ...]
├── schema.py                  yalnız *In ve *Out (Enum serbest: olay adları dahil)
├── service.py                 OrdersService (kullanıcı), OrdersAdminService (operatör), aynı dosyada
├── errors.py                  OrdersErrorCode (Enum): hata kodları; HTTP durumu yok
├── helpers.py                 yalnız iki yerde kullanılan fonksiyon
├── runner.py                  OrdersRunner: worker'ın koştuğu iş (isteğe bağlı)
└── <kavram>/                  alt paket: service.py, schema.py, errors.py, helpers.py,
                               runner.py, loading.py, saving.py

features/billing/              --kind engine (lib motorunu kullanan feature)
├── __init__.py
├── errors.py
├── wiring.py                  motoru ve bağımlılıklarını kurar (bootstrap bunu çağırır)
├── adapters.py                motor portlarının gerçek uygulamaları
└── billing/service.py         kilit → UoW-1 yükle → motor → UoW-2 kaydet
```

### Kapalı dosya kümesi (A3)

| Yer | İzinli dosyalar |
|---|---|
| Feature kökü | `__init__.py`, `errors.py`, `wiring.py`, `adapters.py`, `helpers.py`, `service.py`, `schema.py`, `runner.py` |
| Alt paket | `__init__.py`, `service.py`, `schema.py`, `errors.py`, `helpers.py`, `runner.py`, `loading.py`, `saving.py` |

`__init__.py` zorunludur. Feature'da `base.py` yoktur (A2). `loading.py` ve `saving.py` feature kökünde açılmaz, yalnız alt pakette.

### Adlandırma

- Feature adı küçük harf, rakam ve altçizgiden oluşur (`orders`, `media_library`); torba adlar (`utils`, `helpers`, `manager`…) ve `*_service`, `*_manager`, `*_helper(s)`, `*_utils`, `*_mapper`, `*_dto` kalıpları yasaktır (A2). `check` kalıpları dosya adlarında, klasör adlarında yalnız yasak klasör listesini (`helpers`, `utils`, `common`…) denetler; `scaffold` ise `x_service` gibi bir paket adını baştan reddeder.
- Sınıflar: `XService` (kullanıcı kitlesi), `XAdminService` (operatör), `XRunner` (worker işi), `XIn`, `XOut`, `XErrorCode`, `XError`.
- Kardeş `ticket_service.py` açılamaz (A2); büyüyen servis için çare aşağıda.

## Sözleşmeler

### schema.py: yalnız *In ve *Out (C3)

`schema.py`'deki her sınıf `*In` ya da `*Out` ile biter. `Enum` alt sınıfları ve alt çizgiyle başlayan taban sınıflar (`_Base`) serbesttir. DTO, ara nesne, eşleyici yoktur. Dış sözleşme `*In`/`*Out`'tur ([contracts.md](contracts.md)).

```python
# features/orders/schema.py
from app.core.schema import FeatureIn, FeatureOut


class OrderIn(FeatureIn):
    sku: str
    quantity: int = 1


class OrderOut(FeatureOut):
    id: str
    status: str
    total: int
```

`*In` `FeatureIn`'den türer: bilinmeyen alan reddedilir, örnek değişmez. `*Out` `FeatureOut`'tan türer: fazla alan reddedilir, zaman JSON'da `Z` ile yazılır. Taban `core/schema.py`'dedir.

✗ `class OrderDTO:` ya da `class OrderRow:` → C3.

### service.py: In alır, Out döner (C2)

Servisin açık (alt çizgiyle başlamayan) metodu:

- **Girdi:** `*In`, düz değer (`str`, `int`, `UUID`, `datetime`… ya da bir `Enum`), kap (`list[str]`, `Optional[...]`) ve bağlam tipi alır. Bağlam tipleri: `*Actor`, `*Context`, `*Page`, `PageRequest`; SQL profilinde `UnitOfWork`; projenin `architecture.yaml` `context: [Tip]` ile eklediği tipler. `limit` ve `cursor` `*In` gövdesine yazılmaz. Yüzey sorgu değerlerini `PageRequest` yapar. Servis `Page[XOut]` döner.
- **En çok 3 düz değer.** Fazlası bir `*In` nesnesinde toplanır.
- **Dönüş:** `*Out`, düz değer, `None` ya da bunların kabı (`list[...]`, `Page[...]`, `Optional`, `dict[str, int]`). Model ve ham `dict` sızmaz.
- Bütün parametre ve dönüş tipleri yazılıdır; `*args`/`**kwargs` yoktur.
- Aynı kurallar `service.py` içindeki açık modül fonksiyonlarına da uygulanır.

```python
# features/orders/service.py
from app.core.actor import Actor
from app.infra.database import Order
from app.lib.refunds import unit_price

from .errors import OrdersError
from .errors import OrdersErrorCode as Code
from .schema import OrderIn, OrderOut


def _out(order: Order) -> OrderOut:                        # özel: kurallara tabi değil
    return OrderOut(id=order.id, status=order.status, total=order.total)


class OrdersService:
    def __init__(self, uow_factory) -> None:
        self.uow_factory = uow_factory

    async def create(self, data: OrderIn, actor: Actor) -> OrderOut:
        if data.quantity < 1:
            raise OrdersError(Code.invalid_quantity)       # 1. doğrula
        order = Order(sku=data.sku, quantity=data.quantity,
                      total=unit_price(data.sku) * data.quantity)   # 2. karar lib'de, modeli servis kurar
        with self.uow_factory(actor.tenant_id) as uow:
            saved = uow.orders.add(order)                  # 3. depoya ver
            uow.commit()
        return _out(saved)                                 # 4. Out dön
```

Akış tek metotta okunur: **yükle → karar → modeli kur → depoya ver → `Out` dön**. Akış başka dosyaya saklanmaz.

✗

```python
class OrdersService:
    async def raw(self, order_id: str) -> dict: ...                       # ✗ C2: dict dönüyor
    async def leak(self, order_id: str) -> Order: ...                     # ✗ C2: model dönüyor
    async def bare(self, order_id: str): ...                              # ✗ C2: dönüş tipi yok
    async def wide(self, a: str, b: str, c: int, d: int) -> None: ...     # ✗ C2: 4 düz değer
    async def model(self, row: Order) -> None: ...                        # ✗ C2: girdi *In değil
    async def kw(self, **fields: str) -> None: ...                        # ✗ C2: **kwargs
```

✓ Fazla düz değeri `*In`'e topla, modeli dışarı çıkarma:

```python
class OrderUpdateIn(BaseModel):
    order_id: str
    sku: str
    quantity: int
    note: str

async def update(self, data: OrderUpdateIn, actor: Actor) -> OrderOut: ...
```

### Depo kullanımı

Servis depoya model verir ve depodan model alır. Depo sözleşmesi (C4) [infra.md](infra.md#depo-repo-sözleşmesi-c4)'de anlatılır. SQL profilinde feature `session.add/execute/commit…` çağırmaz; veritabanına yalnız depo ile gider (C1).

### Model sınırı

ORM modeli (ya da NoSQL belgesi) yalnız **kalıcılık modelidir**; ayrı bir domain modeli katmanı açılmaz. Sınır şöyle çizilir:

- Model servisten dışarı çıkmaz: yüzeye, worker'a ve başka feature'a `*Out` ya da düz değer gider (C2). lib'e girmez: lib `infra`'daki modeli import edemez (B1); modeli argüman olarak lib'e geçirmeyi makine yakalamaz, inceleyici arar.
- Dış sözleşme modelden türetilmez: `XOut` elle yazılır. `from_orm` ya da `model_validate(model)` ile modelin bütün alanlarını açan genel çeviri yapılmaz; sütun eklemek API'yi kendiliğinden değiştirmemelidir.
- İş kararı modelin ORM davranışına dayanmaz: tembel yükleme (lazy load), `expire`, olay dinleyicisi ya da hibrit özellik karar vermez; karar yüklenen değerlerle `lib`'de ya da `_özel` fonksiyonda verilir.
- Başka bir kalıcılık teknolojisi gerekirse (örneğin bir feature için belge deposu) bu mimari karardır (`arch/decisions.yaml`); servis kodu yine depo ve `*Out` üzerinden konuştuğu için değişiklik depo ve modelle sınırlı kalır.

Model sınırının son üç maddesini makine yakalamaz; reviewer diff'te arar.

### Port yalnız motorundur (C5)

Feature içinde `Protocol` tanımlanmaz. Port `lib/<ad>/ports.py`'de, uygulaması feature'ın `adapters.py`'sinde durur; lib'in `testing.py`'sindeki test çifti ikinci uygulama sayılır. Motor veritabanını görmez: okuma port ile yapılır, yazılacak her şey sonuç tipinde döner.

```python
# ✗ features/orders/service.py
from typing import Protocol

class Sink(Protocol):         # ✗ C5: feature içinde soyutlama açılmaz
    def send(self) -> None: ...
```

### Nesne ömrü (C6)

Modül düzeyinde istemci, `global` durum ve singleton yoktur; süreç ömürlü nesneyi `bootstrap.py` kurar, sınıf kurucudan alır. Ayrıntı ve örnek [infra.md](infra.md#nesne-ömrü-c6)'de.

### Başka feature'ın verisi (O1)

`arch/architecture.yaml` `owns` her tablo ya da koleksiyonu tek feature'a bağlar. Bir feature başka feature'ın tablosuna ya da deposuna doğrudan erişmez; o feature'ın servisini çağırır.

```yaml
owns:
  orders: [orders, order_items]
  billing: [invoices]
```

✗ `features/billing/service.py` içinde `from app.infra.database import OrdersRepo` → O1.
✓ `from app.features.orders import OrdersService` ve servisin açık metodu.

### Feature sırası (B3)

`inventory.features` listesi sıralıdır: soldaki feature yalnız sağındakileri, yalnız paket kökünden import eder. `nightshift layout scaffold features billing --position last` yeni feature'ı sona, `--position first` başa koyar (başa konan, sağındaki herkesi kullanabilir). Böylece feature'lar arası döngü kurulamaz. Ters yönlü tepki olayla kurulur ([events.md](events.md)).

```python
from app.features.conversations import ConversationsService       # ✓ paket kökünden
from app.features.conversations.schema import ConversationOut     # ✗ B3: yalnız paket kökünden
```

## Boyut, yardımcı ve alt paket

### helpers.py (HP uyarısı)

`helpers.py`'deki açık fonksiyonun aynı paketteki başka dosyalardan en az iki kullanıcısı olmalıdır. Tek kullanıcılı yardımcı kullanıldığı dosyada `_ad()` özel fonksiyonu olur. Kural dosya düzeyinde değil fonksiyon düzeyinde sayılır; bu yüzden hiç kullanılmayan yardımcı da uyarı alır.

### service.py büyüdü: çare sırası (SZ uyarısı)

Her `service.py` (feature kökünde ya da alt pakette) 400 **kod satırını** geçince SZ uyarısı verir; boş satır, yalnız yorum taşıyan satır ve docstring sayılmaz. 400 bir inceleme eşiğidir, kalite garantisi değildir. Dosya büyüdüğü için bölünecekse çareler sırayla denenir:

1. Saf kararı `lib/<ad>`'a taşı.
2. Dış çağrılı uzun metodu alt pakette `loading.py` / `saving.py`'ye böl.
3. Kavrama göre alt paket aç: `support/inbox/service.py`.

Kardeş `ticket_service.py` açılamaz (A2).

**`loading.py` ve `saving.py`:** yalnız depodan okur ve depoya yazar, karar vermez; onları yalnız aynı alt paketin `service.py`'si çağırır (paketin `__init__.py`'si dışa açmaz). Adımların sırası, hata yönetimi, transaction, kilit ve yeniden deneme servis metodunda görünür kalır; "akış başka dosyaya saklanmaz" kuralı bu yüzden bozulmaz.

### Alt paket ne zaman açılır

Üç nedenle:

- **Kavramsal ayrışma:** dosya birbirinden bağımsız iş kavramlarını taşıyor. Boyuttan bağımsızdır; 400'ün altında da açılır ve yukarıdaki sırayı beklemez.
- **Ayrı yaşam döngüsü:** kendi zamanlaması, dış servisi ya da kendinden başlayıp biten iş akışı var.
- **Boyut:** ilk iki çareden sonra dosya hâlâ sınırı aşıyor.

"Admin tarafı" ya da "küçük parça" tek başına neden değildir: admin sınıfı kullanıcı sınıfıyla aynı `service.py`'de, küçük parça üst kavramın servisinde durur.

### Servisler döngü kurmaz (CY uyarısı)

Alt paket üst paketin `schema.py`, `helpers.py` ve `errors.py`'sini kullanabilir; üst `__init__.py` alt paketleri dışa açabilir. Bir `service.py` başka bir alt paketin `service.py`'sini (üstünü, altını ya da aynı üstün altındaki kardeşi) import edebilir, ama feature içindeki servisler arasında doğrudan (A ↔ B) ya da dolaylı (A → B → C → A) döngü olmaz. `nightshift layout check` döngüyü yolu ile gösterir:

```text
uyarı  [CY] src/app/features/billing/invoices/service.py: servis döngüsü: invoices/service.py → ledger/service.py → invoices/service.py; bağımlılık tek yönde olmalı (uyarı)
```

Bağımlılık yönünü seçerken genel olan (çok kavramın kullandığı) aşağıda, özel olan yukarıda durur.

### Kavram haritası

`nightshift layout facts` feature'ın paket kartına `concepts` bölümünü yazar: kavramlar (kavram = feature kökünün bir alt paketi), import yönüne göre seviyeler, döngüler, sınıflar ve kod satırları, en uzun metotlar ve alt paketlerin koddan görülen nedeni. Bilgidir, kural değildir; feature'ı okumaya başlamak içindir. `nightshift layout anchor features/<ad>` önce bu haritayı basar.

## Admin işlemi

Admin işlemi verinin sahibi feature'dadır (`XAdminService`); ayrı bir "admin" feature'ı başkasının verisine yazmaz. Admin sınıfı bir düzen tercihidir, **güvenlik sınırı değildir**: yetki yüzeydeki denetime ek olarak servis metodunda bağlamdan (`*Actor`) doğrulanır. Worker ya da başka bir feature çağırdığında da geçerlidir; yetkisiz çağrı testle kapsanır.

```python
class OrdersAdminService:
    async def cancel_any(self, order_id: str, actor: Actor) -> OrderOut:
        if not actor.has("admin"):                        # servis kendi yetkisini doğrular
            raise OrdersError(Code.forbidden)
        ...
```

## Motor kullanan feature

lib'de bir karar motoru varsa feature `--kind engine` ile açılır:

- `wiring.py` motoru ve bağımlılıklarını kurar (`BillingDeps`, süreç ömürlü istemciler); `bootstrap.py` onu çağırır ve lib'i doğrudan import etmez.
- `adapters.py` lib `ports.py`'deki portların gerçek uygulamalarını taşır (zaman aşımı, yeniden deneme ve sağlayıcı hatasının çevirisi burada).
- `<ad>/service.py` akışı yazar: kilit → UoW-1 yükle → motor → UoW-2 kaydet. Motor çağrısı (LLM gibi) transaction dışındadır.

Motorun kuralları [lib.md](lib.md)'de.

## Bağlam: olay, kimlik, kiracı

- **Olay:** yayımlayan servis aynı transaction'da outbox'a yazar; olay adı `<sahip>.<geçmiş zaman>` (`payments.paid`) ve sahibin `schema.py`'sinde bir Enum'dur. Dinleyen feature'ın `runner.py`'si işi koşar. Ayrıntı: [events.md](events.md).
- **Kimlik:** kimliğin sahibi tek feature'dır (`identity`, `accounts`…); `authenticate(token) -> ActorOut` orada yazılır. Ayrıntı: [saas-patterns.md](saas-patterns.md).
- **Kiracı:** kiracı istekten değil aktörden gelir ve veri katmanında zorlanır (RLS ya da taban depo); servis kiracı süzgecini elle yazmaz. Ayrıntı: [tenancy.md](tenancy.md).

## Akış dosyası ile bağı

Her giriş (`POST /v1/orders`, `job download`, `webhook stripe paid`…) bir akıştır ve `arch/flows/<feature>/<kavram>.yaml` içinde yazılır. `nightshift layout verify` giriş, servis metodu, adımlar, hata dalları ve testleri kodla karşılaştırır. Ayrıntı: [arch-files.md](../arch-files.md).

## İlgili kural kodları

| Kod | Konu | Tür |
|---|---|---|
| B1 | features `core, config, infra, lib` import eder | hata |
| B3 | Feature sırası, yalnız paket kökü | hata |
| B4 | SDK hapsi | hata |
| A2, A3 | Yasak ad; kapalı dosya kümesi | hata |
| C1 | SQL'de feature oturum çağırmaz | hata |
| C2 | Servis `*In` alır, `*Out` döner | hata |
| C3 | `schema.py` yalnız `*In`/`*Out` | hata |
| C5 | Feature'da `Protocol` yok | hata |
| C6 | Modül düzeyinde istemci yok | hata |
| O1 | Başka feature'ın verisine erişim yok | hata |
| D0–D2 | `__init__.py` | hata |
| HP | Tek kullanıcılı yardımcı | uyarı |
| SZ | Servis 400 kod satırını aştı | uyarı |
| CY | Servis döngüsü | uyarı |
| LT | lib tipi feature yüzeyinden yeniden dışa açıldı | uyarı |

Her birinin ✗/✓ örneği ve düzeltmesi [rules.md](rules.md)'de.
