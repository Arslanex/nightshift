# Öneri: backend lib mimarisi (0.8.0 planı)

Bu belge nightshift backend standardının **lib** katmanı için hedef mimariyi, katmanlar arası ilişkiyi, `arch/` içinde neyin izleneceğini ve bunu getirecek sürümün planını anlatır. Bağımsız gözden geçirme içindir: okuyanın nightshift'i ya da herhangi bir projeyi bilmesi gerekmez.

- **Durum:** 0.8.0'da uygulandı (2. sürüm, ilk dış gözden geçirmeden sonra). Uygulamada değişenler: motoru feature'ın `wiring.py`'si kurar, bootstrap onu çağırır (bootstrap lib'i import etmez; katman matrisi değişmedi); örnek projeye motor eklenmedi, motor kuralları testlerde kurulan küçük bir motorla sınanıyor; iskeletlere uydurma aşama konmadı, kurallar yorum olarak yazıldı.
- **Kapsam:** yalnız `lib` katmanı ve onun diğer katmanlarla sınırı. Feature kuralları (0.7.1) değişmez.
- **Kaynak:** standart `standards/backend/README.md` (insan için) ve `core.yaml` (denetim için) dosyalarından oluşur. Denetim `nightshift layout check`, türetilen harita `nightshift layout facts` ve `nightshift layout anchor` ile çalışır.

### nightshift'te bugün zaten olanlar (gözden geçirenin bilmesi için)

- **Gerekçeli istisna mekanizması:** `arch/architecture.yaml` içinde `exceptions: [{from, to, why}]`. `why` zorunlu; yoksa denetim başlamaz. Bu plan yeni bir istisna biçimi icat etmez, bunu kullanır.
- **Taban listesi:** standart sonradan uygulanan projede eski hatalar `arch/baseline.json`'da tutulur, yeni hatalar engellenir, liste yalnız küçülür. Yeni hata kuralları var olan projeleri bu yolla durdurmaz.
- **Örnek proje:** `examples/projects/identity` testlerin üzerinde koştuğu küçük, temiz bir backend projesidir.
- **Feature kavram haritası ve döngü taraması (0.7.1):** import grafiği, güçlü bağlı bileşenler ve seviyeler hazır; lib için genelleştirilir.

---

## 1. Bugünkü durum

### 1.1 Standart lib için ne diyor

| Kural | Durum |
|---|---|
| lib yalnız `core`'u import eder | var, denetleniyor (B1) |
| lib paketleri birbirini import etmez | var, denetleniyor (B2) |
| Her lib paketi bir klasör, `__init__.py` zorunlu, ilk satırı amaç, `__all__` dışa açık yüzey | var, denetleniyor (A3, D1, D2) |
| Kullanıcısı olmayan lib paketi | uyarı (B5) |
| İki iskelet: `pure` (saf kurallar) ve `engine` (motor: cephe + port) | var (`nightshift layout scaffold lib <ad> --kind ...`) |
| "lib saf karardır, I/O yok" | **yazılı ama denetlenmiyor** |
| Port `lib/<ad>/ports.py`'de, uygulaması feature'ın `adapters.py`'sinde | yazılı, kısmen denetleniyor (feature'da `Protocol` yasak, C5) |
| Paketin iç düzeni (dosyalar, alt paketler, boyut, döngü) | **yok** |
| Başka paketlerin lib'i paket kökünden import etmesi | **yok** (feature'lar için var, lib için yok) |
| lib tiplerinin dolaşımı | **yok** |

### 1.2 `arch/` lib için ne tutuyor

Her lib paketinin bir kartı var (`arch/packages/lib.<ad>.yaml`): tür, amaç, bağımlılıklar, kullananlar, portlar ve dışarıdan kullanılan işlemlerin imzaları. Eksikler:

- Motorun iç düzeni görünmüyor; çapa 50 dosyalık düz liste basıyor.
- Port uygulayıcıları çoğu zaman boş görünüyor: yalnız aynı metotları taşıyan sınıflar aranıyor.
- Saflık durumu, dış paketlerin gerekçesi ve paketin tiplerinin kimlere, hangi yoldan ulaştığı tutulmuyor.

### 1.3 Gerçek bir projede gözlenenler

