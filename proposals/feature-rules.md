# Öneri: backend feature kuralları (güncellenmiş hali)

Bu belge nightshift backend standardının **feature** bölümünün, önerilen değişiklikler uygulandıktan sonra nasıl okunacağını gösterir. Bağımsız gözden geçirme içindir: okuyanın nightshift'i ya da herhangi bir projeyi bilmesi gerekmez.

- **Durum:** 2. sürüm (ilk dış gözden geçirmeden sonra), nightshift 0.7.1'de uygulandı. Uygulamada kesinleşen ayrıntılar bölüm 4 ve 5'te; farklar bölüm 7'nin sonunda.
- **Kapsam:** yalnız `features` katmanı. Katmanlar, import yönü, yüzeyler (interface, worker), depo ve şema kuralları **değişmiyor**.
- **Kaynak:** standart iki dosyadan oluşur. `README.md` insan için kuralları anlatır; `core.yaml` aynı kuralları `nightshift layout check` denetimi için makine diliyle tutar.

### nightshift'te bugün zaten olanlar (gözden geçirenin bilmesi için)

Bu öneri bunları yeniden tasarlamaz:

- **Taban listesi bulgu kimliklidir.** `arch/baseline.json` her eski ihlali kural, yol ve mesajla tutar. Liste yalnız küçülür; büyütmek açık insan kararıdır. Bir eski ihlal düzelince denetim "listeyi küçült" uyarısı verir.
- **Türetilen bilgi ile insan bilgisi ayrıdır.** Paket kartında (`arch/packages/<katman>.<ad>.yaml`) `operations`, `depends`, `ports` koddan yazılır; `purpose`, `contracts`, `notes` insanındır. Kart onayı yalnız insan kısmını kapsar.
- **Davranış ayrı denetlenir.** Yapı `nightshift layout check` ile; davranış akış dosyaları (`arch/flows/`), test bağları, `nightshift layout audit`, `nightshift layout verify`, akış gözden geçirmesi ve inceleyici ajanla denetlenir. Bu öneri yalnız yapı tarafını değiştirir.

---

## 1. Ne değişiyor (özet)

| # | Değişiklik | Bugün | Önerilen |
|---|---|---|---|
| 1 | Servis boyutu ölçümü | Dosyanın ham satırı (docstring, yorum, boş satır dahil), sınır 400 | Dosyanın kod satırı, sınır 400 |
| 2 | Büyüyen servis için çare | Tek çare: alt pakete böl | Üç çare: saf kararı `lib`'e taşı, `loading.py`/`saving.py`, alt paket |
| 3 | Ne zaman klasör açılır | Yazılı değil (yalnız "400'ü geçince böl") | Üç neden: kavramsal ayrışma, ayrı yaşam döngüsü, boyut |
| 4 | Servis sınıfları | "Kitle başına bir sınıf" | Kitle başına bir ya da daha çok kavram sınıfı, aynı dosyada; işlem başına sınıf yok |
| 5 | `loading.py` / `saving.py` | "Ayrılabilir" (sınırı yok) | Yalnız I/O; karar, sıra, hata, transaction ve kilit `service.py`'de |
| 6 | Admin ve yetki | Yazılı değil | Admin sınıfı bir düzen tercihidir, güvenlik sınırı değildir |
| 7 | Servisler arası döngü | Denetlenmiyor | Yeni uyarı **CY**: feature içindeki servis grafiğinde her döngü (doğrudan, dolaylı, kardeş) |
| 8 | Denetim özeti | "0 hata, 35 uyarı" | Hata, uyarı ve taban listesi ayrı sayılır |
| 9 | Feature'ın kavram haritası | Yok; çapa yalnız dosya listesi verir | Koddan türetilen harita: katmanlı sıra, döngüler, sınıflar, alt paketler, boyut |

---

## 2. Bir feature nasıl yazılır (README bölümünün yeni hali)

Her feature aynı okunur; veri tek yönde ve tek biçimde akar:

```
yüzey (routes/…) ──XIn──▶ servis ──model──▶ depo (infra/<veri>/repos)
                          │  ▲                 │
                          │  └────model────────┘
                          ├──hazır veri──▶ lib (saf karar) ──sonuç tipi──▶ servis
                          └──XOut──▶ yüzey
```

### 2.1 Dosyalar

