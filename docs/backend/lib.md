# lib katmanı: saf kararlar

Bu belge `lib/` katmanını anlatır: projenin iş kararlarını veren, hiçbir somut I/O yapmayan paketler. Hesaplama, kural ve karar kodunu yazan ya da bir lib paketine feature'dan çağrı bağlayan geliştirici okumalıdır. Genel resim için [overview.md](overview.md), kural kodları için [rules.md](rules.md).

## Amaç

**lib, projenin iş kararlarını veren koddur ve hiçbir somut I/O yapmaz.** Kararın sahibi lib'dir; feature o kararın işleticisidir: veriyi yükler, lib'e verir, sonucu kaydeder. Böylece karar kodu veritabanı, ağ ve saat olmadan, yalnız girdi vererek test edilir.

lib yalnız `core` import eder (B1). Başka bir lib paketini import edemez (B2); bir feature de lib'i yalnız paket kökünden import eder (L3).

### İçine ne girer, ne girmez

| Girer | Girmez |
|---|---|
| İade penceresi, fiyat hesabı, parola özeti doğrulama gibi deterministik kararlar | Veritabanı, HTTP, kuyruk, dosya, ortam, saat, rastgelelik, süreç, log |
| Çok aşamalı karar motoru ve ona ait portlar | Transaction, kilit, yetki, kaydetme (feature'ın işi) |
| Kendi istisna sınıfları ve sonuç tipleri | ORM modeli, oturum, istemci (lib'e model girmez) |
| Port arayüzleri (`Protocol`) ve test çiftleri | Kriptografik sır, tuz, kimlik **üretmek**: üretim feature ya da infra'dadır, lib üretilmiş değeri argümanla alır (hesaplama ve doğrulama lib'de kalır) |

Parola ve jeton bu satıra uyar. `layout init` `lib/credentials` açar: `hash_password` / `verify_password` argon2id kullanır; `digest_token` ve `digest_api_key` yüksek entropili jeton ve API anahtarını saklamak için özetler. Jeton ve anahtar üretimi feature'dadır (`secrets`); lib üretilmiş değeri argümanla alır. Politika saf fonksiyondur: girdi paroladır, dönüş bir neden enum'udur (`PasswordProblem`). HTTP kodu yoktur. `PasswordHasher` ve `TokenSigner` kurucudan parametre ve anahtar alır. Saat gerekiyorsa argümandır. Ortam okunmaz. Özet algoritması `architecture.yaml` içinde `lib.external` kaydıdır (`argon2` gibi). Parola için standart kütüphane özeti (`hashlib.md5/sha1/sha256`, tuzsuz `hexdigest`) yetmez: `layout check` bunu PH hatası yapar. Yüksek entropili jeton özeti PH'nin dışındadır. Sızmış parola sorgusu ağdır, `infra` paketindedir. Feature, politika sonucundan sonra onu çağırır. Kurtarma kodu, TOTP sırrı ve tuz lib'de üretilmez. `secrets` import'u L1'de yasak kalır. CPU'yu iş parçacığına almak feature'dadır. Hasher çağrısı transaction içinde yapılmaz. Eski projelerdeki `lib/passwords` adı CT ve scaffold tarafında durur.

## İki tür paket

| Soru | Tür |
|---|---|
| Girdi alıp karar veriyor, I/O yok mu? | Saf kural paketi: `nightshift layout scaffold lib <ad> --kind pure` |
| Karar verirken çalışmanın ortasında dış iş gerekiyor mu (LLM çağrısı, arama, ilerleme bildirimi), ya da karar birden çok aşamadan mı geçiyor? | Motor: `--kind engine`; dış iş port ile, uygulaması feature'da. Portsuz motor da olabilir (yalnız aşamalı saf hesap) |
| `async` mı? | Tür ölçütü değildir. Saf kural paketi varsayılan olarak senkrondur; tür I/O ihtiyacına göre seçilir |

### Saf kural paketi (`pure`)

```text
lib/refunds/
├── __init__.py    amaç + __all__
├── types.py       ortak tipler
└── <konu>.py      konu başına bir modül (refunds.py, windows.py…)
```

Modüller birbirini kullanabilir ama döngü kurmaz. Port ve alt paket yoktur: port ya da aşama gerekiyorsa paket motordur. Konular birbirinden bağımsız kaldıkça paket saf kalır; büyüyorsa ikiye ayrılır.

### Motor (`engine`)

```text
lib/pricing/
├── __init__.py    amaç + __all__: cephe, config, portlar, sonuç tipleri
├── engine.py      cephe: tek orkestratör
├── config.py      ayarlar (frozen)
├── ports.py       Protocol'ler: yalnız çalışmanın ortasındaki dış iş
├── types.py       dış sözleşme: girdi ve sonuç tipleri
├── testing.py     port test çiftleri (FixedClock…); yalnız testler kullanır
├── text.py        aşamaların ortak saf kodu (isteğe bağlı)
└── <aşama>/       alt paket = aşama; __init__.py aşamanın kapısıdır
```

Terimler: **paket kökü** `lib/<ad>/__init__.py`'dir; **kök yardımcısı** kökteki diğer modüllerdir (`types.py`, `config.py`, `ports.py`, `text.py`…; `engine.py` ve `testing.py` hariç); **aşama** bir alt pakettir.

`nightshift layout scaffold lib pricing --kind engine --purpose "Fiyat motoru."` bu iskeleti açar (`__init__.py`, `engine.py`, `ports.py`, `config.py`, `types.py`, `testing.py`). Aşamalar elle eklenir.

## Motor kuralları

1. **Cephe tek orkestratördür** (inceleme). Aşamaları sırayla çağıran yalnız `engine.py`'dir. Başka katmanlar lib'i yalnız paket kökünden import eder: `from app.lib.pricing import PricingEngine` (L3).
2. **Aşamalar kapıdan kullanılır** (L4). `from .scoring import score` doğru; `from .scoring.score import ...` yanlış.
3. **Aşamalar yukarıyı bilmez** (L4). Aşama `engine.py`'yi ve paket kökünü import etmez; kök yardımcılarını ve gerekirse başka bir aşamanın kapısını kullanır. Kök yardımcısı aşama import etmez.
4. **Döngü yok** (LY hata). İki aşama birbirine ihtiyaç duyuyorsa ortak kısım köke iner. Yalnız bir aşamanın kullandığı kök yardımcısı o aşamanın içine taşınır.
5. **Port yalnız çalışmanın ortasındaki dış iş içindir** (inceleme). Girdi önceden yüklenip argümanla verilebiliyorsa port açılmaz. Saat bir porttur (`ports.py`'de `Clock`, kurucudan gelir, testte `FixedClock`); tek bir "şimdi" yetiyorsa argüman da olur. Rastgele değer argümanla gelir. Port çağrısı (LLM gibi) servisin transaction'ı dışında yapılır: kilit → yükle → motor → kaydet.
6. **Motor durumsuzdur** (LS). Bir çağrının verisi motorun alanlarında saklanmaz; aynı motor nesnesi eşzamanlı çağrılarda paylaşılır. Bütün çağrılar için aynı olanlar (LLM istemcisi, saat, config) kurucudan gelir. Motor süreç ömürlüdür: kurucu çağrısı feature'ın `wiring.py`'sindedir ve onu `bootstrap.py` bir kez çağırır (C6); bootstrap lib'i doğrudan import etmez. Tek bir işe ait port (ilerleme bildirimi gibi) cephe metodunun argümanıdır.
7. **Port sözleşmesi** (inceleme). Zaman aşımı, yeniden deneme, hız sınırı ve sağlayıcı hatasının çevirisi portun gerçek uygulamasının işidir (`adapters.py` ve altındaki `infra` istemcisi); lib bunları bilmez. Port metodu ya sonucu döner ya da lib'in `ports.py`'de tanımladığı tek istisnayı (örneğin `LlmUnavailable`) fırlatır. Uzun port çağrısı `async` ise görev iptali yukarı geçer, motor yakalamaz.
8. **Asıl çağrı ve yardımcı adım** (LD). Kararı üreten çağrı asıldır. O düşünce istisna çağırana çıkar. Özet, olgu, ikinci bir açıklama gibi yardımcı adım düşünce tur bozulmaz. Sonuç tipinde `degraded` listesi durur. Her öğe adımın adını ve port istisnasını taşır. Liste boşsa tur tamdır. Tek "eksik" bayrağı yetmez.
9. **İlerleme portu** (LP). `ProgressSink` kararı değiştirmez. Hatası yutulur ve `degraded` listesine yazılmaz. Yutma dardır (`except SinkError`). Geniş `except Exception` ile bütün portlar yutulmaz.
10. **Yan yana aşama** (inceleme). Birbirinin çıktısına bakmayan aşamaları cephe yan yana koşturabilir. Aşamalar birbirini import etmez. Ortak veri argümanla girer. Sırayı yine yalnız `engine.py` bilir. L4 durur.

Örnek: saat portu, test çifti ve motor.

```python
# lib/pricing/ports.py
from datetime import datetime
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime: ...


# lib/pricing/testing.py        yalnız testler kullanır
from datetime import datetime


class FixedClock:
    def __init__(self, at: datetime) -> None:
        self.at = at

    def now(self) -> datetime:
        return self.at


# lib/pricing/engine.py
class PricingEngine:
    def __init__(self, config: PricingConfig, clock: Clock) -> None:
        self.config, self.clock = config, clock

    def quote(self, request: QuoteRequest) -> Quote: ...
```

Gerçek saat uygulaması (`SystemClock`) feature'ın `adapters.py`'sindedir; `bootstrap` onu `wiring.py` üzerinden motora verir.

## testing.py

`testing.py` yalnız testlerin kullandığı port test çiftlerini taşır. Üretim kodu onu import etmez (LK yalnız importu denetler); adların `__all__`'da yer almaması inceleme kuralıdır. Testler kaynak ağacının dışında olduğu için L3 onlara uygulanmaz:

```python
from app.lib.pricing.testing import FixedClock      # testte serbest
```

Test çifti, porta ikinci bir uygulama sayılır; bu yüzden tek gerçek uygulamalı port yeterlidir.

## Ortak kurallar

### Somut I/O yok (L1)

Saf bir paket çalışma anında dış dünyaya dokunmaz. Denetim sözdizim ağacıyla yapılır, takma adlar çözülür (`from datetime import datetime as dt; dt.now()` yakalanır). `if TYPE_CHECKING:` bloğundaki importlar çalışma anında yüklenmediği için sayılmaz.

| Tür | Yasak ad ve modüller (çekirdek `lib_rules`) |
|---|---|
| saat | `datetime.now/utcnow/today`, `date.today`, `time.time/time_ns/monotonic/perf_counter/sleep` |
| rastgelelik | `random`, `secrets`, `uuid.uuid1/uuid4`, `os.urandom` |
| ortam | `os.environ`, `os.getenv`, `os.putenv` |
| dosya | `open`, `io.open`, `os.listdir/remove/makedirs/getcwd/walk/scandir/rename/stat`, `Path.cwd/home`; `pathlib` import eden modülde `read_text`, `write_text`, `read_bytes`, `write_bytes`, `open`, `exists`, `is_file`, `is_dir`, `glob`, `rglob`, `stat`, `mkdir`, `unlink`, `iterdir`, `rmdir`, `touch`; `shutil`, `tempfile`, `glob` modülleri |
| süreç | `subprocess`, `multiprocessing`, `os.system`, `os.popen` |
| ağ | `socket`, `ssl`, `http.client`, `http.server`, `urllib.request`, `smtplib`, `ftplib` |
| veritabanı | `sqlite3` |
| log | `logging` (lib log yazmaz: kararını sonuç tipinde döner, feature loglar) |

Gerekçeli istisna insan onayıyla `arch/architecture.yaml` `exceptions` listesine yazılır:

```yaml
exceptions:
  - {from: lib/recovery/codes.py, to: secrets, why: "kurtarma kodu: kriptografik rastgelelik"}
```

`from` dosya ya da klasör, `to` modül ya da noktalı addır. Statik analiz izin verilen bir paketin içine gizlenmiş I/O'yu göremez; bu yüzden L2 L1'in tamamlayıcısıdır.

### Dış paket izin listesi (L2)

lib yalnız standart kütüphaneyi ve saf paketleri kullanır: çekirdeğin listesi (`pydantic`, `pydantic_core`, `annotated_types`, `typing_extensions`, `regex`) artı projenin insan onayı ve gerekçeyle eklediği modüller:

```yaml
lib:
  external:
    - {module: argon2, why: "parola özeti: deterministik hesaplama"}
```

`module` alt modül de olabilir (`argon2.low_level`). Veritabanı, HTTP ve kuyruk istemcileri listede olmadığı için burada yakalanır.

### Tek kanonik yol (LT uyarısı)

lib'in iş tipi lib'in paket kökünden alınır. Feature onu kendi yüzeyinden yeniden dışa açmaz, başka bir feature onu o feature üzerinden almaz. lib tipi `interface`'e (HTTP gövdesi, CLI çıktısı) ulaşmaz: dış sözleşme feature'ın `*Out`'udur. İki ayrı alanın lib paketi aynı kavrama ihtiyaç duyarsa her paket kavramı kendi dilinde tanımlar, feature çevirir; kavram gerçekten tek alanınsa iki paket birleşir (karar `arch/decisions.yaml`'a yazılır).

### Boyut ve imza (SZ uyarısı, C2L hatası)

- Her lib modülü en çok 400 **kod satırı** olmalıdır; boş satır, yalnız yorum taşıyan satır ve docstring sayılmaz. Aşılırsa SZ uyarısı çıkar (uyarıdır, işi durdurmaz).
- `__all__`'daki fonksiyon ve metotların parametre ve dönüş tipleri yazılıdır; `dict`, `Any`, `object`, `Mapping` gibi ham tipler yalnız `_özel` fonksiyonlarda kalır (C2L). Parametreli kap (`dict[str, Rights]`) ham sayılmaz; yalnız içindeki tipe bakılır. İstisna ve enum alt sınıfları denetlenmez.

### Hata

lib kararı sonuç tipinde döner. Yol baştan seçilir. Aynı fonksiyon hem istisna fırlatıp hem liste doldurmaz.

Tek çağrı bozuksa lib kendi istisnasını fırlatır (`types.py` ya da `errors.py`). Örnek: boş kimlik, aralık dışı tek sayı. Hata koduna ve HTTP durumuna çeviri feature'dadır. lib model, oturum ya da istemci almaz (lib `infra`'yı import edemez, B1; argümanla geçen modeli inceleyici arar); çeviri servis metodunda ya da aynı `service.py`'deki `_özel` fonksiyondadır, ayrı eşleyici dosyası açılmaz.

