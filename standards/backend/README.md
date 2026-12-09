# Backend standardı

Her backend projesi (sohbet botu, mesajlaşma, indirici…) aynı iskeleti kullanır. Değişen yalnız `arch/architecture.yaml` envanteridir.

## Üç katman

| Katman | Dosya | Kim değiştirir |
|---|---|---|
| Evrensel çekirdek | `core.yaml` | Hiçbir proje; yalnız bu paket |
| Profil | `profiles/nosql.yaml`, `profiles/sql.yaml` | Proje seçer |
| Proje envanteri | projenin `arch/architecture.yaml` dosyası | Yalnız insan onayıyla |

## Katmanlar ve import yönü

```
main.py   ─▶ interface/*, worker, bootstrap  süreç seçimi; yüzeyleri burada birleştirir, iş mantığı yok
interface ─▶ features ─▶ lib ─▶ core        interface yalnız features, core, config, bootstrap
            (yüzey ─▶ interface/http)       yüzeyler birbirini bilmez; yalnız http çekirdeğini kullanır
worker    ─▶ features                       worker motoru ve altyapıyı doğrudan çağırmaz
features  ─▶ infra, lib, core, config
infra     ─▶ core, config                   iş kuralı yok
lib       ─▶ core                           saf karar; paketler birbirini import etmez
bootstrap ─▶ infra, features                süreç ömürlü nesneleri bir kez kurar
```

## Bu kod nereye?

| Soru | Cevap |
|---|---|
| Dış sisteme (DB, ağ, LLM, depo) açılıyor mu? | `infra/<ad>` |
| Girdi alıp karar veriyor, I/O yok mu? | `lib/<ad>` (aşağıda: "Bir lib paketi nasıl yazılır") |
| Transaction, kilit, hak, kaydetme akışı mı? | `features/<ad>` servisi |
| Dışarıdan biri mi başlatıyor (istemci, sağlayıcı, ajan, operatör, başka servis)? | `interface/<yüzey>` (aşağıdaki tablo) |
| Biz mi başlatıyoruz (kuyruktaki iş, zamanlı iş)? | `worker` (`kinds.py`, `schedules.py`) |
| Kimin çağırdığı belirsiz mi? | Çağıran katman belirler. Yalnız `interface` kullanıyorsa `infra`'da olamaz |

## Yüzeyin dış sisteme ihtiyacı (kimlik doğrulama gibi)

Ara katman ya da uç (`interface/*`) bir dış sisteme gitmek zorunda kalırsa (jeton ya da belge doğrulama, imza kontrolü,
hız sınırı sayacı) `infra`'yı doğrudan import edemez (B1). Kalıp hep aynıdır:

```
infra/<sağlayıcı>          belgeyi doğrular, ham sonucu döner (iş kuralı yok)
features/<ad>/service.py   XService.authenticate(token) -> kimlik (*Out) ya da hata kodu; kuralı burada (rol, durum)
bootstrap.py               servisi bir kez kurar, yüzeye verir
interface/http/deps.py     yalnız servisi çağırır (FastAPI Depends); hata kodunu tek tablodan HTTP durumuna çevirir
```

Paketi yalnız `bootstrap` kurup yüzeye verirse B5 hatası çıkar (sağlayıcı iş kuralını atlayıp yüzeye sızmış olur).
`deps.py` ortak kayıt dosyasıdır: her yüzey görevi kendi bağımlılığını sona ekler, var olan satırı değiştirmez. Hangi feature: kimliğin sahibi olan (kişiler, hesaplar); yoksa küçük bir `features/auth` açılır. Kimlik doğrulamanın dalları
(geçersiz, süresi dolmuş, askıda) o servisin akışında yazılır ve testlenir; her uç tekrar yazmaz.

## Bir feature nasıl yazılır

Her feature aynı okunur; veri tek yönde ve tek biçimde akar:

```
yüzey (routes/…) ──XIn──▶ servis ──model──▶ depo (infra/<veri>/repos)
                          │  ▲                 │
                          │  └────model────────┘
                          ├──hazır veri──▶ lib (saf karar) ──sonuç tipi──▶ servis
                          └──XOut──▶ yüzey
```