| Dosya | İçinde ne var | Kural |
|---|---|---|
| `__init__.py` | Paketin amacı (ilk satır) ve `__all__` | Başka feature yalnız buradan import eder |
| `schema.py` | `*In`, `*Out` | Başka sınıf olmaz (Enum ve `_özel` taban hariç). Ara nesne, DTO, eşleyici yok (C3, A2) |
| `service.py` | Servis sınıfları: kitle başına (`XService` kullanıcı, `XAdminService` operatör) bir ya da daha çok kavram sınıfı | Hepsi aynı dosyada durur. İşlem başına sınıf yazılmaz. Açık yüzey `*In` + düz kimlik + bağlam alır, yalnız `*Out` / düz değer / `None` döner; en çok 3 düz değer, fazlası `*In` (C2) |
| `loading.py`, `saving.py` | Yavaş dış çağrılı uzun metodun yükleme ve kaydetme kısımları | Yalnız alt pakette. Yalnız I/O yapar, karar vermez (bkz. 2.3) |
| `helpers.py` | Paketin en az iki yerde kullanılan fonksiyonu | Tek kullanıcılı iş kullanıldığı dosyada `_ad()` olur (HP uyarısı) |
| `errors.py` | Hata kodları | HTTP durumu taşımaz; durum tek tabloda (F8) |
| `runner.py` | Zamanlanmış ya da kuyruktaki işin feature tarafı | |
| `wiring.py`, `adapters.py` | Yalnız feature kökünde: bağımlılık kurulumu, port uygulamaları | |

Feature kökünde izinli dosyalar: `__init__`, `errors`, `wiring`, `adapters`, `helpers`, `service`, `schema`, `runner`.
Alt pakette izinli dosyalar: `__init__`, `service`, `schema`, `errors`, `helpers`, `runner`, `loading`, `saving`.

Akış tek servis metodunda yukarıdan aşağı okunur: yükle → karar (`lib` fonksiyonu ya da `_özel` fonksiyon) → modeli kur → depoya ver → `Out` dön. Akış başka dosyaya saklanmaz.

### 2.2 Boyut ve büyüme

**Ölçü dosyadır.** Bir `service.py` dosyası **400 kod satırını** geçince SZ uyarısı verir. Kod satırı; boş satırlar, yalnız yorum taşıyan satırlar ve docstring'ler çıkarıldıktan sonra kalan satırlardır. Belgelemek boyutu büyütmez.

Sınıf başına satır ve en uzun metotlar kavram haritasına (bölüm 4) bilgi olarak yazılır; uyarı üretmez. 400 bir kalite garantisi değil, inceleme eşiğidir.

Uyarı gelince sırayla şu sorular sorulur:

1. **Saf karar mı büyüyor?** Girdi alıp karar veren, I/O yapmayan kısım `lib/<ad>`'a taşınır. Servis inceleşir, karar ayrı test edilir.
2. **Tek bir metot mu uzun, ve dış çağrı mı yapıyor?** Yükleme `loading.py`'ye, kaydetme `saving.py`'ye ayrılır (2.3). Yeni klasör açılmaz.
3. **Dosya birden çok kavramı mı taşıyor, ya da bir kavram tek başına mı sığmıyor?** Alt paket açılır (2.4). Kardeş `ticket_service.py` açılamaz (A2).

### 2.3 `loading.py` ve `saving.py`

Yavaş dış çağrı sırasında transaction açık tutulmaz: kilit → yükle → dış çağrı → kaydet. Uzun olan yükleme ve kaydetme kısımları bu iki dosyaya alınabilir. Sınırları:

- **Yalnız I/O yaparlar:** depodan okumak, depoya yazmak. İş kararı vermezler.
- **Akışı `service.py` yönetir:** adımların sırası, hata yönetimi, transaction sınırları, kilit ve yeniden deneme servis metodunda görünür.
- İkinci bir servis katmanı değildirler; dışa açık yüzeyleri olmaz, başka paket onları import etmez.

```python
class SubscriptionChangeService:
    async def change(self, uow, data: ChangeIn) -> ChangeOut:
        async with uow:                                  # transaction ve kilit burada
            current = await load_for_change(uow, data)   # loading.py: yalnız okuma
        result = await self.provider.change(current)     # dış çağrı, transaction dışında
        async with uow:
            await save_change(uow, current, result)      # saving.py: yalnız yazma
        return ChangeOut.of(result)
```

### 2.4 Alt paket (klasör) ne zaman açılır

Alt paket üç nedenle açılır:

1. **Kavramsal ayrışma:** dosya, birbirinden bağımsız iş kavramlarını taşıyor (ör. destek talebi, gelen kutusu, raporlama). Dosya 400 satırın altında olsa da kavramlar ayrılır.
2. **Ayrı yaşam döngüsü:** kavramın kendi zamanlaması (runner, zamanlanmış iş), kendi dış servisi ya da kendinden başlayıp biten ayrı bir iş akışı var.
3. **Boyut:** 2.2'deki ilk iki çare uygulandıktan sonra dosya hâlâ sınırı aşıyor.