Bir belgenin, katalogun ya da paketin bütünü denetleniyorsa lib ihlal listesi döner. İlk hatada durmaz. Boş liste serbest demektir. İhlal tipi `types.py` içindedir. Alanları sabittir: kural kimliği, yer (alan ya da satır), kısa neden. `dict` ve `Any` dönmez (C2L). Feature listeyi kendi hata koduna çevirir.

`layout check` LS (alana yazma), LD (`degraded` listesi), LP (geniş yutma) yollarını seçer. Portun önceden yüklenebilir olup olmadığı ve retry'nin adapter'da durması incelemede kalır.

## Feature ile birlikte kullanım

```python
# features/billing/service.py
from app.lib.pricing import Clock, PricingEngine, QuoteRequest      # ✓ paket kökünden

class BillingService:
    def __init__(self, uow_factory, engine: PricingEngine) -> None: ...

    async def quote(self, data: QuoteIn, actor: BillingActor) -> QuoteOut:
        with self.uow_factory(actor.tenant_id) as uow:               # UoW-1: yükle
            plan = uow.plans.get(data.plan_id)
        result = self.engine.quote(QuoteRequest(plan=plan.code, seats=data.seats))   # karar lib'de, transaction dışı
        return QuoteOut(total=result.total)
```

## Örnekler

