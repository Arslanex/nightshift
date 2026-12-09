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
| Girdi alıp karar veriyor, I/O yok mu? | `lib/<ad>` |
| Transaction, kilit, hak, kaydetme akışı mı? | `features/<ad>` servisi |
| Dışarıdan biri mi başlatıyor (istemci, sağlayıcı, ajan, operatör, başka servis)? | `interface/<yüzey>` (aşağıdaki tablo) |
| Biz mi başlatıyoruz (kuyruktaki iş, zamanlı iş)? | `worker` (`kinds.py`, `schedules.py`) |
| Kimin çağırdığı belirsiz mi? | Çağıran katman belirler. Yalnız `interface` kullanıyorsa `infra`'da olamaz |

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

- **Port yalnız motorundur (C5).** Feature içinde `Protocol` tanımlanmaz. Soyutlama iki gerçek uygulama olunca açılır; port `lib/<ad>/ports.py`'de, uygulaması feature'ın `adapters.py`'sinde durur. Motor veritabanını görmez: okur port ile, yazılacak her şeyi sonuç tipinde döner.
- **Nesne ömrü (C6).** `infra` ve `features` içinde modül düzeyinde istemci, `global` durum, singleton olmaz. Süreç ömürlü nesneyi `bootstrap.py` bir kez kurar; sınıf constructor'dan alır. Saf fonksiyonda `@cache` serbesttir.
- **Yavaş dış çağrı sırasında transaction açık tutulmaz** (öneri, denetlenmez): kilit → yükle → dış çağrı → kaydet. Uzun yükleme ve kaydetme kısımları alt pakette `loading.py` ve `saving.py`'ye alınabilir. Bu iki dosya yalnız depodan okur ve depoya yazar, karar vermez; onları yalnız aynı alt paketin `service.py`'si çağırır (paketin `__init__.py`'si dışa açmaz). Adımların sırası, hata yönetimi, transaction, kilit ve yeniden deneme servis metodunda görünür kalır; "akış başka dosyaya saklanmaz" kuralı bu yüzden bozulmaz.
- **Boyut kod satırıyla ölçülür, ölçü dosyadır.** Her `service.py` (feature kökünde ya da alt pakette) 400 kod satırını geçince SZ uyarısı verir (uyarıdır, işi durdurmaz); boş satır, yalnız yorum taşıyan satır ve docstring sayılmaz (belgelemek boyutu büyütmez). 400 bir inceleme eşiğidir, kalite garantisi değil. Dosya büyüdüğü için bölünecekse çareler sırayla denenir: (1) saf kararı `lib/<ad>`'a taşı; (2) dış çağrılı uzun metodu `loading.py` / `saving.py`'ye böl; (3) kavrama göre alt paket aç: `support/inbox/service.py`. Kardeş `ticket_service.py` açılamaz (A2).
- **Alt paket üç nedenle açılır:** kavramsal ayrışma (dosya birbirinden bağımsız iş kavramlarını taşıyor; boyuttan bağımsızdır, 400'ün altında da açılır ve yukarıdaki sırayı beklemez), ayrı yaşam döngüsü (kendi zamanlaması, dış servisi ya da kendinden başlayıp biten iş akışı) ya da boyut (ilk iki çareden sonra dosya hâlâ sınırı aşıyor). "Admin tarafı" ya da "küçük parça" tek başına neden değildir: admin sınıfı kullanıcı sınıfıyla aynı `service.py`'de, küçük parça üst kavramın servisinde durur.
- **Servisler döngü kurmaz (CY uyarısı).** Alt paket üst paketin `schema.py`, `helpers.py`, `errors.py`'sini kullanabilir; üst `__init__.py` alt paketleri dışa açabilir. Bir `service.py` başka bir alt paketin `service.py`'sini (üstünü, altını ya da aynı üstün altındaki kardeş alt paketi) import edebilir, ama feature içindeki servisler arasında doğrudan (A ↔ B) ya da dolaylı (A → B → C → A) döngü olmaz; `crew layout check` döngüyü yolu ile gösterir. Bağımlılık yönünü seçerken genel olan (çok kavramın kullandığı) aşağıda, özel olan yukarıda durur.
- **Admin işlemi verinin sahibi feature'dadır** (`XAdminService`); ayrı bir "admin" feature'ı başkasının verisine yazmaz. **Admin sınıfı bir düzen tercihidir, güvenlik sınırı değildir:** yetki, yüzeydeki denetime ek olarak servis metodunda bağlamdan (`*Actor`) doğrulanır; worker ya da başka feature çağırdığında da geçerlidir, yetkisiz çağrı testle kapsanır.
- **Kavram haritası koddan türetilir** (bilgidir, kural değildir; feature'ı okumaya başlamak içindir). `crew layout facts` feature'ın paket kartına `concepts` bölümünü yazar: kavramlar (burada kavram = feature kökünün bir alt paketi), import yönüne göre seviyeler (her seviye yalnız alttakileri import eder), döngüler, sınıflar ve kod satırları, en uzun metotlar, alt paketlerin koddan görülen nedeni (`schedule`, alt paketin üst kavramdan farklı olarak kullandığı `infra/<ad>`, `size`: üst servise katılsa sınır aşılır; hiçbiri görülmezse `?`, uyarı değildir). `crew layout anchor features/<ad>` önce bu haritayı basar.
- **Bağlam tipleri projeye özgüdür.** Çekirdek `*Actor`, `*Context`, `*Page`, `PageRequest` tanır; SQL profili `UnitOfWork` ekler; proje `arch/architecture.yaml` içinde `context: [Tip]` ile kendi tipini ekler.

SQL profilinde ek olarak: feature `session.add/execute/…` çağırmaz, veritabanına yalnız depo ile gider (C1).

## Zorunlu denetim

`crew layout check`. Kurallar: A1 kapalı yerleşim, A2 yasak adlar, A3 feature dosyaları, A4 profil ve birim şekli, B1 katman matrisi, B2 yalıtım (lib paketleri birbirini, yüzeyler birbirini import etmez; çekirdek yüzey bilmez), B3 feature sırası, B4 SDK hapsi, B5 infra kullanımı, C1 içerik (işleyici klasöründe `try` yok; SQL'de feature oturum çağırmaz), C2 servis In/Out, C3 şema adları, C4 depo model alır/döner, C5 feature'da port yok, C6 modül düzeyinde istemci yok, S1 işleyici dosya adı, S2 zincir kaydı, S3 işleyici kaydı, F8 HTTP durum tablosu. Uyarılar: HP tek kullanıcılı yardımcı, SZ büyüyen servis (kod satırı), CY feature içinde servis döngüsü. Taban listesi (`arch/baseline.json`) bilinen eski hataları tutar; check bunları saymaz ama özet satırında sayısını söyler, `crew layout baseline --list` nerede toplandıklarını gösterir.

Yeni paket elle açılmaz: `crew layout scaffold <katman> <ad> [--kind ...]`.
Kinds: `features` flat | engine, `lib` engine | pure, `infra` client | store. `interface` için tür yoktur: ad yüzeyin adıdır ve şablon `surfaces/<ad>/` klasöründen kopyalanır (`crew layout scaffold interface webhooks`). `init` boş projede `http` ve `api` yüzeylerini açar.

## NoSQL profili

| SQL'de | NoSQL'de |
|---|---|
| `models/` + göç | `collections/` + tek `indexes.py` kaydı |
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