| Dosya | İçinde ne var | Kural |
|---|---|---|
| `schema.py` | `*In`, `*Out` | Başka sınıf olmaz (Enum ve `_özel` taban hariç). Ara nesne, DTO, eşleyici yok (C3, A2) |
| `service.py` | Servis sınıfları: kitle başına (`XService` kullanıcı, `XAdminService` operatör) bir ya da daha çok kavram sınıfı, hepsi aynı dosyada | Açık yüzey `*In` + düz kimlik + bağlam alır, yalnız `*Out` / düz değer / `None` döner; en çok 3 düz değer, fazlası `*In` (C2). İşlem başına sınıf yazılmaz |
| `infra/<veri>/repos/<ad>.py` | Depo | Model alır, model döner; `dict`, `Any`, `**kwargs` yok. `add/save/insert/upsert` tek bir model alır: modeli servis kurar, depo yalnız kaydeder (C4) |
| `infra/<veri>/models` ya da `collections` | Model | Servis modeli buradan (paket kökünden) alır; model servisten dışarı çıkmaz, `XOut`'a doğrudan çevrilir |
| `helpers.py` | Paketin iki yerde kullanılan fonksiyonu | Tek kullanıcılı iş kullanıldığı dosyada `_ad()` olur (HP uyarısı) |
| `errors.py` | Hata kodları | HTTP durumu taşımaz; durum tek tabloda (`interface/http/errors.py`, F8) |

Akış tek servis metodunda yukarıdan aşağı okunur: yükle → karar (`lib` fonksiyonu ya da `_özel` fonksiyon) → modeli kur → depoya ver → `Out` dön. Akış başka dosyaya saklanmaz.

Diğer kurallar:

