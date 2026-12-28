# nightshift skill planı — Mode 1

*Tarih: 2026-12-23. Sürüm 7: Mode 1 için ilk çalışan sürüm yazıldı ve denendi; arka uçta kayıt tek sınıfa indi; ayrıntı "Durum" bölümünde. Gerçek bir projede henüz kullanılmadı.*

## Durum

İlk çalışan sürüm yazıldı. Aşağıdaki her satır, sonucu görülerek yazıldı.

| Adım | Durum | Kanıt |
|---|---|---|
| 0 Zemin ve belgeler | Yapıldı | `architecture/mode1.md` iskeletle eşitlendi; `mode1-frontend.md` ve `deploy.md` yazıldı; sürüm `2.0.0-dev` |
| 1 Kişisiz çalışma | Yapıldı | Otomatik izin modunda dosya yazma, test, bağımlılık, Docker, commit, alt ajan: sıfır ret |
| 2 Arka uç iskeleti | Yapıldı | Gerçek PostgreSQL ile 23 test (sürüm 7'de kuralsız iki test kaldırıldı); tam denetim 3,6 sn; sürüm 7 kurallarıyla 18 kasıtlı ihlalin 18'i ayrı ayrı kırmızı |
| 3 Ön yüz iskeleti | Yapıldı | 11 test; tam denetim 5 sn; 13 kasıtlı ihlalin 13'ü kırmızı; arka uçta alan adı değişince tip denetimi kırmızı |
| 4 Dağıtım iskeleti | Yapıldı | Canlı düzen yerelde ayağa kalktı (22 sn); 12 kasıtlı ihlalin 12'si kırmızı |
| 5 Kural kartları | Yapıldı | Üç kart, her biri 2 KB'ın altında |
| 6 Enjeksiyon | Yapıldı | Gerçek oturumda etkin işin kartı bağlama eklendi |
| 7 Koruma | Yapıldı | Gerçek oturumda korunan dosyaya ve kapsam dışına yazma reddedildi; kapsam içi yazma geçti |
| 8 Durum aracı | Yapıldı | `tests/test_ns.py`: 33 test; kapsam ve koruma tablolarının iskeletle aynı yolları gösterdiği de sınanır |
| 9 Yazar, inceleyici, plan | Kısmen | Yazar ve inceleyici gece koşularında çalıştı. Plan skill'i iki fikirle kişisiz denendi: bülten ve etiket planı denetimi geçti (108 sn), rollü CRM "Mode 1'e sığmıyor" cevabını aldı ve hiçbir dosya yazılmadı. Kişiyle karşılıklı bir plan oturumu yapılmadı |
| 10 Gece döngüsü | Kısmen | İki kişisiz koşu. Birincisi (4 deneme işi): 2 iş bitti, imkânsız iş engellendi, bağlı iş atlandı; 83 sn, 0,47 dolar. İkincisi (plan skill'inin çıkardığı etiket özelliği, 5 iş, 2 faz): 5 iş bitti, inceleme yapıldı; 4 dk, 1,19 dolar; bağımsız doğrulamada 50 arka uç ve 20 ön yüz testi yeşil. Faz sonu denetimi, deneme ortamındaki bayat test veritabanı yüzünden kırmızı kapandı; düzeltme işi nedeni doğru teşhis edip engellendi. Uzun gece ve bütçe tavanında durma denenmedi |
| 11 Gerçek projeler | Başlanmadı | |

Plandan bilerek sapılan yerler:

- **Araç komutları:** `init`, `plan-check`, `approve`, `next`, `done`, `phase`, `review`, `block`, `report`, `night`. Onay ve inceleme sonucu ayrı komut oldu; `night` geceyi kişisiz başlatır ve maliyeti rapora yazar.
- **İlgili test eşlemesi** dizinle değil dosya adıyla yapılır: arka uçta `features/<ad>/` ↔ `tests/**/test_<ad>*.py`, ön yüzde `features/<ad>/` ↔ `tests/features/<ad>/`, `pages/<ad>.tsx` ↔ `tests/pages/<ad>.test.tsx`.
- **Ön yüzde sayfa `app`'i import etmez.** Yerleşimi `router.tsx` seçer; böylece `app ↔ pages` döngüsü oluşmaz.
- **Out'un alan listesi** korunan sözleşme testinde değil, feature'ın kendi testinde sabitlenir; yoksa planlı bir alan ekleme işi korunan dosyaya takılır.
- **Arka uç yapı aramaları hâlâ metin araması.** Kodu ayrıştıran denetime taşınmadı; yorum satırındaki eşleşme de ihlal sayılır.
- **Her işte test zorunluluğu makineyle denetlenir:** `tests` alanı dolu bir iş hiç test dosyasına dokunmadıysa `ns done` kırmızı verir.

- **Arka uçta kayıt tek sınıf oldu (sürüm 7).** İlk iskelette her kayıt iki kez yazılıyordu (saf veri sınıfı ve tablo modeli) ve her tablo için soyut depo sözleşmesi vardı. Kullanım sırasında bunun fazlalık olduğu görüldü; incelenen gerçek projelerin (Polar, Netflix Dispatch, FastAPI resmi şablonu) hiçbiri böyle yapmıyor. Yeni düzen: kayıt `domain/<kayıt>.py` içinde tek sınıf (tablo modeli), kural onun metodu; depolar `Repository[M]` tabanından türer; `ports.py` yalnız dış servis sözleşmesi tutar; `UnitOfWork` somut sınıf. Ayrıntı `architecture/mode1.md` içinde. Üç mod belgesi de bu kurala göre güncellendi.

AI News planıyla yapılan koşudan sonra (23 iş, 35 dakika) dört hata düzeltildi: denetimi kırmızı çıkıp düzelen faz incelenmeden kapanıyordu; var olan feature'a uç grubu ekleyen iş `main.py` yazamıyordu; ürün adı iskelet değerinde kalıyordu; boş ad varsayılana dönmüyordu. İki zayıflık için de ekleme yapıldı: sayfa kaydı `from` alanı taşır ve `ns brief <id>` yazara gerekli bağlantıları ve var olan ortak adları verir. Bunlar birim testleriyle sınandı, henüz bir gece koşusunda denenmedi. Gece sonu görsel kontrol (tarayıcıda sayfa gezme) karar bekliyor.

Sonraki değişiklikler: migration klasörü `backend/migrations` altına alındı; depolar kayıt başına dosyaya ayrıldı (`repos/<kayıt>.py`, adı `domain/` ile aynı, denetim eşleşmeyi arar); tam denetime kayıt ile migration uyumu eklendi (eksik bir indeks tanımı böyle görüldü); koşulmayan adla yazılan test artık test sayılmıyor; `Field` hata metni ekran okuyucuya duyuruluyor.

Son karar (yukarıdaki depo yerleşiminin yerine geçer): depo sınıfı kaydın `domain/<kayıt>.py` dosyasında, modelin altında durur; `Base` ve `Repository` `infra/database/base.py` içindedir. Model/depo sınırını `backend/scripts/check_domain.py` ayrıştırarak denetler. `UnitOfWork` çıkışı iptale dayanıklı oldu ve iç içe açılamaz.

Sonradan kapatılanlar: yayın satır kilidi (`get(..., for_update=True)`); gönderim satırı sahiplenilir (`claimed_at`), iki gönderici aynı postayı atmaz, süreç çökerse sahiplik 10 dakikada düşer; `rules/` ve `api/` altında aynı adlı test çakışmaz; kırmızı denemede üretilen dosya geri alınır; editör anahtarı `api()` içinde denetlenir; iskelete CI dosyası eklendi (GitHub'da henüz koşmadı).

Denemelerde bulunup düzeltilen hatalar: aracın kendi günlük dosyası çalışma ağacını kirli gösterip geceyi durduruyordu; değişen dosya adlarının ilk harfi kırpılıyordu; düzeltme işi bittikten sonra faz "açık bulgu" görünüyordu; plan aşamasında değişen `.env.example` onayla birlikte commit'lenmiyordu; şablonun `.env.example` dosyası git tarafından yok sayılıyordu; aynı makinedeki iki proje aynı veritabanı kapsayıcısını paylaşıyordu (artık `DEPLOY_PROJECT` ile ayrılır); bayat bir test veritabanı testleri düşürüyordu (artık her test oturumu şemayı sıfırdan kurar).

## Amaç

Akşam kişiyle planlanan küçük bir ürünü, gece kendi başına yazan ve sabah dürüst bir rapor bırakan bir Claude Code eklentisi. Üç hedef:

1. **Yalın ve hızlı kod.** Ponytail gibi: yazılması gerekmeyen kod yazılmaz; token ve süre bunun yan etkisi olarak düşer.
2. **Kişiyle plan.** Ürün, sayfalar, görünüm ve dağıtım konuşulur; moda uyup uymadığı söylenir; iş listesi çıkarılır; kişi onaylar.
3. **Gece kendi başına.** Onaydan sonra insan gerekmez; takılan iş atlanır, sabah rapor okunur.

Ürün üç parçadır: arka uç, ön yüz ve dağıtım dosyaları. İlk sürüm yalnız **Mode 1**'i destekler (`architecture/mode1.md`). Mode 2 ve Mode 3, Mode 1 ile birkaç gerçek proje bittikten sonra ele alınır.

## Bu dizin

Bu dizin skill'in çalışma alanıdır. **Skill hazır olana kadar buradan hiçbir şey silinmez.**

| Yol | Ne | Rolü |
|---|---|---|
| `architecture/` | Üç modun mimari belgeleri | Kuralların kaynağı. Kart ve iskelet buradan türer. |
| `ponytail/` | Ponytail v5.4.0 kopyası (MIT) | Yöntem referansı. Kod kopyalanmaz. |
| `ponytail-analiz-raporu.md` | Ponytail incelemesi | Hangi mekanizmanın neden işe yaradığı |
| `.claude-plugin/` | Eklenti kimliği (şu an 1.40.0) | Yeni sürümde güncellenir |
| git geçmişi | Eski nightshift (609 dosya) | Gerekirse bakılır; geri yüklenmez |

Yayın öncesi `ponytail/` ve analiz raporu paketin dışında bırakılır; o güne kadar yerinde durur.

## Tasarım ilkeleri

1. **Kural söylenmez, çalıştırılır.** Her kuralın bir denetimde veya testte karşılığı olur. Karşılığı olmayan kural karta girmez.
2. **İskelet üretilmez, kopyalanır.** Model, çalıştığı bilinen bir iskeletin üzerine yazar.
3. **Kart kısa, belge uzun.** Ajan her işte en çok 2 KB kural okur; mimari belge yalnız gerektiğinde açılır.
4. **İnsan kararı akşam kapanır.** Gece sorulamayacak her şey planda cevaplanır veya iş "bekliyor" kalır.
5. **Plan da makineyle denetlenir.** Eksik bilgiyle gece başlamaz; hangi bilginin eksik olduğunu araç söyler.
6. **Her bilginin tek yeri vardır.** Renk bir dosyada, sayfa tanımı bir dosyada, ortam değişkeni bir dosyada durur. Ajan tahmin etmez, okur.
7. **Durum diskte durur.** Bağlam dolsa veya süreç dursa kaldığı işten devam eder.
8. **Ajan denetimi gevşetemez.** Denetim dosyaları yazmaya kapalıdır.
9. **Ölçülmeyen kural eklenmez.** Rakamı oynatmayan kural karttan çıkar.
10. **Akış ileri doğru yürür.** İş başına kontrol hafiftir; tam denetim ve inceleme faz sonunda bir kez yapılır. Ajanlar birbirini beklemez ve iş bir ajandan diğerine geri dönmez.
11. **Önce çalışan iskelet.** Eksikliği gerçek bir projede görülmeyen parça yazılmaz; ertelenenler [İlk projeden sonra](#i̇lk-projeden-sonra) bölümündedir.

## Üretilen projenin düzeni

Skill'in kurduğu her proje bu düzendedir. Üç parça aynı hizadadır ve tek bir kök `.env` ile çalışır.

```
<proje>/
├── .env                          # tek ortam dosyası; depoya girmez
├── .env.example                  # her anahtarın adı, açıklaması ve örnek değeri
│
├── backend/                      # architecture/mode1.md düzeni
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── scripts/check.sh
│   ├── src/app/
│   └── tests/
│
├── frontend/
│   ├── Dockerfile
│   ├── package.json
│   ├── scripts/check.sh
│   ├── src/
│   └── tests/
│
├── deploy/
│   ├── compose.dev.yml           # yerel geliştirme: veritabanı ve yardımcı servisler
│   ├── compose.yml               # canlı: nginx, backend, frontend, veritabanı
│   ├── docker/                   # ortak kapsayıcı dosyaları: giriş betiği, veritabanı ilk kurulumu
│   ├── nginx/                    # nginx.conf ve site ayarı
│   └── scripts/                  # migrate, yedek, sağlık kontrolü
│
└── .nightshift/                  # plan ve durum; aşağıda
```

Kurallar:

- `Dockerfile` ait olduğu parçanın dizinindedir. Bütün `compose` dosyaları `deploy/` altındadır; başka yerde `compose` dosyası olmaz.
- `backend`, `frontend` ve `deploy` birbirinin dosyasını import etmez ve birbirinin dizinine yazmaz. Aralarındaki tek bağ API sözleşmesi ve kök `.env`'dir.
- Proje kökünde uygulama kodu durmaz.

### Kök `.env`

Tek ortam dosyası vardır ve üç parça da onu okur.

| Parça | Nasıl okur |
|---|---|
| `backend` | Yalnız `config/settings.py` okur. Yerelde kök `.env`'den, kapsayıcıda `compose` dosyasının verdiği ortamdan. |
| `frontend` | Derleme aracı ortam dizini olarak proje kökünü kullanır. Tarayıcıya yalnız `VITE_` ile başlayan anahtarlar gider. |
| `deploy` | `compose` dosyaları kök `.env`'i ortam dosyası olarak gösterir. |

Kurallar:

- Anahtarlar parçaya göre öneklenir: `APP_` arka uç, `VITE_` ön yüz, `DEPLOY_` dağıtım. Bir anahtar tek bir parçaya aittir.
- Bir ayarın tek adı vardır. `Settings` alanı öneksiz ve küçük harflidir, ortam anahtarı önekli ve büyük harflidir: `database_url` ↔ `APP_DATABASE_URL`, `editor_token` ↔ `APP_EDITOR_TOKEN`. Bu eşleme `config/settings.py` içinde bir kez tanımlanır; mimari belge, iskelet, kart ve `.env.example` aynı adı kullanır.
- Secret hiçbir zaman `VITE_` öneki almaz. `VITE_` ile başlayan her değer tarayıcıda herkese açıktır.
- `.env.example` her anahtarı taşır. `.env`'de olup `.env.example`'da olmayan anahtar denetimde kırmızı verir.
- `backend/` ve `frontend/` altında ayrı `.env` dosyası olmaz.

`architecture/mode1.md` şu an `.env.example` dosyasını `backend/` altında ve anahtarları öneksiz gösteriyor; Adım 0'da ikisi de bu kurala göre güncellenir.

### Ön yüz düzeni

Arka uçla aynı ilke: sınırları koru, dolambacı at. Katman adları arka uçla eşleşir; aynı feature iki tarafta aynı adı taşır.

```
frontend/src/
├── main.tsx                      # tek giriş noktası
├── app/
│   ├── router.tsx                # rota → sayfa
│   └── shell/                    # sayfa iskeleti: üst çubuk, gezinme, alt bilgi, içerik alanı
├── styles/
│   ├── tokens.css                # renk, yazı, boşluk, köşe; tokens.json'dan üretilir
│   └── base.css                  # sıfırlama ve temel öğe stilleri
├── ui/                           # kavramsız ortak bileşenler: Button, Input, Field, Card, durum görünümleri
├── api/
│   ├── client.ts                 # tek istemci; fetch yalnız burada
│   └── schema.d.ts               # arka ucun OpenAPI çıktısından üretilir; elle yazılmaz
├── features/
│   └── <ad>/                     # arka uçtaki feature ile aynı ad: veri çağrıları, bileşenler
└── pages/
    └── <ad>.tsx                  # rota başına bir sayfa; feature'ları ve shell'i birleştirir
```

Kim kimi import eder:

| Katman | Import edebilir |
|---|---|
| `app` | `pages`, `ui`, `styles` |
| `pages` | `features`, `ui`, `api` |
| `features` | `ui`, `api`; yalnız kendi feature'ı |
| `ui` | Yalnız `styles` |
| `api` | Hiçbiri |

Kurallar:

- Feature başka feature'ı import etmez. İki feature'ı birleştiren yer sayfadır.
- `fetch` yalnız `api/client.ts` içindedir. İstek ve cevap tipleri `schema.d.ts`'ten gelir; elle tip yazılmaz.
- Renk, boşluk ve yazı boyutu yalnız `tokens.css` içindeki değişkenlerle kullanılır. Bileşende ham renk kodu olmaz.
- İki sayfanın kullandığı yapı `ui/` veya `app/shell/` altına iner; sayfada kopyalanmaz. Tek sayfanın kullandığı yapı o sayfada kalır.
- Her veri gösteren sayfa dört durumu gösterir: yükleniyor, boş, hata, dolu. Durum görünümleri `ui/` içindedir.
- Yeni bağımlılık, planda yazılı değilse eklenmez.

Teknoloji: React, TypeScript, Vite, düz CSS. Ayrıntı: `architecture/mode1-frontend.md`.

### Üretilen dosyalar

İki dosya elle yazılmaz, bir kaynaktan üretilir:

| Dosya | Kaynağı | Ne zaman eskir |
|---|---|---|
| `frontend/src/api/schema.d.ts` | Arka ucun OpenAPI çıktısı | Bir arka uç işi In, Out veya uç değiştirince |
| `frontend/src/styles/tokens.css` | `.nightshift/design/tokens.json` | Kişi görünüm değerlerini değiştirince |

- Tipler sunucu açılmadan üretilir: `ns.py` uygulamayı import eder, `create_app().openapi()` çıktısını alır ve tip dosyasına çevirir. Bunun için `create_app()` çağrıldığında veritabanına veya dış servise bağlanmaz; bağlantı ilk istekte kurulur. Hedef: bir saniyenin altında.
- Üretilen dosyayı yalnız `ns.py` yeniler. Yazar ajan bu dosyalara yazamaz ve yenilemek onun işi değildir.
- `ns done` her işin sonunda, denetimden önce ikisini de yeniden üretir. Böylece arka uç işi bir alanı değiştirdiğinde tipler aynı commit içinde güncellenir.
- Yenilenen tip var olan bir ön yüz dosyasını kırıyorsa arka uç işi engellenmez. `ns done` kırılan dosyayı ve alanı söyler; düzeltme, o feature'ın ön yüz işine not olarak eklenir. Ön yüz işi yoksa bir düzeltme işi sıraya girer.
- Kişi, plan aşamasında `tokens.json`'u değiştirebilir; gece ajanı değiştiremez.

### Dağıtım düzeni

- `compose.dev.yml` yalnız yerel geliştirme içindir: veritabanı ve gerekiyorsa sahte posta kutusu. Arka uç ve ön yüz yerelde doğrudan çalışır.
- `compose.yml` canlı içindir: `nginx` dışarıya açılan tek servistir; ön yüzün derlenmiş dosyalarını sunar ve `/api` yolunu arka uca iletir.
- Migration ayrı bir adımdır; uygulama açılırken kendiliğinden çalışmaz.
- Gece dağıtım yapılmaz. Dağıtım dosyaları yazılır ve yerelde doğrulanır; sunucuya göndermek kişinin kararıdır.

Ayrıntı: `architecture/deploy.md`.

## Plan aşamasında bilgi toplama

Gece ajanının iyi çalışması, akşam toplanan bilginin eksiksiz ve tek anlamlı olmasına bağlıdır. Bu yüzden plan serbest bir sohbet değildir: sabit bölümleri olan bir formu doldurur ve formun eksiksiz olduğunu bir araç denetler.

### Toplanan bilgi

| Bölüm | Sorulan | Zorunlu mu | Cevap yoksa |
|---|---|---|---|
| Ürün | Ne yapar, kim kullanır, hangi işler var | Evet | Plan bitmez |
| Mod | Kullanıcı, rol veya birden fazla kurum var mı | Evet | Plan bitmez |
| Kayıtlar | Hangi veriler tutulur, hangi kurallar var | Evet | Plan bitmez |
| Sayfalar | Hangi sayfalar var, her biri ne gösterir, kim görür | Evet | Plan bitmez |
| Örnek ekranlar | Beğenilen ekran görüntüleri; her birinden ne alınacak | Hayır | Hazır yerleşim ve tema kullanılır |
| Renkler | Ana renk, vurgu rengi, açık veya koyu zemin | Hayır | Hazır palet; ana renk verildiyse geri kalanı ondan türetilir |
| Yazı | Yazı ailesi, yoğunluk (ferah veya sıkı) | Hayır | Sistem yazı tipi, ferah |
| Yerleşim | Üç hazır stratejiden biri | Evet | Öneri sunulur, kişi seçer |
| Dil ve ton | Arayüz dili, hitap biçimi | Evet | Plan bitmez |
| Ortam | Gereken dış servisler ve anahtarları | Evet | İlgili iş "bekliyor" olur |
| Dağıtım | Alan adı, sunucu türü, sertifika | Hayır | Dağıtım dosyaları varsayılanla yazılır; canlıya özel değerler "bekliyor" kalır |

Yerleşim stratejileri hazır üç seçenektir; kişi birini seçer:

1. **Tek sütun içerik:** üstte ince çubuk, ortada dar içerik. İçerik ve bülten siteleri için.
2. **Üst gezinme ve geniş içerik:** üstte menü, altında tam genişlik içerik. Birkaç bölümlü siteler için.
3. **Yan menü ve içerik:** solda sabit menü, sağda içerik. Yönetim ekranları için.

Bir ürün ziyaretçi ve editör için farklı strateji kullanabilir; her sayfa kaydı hangisini kullandığını söyler.

### Nasıl sorulur

1. **Önce serbest anlatım.** Kişi ürünü kendi cümleleriyle anlatır; ajan formu bu anlatımdan doldurur.
2. **Sonra yalnız eksikler.** Ajan doldurduğu formu gösterir ve yalnız boş veya belirsiz kalan bölümleri sorar. Sorular seçeneklidir; öneri ilk sıradadır.
3. **Örnek ekranlar bir kez okunur.** Kişi ekran görüntüsü verirse ajan her birine bakar ve gördüğünü yazıya çevirir: yerleşim, renkler, öne çıkan bileşenler. Kişi "bundan şunu al, şunu alma" der. Sonuç metin olarak kaydedilir.
4. **Görünüm özeti.** Renkler ve yerleşim seçilince ajan sonucu yazıyla gösterir: her rengin adı, kodu ve nerede kullanılacağı; yazı ailesi ve yoğunluk; her sayfanın yerleşimi ve bölümleri. Kişi kod yazılmadan önce onaylar ya da düzeltir. Tarayıcıda açılan bir önizleme sayfası ilk sürümde yoktur.
5. **İş listesi ve onay.** İşler gösterilir; kişi onaylar.

Soru sayısı sınırlıdır ve plan bir oturumda biter. Ajan cevabını bilmediği bir şeyi sessizce varsaymaz: ya sorar ya da varsayılanı açıkça "varsayılan" diye işaretler.

### Bilgi nerede ve hangi biçimde durur

Bilgi, onu okuyacak ajana göre parçalanır. Bir iş yalnız kendi ihtiyacı olan dosyaları alır.

```
.nightshift/
├── project.md                    # ürün, mod, dil ve ton, verilen kararlar, bekleyenler
├── data.md                       # kayıtlar, alanları ve kuralları
├── env.md                        # her ortam anahtarı: sahibi, açıklaması, secret mı, değeri var mı
├── deploy.md                     # hedef, alan adı, bekleyen değerler
├── design/
│   ├── design.md                 # yerleşim stratejisi, ilkeler, ortak bileşen listesi, durumlar
│   ├── tokens.json               # renk, yazı, boşluk, köşe; görünümün tek kaynağı
│   ├── pages/
│   │   └── <ad>.md               # sayfa kaydı
│   └── refs/
│       ├── refs.md               # her görüntü için: hangi sayfa, ne alınacak, ne alınmayacak, yazılı tarif
│       └── *.png                 # kişinin verdiği ekran görüntüleri
├── jobs/
│   └── 01-<ad>.md                # iş kaydı
├── state.json                    # sıra, deneme, bütçe, onay; yalnız ns.py yazar
└── report.md                     # sabah raporu
```

Biçim kararları ve nedenleri:

| Bilgi | Biçim | Neden |
|---|---|---|
| Görünüm değerleri | `tokens.json` | Makine okur ve `tokens.css`'i ondan üretir. Renk tek yerde durur; ajan renk uydurmaz. |
| Sayfa, iş, kayıt | Üstünde düz `anahtar: değer` satırları olan Markdown | Üst kısmı araç, gövdeyi ajan okur. Ek kütüphane gerekmez. |
| Ekran görüntüsü | Görüntü ve yanında yazılı tarif | Görüntü okumak pahalıdır. Gece ajanı tarifi okur; görüntüyü yalnız o sayfayı yazan iş açar. |
| Açıklama ve ilke | Kısa Markdown | İnsan da okur ve düzeltir. |
| Durum | `state.json` | Yalnız araç yazar; ajan elle değiştirmez. |

`.nightshift/` depoya girer; plan projenin bilgisidir. `state.json` ve `report.md` depoya girmez.

Sayfa kaydı şu alanları taşır:

```
route: /issues/:id
audience: ziyaretçi
layout: tek-sutun
feature: issues
data: GET /issues/{id} → IssueOut
shared: PageHeader, EmptyState, ErrorState
ref: refs/bulten-detay.png

## Amaç
Yayınlanmış bir bülteni okutmak.

## Bölümler
1. Başlık ve yayın tarihi
2. Gövde
3. Abone ol çağrısı

## Durumlar
- Bulunamadı: "Bu bülten yok." ve listeye dönüş bağlantısı
```

İş kaydı şu alanları taşır:

```
id: 07
area: frontend
phase: issues
depends: 03, 06
scenario: yeni sayfa
risk: normal
reads: design/pages/issue-detail.md, design/design.md
touches: frontend/src/pages/issue-detail.tsx, frontend/src/features/issues/
tests: bulunamayan bülten "yok" durumunu gösterir; taslak bülten görünmez

## Amaç
...
```

`reads` alanı ajanın açacağı dosyaları, `touches` yazacağı yerleri, `tests` yazması gereken testleri adıyla verir. `phase` işin hangi faza ait olduğunu söyler. `risk: yüksek` işaretli iş, faz incelemesinde inceleyiciye ayrıca gösterilir. Ajan depoyu gezmez ve neyi doğrulayacağını tahmin etmez.

`touches` işin asıl dosyalarını sayar. Bir senaryonun her zaman dokunduğu bağlantı dosyaları ayrıca yazılmaz; senaryoya göre örtük olarak izinlidir:

| Senaryo | Örtük izinli dosyalar |
|---|---|
| Yeni sayfa | `frontend/src/app/router.tsx` |
| Yeni ortak bileşen | `frontend/src/ui/` içindeki dışa aktarma dosyası |
| Yeni arka uç feature'ı | `backend/src/app/main.py`, `infra/database/uow.py`, yeni migration dosyası |
| Var olan feature'a yeni iş | `main.py`, `domain/`, o feature'ın router dosyası |
| Yeni dış servis veya ayar | Kök `.env.example`, `config/settings.py`, `main.py`, `ports.py` |
| Her iş | Kendi alanının `tests/` dizini |

Bu tablo `ns.py` içinde tek yerde durur; `guard.py` aynı tabloyu okur. Bir iş tablonun ve `touches` alanının dışına yazmak zorunda kalırsa yazmaz, nedenini raporlar ve iş "engelli" olur. Aynı ret iki projede görülürse tablo genişletilir.

### Planın denetimi

`ns plan-check` şunlara bakar ve eksik olanı adıyla söyler:

- Zorunlu bölümlerin hepsi dolu
- Her sayfanın `route`, `layout`, `feature` ve `data` alanı var; `data` içindeki her uç bir arka uç işinde tanımlı
- Her sayfanın `shared` alanındaki bileşenler `design.md` listesinde ve bir işe bağlı
- İki veya daha fazla sayfanın kullandığı her bileşen ortak listede
- Her işin `touches` ve `tests` alanı dolu; hiçbir iş bağımlılık döngüsünde değil
- `env.md` içindeki her anahtar `.env.example` içinde; değeri olmayan her anahtar bir işi "bekliyor" yapıyor
- `tokens.json` içinde zorunlu değerlerin hepsi var

Denetim geçmeden ve kişi onaylamadan gece başlamaz.

## İşlerin sırası

Plan, işleri ajanların en az bekleyeceği ve en az kopyalayacağı sırada dizer:

1. **Zemin:** iskelet kopyalanır, `tokens.css` üretilir, kök `.env.example` yazılır.
2. **Ortak ön yüz:** shell ve `design.md` listesindeki ortak bileşenler. Sayfalardan önce yazılır ki hiçbir sayfa kendi kopyasını üretmesin.
3. **Feature fazları:** her feature bir fazdır: önce arka uç işi, sonra o feature'ın sayfaları; tipleri arka uç işinin sonunda `ns done` yeniler. Faz bitince tam denetim ve inceleme bir kez çalışır. Bir feature takılırsa diğerleri devam eder.
4. **Dağıtım:** kapsayıcı dosyaları, `compose` ve `nginx` ayarı; yerelde doğrulanır.
5. **Bütünleşik kontrol:** bütün parçalar birlikte ayağa kalkar, her sayfa açılır.

Ön yüz işi, bağlı olduğu arka uç işi yeşil olmadan başlamaz. Tipler sözleşmeden üretildiği için ön yüz ajanı cevabın biçimini tahmin etmez.

İşler tek çalışma ağacında, sırayla yürür; her iş bir commit'tir. İşler zaten birbirine bağlı olduğu için ayrı ağaç kazanç sağlamaz, üretilen dosyalarda ve `router.tsx`'te çakışma üretir.

## Fazlar ve kapılar

Gece, fazlar halinde yürür. Bir faz, birlikte anlam taşıyan işlerin kümesidir: zemin, ortak ön yüz, her feature, dağıtım. Kontrol iki düzeydedir ve ağır olan yalnız faz sonunda çalışır.

| | İş sonu | Faz sonu |
|---|---|---|
| Ne zaman | Her işten sonra | Fazın son işinden sonra, bir kez |
| Kim | Yazarın kendisi, `ns done` ile | `ns phase` ve ardından inceleyici |
| Testler | Yalnız ilgili testler (tanımı aşağıda) | Bütün testler |
| Denetim | Yalnız hızlı olanlar, yalnız dokunulan dosyalarda; korunan dosya kontrolü | Tam denetim: import sözleşmeleri, yapı denetimleri, migration, tip denetimi, derleme |
| İnceleme | Yok | Bir kez; fazın bütün diff'i |
| Hedef süre | Saniyeler | Dakikalar |
| Kırmızıysa | Aynı yazar, aynı oturumda düzeltir | Tek bir düzeltme işi açılır |

İlgili test üç kaynaktan toplanır; bunu yazar değil `ns done` seçer:

1. İşin yazdığı ve değiştirdiği test dosyaları.
2. Dokunulan kaynak dosyanın **var olan** testleri: bir feature dosyasına dokunulduysa o feature'ın bütün testleri. Yazar `service.py`'yi değiştirip eski test dosyasına dokunmasa da o testler koşar.
3. Dokunulan dosya ortak bir katmandaysa (`domain`, `ports.py`, `core`, `infra`, `ui`, `api`, `app/shell`) o alanın bütün testleri; çünkü herkes ona bağlıdır.

Eşleme dosya adından yapılır: arka uçta `features/<ad>/` ↔ `tests/**/test_<ad>*.py`, ön yüzde `features/<ad>/` ↔ `tests/features/<ad>/` ve `pages/<ad>.tsx` ↔ `tests/pages/<ad>.test.tsx`. Eşlemesi bulunamayan dosya için alanın bütün testleri koşar.

İş sonu:

- Yazar yazdığı her şeyin testini yazar ve yalnız o testleri çalıştırır. Bütün test takımı her işte koşulmaz.
- `ns done` üretilen dosyaları yeniler, ilgili testleri ve hızlı denetimleri koşar, yeşilse commit'ler.
- Kırmızıysa iş başka bir ajana gitmez. Aynı yazar, bağlamını kaybetmeden düzeltir; üç denemede geçmezse iş "engelli" olur.

Faz sonu:

- `ns phase` tam denetimi ve bütün testleri bir kez koşar. Bir işin başka bir işi bozduğu burada görülür.
- Yeşilse inceleyici fazın diff'ine bir kez bakar.
- Tam denetimin kırmızıları ve inceleyicinin bulguları **tek bir düzeltme işinde** toplanır. Düzeltme işi bir kez koşar, ardından `ns phase` bir kez daha çalışır. İkinci inceleme yapılmaz.
- Hâlâ kırmızı varsa faz "kırmızı kapandı" olarak rapora yazılır; ona bağlı fazlar başlamaz, bağımsız fazlara geçilir. Faz, ajanlar arasında gidip gelmez.

İşin durumu yalnız ileri gider: `bekliyor → yazılıyor → bitti` veya `engelli`. "İncelemede" ve "revizede" durumu yoktur.

Bilinen bedel: bir işin bozduğu başka bir test, faz sonuna kadar fark edilmez. Fazlar küçük tutulduğu için (bir feature) düzeltme alanı dardır. İlk projelerde faz sonunda kaç kırmızı çıktığı sayılır; çoksa iş sonu kontrolüne o denetim eklenir.

Faz üç biçimde kapanır ve yalnız biri sonrakini durdurur:

| Fazın sonu | Ona bağlı faz | Bağımsız faz |
|---|---|---|
| Yeşil | Başlar | Başlar |
| Yeşil, ama inceleyicinin açık bulgusu var | Başlar; bulgu rapora yazılır | Başlar |
| Makine denetimi kırmızı veya bir işi "engelli" | **Başlamaz;** "bekliyor" kalır ve nedeni rapora yazılır | Başlar |

Kırık bir arka ucun üzerine ön yüz yazılmaz. Bu bir ajanın diğerini beklemesi değildir; bağımlılık kuralıdır ve yalnız makine kırmızısında işler. İnceleyicinin görüşü hiçbir fazı durdurmaz.

## Skill'in dosyaları

`(var)` işaretliler şu an dizindedir.

```
nightshift/
├── PLAN.md                       # bu dosya
├── .claude-plugin/
│   ├── plugin.json        (var)
│   └── marketplace.json   (var)
│
├── skills/
│   ├── plan/SKILL.md             # /nightshift:plan — akşam: bilgi toplama, görünüm özeti, iş listesi, onay
│   ├── run/SKILL.md              # /nightshift:run — gece döngüsü
│   └── status/SKILL.md           # /nightshift:status — sabah raporu ve bekleyen sorular
│
├── agents/
│   ├── writer.md                 # tek işi yazar; işin alanına göre kart alır
│   └── reviewer.md               # taze göz; yalnız okur, kanıtlı bulgu verir
│
├── templates/mode1/.nightshift/arch/rules/
│   ├── backend.md                # arka uç kartı, en çok 2 KB
│   ├── frontend.md               # ön yüz kartı, en çok 2 KB
│   └── deploy.md                 # dağıtım kartı, en çok 2 KB
│
├── hooks/
│   ├── hooks.json                # SessionStart, SubagentStart, PreToolUse
│   ├── inject.py                 # işin alanına göre kartı ve proje özetini ekler
│   └── guard.py                  # korunan dosyalara yazmayı reddeder
│
├── scripts/
│   └── ns.py                     # init, plan-check, approve, next, done, phase, review, block, report, night
├── bin/ns                        # aracın kısa adı; eklenti yüklenince yolda olur
│
├── templates/
│   └── mode1/                    # çalışan iskelet
│       ├── .env.example
│       ├── backend/
│       ├── frontend/
│       └── deploy/
│
├── tests/                        # eklentinin kendi testleri
│
├── architecture/          (var)  # mode1-frontend.md ve deploy.md eklenecek
├── ponytail/              (var)
└── ponytail-analiz-raporu.md (var)
```

Hook'lar ve `ns.py` yalnız Python standart kütüphanesini kullanır.

## Ne neye bağlı

```
architecture/*.md ──→ templates/mode1 (iskelet) ──→ .nightshift/arch/rules/*.md (kartlar)
                              │                          │
                              ▼                          ▼
                    backend ve frontend check.sh    hooks/inject.py ──→ her oturum ve alt ajan

skills/plan ──→ .nightshift/ (form) ──→ ns plan-check ──→ kişi onayı
                                              │
                                              ▼
                 ns.py (sıra, durum) ──→ skills/run ──→ agents/writer ──→ ns done ──→ sıradaki iş
                                                              ▲              │
                                                        hooks/guard.py       └─ faz bitince ──→ ns phase ──→ agents/reviewer
```

- Kart iskeletten sonra yazılır. Çalışmayan kural karta girmesin.
- `plan`, iskelet ve form şeması olmadan yazılmaz; iş kaydı "hangi dosyalara dokunulur" bilgisini oradan alır.
- `run`, `ns.py` olmadan yazılmaz. Sıra ve durum modelin belleğine bırakılmaz.
- Ön yüz iskeleti, arka uç iskeleti yeşil olmadan yazılmaz; tipleri ondan üretir.

## Kullanıcı etkileşimi

Üç temas noktası vardır; aradaki her şey kişisiz yürür.

**Akşam — `/nightshift:plan`**

1. Kişi ürünü anlatır; varsa ekran görüntülerini verir.
2. Ajan formu doldurur ve mod kontrolünü yapar. Giriş yapan kullanıcılar, roller veya birden fazla kurum gerekiyorsa açıkça söyler: "Bu ürün Mode 1'e sığmıyor; şu an yalnız Mode 1 destekleniyor." Kişi kapsamı daraltabilir veya durur.
3. Ajan yalnız eksikleri sorar.
4. Görünüm özeti gösterilir; kişi onaylar ya da düzeltir.
5. İş listesi gösterilir: her iş bir cümle, alanı, sırası ve neye bağlı olduğu.
6. `ns plan-check` geçer, kişi onaylar. Onay `state.json`'a yazılır.

**Gece — `/nightshift:run`**

- Etkileşim yoktur. İzin soran bir işlem reddedilmiş sayılır ve iş "engelli" olur.
- Kişisiz başlatma komutu Adım 1'deki denemeyle belirlenir.

**Sabah — `/nightshift:status`**

- Biten işler, engelli işler ve nedenleri, kişiyi bekleyen sorular, ajanın kendi verdiği kararlar, harcanan token ve süre.
- Arayüzü görmek için tek komut: bütün parçaları yerelde ayağa kaldırır.
- Her satır doğrulanabilir bir şeye bağlıdır: commit, test adı veya hata çıktısı.
- Birleştirme ve dağıtım kararı kişinindir.

## Ajanlar

Üç rol vardır. Ayrı bir test ajanı yoktur; testi `check.sh` koşar.

| Rol | Kim | Ne görür | Ne yapar | Ne yapamaz |
|---|---|---|---|---|
| **Yönetici** | Ana oturum, `run` skill'i ile | `ns.py` çıktısı, alt ajanların kısa raporu | Sıradaki işi alır, yazarı ve inceleyiciyi çağırır, sonucu kaydeder | Kod okumaz ve yazmaz |
| **Yazar** | `agents/writer.md` | İşin alanına ait kart, iş kaydı ve `reads` dosyaları | İşi yazar, testini yazar, `ns done` çalıştırır | Başka alana ve başka işe dokunmaz; denetim dosyalarını ve üretilen dosyaları değiştiremez |
| **İnceleyici** | `agents/reviewer.md` | Fazın bütün diff'i, dokunulan dosyalar, fazın iş kayıtları ve sayfa kayıtları | Somut vakaya dayalı bulgu verir veya onaylar | Dosya değiştiremez; yazarın konuşmasını görmez |

Rollerin maliyeti aynı değildir:

- **Yönetici ek ajan değildir;** ana oturumun kendisidir.
- **İş başına taze yazar tasarruftur.** Bütün işleri tek bağlamda yazan ajan, her işte öncekilerin geçmişini taşır.
- **İnceleyici gerçek ek maliyettir.** Bu yüzden yalnız faz sonunda, bir kez çalışır.

Ajanlar birbirini kilitlemez:

- Yazar, işini kendi testleriyle kendisi kapatır; kimsenin onayını beklemez.
- İnceleyici hiçbir işi geri göndermez. Bulgularını yazar; bulgular tek bir düzeltme işi olur.
- İnceleme ikinci kez yapılmaz. Düzeltmeden sonra yalnız makine denetimi koşar.
- Hiçbir iş iki ajan arasında gidip gelmez.

Tek bir yazar tanımı vardır; alanı kart belirler. Arka uç işi yazan ajan ön yüz kurallarını, ön yüz işi yazan ajan arka uç kurallarını bağlamında taşımaz.

Yazarın talimatı eylem cümleleriyle yazılır:

1. İş kaydını ve `reads` alanındaki dosyaları oku. Başka dosya gerekiyorsa nedenini rapora yaz.
2. Karar merdivenini uygula: gerekli mi, depoda var mı, platform veya standart kütüphane yapıyor mu, var olan dosyaya sığar mı, en az kod.
3. Yaz. Yazdığın her şeyin testini yaz; `tests` alanındakiler en azıdır.
4. Yalnız kendi testlerini çalıştır; bütün takımı koşma. Sonra `ns done` çalıştır. Kırmızıysa yalnız kırmızı satırı düzelt. Üretilen dosyayı elle düzeltme; onu `ns done` yeniler.
5. Beş satırı geçmeyen rapor ver: ne yaptın, ne atladın, hangi risk kaldı.

Ön yüz işinde ek adımlar:

- Sayfa kaydındaki `shared` bileşenleri kullan; aynı işi yapan yeni bileşen yazma.
- Değerleri `tokens.css`'ten al. İhtiyacın olan değer yoksa uydurma; rapora "eksik değer" olarak yaz.
- `ref` alanında görüntü varsa bir kez aç; `refs.md`'deki "ne alınacak" satırına uy.
- Dört durumu yaz: yükleniyor, boş, hata, dolu.

İnceleyicinin kuralı: somut vaka yoksa bulgu yok. Üslup zevki bulgu değildir.

## Kaynak ve süre tasarrufu

Etkisine göre sıralı. Her birinin ölçülecek bir karşılığı vardır.

| Kaynak | Nasıl | Nerede ölçülür |
|---|---|---|
| İskeleti kopyalamak | Üç parçanın temel dosyaları model tarafından yazılmaz | Proje başına ilk iş için harcanan token |
| Karar merdiveni | İstenmemiş özellik, soyutlama ve dosya yazılmaz | Görev başına kod satırı |
| Ortak bileşenlerin önce yazılması | Sayfalar kopya üretmez | Sayfa başına kod satırı; yinelenen bileşen sayısı |
| Üretilen tipler | Ön yüz, cevap biçimini okumak için arka ucu gezmez | Ön yüz işinde arka uç dosyası okuma sayısı |
| İş kaydındaki `reads` ve `touches` | Ajan depoyu gezmez | Yazım öncesi araç çağrısı sayısı |
| Alana göre kart | Her işte tek kart, en çok 2 KB | Oturum başına girdi token'ı |
| Görüntünün yazılı tarifi | Görüntü her işte yeniden okunmaz | İş başına görüntü okuma sayısı |
| Taze bağlam | Her iş kendi alt ajanında | İş başına bağlam boyutu |
| Kısa rapor | Yönetici kod değil beş satır görür | Yöneticinin bağlam boyutu |
| İş başına yalnız ilgili testler | Bütün takım her işte koşmaz; `ns done` saniyeler sürer | İş sonu kontrolünün süresi |
| Faz sonunda tek tam denetim | Ağır denetim iş sayısıyla değil faz sayısıyla büyür | Faz sonu kontrolünün süresi; orada çıkan kırmızı sayısı |
| Faz başına tek inceleme, revize döngüsü yok | İnceleme bir kez; düzeltme bir kez | İncelemenin toplam içindeki payı |
| Tek çalışma ağacı | Birleştirme ve çakışma çözme yok | Gece başına çakışma sayısı |

Tasarrufu neyin sağlamadığı da bilinir: kısa konuşmak. Ponytail ölçümünde düzyazıyı kısaltan ajan ucuzlamadı; kazanç çözüm kararından geldi.

## Kalite güvencesi

Altı kat vardır; her biri bir öncekinin kaçırdığını tutar.

1. **Plan kapısı.** `ns plan-check` geçmeden ve kişi onaylamadan gece başlamaz.
2. **Taban: asla kesilmeyenler.** Girdi doğrulaması, veri kaybını önleyen hata yönetimi, güvenlik, veritabanı kısıtı, In ve Out, riskli mantığın testi; ön yüzde dört durum, klavye ile kullanım ve yeterli renk karşıtlığı. Kartlarda açıkça yazar.
3. **Makine kapısı.** İki düzeydedir: iş sonunda yalnız ilgili testler ve hızlı denetimler, faz sonunda aşağıdaki tam denetim. Ayrıntı: [Fazlar ve kapılar](#fazlar-ve-kapılar).

   | Alan | Denetim |
   |---|---|
   | `backend` | Import sözleşmeleri, yapı denetimleri, tek uçlu migration, testler |
   | `frontend` | Tip denetimi, import sınırları, ham renk ve `api/` dışında `fetch` yasağı, `schema.d.ts` güncel mi, `tokens.css` `tokens.json` ile aynı mı, testler, derleme |
   | `deploy` | `compose` dosyaları geçerli, `deploy/` dışında `compose` yok, kapsayıcılar derleniyor, `.env.example` eksiksiz |
   | Bütün | Bütün parçalar birlikte ayağa kalkar; her rota açılır, konsolda hata yok |

4. **Koruma.** `guard.py`; denetim betiklerine, import sınırı ayarlarına, sözleşme testlerine, `tokens.json`'a, üretilen dosyalara ve işin yazma alanı dışına yazmayı reddeder. `ns.py` ayrıca commit öncesi korunan dosyaların ajan tarafından değişmediğini kontrol eder. Üretilen dosyaları yalnız `ns.py` yeniler.
5. **Taze göz.** İnceleyici, faz bitince yazarın konuşmasını görmeden fazın diff'ine bir kez bakar; `tests` alanındaki testlerin var olduğunu ve bir şey doğruladığını, sayfaların sayfa kaydındaki bölümleri ve durumları taşıdığını kontrol eder. Yüksek riskli işlere önce bakar. Bulguları tek bir düzeltme işi olur; ikinci inceleme yapılmaz.
6. **Dürüst rapor.** Her iş "ne atlandı, ne denenmedi" satırıyla kapanır. Sabah raporu bunları toplar; yeşil olmayan şey yeşil gösterilmez.

Durma kuralları:

- Bir iş, aynı yazarın üç denemesinde geçmezse "engelli" olur; yarım kalan değişiklikleri geri alınır ve ona bağlı olmayan işlere geçilir.
- Faz, düzeltme işinden sonra hâlâ kırmızıysa rapora yazılır; ona bağlı fazlar başlamaz, bağımsız fazlara geçilir.
- Token veya süre tavanı aşılırsa döngü durur ve rapor yazılır.
- Gece hiçbir koşulda yapılmayanlar: dağıtım, secret'a dokunma, veri silen migration, ana dala yazma, uzak depoya gönderme, planda olmayan bağımlılık ekleme.

## Ponytail nasıl yapıyor, biz nasıl yapacağız

| Konu | Ponytail | nightshift |
|---|---|---|
| Kural | 3,5 KB tek prompt, genel | Alan başına en çok 2 KB kart |
| Kuralın kaynağı | Prompt'un kendisi | Çalışan iskelet ve mimari belgeler |
| Enjeksiyon | `SessionStart` ve `SubagentStart` hook'u | Aynı; kart işin alanına göre seçilir |
| Sıkıştırma sonrası | Kural yeniden yüklenir | Aynı |
| Kod haritası | Dosya başına adlar, 2.000 karakter | İlk sürümde yok; iş kaydının `reads` alanı dosyayı verir |
| Az kod | Altı basamaklı merdiven | Aynı merdiven ve tetikleyici tablosu |
| Taban | "Asla kesilmeyenler" cümlesi | Aynı cümle ve alan başına denetim |
| Uygulatma | Yok; kural yalnız söylenir | Denetim betikleri ve korunan dosyalar |
| Mimari | Deponun var olan düzenine uyar | Düzeni iskelet verir |
| Planlama | Yok; görev hazır gelir | Form, görünüm özeti, plan denetimi, onay |
| Görünüm | Platformun hazır öğesini kullan | Aynı; ayrıca tek kaynaklı değerler ve ortak bileşen listesi |
| Uzun çalışma | Tek görev, 10 tur | İş sırası, diskte durum, engel kuralı, bütçe |
| İnceleme | Ana skill'de yok; uzun akışta her turda taze inceleyici, 10 tura kadar | Faz başına bir kez; revize döngüsü yok |
| Test | Riskli mantık test bırakır | Yazar her yazdığının testini yazar ve yalnız onları koşar; bütün takım faz sonunda |
| Kısayol borcu | `shortcut:` yorumu ve borç defteri | Aynı yorum; sabah raporunda listelenir |
| Ölçüm | Görev başına eşli koşu | Önce gerçek projelerde sayım; eşli koşu ilk projeden sonra |
| Dil | Node | Python standart kütüphanesi |

Alınmayanlar: çok sayıda ajan ürününe adaptör, seviye sistemi, görev panosu ve webhook.

## Adımlar

Her adımın sonunda "Bakılacaklar" listesi vardır. Liste tamamlanmadan sonraki adıma geçilmez; her kutu, sonucu görülerek işaretlenir.

Sıra kuralı: arka uç iskeleti yeşil olmadan ön yüze, üç iskelet yeşil olmadan karta ve skill'e geçilmez. [İlk projeden sonra](#i̇lk-projeden-sonra) bölümündeki parçalara ilk gerçek proje bitmeden başlanmaz.

### Adım 0 — Zemin ve belgeler

Yapılacaklar:

- Açık kararlar kişiyle kapatılır; en başta ön yüz teknolojisi. Kapanmadan iskelete geçilmez.
- Sürüm `2.0.0-dev` yapılır; açıklama yeni kapsamı söyler. Geliştirme sırasında eklenti bu dizinden yüklenir.
- `architecture/mode1.md` güncellenir: editör belirtecinin hangi başlıkla taşındığı, `config`'in uygulamayı import etmediğini söyleyen sözleşme, `features` ile `infra`'nın kardeş katman yazılması, `.env.example`'ın proje köküne taşınması, ortam anahtarlarının `APP_` önekiyle tek ada indirilmesi.
- `architecture/mode1-frontend.md` yazılır: düzen, import tablosu, kurallar, senaryo tablosu, denetim.
- `architecture/deploy.md` yazılır: `deploy/` düzeni, kök `.env` kuralları, `compose` ve `nginx` kuralları, denetim.

Bakılacaklar:

- [ ] Açık kararlar tablosunda cevapsız satır kalmadı.
- [ ] Eklenti bu dizinden yükleniyor ve boş bir skill listede görünüyor.
- [ ] Eski sürümün ajanları ile yeni ajan adları karışmıyor.
- [ ] Her ortam anahtarı üç belgede ve bu planda aynı adla geçiyor; `Settings` alanı ile anahtar adı arasındaki eşleme tek yerde yazılı.
- [ ] Üç belgede aynı kavram aynı adla geçiyor; feature adları tutarlı.
- [ ] Her belgedeki her kuralın yanında nasıl denetleneceği yazılı.
- [ ] `git status` yalnız beklenen dosyaları gösteriyor; hiçbir şey silinmedi.

### Adım 1 — Kişisiz çalışma denemesi

Gecenin bütün tasarımı, ajanın kimse yokken çalışabilmesine bağlıdır. Bu yüzden iskeletten önce, atılacak küçük bir depoda bir kez denenir.

Yapılacaklar:

- Boş bir deneme deposunda, kişisiz ve otomatik izin modunda şu işlemler tek tek istenir: dosya yazma, test çalıştırma, bağımlılık kurma, kapsayıcı başlatma, veritabanına bağlanma, commit, alt ajan başlatma.
- Reddedilen her işlem ve nedeni yazılır.
- Reddedilenler için çözüm seçilir: izin kuralı, işlemin `ns.py`'ye taşınması veya işin kişiye bırakılması.

Bakılacaklar:

- [ ] Yedi işlemin her biri için sonuç yazılı: geçti, reddedildi, soruldu.
- [ ] Gecenin ihtiyaç duyduğu her işlem ya geçiyor ya da yazılı bir çözümü var.
- [ ] Tur sınırı ve bütçe sınırı verildiğinde koşu gerçekten duruyor.
- [ ] Koşunun token ve süre bilgisi okunabiliyor; sabah raporu bunu nereden alacak, belli.
- [ ] Çözümü olmayan bir ret varsa plan burada durdu ve kişiye soruldu.

İlk deneme (2026-12-23, Claude Code 2.1.356, boş bir deneme deposu, kişisiz ve otomatik izin modu):

| İşlem | Sonuç |
|---|---|
| Dosya yazma | Geçti |
| Test çalıştırma | Geçti |
| Sanal ortam ve bağımlılık kurma | Geçti |
| Kapsayıcı başlatma | Geçti |
| Commit | Geçti; ama ajan istenmeden yeni bir dal açtı |
| Alt ajan başlatma | Geçti |
| Veritabanına bağlanma | Denenmedi |

Altı işlem tek koşuda, 31 saniyede, sıfır retle bitti; koşunun süresi, tur sayısı, token ve maliyet bilgisi JSON çıktısında geliyor. Kalanlar: veritabanı bağlantısı, tur ve bütçe sınırında durma, uzun koşu. Çıkan ders: dalı ajan seçmemeli; gecenin dalını `ns.py` açar ve commit'i `ns done` atar.

### Adım 2 — Arka uç iskeleti

Yapılacaklar:

- `templates/mode1/backend/` altına bülten örneğinin çalışan hali yazılır: `architecture/mode1.md` sonundaki 22 uygulama ve 7 test dosyası.
- `templates/mode1/deploy/compose.dev.yml` ile veritabanı tek komutla ayağa kalkar. Bağımlılıklar kilitlenir.
- İlk gün sırası yazılır: kur, veritabanını aç, migration çalıştır, denetimi çalıştır, uygulamayı aç.
- Denetimdeki kırılgan metin aramaları, kodu ayrıştıran denetimlere taşınır.

Bakılacaklar:

- [ ] Temiz bir dizine kopyalanınca yazılı sırayla, ek bilgi gerekmeden yeşile ulaşılıyor.
- [ ] Denetim gerçek araçlarla koşuyor; sahte komut yok.
- [ ] Ayarlar kök `.env`'den, `APP_` önekli anahtarlarla okunuyor; `backend/` altında `.env` yok.
- [ ] Kasıtlı ihlal listesi: her kural için bir bozma yapılır ve her biri ayrı ayrı kırmızı verir.
- [ ] Taslak bülten görünmüyor, editör uçları belirteçsiz 401 dönüyor, aynı e-posta ikinci satır açmıyor.
- [ ] `architecture/mode1.md` içindeki kod örnekleri iskeletteki kodla aynı.
- [ ] Sıfırdan kurulum süresi ve denetim süresi not edildi.

### Adım 3 — Ön yüz iskeleti

Yapılacaklar:

- `templates/mode1/frontend/` yazılır: shell, `tokens.css`, temel `ui/` bileşenleri ve dört durum görünümü, `api/client.ts`, üretilen `schema.d.ts`, bülten listesi ve bülten detayı sayfaları.
- İki üretim komutu yazılır: tipleri arka uçtan sunucu açmadan üreten, `tokens.css`'i `tokens.json`'dan üreten.
- `frontend/scripts/check.sh` yazılır.

Bakılacaklar:

- [ ] Arka uç çalışırken ön yüz gerçek veriyi gösteriyor; iki örnek sayfa dört durumu da gösteriyor.
- [ ] Ortam kök `.env`'den geliyor; `frontend/` altında `.env` yok; `VITE_` öneki olmayan anahtar tarayıcıda görünmüyor.
- [ ] Arka uçta bir Out alanının adı değiştirilip üretim komutu çalıştırılınca ön yüz tip denetimi kırmızı veriyor.
- [ ] Üretim komutu çalıştırılmadan bırakılan eski `schema.d.ts` denetimde kırmızı veriyor.
- [ ] Tip üretimi veritabanı kapalıyken ve sunucu açılmadan çalışıyor; süresi not edildi.
- [ ] Kasıtlı ihlaller ayrı ayrı kırmızı veriyor: feature'ın feature'ı import etmesi, `ui`'nin `features`'ı import etmesi, bileşende ham renk, `api/` dışında `fetch`, elle değiştirilmiş `tokens.css`.
- [ ] `tokens.json` içinde ana renk değiştirilince bütün arayüz değişiyor; bileşen dosyasına dokunmak gerekmiyor.
- [ ] Üç yerleşim stratejisinin üçü de shell'de seçilebiliyor.
- [ ] Her rota açılıyor ve konsolda hata yok.

### Adım 4 — Dağıtım iskeleti

Yapılacaklar:

- `backend/Dockerfile`, `frontend/Dockerfile`, `deploy/compose.yml`, `deploy/nginx/` ve `deploy/scripts/` yazılır.
- Kök `.env.example` üç parçanın bütün anahtarlarını taşır.

Bakılacaklar:

- [ ] `deploy/` dışında `compose` dosyası yok; denetim bunu kırmızıya düşürüyor.
- [ ] Canlı `compose` yerelde ayağa kalkıyor: tek adresten ön yüz açılıyor, `/api` arka uca ulaşıyor.
- [ ] Dışarıya açık tek servis `nginx`; veritabanı ve arka uç doğrudan erişilemiyor.
- [ ] Migration ayrı bir komut; uygulama açılırken kendiliğinden çalışmıyor.
- [ ] `.env`'e eklenip `.env.example`'a eklenmeyen anahtar kırmızı veriyor; `VITE_` önekli bir secret kırmızı veriyor.
- [ ] Derlenmiş ön yüz paketinde arka uca ait hiçbir anahtar geçmiyor.

### Adım 5 — Kural kartları

Yapılacaklar:

- `rules/backend.md`, `rules/frontend.md`, `rules/deploy.md` yazılır: parça nereye gider, karar merdiveni, asla kesilmeyenler, yapılmayanlar, iş bitiş sırası.

Bakılacaklar:

- [ ] Hiçbir kart 2 KB'ı geçmiyor.
- [ ] Karttaki her "yapma" satırının bir denetimde veya inceleme listesinde karşılığı var.
- [ ] Hiçbir kart satırı mimari belgelerle çelişmiyor.
- [ ] Yalnız kart verilen bir ajan şu soruları belgeyi açmadan doğru cevaplıyor: yeni feature nereye gider; iki sayfanın kullandığı bileşen nereye gider; yeni ortam anahtarı nereye yazılır.

### Adım 6 — Enjeksiyon

Yapılacaklar:

- `hooks/inject.py`: oturum başında ve alt ajan başlarken, etkin işin alanına göre kartı ve `project.md` özetini ekler.

Bakılacaklar:

- [ ] Hook çıktısı geçerli JSON ve bir saniyenin altında.
- [ ] Yeni oturumda, alt ajanda ve bağlam sıkıştırıldıktan sonra kart bağlamda.
- [ ] Ön yüz işinde yalnız ön yüz kartı geliyor; arka uç kartı gelmiyor.
- [ ] `.nightshift/` olmayan bir projede hook hiçbir şey eklemiyor.
- [ ] Eklenen toplam metin belirlenen bütçeyi geçmiyor.

### Adım 7 — Koruma

Yapılacaklar:

- `hooks/guard.py`: korunan dosyalara ve işin yazma alanı dışına düzenleme ve yazma isteğini reddeder, nedenini söyler.
- `ns.py` içinde ikinci kontrol: commit öncesi korunan dosyaların ajan tarafından değişmediği.

Bakılacaklar:

- [ ] Düzenleme aracıyla denetim betiğine, `tokens.json`'a ve üretilen dosyalara yazma reddediliyor ve ajan nedenini görüyor.
- [ ] Ret mesajı ajana ne yapacağını söylüyor: üretilen dosya için "elle yazma, `ns done` yeniler".
- [ ] Kabuk üzerinden yapılan değişikliği `ns.py` yakalıyor ve işi reddediyor.
- [ ] İşin `touches` alanı ve örtük izinli dosyaları dışındaki bir yere yazma reddediliyor.
- [ ] Sayfa işi `router.tsx`'e, yeni ortam anahtarı ekleyen iş `.env.example`'a yazabiliyor.
- [ ] Korunmayan dosyalarda yanlış ret yok.
- [ ] Kişi, plan aşamasında korunan bir dosyayı bilerek değiştirebiliyor.

### Adım 8 — Durum aracı

Yapılacaklar:

- `scripts/ns.py`, yedi komut: `init`, `plan-check`, `next`, `done`, `phase`, `block`, `report`.
- `done` sırasıyla şunu yapar: üretilen dosyaları yeniler, korunan dosyaları kontrol eder, yalnız ilgili testleri ve dokunulan dosyalardaki hızlı denetimleri koşar, yeşilse commit'ler ve işi kapatır; kırmızıysa yalnız kırmızı satırları döner ve denemeyi sayar.
- `phase` fazın tam denetimini ve bütün testleri koşar; kırmızıları tek bir düzeltme işine yazar.
- Form, sayfa kaydı ve iş kaydı biçimleri ile `state.json` şeması sabitlenir.

Bakılacaklar:

- [ ] Birim testleri: bağımlılık sırası, üç denemede engel, engelli işe bağlı işlerin atlanması, onaysız planın reddi.
- [ ] `plan-check` kasıtlı eksik planların her birinde eksiği adıyla söylüyor: eksik sayfa alanı, işi olmayan uç, ortak listede olmayan ortak bileşen, döngülü bağımlılık, örneği olmayan ortam anahtarı.
- [ ] `init` iskeleti kopyalıyor ve `tokens.css`'i `tokens.json`'dan üretiyor; sonuç hemen yeşil.
- [ ] Bir arka uç işi Out alanını değiştirince `done`, `schema.d.ts`'i kendisi yeniliyor; iş bu yüzden engellenmiyor.
- [ ] Yenilenen şema bir ön yüz dosyasını kırıyorsa `done` bunu açıkça söylüyor: hangi dosya, hangi alan.
- [ ] Süreç bir işin ortasında öldürülür; yeniden başlayınca aynı işten devam eder.
- [ ] `done` yalnız ilgili testleri koşuyor; bütün takımı koşmadığı, süresi ölçülerek doğrulandı.
- [ ] İlgili testlerin seçimi doğru: `service.py` değişip test dosyasına dokunulmadığında o feature'ın var olan testleri koşuyor; başka feature'ın testleri koşmuyor; ortak katmana dokunulunca alanın bütün testleri koşuyor.
- [ ] Makine denetimi kırmızı kapanan faza bağlı faz başlamıyor; bağımsız faz başlıyor; yalnız inceleyici bulgusu olan faz kimseyi durdurmuyor.
- [ ] Bir işin başka bir işin testini bozduğu kasıtlı durumda `done` geçiyor, `phase` yakalıyor ve düzeltme işi açıyor.
- [ ] İşin durumu yalnız ileri gidiyor; "incelemede" veya "revizede" durumu yok.
- [ ] `done` ve `phase` süreleri iskelet üzerinde not edildi.
- [ ] `report` çıktısındaki her iddia `git log` ve test çıktısıyla örtüşüyor.

### Adım 9 — Yazar, inceleyici ve plan skill'i

Yapılacaklar:

- `agents/writer.md` ve `agents/reviewer.md` yazılır.
- `skills/plan/SKILL.md` yazılır: serbest anlatım, form, eksikler, örnek ekranların tarifi, görünüm özeti, iş listesi, onay.
- Elle bir faz koşulur: bir arka uç işi, bir ortak bileşen işi, bir sayfa işi, ardından faz sonu denetimi ve incelemesi.

Bakılacaklar:

- [ ] Yazarın dokunduğu dosyalar `touches` alanı ve örtük izinli dosyalarla sınırlı; okuduğu dosyalar `reads` alanını aşıyorsa nedeni raporda.
- [ ] Sayfa işinde yazar ortak bileşenleri kullandı; kopyasını yazmadı; ham renk kullanmadı.
- [ ] Yazar yazdığı her şeyin testini yazdı ve yalnız onları koştu; bütün takımı koşmadı.
- [ ] İnceleyici, fazın bütün diff'ine bakarak kasıtlı konmuş hataları somut vakayla buluyor: zayıf test, kopya kural, eksik durum görünümü.
- [ ] İnceleyici temiz bir fazda bulgu uydurmuyor.
- [ ] Bulgular tek bir düzeltme işine dönüştü; düzeltmeden sonra ikinci inceleme başlamadı.
- [ ] Faz incelemesinin süresi ve token'ı, fazdaki işlerin toplamına oranla not edildi.
- [ ] Plan üç ürün fikriyle denendi: bülten ve küçük içerik sitesi plana dönüşüyor; rol gerektiren bir CRM "Mode 1'e sığmıyor" cevabını alıyor.
- [ ] Ekran görüntüsü verilen planda `refs.md` her görüntünün yazılı tarifini ve "ne alınacak" satırını taşıyor; verilmeyen planda hazır tema seçiliyor ve "varsayılan" diye işaretleniyor.
- [ ] Görünüm özeti kişiye renkleri adı ve koduyla, yerleşimi sayfa sayfa gösteriyor; onay `state.json`'a yazılıyor.
- [ ] Ajan cevabını bilmediği hiçbir şeyi sessizce varsaymadı; her varsayım `project.md` içinde yazılı.
- [ ] İş sırası kurala uyuyor: zemin, ortak ön yüz, feature fazları, dağıtım, bütünleşik kontrol; her iş bir faza bağlı.
- [ ] Kimlik, para veya veri silen değişiklik içeren işler `risk: yüksek` olarak işaretlendi.
- [ ] Plan oturumunun süresi ve soru sayısı not edildi.

### Adım 10 — Gece döngüsü

Yapılacaklar:

- `skills/run/SKILL.md`: sıradaki iş, yazar, `ns done`, sıradaki; faz bitince `ns phase`, inceleyici, gerekiyorsa tek düzeltme işi.
- İşler tek çalışma ağacında, gecenin dalında, sırayla yürür. Her iş bir commit'tir.
- Kişisiz başlatma komutu Adım 1'in sonuçlarıyla yazılır.

Bakılacaklar:

- [ ] Gündüz prova: beş işlik plan (arka uç, ortak bileşen, sayfa, dağıtım, bütünleşik kontrol), kişi başında, baştan sona.
- [ ] Kişisiz prova: aynı plan hiçbir soru sorulmadan bitiyor.
- [ ] Kasıtlı imkânsız bir iş engelli oluyor, yarım kalan değişiklikleri geri alınıyor ve döngü diğer feature'larla devam ediyor.
- [ ] Faz sonu kırmızıları ve inceleyici bulguları tek düzeltme işinde toplanıyor; faz bir kez inceleniyor.
- [ ] Düzeltmeden sonra hâlâ kırmızı olan faz rapora yazılıyor; ona bağlı fazlar bekliyor, döngü bağımsız fazlara geçiyor; hiçbir iş iki ajan arasında gidip gelmiyor.
- [ ] Gece boyunca bütün test takımı kaç kez koştu, sayıldı; sayı faz sayısına yakın.
- [ ] Bütçe tavanı düşük verilince döngü duruyor ve rapor yazıyor.
- [ ] Ana dal değişmedi; uzak depoya hiçbir şey gitmedi; dağıtım yapılmadı.
- [ ] Sabah raporu ile depo karşılaştırıldı: biten her iş yeşil, engelli her işin nedeni çıktıyla belgeli.
- [ ] Yöneticinin bağlamı iş sayısıyla birlikte ne kadar büyüdü, not edildi.
- [ ] İş başına ortalama süre ve token not edildi; iş sonu kontrolü, faz sonu kontrolü ve inceleme payları ayrı ayrı yazıldı.

### Adım 11 — Gerçek projeler

Yapılacaklar:

- Mode 1'e uyan iki veya üç gerçek proje bu akışla yapılır; en az birinde kişi örnek ekran verir.
- Her proje sonunda neyin elle düzeltildiği yazılır.

Bakılacaklar:

- [ ] Her projede: gece biten iş oranı, engelli işlerin nedenleri, sabah elle yapılan düzeltmeler.
- [ ] Faz sonunda çıkan kırmızılar ve incelemenin bulduğu, kaçırdığı hatalar yazıldı; faz büyüklüğü ve iş sonu kontrolü buna göre ayarlandı.
- [ ] Planda sorulmayıp gece eksikliği hissedilen her bilgi forma eklendi.
- [ ] Aynı sorun iki projede çıktıysa bir karta veya denetime kural olarak girdi.
- [ ] İskelette değişmesi gereken her şey `templates/mode1/` içine geri yazıldı.
- [ ] "İlk projeden sonra" listesindeki parçalardan hangisinin eksikliği gerçekten hissedildi, yazıldı.

Mode 2'ye geçiş ölçütü: en az iki proje, elle mimari düzeltme gerekmeden bitti ve engelli iş oranı kabul edilen sınırın altında.

## İlk projeden sonra

Aşağıdakiler bilerek ertelendi. Her biri, ilk gerçek projede eksikliği görülürse eklenir; görülmezse eklenmez.

| Parça | Ne zaman eklenir | Eklenince bakılacak |
|---|---|---|
| Görünüm önizleme sayfası | Kişi, yazılı görünüm özetinden sonucu kestiremediğini söylerse | Önizleme `tokens.json` değişince değişiyor; onaylanan ile gece çıkan arayüz aynı değerleri kullanıyor |
| Renk karşıtlığı denetimi | Bir projede okunmayan yazı çıkarsa | Düşük karşıtlıklı palet `plan-check`'te kırmızı veriyor |
| Sabah raporunda sayfa görüntüleri | Kişi sabah arayüzü görmek için projeyi çalıştırmak zorunda kalıyorsa | Her rotanın görüntüsü var; inceleyici görüntüyü örnek ekranla karşılaştırıyor |
| Kod haritası | Yazar, `reads` alanına rağmen var olanı arıyor veya kopyasını yazıyorsa | Haritadaki her ad kodda var; arama sayısı düşüyor |
| Eşli ölçüm (kartlı ve kartsız) | En az bir gerçek proje bitince | Kartsız kola hook sızmıyor; gizli kabul testleri iyi çözümde geçiyor, kötü çözümde kalıyor; sonuçlar koşu sayısıyla yazılı; rakamı oynatmayan kart satırı çıkarıldı |
| İş sonuna daha ağır denetim | Faz sonunda sık sık aynı türden kırmızı çıkıyorsa | Yalnız o denetim eklenir; iş sonu süresi yeniden ölçülür |
| Paralel işler ve ayrı çalışma ağaçları | Gece, sıralı çalışmayla bitmiyorsa ve bağımsız fazlar varsa | Üretilen dosyalarda ve `router.tsx`'te çakışma olmuyor |

## Açık kararlar

Uygulamaya başlamadan önce kişinin cevabı gereken noktalar. Her birinde öneri ilk sırada.

| Karar | Öneri | Diğer seçenek |
|---|---|---|
| Hook ve araç dili | Python standart kütüphanesi | Node, Ponytail gibi |
| Eklenti adı | `nightshift` kalır, sürüm 2.0.0 | Geliştirme süresince farklı ad |
| Eski sürümün kodu | Geri yüklenmez; gerekirse geçmişten bakılır | Parçaları yeniden kullanılır |
| Faz büyüklüğü | Bir feature bir faz | Daha büyük fazlar (daha hızlı, hata daha geç görülür) |
| Bütçe tavanı | Kişi planda verir; varsayılanı ölçümden sonra belirlenir | Sabit varsayılan |

Öneriyle ilerlenen ve kişinin değiştirebileceği kararlar: ön yüz React, TypeScript, Vite ve düz CSS ile yazıldı; hazır bileşen kütüphanesi yok.

Verilmiş kararlar: işler tek çalışma ağacında, gece başına tek dalda, iş başına bir commit ile yürür. Üretilen dosyaları yalnız `ns.py` yeniler. İş sonunda yalnız ilgili testler koşar; tam denetim ve inceleme faz sonunda bir kez yapılır; revize döngüsü yoktur.

## Mimari paketleri (2026-12-28)

Kapsam genişledi: bütün modlar ve projeye özel mimari. Tek nightshift kalır; mod başına ayrı sürüm yapılmaz, çünkü sıra, kapılar, inceleme ve rapor her modda aynıdır. Moda özgü her şey projeye kopyalanan `.nightshift/arch/` içindedir: `arch.json`, kural kartları, inceleme listesi. `ns.py` hiçbir klasör adı bilmez.

- **Kural çalıştırılır, projenin kendi kuralı da.** `arch.json` veya korunan denetim dosyası değişirse `ns arch-check` yeşil olmadan plan onaylanmaz. Yazılı kurallar (`proje.md`, kartlar) deneme istemez.
- **On-prem ayrı mod değildir.** Mode 2 kodunun müşteri başına kurulan dağıtım ekidir.
- **Değiştirilemeyenler `ns.py` ve ajan metinlerindedir:** gece dağıtım ve uzak depoya gönderme yok; `.nightshift/` gece kapalı.

Sıra: (1) paket düzeni, (2) projeye özel mimari ve planda mod seçimi, (3) Mode 2 iskeleti ve on-prem eki, (4) Mode 3 iskeleti ve izolasyon testleri. 1 ve 2 yapıldı. 3'ün ilk aşaması (kullanıcı, oturum, yetki) yapıldı ve deneme gecesiyle sınandı; kalanlar aşağıdaki tablodadır.

Deneme gecesi: Mode 1 projesine `reports/` katmanı ve dört yazılı kural eklendi; `ns arch-check` 8 ihlali yakaladı. İki iş 1 dakika 14 saniyede, 1,22 dolara, ilk denemede bitti; yazar yeni katmana ve adlandırma kuralına uydu. Plan skill'inin mod sorusu kişiyle karşılıklı denenmedi.

### Kalan fazlar

Her faz aynı kapıdan geçer: iskeletin tam denetimi, korumaları tek tek bozan deneme, `ns arch-check`, küçük bir deneme gecesi, belge, commit. Biri kırmızıyken sonrakine geçilmez.

| Faz | İçerik | Bitti sayılması için | Durum |
|---|---|---|---|
| 1. Parola sıfırlama | Yönetici ekrandan yeni parola verir; `reset-password` komutu giremeyen yönetici içindir | Eski oturumlar kapanır, giriş kilidi kalkar, yetkisiz kişi yapamaz | Yapıldı |
| 2. Arka plan işleri | `jobs` tablosu, `workers/`, worker servisi, zamanlanmış temizlik; örnek kullanım "parolamı unuttum" e-postası | Worker işin ortasında ölünce iş kaybolmaz; iki worker aynı işi almaz; tekrar gelen iş ikinci kez zarar vermez | Yapıldı; gece 3 iş, 6 dakika, 2,48 dolar |
| 3. On-prem eki | Sürümlü paket, internetsiz kurulum, yükseltme, yedek ve geri dönüş | Ağ kapalıyken kurulur; eski sürümden veriyle yükselir; bozuk yükseltmede eski sürüm ve veri geri gelir | Yapıldı; `smoke-onprem.sh` baştan sona dener. Gerçek müşteri sunucusunda denenmedi |
| 4. Mode 3 iskeleti | Kurum, üyelik, davet, kurum süzgeci; veritabanında satır düzeyi koruma | Süzgeci unutan sorgu bile başka kurumun verisini döndürmez; her uç iki kurumla denenir | Yapıldı; gece yeni bir kurum tablosu ve kurum başına zamanlanmış iş yazıldı: 3 iş, 8 dakika, 2,96 dolar |
| 5. Bütünün sınanması | Plan sohbetinde mod seçimi, boş taslaktan özel mimari gecesi, 8-10 işlik gerçek boyda gece | Elle mimari düzeltme gerekmeden biter | Yapıldı: mod seçimi 6 denemede 6 doğru; özel mimari gecesi 9 iş, 9 dakika, 3,95 dolar; Mode 3 gecesi 19 iş ve 4 düzeltme, 44 dakika, 15,49 dolar (planı 3,14 dolar), engellenen iş yok |
| 6. Yayın | Uzak depoya gönderme, GitHub testleri, sürüm numarası | Kişinin onayı gerekir; depo herkese açıktır | Onay bekler |

Faz 5'te bulunup iskelete veya araca işlenenler: aynı anda gelen iki isteğin birbirinin kaydını ezmesi (inceleme listesine eklendi), yetkisi alınırken sırada bekleyen isteğin geçmesi, iki pencerede yanlış kuruma yazma, davetle istenmeyen e-posta gönderme, gece aracının yarıda kesilince toparlanamaması, Linux'ta dosya izinleri. Hangi güvenlik ölçülerinin karşılandığı ve neyin olmadığı: [standartlar.md](architecture/standartlar.md).

Yalnız kişinin yapabileceği denemeler: GitHub üzerinde testler, gerçek bir sunucuda ilk kurulum, gerçek alan adı ve e-posta hizmeti.

## Riskler

- **İskelet belgeden ayrışır.** Belgedeki kod örnekleri iskeletten alınmazsa iki kaynak oluşur.
- **Zayıf test, yeşil kapı.** Yazar kendi testini yazar. Testlerin adı planda verilir ve inceleyici varlığını kontrol eder; yine de en zayıf halkadır.
- **Görünüm makineyle tam denetlenemez.** Denetim ham rengi, kopya bileşeni ve açılmayan sayfayı yakalar; "güzel mi" sorusunu yakalamaz. İlk sürümde kişi sonucu sabah projeyi çalıştırarak görür; önizleme ve sayfa görüntüleri ertelenmiştir.
- **Faz sonu kontrolü hatayı geç bulur.** Bir işin bozduğu başka bir test veya mimari kural, faz bitene kadar fark edilmez ve sonraki işlere taşınabilir. Fazlar bir feature ile sınırlı tutulur; faz sonunda çıkan kırmızı sayısı ilk projelerde sayılır.
- **Tek düzeltme, tek inceleme.** Düzeltme işinin kendisi incelenmez. Yeni bir hata getirirse yalnız makine denetimi yakalar; yakalayamadığı sabah raporunda "açık bulgu" olarak görünmez. Bu, hız için bilerek alınan risktir.
- **Örtük izin tablosu eksik kalabilir.** Tabloda olmayan bir bağlantı dosyası gerekirse iş engellenir. Engel nedeni raporda görünür ve tablo genişletilir.
- **Örnek ekran ile telif.** Kişinin verdiği ekran görüntüsü başka bir ürüne aitse yerleşim ve yoğunluk örnek alınır; marka, görsel ve metin kopyalanmaz. Kart bunu açıkça yazar.
- **Üç parça işi üçe katlar.** İlk projelerde gece tek seferde bitmeyebilir. Feature fazları bu yüzden bağımsızdır: bitenler kullanılabilir kalır.
- **Kişisiz çalışmada izin.** Otomatik izin modunun hangi işlemleri reddettiği önceden bilinmiyor; Adım 1'de, iskeletten önce ölçülür. Çözümsüz bir ret gecenin tasarımını değiştirir.
- **Uzun gecede yöneticinin bağlamı büyür.** Durum diskte olduğu için oturum yenilenebilir; kaç işte gerektiği ölçülecek.
- **Kart kısaldıkça kural kaybolur.** Karttan çıkan her kuralın denetimde karşılığı kalmalıdır.

## Doğrulananlar ve doğrulanmayanlar

Doğrulanan:

- Eklenti düzeni, hook olayları (`SessionStart`, `SubagentStart`, `PreToolUse` ile ret) ve kişisiz çalışma seçenekleri Claude Code belgesinden okundu.
- Vite'ın ortam dosyalarını başka bir dizinden okuyabildiği ve tarayıcıya yalnız `VITE_` önekli anahtarları verdiği kendi belgesinden okundu.
- Ponytail'in mekanizmaları kendi dosyalarından okundu; ölçüm rakamları yeniden koşulmadı.

- Tiplerin sunucusuz üretimi denendi: `create_app().openapi()` veritabanı olmadan 0,9 saniyede şemayı verdi; `openapi-typescript` bunu `schema.d.ts`'e çevirdi (araç başlatmasıyla 3,4 saniye). "Bir saniyenin altı" hedefi Python tarafı için tutuyor, çeviri için tutmuyor; Adım 3'te çevirinin yerel kurulumla süresi ölçülür.
- Kişisiz çalışmanın ilk denemesi yapıldı; sonuç Adım 1'de.

Doğrulanmayan:

- Gerçek bir ürün bu akışla baştan sona yapılmadı. Deneme planı dört küçük işti.
- Plan skill'i kişiyle karşılıklı bir oturumda denenmedi.
- Saatler süren bir gece, bağlamın dolması ve yöneticinin kaldığı yerden devam etmesi denenmedi.
- Bütçe ve süre tavanında durma gerçek koşuda denenmedi.
- `.github/workflows/tests.yml` yeniden yazıldı ama GitHub üzerinde koşturulmadı.
- Görünümün kalitesi makineyle denetlenmiyor; önizleme ve sayfa görüntüleri ertelendi.
- Kart boyutu, "üç deneme" eşiği, soru sınırı ve faz büyüklüğü tahmindir; gerçek projelerde sayılarak düzeltilir.