Şunlar **tek başına neden değildir:**

- "Bu admin tarafı": admin sınıfı kullanıcı sınıfıyla aynı `service.py`'de durur.
- "Bu küçük bir parça": küçük parça üst kavramın servisinde kalır.

### 2.5 Paketler arası bağımlılık

Feature içinde iki tür import vardır:

| Import | Durum |
|---|---|
| Alt paket → üst paketin `schema.py`, `helpers.py`, `errors.py` | İzinli |
| Üst paketin `__init__.py` → alt paketler (dışa açmak için) | İzinli |
| Bir `service.py` → başka bir `service.py` (üst, alt ya da kardeş) | İzinli, ama **döngü oluşturamaz** (CY) |

CY, feature içindeki bütün servis dosyalarının import grafiğine bakar. Doğrudan (A ↔ B), dolaylı (A → B → C → A) ve kardeş alt paketler arasındaki her döngüyü yakalar ve döngüye giren bütün servisleri tek bulguda listeler.

### 2.6 Admin ve yetki

Admin işlemi verinin sahibi feature'dadır (`XAdminService`); ayrı bir "admin" feature'ı başkasının verisine yazmaz.

**Admin sınıfı bir düzen tercihidir, güvenlik sınırı değildir.** Bir metodun `XAdminService` içinde durması onu korumaz. Yetki, yüzeydeki denetime ek olarak servis metodunda bağlamdan (`*Actor`) doğrulanır; worker ya da başka feature servisi çağırdığında da geçerlidir. Yetkisiz çağrı testlerle kapsanır.

### 2.7 Değişmeyen diğer kurallar

- **Port yalnız motorundur (C5).** Feature içinde `Protocol` tanımlanmaz.
- **Nesne ömrü (C6).** Modül düzeyinde istemci, `global` durum, singleton yok; süreç ömürlü nesneyi `bootstrap.py` kurar.
- **Bağlam tipleri projeye özgüdür** (`*Actor`, `*Context`, `*Page`, `PageRequest`; SQL profili `UnitOfWork` ekler).
- SQL profilinde feature veritabanına yalnız depo ile gider (C1).

---

## 3. Örnek feature ağacı

Kurgusal bir ödeme feature'ı. Her klasörün yanında hangi nedenle açıldığı yazıyor.

```
features/payments/
├── __init__.py          dışa açık yüzey
├── errors.py            feature'ın hata kodları
├── schema.py            kavramlar arası ortak *In / *Out
├── helpers.py           en az 2 kavramın kullandığı ortak iş
├── wiring.py            bağımlılık kurulumu
│
├── ledger/              kavram: hak defteri; alt paketi yok
│   └── service.py       Ledger
│
├── catalog/             kavram: fiyat kataloğu
│   ├── service.py       CatalogService (okuma)
│   ├── schema.py
│   ├── runner.py        zamanlanmış iş: fiyat bildirimi
│   ├── admin/           boyut: taslak yönetimi üst servise sığmıyor
│   │   ├── service.py   CatalogAdminService
│   │   └── schema.py
│   ├── publish/         yaşam döngüsü: önizleme → yayım → geri çekme
│   │   └── service.py
│   └── provider_sync/   yaşam döngüsü: ödeme sağlayıcısıyla fiyat eşleme
│       └── service.py
│
├── metering/            kavram: kullanım ölçümü
│   ├── service.py       Metering (rezerve, kesinleştir)
│   └── usage/           kavram: kullanıcının hak durumu
│       └── service.py   UsageService + UsageAdminService      ← iki kitle, bir dosya
│
├── subscriptions/       kavram: abonelik
│   ├── service.py       SubscriptionService
│   ├── schema.py
│   ├── change/          yaşam döngüsü: dış servis; uzun metot bölündü
│   │   ├── service.py   akış, transaction, kilit
│   │   ├── loading.py   yalnız okuma
│   │   └── saving.py    yalnız yazma
│   ├── renewals/        yaşam döngüsü: dış servis + zamanlama
│   │   ├── service.py
│   │   ├── loading.py
│   │   └── saving.py
│   └── admin/           boyut
│       └── service.py   SubscriptionAdminService + PriceMigrationAdminService
│                        ← aynı kitle, iki kavram sınıfı
│
└── accounts/            kavram: ödeme hesabı; admin aynı dosyada
    └── service.py       AccountService + AccountAdminService
```

---

## 4. Kavram haritası (yeni, koddan türetilir)