- **Port yalnız motorundur (C5).** Feature içinde `Protocol` tanımlanmaz. Port `lib/<ad>/ports.py`'de, uygulaması feature'ın `adapters.py`'sinde durur; lib'in `testing.py`'sindeki test çifti ikinci uygulama sayılır (ayrıntı: "Bir lib paketi nasıl yazılır"). Motor veritabanını görmez: okur port ile, yazılacak her şeyi sonuç tipinde döner.
- **Nesne ömrü (C6).** `infra` ve `features` içinde modül düzeyinde istemci, `global` durum, singleton olmaz. Süreç ömürlü nesneyi `bootstrap.py` bir kez kurar; sınıf constructor'dan alır. Saf fonksiyonda `@cache` serbesttir.
- **Yavaş dış çağrı sırasında transaction açık tutulmaz** (öneri, denetlenmez): kilit → yükle → dış çağrı → kaydet. Uzun yükleme ve kaydetme kısımları alt pakette `loading.py` ve `saving.py`'ye alınabilir. Bu iki dosya yalnız depodan okur ve depoya yazar, karar vermez; onları yalnız aynı alt paketin `service.py`'si çağırır (paketin `__init__.py`'si dışa açmaz). Adımların sırası, hata yönetimi, transaction, kilit ve yeniden deneme servis metodunda görünür kalır; "akış başka dosyaya saklanmaz" kuralı bu yüzden bozulmaz.
- **Boyut kod satırıyla ölçülür, ölçü dosyadır.** Her `service.py` (feature kökünde ya da alt pakette) 400 kod satırını geçince SZ uyarısı verir (uyarıdır, işi durdurmaz); boş satır, yalnız yorum taşıyan satır ve docstring sayılmaz (belgelemek boyutu büyütmez). 400 bir inceleme eşiğidir, kalite garantisi değil. Dosya büyüdüğü için bölünecekse çareler sırayla denenir: (1) saf kararı `lib/<ad>`'a taşı; (2) dış çağrılı uzun metodu alt pakette `loading.py` / `saving.py`'ye böl (bu iki dosya feature kökünde açılmaz); (3) kavrama göre alt paket aç: `support/inbox/service.py`. Kardeş `ticket_service.py` açılamaz (A2).
- **Alt paket üç nedenle açılır:** kavramsal ayrışma (dosya birbirinden bağımsız iş kavramlarını taşıyor; boyuttan bağımsızdır, 400'ün altında da açılır ve yukarıdaki sırayı beklemez), ayrı yaşam döngüsü (kendi zamanlaması, dış servisi ya da kendinden başlayıp biten iş akışı) ya da boyut (ilk iki çareden sonra dosya hâlâ sınırı aşıyor). "Admin tarafı" ya da "küçük parça" tek başına neden değildir: admin sınıfı kullanıcı sınıfıyla aynı `service.py`'de, küçük parça üst kavramın servisinde durur.
- **Servisler döngü kurmaz (CY uyarısı).** Alt paket üst paketin `schema.py`, `helpers.py`, `errors.py`'sini kullanabilir; üst `__init__.py` alt paketleri dışa açabilir. Bir `service.py` başka bir alt paketin `service.py`'sini (üstünü, altını ya da aynı üstün altındaki kardeş alt paketi) import edebilir, ama feature içindeki servisler arasında doğrudan (A ↔ B) ya da dolaylı (A → B → C → A) döngü olmaz; `crew layout check` döngüyü yolu ile gösterir. Bağımlılık yönünü seçerken genel olan (çok kavramın kullandığı) aşağıda, özel olan yukarıda durur.
- **Admin işlemi verinin sahibi feature'dadır** (`XAdminService`); ayrı bir "admin" feature'ı başkasının verisine yazmaz. **Admin sınıfı bir düzen tercihidir, güvenlik sınırı değildir:** yetki, yüzeydeki denetime ek olarak servis metodunda bağlamdan (`*Actor`) doğrulanır; worker ya da başka feature çağırdığında da geçerlidir, yetkisiz çağrı testle kapsanır.
- **Kavram haritası koddan türetilir** (bilgidir, kural değildir; feature'ı okumaya başlamak içindir). `crew layout facts` feature'ın paket kartına `concepts` bölümünü yazar: kavramlar (burada kavram = feature kökünün bir alt paketi), import yönüne göre seviyeler (her seviye yalnız alttakileri import eder), döngüler, sınıflar ve kod satırları, en uzun metotlar, alt paketlerin koddan görülen nedeni (`schedule`, alt paketin üst kavramdan farklı olarak kullandığı `infra/<ad>`, `size`: üst servise katılsa sınır aşılır; hiçbiri görülmezse `?`, uyarı değildir). `crew layout anchor features/<ad>` önce bu haritayı basar.
- **Bağlam tipleri projeye özgüdür.** Çekirdek `*Actor`, `*Context`, `*Page`, `PageRequest` tanır; SQL profili `UnitOfWork` ekler; proje `arch/architecture.yaml` içinde `context: [Tip]` ile kendi tipini ekler.

SQL profilinde ek olarak: feature `session.add/execute/…` çağırmaz, veritabanına yalnız depo ile gider (C1).

## Bir lib paketi nasıl yazılır

**lib, projenin iş kararlarını veren koddur ve hiçbir somut I/O yapmaz.** Saf kural paketi yalnız hesaplar. Motor, çalışmanın ortasında dış işe ihtiyaç duyarsa bunu yalnız kendi portlarından ister; portların uygulamaları lib'in dışındadır. Kısaca: lib kararın sahibidir, feature o kararın işleticisidir (yükler, lib'e verir, sonucu kaydeder).

| Soru | Cevap |
|---|---|
| Girdi alıp karar veriyor, I/O yok mu? | Saf kural paketi: `crew layout scaffold lib <ad> --kind pure` |
| Karar verirken çalışmanın ortasında dış iş gerekiyor mu (LLM çağrısı, arama, ilerleme bildirimi), ya da karar birden çok aşamadan geçiyor mu? | Motor: `--kind engine`; dış iş port ile, uygulaması feature'da. Portsuz motor olabilir (yalnız aşamalı saf hesap) |
| Kriptografik sır, tuz, kimlik üretmek mi? | Üretim feature ya da infra'da; lib üretilmiş değeri argümanla alır (hesaplama ve doğrulama lib'de kalır) |
| `async` mı? | Tür ölçütü değildir. Saf kural paketi varsayılan olarak senkrondur; tür I/O ihtiyacına göre seçilir |

**Saf kural paketi (`pure`):** konu başına bir modül (`refunds.py`, `upgrades.py`), ortak tipler `types.py`'de. Modüller birbirini kullanabilir, döngü kurmaz. Port ve alt paket yoktur: port ya da aşama gerekiyorsa paket motordur; konular birbirinden bağımsız kaldıkça paket saf kalır, büyüyorsa ikiye ayrılır.

**Motor (`engine`):**

```
lib/<ad>/
├── __init__.py     amaç + __all__: cephe, config, portlar, sonuç tipleri
├── engine.py       cephe: tek orkestratör
├── config.py       ayarlar (frozen)
├── ports.py        Protocol'ler: yalnız çalışmanın ortasındaki dış iş
├── types.py        dış sözleşme: girdi ve sonuç tipleri
├── testing.py      port test çiftleri (yalnız testler kullanır)
├── text.py         aşamaların ortak saf kodu (isteğe bağlı)
└── <aşama>/        alt paket = aşama; __init__.py aşamanın kapısıdır
```

Terimler: **paket kökü** = `lib/<ad>/__init__.py`; **kök yardımcısı** = kökteki diğer modüller (`types.py`, `config.py`, `ports.py`, `text.py`…; `engine.py` ve `testing.py` hariç); **aşama** = alt paket. Kurallardan L ile başlayanlar denetlenir; "(inceleme)" yazanları reviewer okur.

1. **Cephe tek orkestratördür (inceleme).** Aşamaları sırayla çağıran yalnız `engine.py`'dir. Başka katmanlar lib'i yalnız paket kökünden import eder (L3): `from app.lib.<ad> import XEngine`.
2. **Aşamalar kapıdan kullanılır (L4).** `from .scoring import score`; `from .scoring.score import ...` değil.
3. **Aşamalar yukarıyı bilmez (L4).** Aşama `engine.py`'yi ve paket kökünü import etmez; kök yardımcılarını ve gerekirse başka bir aşamanın kapısını kullanır. Kök yardımcısı aşama import etmez.
4. **Döngü yok (LY uyarısı).** Aşamalar arası ve bir klasördeki modüller arası bağımlılık tek yönlüdür. İki aşama birbirine ihtiyaç duyuyorsa ortak kısım köke iner. Yalnız bir aşamanın kullandığı kök yardımcısı o aşamanın içine taşınır.
5. **Port yalnız çalışmanın ortasındaki dış iş içindir (inceleme).** Girdi önceden yüklenip argümanla verilebiliyorsa port açılmaz. Port tek gerçek uygulamalı olabilir: `testing.py`'deki test çifti ikinci uygulama sayılır. Saat bir porttur (`ports.py`'de `Clock`, kurucudan gelir, testte `FixedClock`); tek bir "şimdi" yetiyorsa argüman da olur. Rastgele değer argümanla gelir. Port çağrısı (LLM gibi) servisin transaction'ı dışında yapılır: kilit → yükle → motor → kaydet.
6. **Motor durumsuzdur (inceleme).** Bir çağrının verisi motorun alanlarında saklanmaz; aynı motor nesnesi eşzamanlı çağrılarda paylaşılır. Bütün çağrılar için aynı olanlar (LLM istemcisi, saat, config) kurucudan gelir. Motor süreç ömürlüdür: kurucu çağrısı feature'ın `wiring.py`'sindedir, onu `bootstrap.py` bir kez çağırır (C6); bootstrap lib'i doğrudan import etmez. Tek bir işe ait port (ilerleme bildirimi gibi) cephe metodunun argümanıdır.