Standardı uygulayan, dört lib paketi olan bir projede (iki motor, ~5.500'er satır; iki saf kural paketi, 2.000 ve 500 satır) ölçüldü.

**İyi olanlar.** Saat, ortam değişkeni, dosya, ağ, veritabanı, log çağrısı yok; zaman motora port ya da argümanla geliyor. lib paketleri birbirini import etmiyor. Dışarıdan hiçbir dosya paket kökünü atlamıyor. Portlar `ports.py`'de, uygulamaları feature'ların `adapters.py`'sinde, test çiftleri `testing.py`'de.

**Sorunlar.**

1. Bir motorda iki aşama birbirini import ediyor.
2. Bir motorun cephesi kendi paketinin 17 modülünü import ediyor; bazılarında aşamanın kapısını atlıyor, birinde kendi paket kökünü import ediyor.
3. Saf bir kural paketi 113 ad dışa açıyor; 16'sını hiçbir dış kod adıyla kullanmıyor.
4. Bir kriptografi paketi parola tuzu ve kurtarma kodu üretmek için `secrets` kullanıyor: saflık kuralının sessiz istisnası.
5. Bir feature, lib'in tiplerini kendi yüzeyinden yeniden dışa açıyor; iki başka feature aynı tipleri o feature üzerinden alıyor. Aynı tipin iki import yolu var.
6. Bir HTTP rotası, bir motorun iç tipini feature üzerinden alıyor.
7. İki motor cephesi 400 satırın üstünde; boyut uyarısı lib'e uygulanmadığı için görünmüyor.

---

## 2. lib'in görevi

> **lib, projenin iş kararlarını veren koddur ve hiçbir somut I/O yapmaz.** Saf kural paketi yalnız hesaplar. Motor, çalışmanın ortasında dış işe ihtiyaç duyarsa bunu yalnız kendi portlarından ister; portların uygulamaları lib'in dışındadır.

Kısaca: **lib kararın sahibidir, feature o kararın uygulamadaki işleticisidir.** Feature veriyi yükler, lib'e verir, sonucu kaydeder.

| Soru | Cevap |
|---|---|
| Girdi alıp karar veriyor, I/O yok mu? | `lib/<ad>` (saf kural paketi) |
| Karar verirken çalışmanın ortasında dış iş gerekiyor mu (LLM çağrısı, arama, ilerleme bildirimi)? | `lib/<ad>` motor; dış iş port ile, uygulaması feature'da |
| Transaction, kilit, hak, yetki, kaydetme akışı mı? | `features/<ad>` servisi (lib'i çağırır) |
| Dış sisteme açılan istemci mi? | `infra/<ad>` |
| Kriptografik sır, tuz, kimlik üretmek mi? | Üretim feature ya da infra'da; lib üretilmiş değeri argümanla alır (hesaplama ve doğrulama lib'de kalır) |

`async` bir tür ölçütü değildir. Saf kural paketi varsayılan olarak senkrondur; tür, I/O ihtiyacına göre seçilir.

---

## 3. İki tür lib paketi

### 3.1 Saf kural paketi (`pure`)

```
lib/pricing/
├── __init__.py      amaç + __all__: kararlar ve onların tipleri
├── types.py         ortak tipler (değer nesneleri, enum'lar)
├── refunds.py       konu başına bir modül: bir karar ailesi
├── upgrades.py
└── windows.py
```

- Konu başına bir modül. Modüller `types.py`'yi ve birbirini kullanabilir; döngü olmaz.
- Port yok. Port gerekiyorsa paket motordur.
- Alt paket yok. Konu kendi içinde bölünecek kadar büyüdüyse paket motora dönüşüyor ya da ikiye ayrılıyor demektir.
- Açık fonksiyonların girdisi ve çıktısı tiplidir.

### 3.2 Motor (`engine`)

```
lib/evaluation/
├── __init__.py          amaç + __all__: cephe, config, portlar, sonuç tipleri
├── engine.py            cephe: tek orkestratör
├── config.py            ayarlar (frozen)
├── ports.py             Protocol'ler: yalnız çalışmanın ortasındaki dış iş
├── types.py             paketin dış sözleşmesi: girdi ve sonuç tipleri
├── testing.py           port test çiftleri (yalnız testler kullanır)
├── text.py              aşamaların ortak saf yardımcıları (isteğe bağlı)
│
├── assessment/          aşama
│   ├── __init__.py      aşamanın kapısı
│   ├── assess.py
│   └── quotes.py
├── rules/               aşama
│   ├── __init__.py
│   └── conflicts.py
└── scoring/             aşama
    ├── __init__.py
    └── score.py
```

1. **Cephe tek orkestratördür.** Aşamaları sırayla çağıran yalnız `engine.py`'dir. Feature motoru yalnız paket kökünden, cephe üzerinden kullanır.
2. **Aşamalar kapıdan kullanılır.** `from .scoring import score`; `from .scoring.score import ...` değil.
3. **Aşamalar yukarıyı bilmez.** Bir aşama `engine.py`'yi ve paket kökünü import edemez; kök yardımcılarını ve gerekirse başka bir aşamanın kapısını kullanır.
4. **Aşamalar ve modüller döngü kurmaz.** Aşamalar arası bağımlılık sıralanabilir olmalıdır. İki aşama birbirine ihtiyaç duyuyorsa ortak kısım köke iner.
5. **Kök yardımcısı ortak olmalıdır.** Yalnız bir aşamanın kullandığı yardımcı o aşamanın içine taşınır.
6. **Port yalnız çalışmanın ortasındaki dış iş içindir.** Girdi önceden yüklenip argümanla verilebiliyorsa port açılmaz. Port tek uygulamalı olabilir; test çifti ikinci uygulama sayılır. Zaman port ya da argümanla, rastgele değer argümanla gelir.

### 3.3 Motorun ve portların ömrü

- **Motor durumsuzdur.** Bir çağrının verisi motorun alanlarında saklanmaz; aynı motor nesnesi eşzamanlı çağrılarda güvenle paylaşılır.
- **Süreç ömürlü olanlar kurucudan gelir.** LLM istemcisi, saat, config gibi bütün çağrılar için aynı olanlar motorun kurucusuna verilir; motoru `bootstrap.py` bir kez kurar.
- **İşe ya da kullanıcıya özgü olanlar çağrıyla gelir.** İlerleme bildirimi gibi tek bir işe ait port, cephe metodunun argümanıdır; kurucuya verilmez.

### 3.4 `testing.py`

- Yalnız testler kullanır: üretim kodu (lib, feature, infra, interface, worker, bootstrap) import edemez.
- `__all__`'da yer almaz; testler `from app.lib.evaluation.testing import FixedClock` ile alır.

### 3.5 İkisinde ortak

- **Boyut:** her modül 400 kod satırında uyarı verir (feature servisleriyle aynı sayım).
- **Yüzey:** `__all__` paketin sözleşmesidir: cephe ya da kararlar, config, portlar ve bunların girdi/çıktı tipleri.
- **Dış paket:** yalnız izin listesindeki saf üçüncü taraf paketler (bölüm 5.2).

---

## 4. lib ve diğer katmanlar

```
interface ──▶ features ──▶ lib ──▶ core
                 │          ▲
                 │          │ port (Protocol, lib/<ad>/ports.py)
                 └─ adapters.py (port uygulaması, infra'yı kullanır)
```

| İlişki | Kural |
|---|---|
| **features → lib** | Serbest, yalnız paket kökünden. Feature lib'i servis metodunun "karar" adımında çağırır: yükle → model'den lib tipine çevir → **lib ile karar** → sonucu modele çevir → kaydet. |
| **lib → features, infra, interface, worker, bootstrap** | Yasak. |
| **lib → lib** | Yasak. |
| **lib → core** | Serbest: genel teknik sözleşmeler ve temel tipler. |
| **interface, worker → lib** | Yasak. Girişler yalnız feature'ı çağırır. |
| **bootstrap → lib** | Yok: motoru feature'ın `wiring.py`'si kurar, bootstrap onu çağırır. |
| **Port uygulaması** | Feature'ın `adapters.py`'sinde. Infra'yı kullanır, iş kararı vermez. |
| **Veri** | lib'e model, oturum ya da istemci girmez; lib'den yalnız lib tipi çıkar. Çeviri feature'dadır. |

### 4.1 Tip sahipliği ve dolaşımı

**Her tipin tek bir kanonik import yolu vardır.**

| Tip | Sahibi ve kanonik yolu |
|---|---|
| lib'in iş tipi (`Operation`, `Allocation`) | lib'in paket kökü: `from app.lib.pricing import Operation`. Kullanan her feature oradan alır. Feature bu tipi kendi yüzeyinden yeniden dışa açmaz. |
| Feature'ın kendi sözlüğü | Feature'ın paket kökü |
| Genel teknik tip (kimlik, sayfa, aktör) | `core` |
| Dış sözleşme (HTTP gövdesi, CLI çıktısı) | Feature'ın `*Out`'u. lib tipi buraya kadar gelmez. |

### 4.2 Ortak kavram ve `core`

- `core` yalnız genel teknik sözleşmeleri ve temel tipleri taşır. Bir iş kavramı sırf iki yerde kullanılıyor diye `core`'a taşınmaz.
- Aynı iş alanının kavramları aynı lib paketinde durur.
- İki farklı iş alanının lib paketi aynı kavrama ihtiyaç duyarsa (lib → lib yasak olduğu için): her paket kavramı kendi dilinde tanımlar, feature aradaki çeviriyi yapar. Kavram gerçekten tek bir alanınsa iki paket birleşir. Hangisi olduğu bir mimari karardır, `arch/decisions.yaml`'a yazılır.

---

## 5. Denetim: yeni kurallar

| Kod | Tür | Ne yakalar |
|---|---|---|
| **L1** saflık | hata | lib'de somut I/O: saat, rastgelelik, ortam, dosya, süreç. Sözdizim ağacıyla bulunur (5.1). |
| **L2** dış paket | hata | lib'de izin listesinde olmayan üçüncü taraf paket (5.2). Veritabanı, HTTP, kuyruk istemcileri listede olmadığı için buraya düşer. |
| **L3** paket kökü | hata | Başka katmandan lib'in iç modülüne import. |
| **L4** motor katmanı | hata | Aşamanın `engine.py`'yi ya da paket kökünü import etmesi; cephenin aşama kapısını atlaması; kök yardımcısının aşama import etmesi. |
| **LY** iç döngü | uyarı | lib paketi içinde modüller ya da aşamalar arası döngü (doğrudan, dolaylı). `TYPE_CHECKING` altındakiler sayılmaz. |
| **LT** tip yolu | uyarı | Bir lib tipinin kanonik yol dışından alınması (feature yüzeyi üzerinden) ya da interface'e ulaşması. |
| **LK** test çifti | hata | Üretim kodunun `testing.py`'yi import etmesi; `testing.py` adlarının `__all__`'da olması. |
| **SZ** | uyarı | Boyut uyarısı lib modüllerine genişler (her modül, 400 kod satırı). |
| **C2L** açık imza | uyarı | lib'in `__all__`'daki fonksiyon ve metotlarında `dict`, `Any`, tipsiz parametre ya da dönüş. |

Hatalar standart sonradan uygulanan projede taban listesine girer: eskiler görünür kalır, yeni ihlal engellenir.

### 5.1 L1: sözdizim ağacıyla

Desen eşleştirme değil, sözdizim ağacı kullanılır; takma adlar çözülür (`from datetime import datetime as dt` → `dt.now()` yakalanır).

1. **Importlar:** modülün her importu takma adıyla çözülür.
2. **Yasak modüller:** `random`, `secrets`, `subprocess`, `socket`, `os.environ` erişimi, `uuid.uuid1/uuid4`.
3. **Yasak çağrılar:** `datetime.now/utcnow/today`, `date.today`, `time.time/monotonic/perf_counter/sleep`, `open`, `Path.read_text/write_text/read_bytes/write_bytes/open/unlink/mkdir`, `os.getenv`.
4. **İstisna:** var olan mekanizma: `exceptions: [{from: "lib/<ad>/<dosya>.py", to: "<modül>", why: "..."}]`.

Liste `core.yaml`'da tutulur; proje genişletemez, yalnız istisna yazar.

**Sınır:** statik analiz izin verilen bir paketin içine gizlenmiş I/O'yu göremez; dinamik import ve `getattr` hileleri yakalanmaz. Bu yüzden L2 (izin listesi) L1'in tamamlayıcısıdır.

### 5.2 L2: izin listesi

Standart kısa bir saf paket listesiyle gelir: `pydantic`, `regex`, `dataclasses` ve standart kütüphanenin saf modülleri. Proje ekler, gerekçe zorunlu:

```yaml
lib:
  external:
    - {module: "argon2", why: "parola özeti: deterministik kriptografik hesaplama"}
    - {module: "jwt", why: "jeton imzalama ve doğrulama; anahtar argümanla gelir"}
```

`module` bir paket ya da alt modül olabilir (`argon2.low_level`); daha dar yazmak serbesttir.

---

## 6. `arch/` içinde neler izlenir

lib paket kartına eklenen bölümler. Hepsi koddan türetilir; insan alanları (`purpose`, `contracts`, `notes`) değişmez. Satır sayısı değişimi kartı bayatlatmaz.

```yaml
package: lib/evaluation
kind: engine
purpose: "Başvuru değerlendirme motoru: karar veren saf kod; tek cephe EvaluationEngine."
surface:                       # __all__ türlere ayrılmış
  facade: [EvaluationEngine]
  config: [EvaluationConfig]
  ports: [Clock, ProgressSink]
  types: [EvaluationInput, EvaluationResult, SectionResult]
  unused: [CheckFlag]          # dışarıda adıyla kullanılmayan (bilgi; dönüş tipi olabilir)
ports:
  Clock:        {implemented_by: [bilinmiyor], test_double: FixedClock}
  ProgressSink: {implemented_by: ["features/evaluations/adapters.py:RedisProgressSink"], test_double: ListSink}
purity: {state: temiz, exceptions: []}
external: ["pydantic 2.13.5"]
stages:                        # yalnız engine
  levels: [[rules, scoring], [assessment], [agents]]
  cycles: []
  items:
    assessment: {lines: 520, modules: 4, gate: [assess, verified_quotes]}
    rules:      {lines: 710, modules: 6}
  helpers: {text: [assessment, rules], numbers: [scoring]}   # kök yardımcısı → kullanan aşamalar
  facade: {lines: 330, reaches_inside: []}
types_crossing:
  consumers: [features/evaluations, features/assistant]
  off_path: []                 # LT: kanonik yol dışından alınanlar
  interface: []                # LT
```

- **Port uygulayıcısı:** aynı metotları taşıyan sınıflar ve `testing.py`'deki çiftler bulunur. Bulunamayan uygulayıcı (fonksiyon, fabrika, enjeksiyon) uydurulmaz, `bilinmiyor` yazılır.
- **Saf kural paketinde** `stages` yerine `modules`: konu modülleri, kod satırları, aralarındaki yön ve döngü.

`nightshift layout anchor lib/<ad>` önce özeti basar; aşamanın modülleri istenince gelir (feature'daki kavram ayrıntısıyla aynı desen):

```
lib/evaluation  Başvuru değerlendirme motoru · engine · saf
  cephe: EvaluationEngine(llm, config, clock)
  portlar: Clock ← bilinmiyor · test: FixedClock
           ProgressSink ← RedisProgressSink (features/evaluations) · test: ListSink
  aşamalar (seviye: yalnız alttakileri kullanır): 4 aşama · döngü yok
     0  rules · scoring
     1  assessment
     2  agents
  kullanan: features/evaluations, features/assistant
  ayrıntı: nightshift layout anchor lib/evaluation <aşama> · dosyalar: --files
```

Proje haritasında (`nightshift layout anchor`) lib satırları tür, saflık ve kullananları gösterir:

```
lib/pricing      Ödeme kuralları · pure · saf · ← pricing, assistant, evaluations
lib/evaluation   Değerlendirme motoru · engine · saf · ← evaluations
```

---

## 7. Var olan projelere etkisi

Gözlenen projede beklenen bulgular:

| Kural | Beklenen | Nasıl kapanır |
|---|---|---|
| L1 | 3 (kriptografi paketinde `secrets`) | Üretim feature'a taşınır, ya da geçici gerekçeli istisna |
| L2 | 2 (`argon2`, `jwt`) | Gerekçeyle izin listesine eklenir |
| L3, LK | 0 | — |
| L4 | 1 grup (cephe kapıyı atlıyor, kökü import ediyor) | Taban listesine girer; düzeltilince çıkar |
| LY | 1 (motor içi döngü) | Ortak yardımcı köke iner |
| LT | ~35 import (bir feature'ın yeniden dışa açtığı lib tipleri) + 1 (HTTP rotası) | Importlar lib köküne çevrilir (mekanik); rota feature'ın `*Out`'unu kullanır |
| SZ | 2 (iki cephe) | Bilgi; gerekirse aşama açılır |
| C2L | 3 (`dict` ile ayrıştıran fonksiyonlar) | Tipli girdi |

Kartlar bir kez "kodla uyuşmuyor" uyarısı verir; `nightshift layout facts` ile yenilenir.

---

## 8. Bilinçli olarak önerilmeyenler

| Öneri | Neden alınmadı |
|---|---|
| lib'e `*In` / `*Out` zorunluluğu | lib tipleri iş dilidir; servis sözleşmesi feature'ındır |
| "Kullanılmayan dışa açık ad" uyarısı | Dönüş tipleri adıyla kullanılmadan da açık olmalıdır; kartta bilgi yeter |
| Ortak lib paketi | `common`, `utils` zaten yasak ad; ortak olan ya çekirdektir ya iki paket birdir |
| Her aşamaya ayrı port | Port yalnız çalışmanın ortasındaki dış iş içindir |
| Kartta ayrı `effect_boundary` / `io_policy` alanı | Tür (`pure` / `engine`) ve `ports` aynı bilgiyi taşır |
| Kartta aşama içi modül haritası | Kartı büyütür; aşamanın modülleri `anchor lib/<ad> <aşama>` ile istenince gelir |
| Kök yardımcısı sayı ya da boyut sınırı | Keyfi; yerine kullanan aşamalar izlenir (yalnız bir aşamanın kullandığı yardımcı oraya taşınır) |
| Modül başına sınıf / metot sayısı, aşama başına sorumluluk ölçümü | Kaliteyle ilişkisi zayıf, gürültü; en uzun metotlar zaten kartta, sorumluluk inceleyicinin işi |
| Test çiftlerini `tests/support/` altına taşımak | Feature testleri de kullanır; kural (üretim import etmez, `__all__`'da yok) aynı güvenceyi verir |
| Port uygulayıcısını enjeksiyon ve fabrika kayıtlarından çözmek | Pahalı ve kırılgan; bulunamayan `bilinmiyor` yazılır |
| `core`'un büyümesini izleyen ayrı ölçüm | Kural (iş kavramı core'a girmez) ve inceleme yeter |
| Ayrı bir referans proje | Var olan örnek proje genişletilir (bölüm 9, adım 10) |

---

## 9. Sürüm planı (0.8.0)

Yeni hata kuralları getirdiği için 0.8.0. Dört aşama, her biri bir öncekine dayanır.

**Aşama 1: mimari sözleşme**

| # | İş | Bitti sayılır |
|---|---|---|
| 1 | Standart metni: lib'in görevi (somut I/O yok, motor portla ister), iki tür, `async` tür ölçütü değil, motor iç düzeni, motor ve port ömrü, `testing.py`, katman tablosu, tip sahipliği ve kanonik yol, ortak kavram ve `core`, kriptografik üretim feature'da | Dış göz okudu, çelişki kalmadı |
| 2 | `core.yaml`: L1 yasak modül ve çağrı listesi, L2 saf paket listesi, lib için boyut ve imza, yeni kodlar | Ayarlar okunuyor |

**Aşama 2: statik denetim**

| # | İş | Bitti sayılır |
|---|---|---|
| 3 | L1 (sözdizim ağacı, takma ad çözümü, `exceptions` ile istisna), L2 (gerekçeli izin listesi), L3, LK | Testler: takma adlı çağrı, `Path` okuma, istisna, gerekçesiz izin reddi |
| 4 | LY ve L4: lib iç grafiği (0.7.1'in grafik kodu genelleşir), motor katman modeli | Testler: iki ve üç düğümlü döngü, `TYPE_CHECKING`, kapı atlama, aşamanın kökü import etmesi |
| 5 | LT (kanonik yol, interface'e ulaşma), SZ ve C2L'nin lib'e genişlemesi | Testler |

**Aşama 3: mimari bilgi (`facts`)**

| # | İş | Bitti sayılır |
|---|---|---|
| 6 | Kartta `surface`, port uygulayıcıları (`bilinmiyor` dahil), `purity`, `external`, `stages` / `modules`, kök yardımcısı kullananları, `types_crossing` | Testler; satır değişimi kartı bayatlatmaz |

**Aşama 4: ajan entegrasyonu ve pilot**

| # | İş | Bitti sayılır |
|---|---|---|
| 7 | `anchor lib/<ad>` özeti, aşama ayrıntısı, proje haritasındaki lib satırları | Motor için tek ekran |
| 8 | İskeletler: `engine` türüne örnek aşama ve test çifti, `pure` türüne örnek konu modülü | Yeni iskelet `check`'ten temiz geçer |
| 9 | Ajan talimatları: writer lib'e yazarken tür, motor düzeni, saflık ve kanonik yolu bilir; reviewer L kurallarını ve "tek dev aşama" kokusunu kontrol listesine alır | |
| 10 | Örnek projeye küçük bir motor ve bir saf kural paketi eklenir; standardın feature ve lib kısımları birlikte orada sınanır | Örnek proje `check`'ten temiz, testler geçer |
| 11 | Gerçek projenin karalama kopyasında `facts`, `check`, `anchor`; bölüm 7'deki beklentilerle karşılaştırma | Beklenmeyen bulgu yok ya da açıklandı |
| 12 | Bağımsız geliştirici incelemesi ve dış göz; düzeltmeler; CHANGELOG, sürüm | Tam test takımı ve korumalar geçer |

---

## 10. Gözden geçirme geçmişi

**1. sürüm → 2. sürüm (ilk dış gözden geçirme).** Alınanlar:

- lib'in görevi "somut I/O yok; motor dış işi yalnız portla ister" diye yeniden yazıldı; iki saflık anlamı ayrıldı.
- L1 desen eşleştirmeden sözdizim ağacına geçti; takma adlar çözülüyor; statik analizin sınırı yazıldı. Veritabanı, HTTP ve kuyruk istemcilerinin L2'ye düştüğü açıklandı.
- L2 izin listesine zorunlu gerekçe ve alt modül düzeyi geldi.
- Kriptografik üretim lib'den çıktı (feature ya da infra üretir, lib argümanla alır); sessiz istisna kalktı.
- `async` tür ölçütü olmaktan çıktı.
- Her tipin tek kanonik yolu var; lib tipleri lib kökünden alınır, feature yeniden dışa açmaz (LT genişledi).
- L4 hata oldu; eski ihlaller taban listesiyle yönetilir.
- Kök yardımcısının ortak olması kuralı ve kullanan aşamaların kartta izlenmesi eklendi.
- Motor ve port ömrü (durumsuz motor, işe özgü port çağrıyla gelir) eklendi.
- `testing.py` kuralları ve LK denetimi eklendi.
- `core`'a iş kavramı taşınmaması ve farklı alanların ortak kavramı için karar kuralı eklendi.
- Port uygulayıcısı bulunamazsa `bilinmiyor` yazılıyor.
- Plan dört aşamaya bölündü; örnek proje standardın birlikte sınandığı yer oldu.

Alınmayanlar ve nedenleri bölüm 8'de.

---

## 11. Gözden geçirenlere sorular

1. **LT ve ortak sözlük:** kanonik yolun lib kökü olması, bir feature'ın kendi iş sözlüğünü lib tipleriyle kurduğu durumda (feature'ın yüzeyi o tiplerle dolu) fazla katı mı?
2. **Kriptografi:** parola özetleme (argon2) tuzu kendi içinde üretiyor. Bunu lib'de hesaplama saymak, "rastgelelik feature'da" kuralıyla çelişir mi?
3. **L4'ün hata olması:** cephe büyüdüğünde aşamaların kapıları da büyür; kapıya her şeyi açmak L4'ü anlamsızlaştırır mı?
4. **Bu kurallarla** standarda uyan ama yine de kötü yapılı bir lib yazmanın en kolay yolu ne?