✗ lib içinde saat, rastgelelik ve dosya:

```python
# lib/refunds/windows.py
import random
from datetime import datetime
from pathlib import Path

def stamp() -> str:
    return str(datetime.now())            # ✗ L1 (saat)

def pick(items: list) -> object:
    return random.choice(items)           # ✗ L1 (rastgelelik)

def load(p: str) -> str:
    return Path(p).read_text()            # ✗ L1 (dosya)
```

✓ Değer argümanla gelir:

```python
# lib/refunds/windows.py
from datetime import datetime, timedelta

def refundable(paid_at: datetime, now: datetime, days: int) -> bool:
    return now - paid_at <= timedelta(days=days)
```

✓ Bütün bir belge denetlenir, ilk hatada durulmaz:

```python
# lib/catalog/types.py
from dataclasses import dataclass

@dataclass(frozen=True)
class Violation:
    rule: str
    where: str
    reason: str

# lib/catalog/validate.py
def validate(snapshot: CatalogSnapshot) -> tuple[Violation, ...]:
    """Boş tuple serbest demektir."""
```

✓ Parola politikası ve özet lib'dedir. Sır üretilmez. Anahtar kurucudan gelir:

```python
# lib/credentials/policy.py
from enum import Enum

class PasswordProblem(str, Enum):
    too_short = "too_short"

def check(password: str) -> PasswordProblem | None: ...

# lib/credentials/hasher.py
class PasswordHasher:
    def __init__(self, time_cost: int, memory_cost: int) -> None: ...
    def verify(self, password: str, digest: str) -> bool: ...
```