**`testing.py` (LK):** yalnız testler kullanır; üretim kodu import etmez, adları `__all__`'da yer almaz. Testler kaynak ağacının dışındadır, L3 onlara uygulanmaz: `from app.lib.<ad>.testing import FixedClock` ile alırlar.

**Ortak kurallar:**

- **Somut I/O yok (L1).** Saat (`datetime.now`, `time.time`…), rastgelelik (`random`, `secrets`, `uuid4`), ortam (`os.environ`), dosya (`open`, `Path.read_text`…), süreç ve ağ modülleri sözdizim ağacıyla, takma adlar çözülerek aranır. Gerekçeli istisna insan onayıyla `arch/architecture.yaml` içindeki `exceptions` listesine yazılır: `{from: lib/<ad>/<dosya>.py, to: secrets, why: "..."}`. Statik analiz izin verilen bir paketin içine gizlenmiş I/O'yu göremez; bu yüzden L2 L1'in tamamlayıcısıdır.
- **Dış paket izin listesi (L2).** lib yalnız standart kütüphaneyi ve saf paketleri kullanır: çekirdeğin listesi (`pydantic`, `regex`…) artı projenin insan onayı ve gerekçeyle eklediği modüller: `lib: {external: [{module: argon2, why: "parola özeti: deterministik hesaplama"}]}`. `module` alt modül de olabilir (`argon2.low_level`). Veritabanı, HTTP ve kuyruk istemcileri listede olmadığı için burada yakalanır.
- **Tek kanonik yol (LT uyarısı).** lib'in iş tipi lib'in paket kökünden alınır; feature onu kendi yüzeyinden yeniden dışa açmaz, başka feature onu feature üzerinden almaz. lib tipi interface'e (HTTP gövdesi, CLI çıktısı) ulaşmaz: dış sözleşme feature'ın `*Out`'udur. Genel teknik tip (kimlik, sayfa, aktör) `core`'dadır; iş kavramı sırf iki yerde kullanılıyor diye `core`'a taşınmaz. İki ayrı alanın lib paketi aynı kavrama ihtiyaç duyarsa (lib → lib yasak) her paket kavramı kendi dilinde tanımlar, feature çevirir; kavram gerçekten tek alanınsa iki paket birleşir. Hangisi olduğu kullanıcının verdiği mimari karardır (`arch/decisions.yaml`).
- **Boyut (SZ uyarısı)** her lib modülünde 400 kod satırıdır (servisle aynı sayım). **Açık imza (C2L uyarısı):** `__all__`'daki fonksiyon ve metotların parametre ve dönüşü tiplidir; `dict`, `Any` yalnız `_özel` fonksiyonlarda.
- **lib'e model, oturum ya da istemci girmez; lib'den yalnız lib tipi çıkar.** Çeviri servis metodunda ya da aynı `service.py`'deki `_özel` fonksiyondadır; ayrı eşleyici dosyası açılmaz.
- **Hata.** lib kararı sonuç tipinde döner; geçersiz girdi ya da port hatası için kendi istisna sınıflarını fırlatır (`types.py` ya da `errors.py`). Hata koduna ve HTTP durumuna çeviri feature'dadır.