Paket kartının türetilen kısmına `nightshift layout facts` tarafından yazılan yeni bir bölüm. Elle yazılmaz; kart onayı bu bölümü kapsamaz, kod değişince kart "bayat" olmaz.

```yaml
concepts:   # koddan (nightshift layout facts). levels: her seviye yalnız alttakileri import eder; lines: kod satırı
  levels: [[catalog, ledger], [metering], [accounts], [subscriptions]]
  cycles: []
  items:
    catalog: {lines: 310, classes: {CatalogService: 240}, longest: {"CatalogService.public_list": 46}, runner: true, subs: {admin: [size], publish: ["?"], provider_sync: ["infra/provider"]}}
    ledger: {lines: 180, classes: {Ledger: 160}}
    subscriptions: {lines: 360, classes: {SubscriptionService: 330}, subs: {change: [size], renewals: [schedule, size], admin: [size]}}
```

- **`levels`:** kavramlar arası import yönünden hesaplanır. Seviye 0 hiçbir kavramı import etmez; her seviye yalnız alttakileri import eder. Döngüdeki kavramlar aynı seviyede durur. Seviye içi sıra alfabetiktir, aynı kod her zaman aynı haritayı üretir.
- **`cycles`:** döngüye giren kavram grupları. Kavram düzeyindeki bu bilgi (her türlü import) servis düzeyindeki CY uyarısından (yalnız `service.py` dosyaları) geniştir.
- **`lines`, `classes`, `longest`:** dosyanın kod satırı (SZ ile aynı sayım), sınıf başına kod satırı, en uzun üç metot. Yalnız bilgidir.
- **`subs`:** her alt paketin koddan görülen nedenleri (liste):

  | Değer | Ne zaman |
  |---|---|
  | `schedule` | Alt pakette `runner.py` var ya da worker modülleri alt paketten doğrudan import ediyor |
  | `infra/<ad>` | Alt paket, üst kavramın servisinin kullanmadığı bir dış bağımlılık (veri deposu olmayan infra paketi) kullanıyor |
  | `size` | Alt paketin servisi üst kavramın servisine katılsa 400 kod satırı aşılır |
  | `?` | Hiçbiri görülmedi |

  `?` **uyarı değildir**, yalnız bilgidir. Kavramsal ayrışma koddan çıkarılamaz, listede yok; gerçek nedeni bilen insan kartın notlarına yazar. Bilinen sınır: worker işi servise import yerine enjekte edilmiş nesne üzerinden çağırıyorsa (`deps.billing.renewals.x`) `schedule` görülmez.
- Alt paketi olmayan (düz) feature'da harita yazılmaz, kart değişmez.

`nightshift layout anchor <feature>` önce bu haritayı kısa biçimde basar, dosya listesi istenirse gelir:

```
features/payments  5 kavram · 13 klasör · döngü yok
  0  catalog (3 alt) · ledger
  1  metering (1 alt)
  2  accounts
  3  subscriptions (3 alt)
```

Amaç: bir ajan feature'ı anlamak için önce bu birkaç satırı okusun, yalnız gerektiğinde tek bir kavramın dosyalarına ve metotlarına insin.

---

## 5. Denetimin (`nightshift layout check`) yeni hali

### 5.1 Değişen ve eklenen uyarılar

| Kod | Tür | Bugün | Önerilen |
|---|---|---|---|
| SZ | uyarı | `<N> satır: kavrama göre alt pakete böl (<feature>/<kavram>/service.py), kardeş dosya açma` | `<N> kod satırı (sınır 400): saf kararı lib'e taşı, dış çağrılı uzun metodu loading.py/saving.py'ye böl ya da kavrama göre alt paket aç; kardeş dosya açma` |
| CY | uyarı (yeni) | — | `servis döngüsü: <a>/service.py → <b>/service.py → <c>/service.py → <a>/service.py; bağımlılık tek yönde olmalı` |

### 5.2 Özet satırı

Bugün:

```
layout: 0 hata, 35 uyarı
```

Önerilen:

```
layout: 0 hata, 35 uyarı · tabanda 582 eski hata (nightshift layout baseline --list)
```

Taban listesindeki bulgular hata ve uyarı sayılarına girmez; yalnız toplamları ayrıca gösterilir. `nightshift layout baseline --list` (yeni) listeyi kural ve dosyaya göre gruplu basar. Bugünkü özet bu listeyi hiç söylemediği için "0 hata", "temiz" diye okunabiliyor.

### 5.3 `core.yaml` farkı