✗ Başka bir feature'ın lib'e dışarıdan erişmesi:

```python
from app.lib.pricing.engine import PricingEngine          # ✗ L3: yalnız paket kökünden
from app.lib.pricing.testing import FixedClock            # ✗ LK: testing.py üretimde yok
```

✓

```python
from app.lib.pricing import PricingEngine
```

## Planlı ağaç

Onaydan önce her lib paketinin türü ve dosyaları `arch/libs.yaml` içine yazılır. Saf paket düzdür: konu başına bir modül, alt klasör yok. Motor iskeleti ve bir seviye aşama klasörü taşır. Aynı kavram birden çok dosyaya bölünmez. Kısa dosya tek başına kusur değildir. Yazımdan sonra `nightshift layout check` kod ağacını bu kayıtla karşılaştırır (LA).

## Paket kartı ve çapa

`nightshift layout facts` her lib paketi için `arch/packages/lib.<ad>.yaml` kartına bir `lib` bölümü yazar: yüzey (cephe, config, port, tip, fonksiyon), port uygulayıcıları (aynı metotları taşıyan sınıflar; bulunamazsa `bilinmiyor`, uydurulmaz) ve test çiftleri, saflık durumu, aşamalar ya da konu modülleri (seviye, döngü, kod satırı, kapı) ve tiplerin dolaştığı yerler. `nightshift layout anchor lib/<ad>` bu özeti basar; `nightshift layout anchor lib/<ad> <aşama>` aşamanın modüllerini gösterir. Komutlar [commands/layout.md](../commands/layout.md)'de.

## İlgili kural kodları

| Kod | Konu | Tür |
|---|---|---|
| B1, B2 | lib yalnız `core`'u import eder; lib paketleri birbirini import etmez | hata |
| L1 | Somut I/O yok | hata |
| L2 | Dış paket izin listesi | hata |
| L3 | Başka katman lib'e yalnız paket kökünden girer | hata |
| L4 | Motor katmanı: kapı, yukarıyı bilmeme | hata |
| LK | `testing.py` üretimde import edilmez | hata |
| LY | lib içinde döngü | hata |
| LS | Motor cephesi durumsuz | hata |
| LD | Port varken `degraded: list` | hata |
| LP | Motor geniş except yutması | hata |
| LT | Tip kanonik yol dışında ya da interface'te | uyarı |
| SZ | Modül 400 kod satırını aştı | uyarı |
| LA | Planlı lib ağacı kodla uyuşmuyor | hata |
| C2L | Açık imzada ham tip | hata |
| D0–D2 | `__init__.py`: sözdizimi, amaç satırı, `__all__` | hata |

Her birinin ✗/✓ örneği ve düzeltmesi [rules.md](rules.md)'de.