**Paket kartı ve çapa.** `crew layout facts` lib kartına `lib` bölümünü yazar: yüzey (cephe, config, port, tip, fonksiyon; dışarıda adıyla kullanılmayanlar bilgi olarak), port uygulayıcıları (aynı metotları taşıyan sınıflar; bulunamazsa `bilinmiyor`, uydurulmaz) ve test çiftleri, saflık durumu, aşamalar ya da konu modülleri (seviye, döngü, kod satırı, kapı), kök yardımcılarını kullanan aşamalar, tiplerin dolaştığı yerler. `crew layout anchor lib/<ad>` önce bu özeti basar; `crew layout anchor lib/<ad> <aşama>` aşamanın modüllerini gösterir.

## Zorunlu denetim

`crew layout check`. Kurallar: A1 kapalı yerleşim, A2 yasak adlar, A3 feature dosyaları, A4 profil ve birim şekli, B1 katman matrisi, B2 yalıtım (lib paketleri birbirini, yüzeyler birbirini import etmez; çekirdek yüzey bilmez), B3 feature sırası, B4 SDK hapsi, B5 infra kullanımı, C1 içerik (işleyici klasöründe `try` yok; SQL'de feature oturum çağırmaz), C2 servis In/Out, C3 şema adları, C4 depo model alır/döner, C5 feature'da port yok, C6 modül düzeyinde istemci yok, L1 lib'de somut I/O yok, L2 lib dış paket izin listesi, L3 lib'e yalnız paket kökünden, L4 motor katmanı, LK test çifti üretimde yok, S1 işleyici dosya adı, S2 zincir kaydı, S3 işleyici kaydı, F8 HTTP durum tablosu, D0–D2 paket `__init__.py` (sözdizimi, amaç, `__all__`). Uyarılar: HP tek kullanıcılı yardımcı, SZ büyüyen servis ya da lib modülü (kod satırı), CY feature içinde servis döngüsü, LY lib içinde döngü, LT lib tipi kanonik yol dışında ya da interface'te, C2L lib açık imzası, T1 test klasöründe `__init__.py` eksik, AR türetilmiş dosya kodla uyuşmuyor, PK onaylı kart bayat, BL taban listesinde düzelmiş kayıt. Taban listesi (`arch/baseline.json`) bilinen eski hataları tutar; check bunları saymaz ama özet satırında sayısını söyler, `crew layout baseline --list` nerede toplandıklarını gösterir.

Yeni paket elle açılmaz: `crew layout scaffold <katman> <ad> [--kind ...]`.
Kinds: `features` flat | engine (engine: lib motorunu kullanan feature; `wiring.py` motoru kurar, `adapters.py` portları uygular), `lib` engine | pure, `infra` client | store. `interface` için tür yoktur: ad yüzeyin adıdır ve şablon `surfaces/<ad>/` klasöründen kopyalanır (`crew layout scaffold interface webhooks`). `init` boş projede `http` ve `api` yüzeylerini açar.

## NoSQL profili

| SQL'de | NoSQL'de |
|---|---|
| `models/` + göç (`infra/database/migrations/`, alembic `env.py` ve `versions/`; proje kökündeki `alembic.ini` oraya işaret eder) | `collections/` + tek `indexes.py` kaydı |
| UnitOfWork | Çoklu belge transaction'ı yok: idempotency anahtarı + `outbox.py` |
| RLS | Taban repo (`tenant.py`) her sorguya kiracı anahtarını ekler |
| `SKIP LOCKED` kuyruk | İş = belge, `leases.py` ile koşullu güncellemeyle kira |

## Giriş yüzeyleri (interface ve worker)

`interface` dışarının başlattığı her girişi taşır; `worker` bizim başlattığımızı (kuyruk ve saat). Her ikisi de servisi çağırmaktan başka iş yapmaz.

### Kararlar (birbiriyle çelişmez; çelişki gibi görünen sorular burada kapanır)

| Soru | Karar | Neden |
|---|---|---|
| HTTP bir yüzey mi? | Hayır. `interface/http` **taşıma çekirdeğidir**: sunucu, ortak zincir, hata tablosu, `deps.py`. Rota taşımaz. | HTTP üstünden giren birden çok yüzey var (api, admin, webhooks, realtime, mcp); ortak olan tek yerde durur. |
| Webhook'lar api'nin içinde mi? | Hayır. `interface/webhooks` **ayrı yüzey paketidir**, api'nin yanında durur ve aynı çekirdeği kullanır. | Kimlik doğrulaması (imza, oturum değil), zinciri (replay, dedupe), hata davranışı (hızlı 2xx) ve ölçeklenmesi farklı. |
| Ayrı paketse ayrı süreç mi? | Küçükken **aynı süreç**: `main.py` bütün HTTP yüzeylerini tek uygulamada önekleriyle bağlar. Büyüyünce **ayrı süreç**: `python -m app.main http webhooks`. Kod değişmez, yalnız dağıtım. | Paket sınırı kodun sınırıdır, süreç sınırı dağıtımın. İkisi ayrı karar. |
| Yüzeyler birbirini kullanabilir mi? | Hayır (B2). Yüzey yalnız `interface/http` çekirdeğini import eder; çekirdek hiçbir yüzeyi bilmez (B2). Birleştirme `main.py`'de. | Bir yüzeyi ayrı sürece taşırken diğerlerini sürüklememek için. |
| `events` ile `worker` farkı? | `interface/events` başka bir servisin/aracının yayınladığı olayı tüketir (dışarı başlatır). `worker` bizim kuyruğa koyduğumuz işi (`job`) ve zamanlanmış işi (`schedule`) koşar. | Başlatan kim sorusu yeri belirler. |
| `cli` ile `main.py` farkı? | `interface/cli` operatör komutlarıdır (servis çağırır). `main.py` yalnız hangi sürecin kalkacağını seçer, iş mantığı taşımaz. | |
| Hatalar nerede HTTP durumuna çevrilir? | Tek yerde: `interface/http/errors.py` `STATUS` tablosu. HTTP'den giren (http, webhook, ws, tool) her akışın hata kodu orada olmalı (F8). İşleyici `try` yazmaz (C1). CLI ve events kendi `app.py`'sinde karar verir (çıkış kodu, yeniden deneme). | Aynı hata her yüzeyde aynı duruma düşer. |
| Ajan araçları neden `mcp`? | `tools` yasak torba adıdır (A2). Yüzey adı kapalı listededir ve hiçbir ad kuralıyla çakışmaz (test bunu denetler). | |

### Yüzeyler (kapalı liste)

| Yüzey | Kim başlatır | Giriş dosyası | İşleyici klasörü (dosya adı) | Kayıt tablosu | Akış girişi (`arch/flows/<feature>/<kavram>.yaml`) |
|---|---|---|---|---|---|
| `http` | — (çekirdek) | `server.py` + `errors.py`, `deps.py` | — | `STATUS` | — |
| `api` | tarayıcı, mobil, frontend | `app.py` (`PREFIX=/v1`) | `routes/<feature>.py` | `HANDLERS` | `POST /v1/downloads` |
| `admin` | iç ekip paneli | `app.py` (`PREFIX=/admin`) | `routes/<feature>.py` | `HANDLERS` | `GET /admin/users` |
| `webhooks` | ödeme, git, e-posta sağlayıcısı | `app.py` (`POST /webhooks/{provider}`) | `providers/<sağlayıcı>.py` | `EVENTS` | `webhook stripe paid` |
| `realtime` | açık bağlantılı istemci | `app.py` (WebSocket `/{channel}`) | `channels/<feature>.py` | `CHANNELS` | `ws progress` |
| `mcp` | yapay zekâ ajanı | `app.py` (katalog + `POST /{tool}`) | `handlers/<feature>.py` | `TOOLS` | `tool fetch` |
| `events` | başka servis / mesaj aracı | `app.py` (`dispatch`) | `topics/<feature>.py` | `TOPICS` | `event media.removed` |
| `cli` | operatör | `app.py` (`run`) | `commands/<feature>.py` | `COMMANDS` | `cli downloads.get` |
| `worker` | biz (kuyruk, saat) | `app.py` (`RUNTIME`) | — | `kinds.py` `KINDS`, `schedules.py` `SCHEDULES` | `job download`, `schedule sweep` |

Başka giriş: `call` (başka feature'ın çağırdığı servis; sınıf `__all__`'da olmalı).

Her yüzey aynı şekildedir, başka dosya ya da klasör açılamaz (A4):

```
interface/<yüzey>/
  __init__.py          amaç satırı; dışa yalnız `surface` (ya da dispatch/run)
  app.py               PREFIX, MIDDLEWARE = [...], HANDLERS = [...]; tek giriş
  middleware/<ad>.py   yalnız bu yüzeyin zinciri; MIDDLEWARE listesinde değilse S2
  <işleyiciler>/<ad>.py ince: girdi al, servisi çağır, dön; HANDLERS'ta değilse S3, adı feature değilse S1
```

Yol tek kaynaktan kurulur: yüzey `PREFIX` + router `prefix` + uç yolu. Akış dosyası (`arch/flows/<feature>/<kavram>.yaml`) tam yolu yazar (`/v1` + `/downloads` + `""` = `POST /v1/downloads`); öneki değiştirmek akışları kırar ve `verify` bunu gösterir.

### Ara katman (middleware) üç seviyededir

| Seviye | Yeri | Ne için | Örnek |
|---|---|---|---|
| Çekirdek | `interface/http/server.py` `MIDDLEWARE` + `http/middleware/` | Her HTTP isteği, yüzeyden bağımsız | request_id, erişim kaydı, gövde boyu sınırı |
| Yüzey | `interface/<yüzey>/app.py` `MIDDLEWARE` + `<yüzey>/middleware/` | O yüzeyin kimliği ve korumaları | api: cors, oturum, kiracı, hız sınırı; webhooks: replay, dedupe; mcp: ajan anahtarı, bütçe |
| Uç | `interface/http/deps.py` (FastAPI `Depends`) | Tek uca özel koşul | rol, kota, sahiplik |

Sıra listede yazandır, dıştan içe; çekirdek önce, yüzey sonra. HTTP dışı zincirler (`worker` `RUNTIME`, `events` `MIDDLEWARE`) `wrap(işleyici) -> işleyici` biçimindedir (yeniden deneme, zaman aşımı, kiracı bağlamı). Çapa (`crew layout anchor`) her yüzeyin zincirini ve oradan giren akışları tek ekranda gösterir.

### Küçük ve büyük dağıtım

| | Küçük (tek ekip, erken ürün) | Büyük (SaaS, ayrı ölçeklenen trafik) |
|---|---|---|
| Süreçler | `app.main http` (bütün HTTP yüzeyleri) + `app.main worker` | yüzey başına süreç: `http api`, `http webhooks`, `http mcp`; ayrı worker havuzları |
| Kod | aynı | aynı; `main.py` `SURFACES` listesinden seçer |
| Ne değişir | — | dağıtım, ölçek, ağ kuralları (ör. webhooks yalnız sağlayıcı IP'lerine açık) |
| Ne zaman ayır | — | trafik profili ya da güvenlik sınırı farklılaşınca; önce ölçüm |