```diff
 contract:
-  service: {glob: "features/**/service.py", context: [...], max_scalars: 3, max_lines: 400}
+  service: {glob: "features/**/service.py", context: [...], max_scalars: 3, max_lines: 400, count: code}   # code: boş, yorum ve docstring hariç; ölçü dosyadır
+  cycles:  {scope: feature}   # CY: feature içindeki service.py dosyaları doğrudan ya da dolaylı döngü kurmaz (uyarı)
```

Dosya izinleri (`files.features.root`, `files.features.sub`), yasak adlar ve diğer sözleşmeler değişmiyor.

---

## 6. Bilinçli olarak önerilmeyenler

| Öneri | Neden alınmadı |
|---|---|
| "Çok ince alt paket" uyarısı (ör. 150 satırın altı) | Eşik keyfi, projeler arasında gürültü üretir. Yerine klasör ölçütü (2.4) yazıya geçiyor |
| Feature içi kavram sırasını projeye elle yazdırmak | Bakım yükü. Sıra koddan türetilir (bölüm 4), CY aynı faydayı verir |
| Sınırı yükseltmek | Sınır 400'de kalıyor; değişen yalnız neyin sayıldığı |
| Fonksiyon sayısı ve docstring uzunluğu ölçümü | Ölçülen şeyin kaliteyle ilişkisi zayıf, gürültü üretir. Uzun metotlar haritada bilgi olarak görünür |
| Uzun metot uyarısı | Bilgi olarak haritada (`longest`). Uyarı ancak gerçek projelerde gürültüsüz olduğu görülürse eklenir |
| Türetilen bilgiyi ayrı `generated/` klasörüne taşımak | Kart zaten türetilen ve insan kısmını ayırıyor, onay yalnız insan kısmını kapsıyor. Taşımak bütün projelerde göç demek, ek kazancı yok |
| nightshift'i `layout` / `architecture` / `quality` olarak yeniden yapılandırmak | Yapı ve davranış denetimi bugün zaten ayrı komutlarda. Kullanıcı sorunu çözmeyen büyük taşıma |

---

## 7. Gözden geçirme geçmişi

**1. sürüm → 2. sürüm (ilk dış gözden geçirme).** Alınanlar:

- Kavramsal ayrışma üçüncü klasör nedeni oldu. 1. sürümde büyüme bölümü bu durumu sayıyor, klasör bölümü saymıyordu.
- CY üst ↔ alt servisle sınırlı değil; feature içindeki bütün servis grafiğinde dolaylı ve kardeş döngüleri de yakalıyor.
- `loading.py` / `saving.py` için "yalnız I/O, karar ve akış serviste" sınırı yazıldı.
- "Admin sınıfı güvenlik sınırı değildir" kuralı eklendi.
- "Kitle başına bir sınıf", "kitle başına bir ya da daha çok kavram sınıfı" oldu; örnekle çelişki giderildi.
- 400'ün ölçüsü dosya olarak kesinleşti; sınıf boyutu bilgi oldu.
- Kavram sırası belirsiz `a|b` gösterimi yerine katmanlı, deterministik `levels` ile yazıldı; `cycles` eklendi.
- Özet satırı hata, uyarı ve taban listesini ayrı gösteriyor.

Alınmayanlar ve nedenleri bölüm 6'da.

**Uygulamada (0.7.1) kesinleşenler.** `reason` alanı, birden çok nedeni taşıyabilen `subs` listesi oldu. `external` yerine alt paketin üst kavramdan farklı olarak kullandığı `infra/<ad>` yazılıyor (her alt paketin telemetri gibi ortak bağımlılıkları gürültü yapmasın diye). `size` "üst servis sınıra yakın" değil "katılsa sınır aşılır" demek (3. sorunun cevabı). Taban listesi yalnız hataları tutar; özet "eski hata" der.

---

## 8. Gözden geçirenlere sorular

1. "Kavramsal ayrışma" (2.4) yargıya kalıyor. İki kavramın "bağımsız" olduğunu anlamak için kullanılabilecek nesnel bir işaret önerebilir misiniz (ör. ortak model ya da şema kullanmamaları)?
2. CY yalnız `service.py` dosyalarına bakıyor. `runner.py`'nin servisleri import etmesi de grafiğe girmeli mi?
3. `size`, birleştirme sonrası sınırı aşacak alt paketi işaretliyor. Üst servis zaten sınırın üstündeyse her alt paket `size` olur; bu bilgi yeterince ayırt edici mi?
4. Admin yetkisinin servis metodunda doğrulanması kuralı yapısal olarak denetlenebilir mi, yoksa yalnız inceleme ve testle mi kalmalı?
5. Bu kurallarla, standarda uyan ama yine de kötü yapılı bir feature yazmanın en kolay yolu ne?
