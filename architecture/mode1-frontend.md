# Mode 1 — ön yüz

Mode 1 ürününün ön yüzü, arka uçla aynı ilkeyle kurulur: **sınırları koru, dolambacı at.** Arka ucun kuralları [mode1.md](mode1.md) içindedir; ortam dosyası ve dağıtım [deploy.md](deploy.md) içindedir. Bu belgenin çalışan hali `templates/mode1/frontend/` altındadır.

- Korunan: kim kimi import eder, arka uçla kim konuşur, görünüm değerleri nereden gelir.
- Atılan: durum kütüphanesi, bileşen kütüphanesi, stil çerçevesi, tek kullanımlık soyutlama.

Teknoloji: React, TypeScript, Vite, React Router, düz CSS ve CSS değişkenleri. Test: Vitest ve Testing Library.

## Ağaç

```
frontend/
├── Dockerfile
├── package.json
├── vite.config.ts               # ortam dizini proje köküdür; yerelde /api → arka uç
├── scripts/
│   ├── check.sh                 # bütün denetimler; tek komut
│   ├── boundaries.mjs           # import sınırları
│   ├── gen-api.sh               # schema.d.ts üretir
│   └── gen-tokens.mjs           # tokens.css üretir
├── src/
│   ├── main.tsx                 # tek giriş noktası
│   ├── app/
│   │   ├── router.tsx           # rota → sayfa; yerleşimi burası seçer
│   │   └── shell/               # sayfa iskeleti ve üç yerleşim stratejisi
│   ├── styles/
│   │   ├── tokens.css           # ÜRETİLİR: renk, yazı, boşluk, köşe, genişlik
│   │   └── base.css             # sıfırlama ve temel öğe stilleri
│   ├── ui/                      # kavramsız ortak bileşenler; index.ts tek kapıdır
│   ├── api/
│   │   ├── client.ts            # arka uçla konuşan tek yer
│   │   ├── use-data.ts          # bir okumayı üç duruma çevirir
│   │   └── schema.d.ts          # ÜRETİLİR: arka ucun sözleşmesi
│   ├── features/
│   │   └── <ad>/                # arka uçtaki feature ile aynı ad
│   └── pages/
│       └── <ad>.tsx             # rota başına bir sayfa
└── tests/
    ├── pages/                   # <ad>.test.tsx
    └── features/<ad>/
```

## Kim kimi import eder

| Katman | Import edebilir |
|---|---|
| `main.tsx` | `app`, `styles` |
| `app` | `pages`, `ui`, `styles` |
| `pages` | `features`, `ui`, `api` |
| `features` | `ui`, `api`; yalnız kendi feature'ı |
| `ui` | `styles` |
| `api` | Hiçbiri |

Sonuçlar:

- Feature başka feature'ı import etmez. İki feature'ı birleştiren yer sayfadır.
- Sayfa `app`'i import etmez. Yerleşimi sayfa değil `router.tsx` seçer; böylece `app ↔ pages` döngüsü oluşmaz.
- `ui` yalnız `ui/index` üzerinden import edilir. Bileşenin iç dosyasına dışarıdan uzanılmaz.

## Parça nereye gider

İlk uyan satır geçerlidir.

| Parça | Nereye gider |
|---|---|
| Yeni rota | `app/router.tsx` |
| Üst çubuk, gezinme, içerik alanı | `app/shell/` |
| Rota başına sayfa | `pages/<ad>.tsx` |
| Bir feature'ın veri çağrısı | `features/<ad>/api.ts` |
| Bir feature'a ait bileşen | `features/<ad>/` |
| İki veya daha fazla sayfanın kullandığı kavramsız bileşen | `ui/` ve `ui/index.ts` |
| Renk, boşluk, yazı değeri | `.nightshift/design/tokens.json` (kaynak) |
| Tarayıcıya giden ortam değeri | Kök `.env`, `VITE_` önekiyle |

Tek sayfanın kullandığı yapı o sayfada kalır. İkinci sayfa ihtiyaç duyunca `ui/` veya `app/shell/` altına iner; kopyalanmaz.

## Yerleşim

Üç strateji vardır; hepsi `Shell` bileşenindedir ve `router.tsx` içinde seçilir:

| `layout` | Görünüm | Ne için |
|---|---|---|
| `tek-sutun` | İnce üst çubuk, dar içerik | İçerik ve bülten siteleri |
| `ust-gezinme` | Üstte menü, geniş içerik | Birkaç bölümlü siteler |
| `yan-menu` | Geniş ekranda solda sabit menü | Yönetim ekranları |

Bir ürün ziyaretçi ve yönetim sayfaları için farklı strateji kullanabilir: `router.tsx` içinde iki ayrı `Shell` rotası açılır.

## Arka uçla konuşma

- `fetch` yalnız `api/client.ts` içindedir. Feature, `api<T>(yol, {method, body})` çağırır.
- İstek ve cevap tipleri `api/schema.d.ts`'ten gelir: `Schemas["IssueOut"]`. Elle tip yazılmaz.
- `schema.d.ts` arka ucun OpenAPI çıktısından üretilir (`npm run gen:api`). Sunucu ve veritabanı gerekmez. Arka uçta bir Out alanı değişince dosya yenilenir ve o alanı kullanan her ön yüz dosyası tip denetiminde kırmızı verir.
- Hata tek biçimdedir: `ApiError(status, code, message, fields)`. Sayfa `code` veya `status` ile dallanır; `message` insana gösterilebilir.
- Yerelde `/api` yolu Vite tarafından, canlıda `nginx` tarafından arka uca iletilir. Ön yüz arka ucun adresini bilmez.

## Görünüm değerleri

- Tek kaynak `.nightshift/design/tokens.json` dosyasıdır. `tokens.css` ondan üretilir (`npm run gen:tokens`) ve elle değiştirilmez.
- Bileşen ve sayfa stilleri yalnız `var(--...)` kullanır. Ham renk (`#abc`, `rgb()`) yazılmaz.
- Ana rengi değiştirmek tek satırdır: `tokens.json` içinde `color.primary`.

## Sayfanın dört durumu

Veri gösteren her sayfa dört durumu gösterir: yükleniyor, boş, hata, dolu. İlk üçü `ui/` içindeki `LoadingState`, `EmptyState` ve `ErrorState` bileşenleridir. `useData` bir okumayı `loading`, `error`, `ready` durumlarına çevirir.

Veri değiştiren eylem sayfa açılınca değil, kişi düğmeye basınca yapılır (örnek: abonelikten çıkış).

## Erişilebilirlik tabanı

- Her girdinin etiketi vardır (`Field`); hata metni girdiye bağlanır.
- Her eylem `button` veya `a` öğesidir ve klavyeyle kullanılır; odak görünür.
- Yükleniyor durumu `role="status"`, hata durumu `role="alert"` taşır.
- Sayfanın tek bir `h1` başlığı vardır.

## Senaryolar: hangi iş hangi dosyalara dokunur

| Senaryo | Dokunulan yerler, sırayla |
|---|---|
| **Yeni sayfa** | `features/<ad>/api.ts` (gerekiyorsa) → `pages/<ad>.tsx` → `app/router.tsx` → `tests/pages/<ad>.test.tsx` |
| **Var olan sayfaya bölüm** | `features/<ad>/` → sayfa → test |
| **Yeni ortak bileşen** | `ui/<Ad>.tsx` → `ui/ui.css` → `ui/index.ts` |
| **Arka uçta alan değişti** | `npm run gen:api` → tip denetiminin gösterdiği dosyalar |
| **Renk veya boşluk değişti** | `tokens.json` → `npm run gen:tokens` |
| **Yeni ortam değeri** | Kök `.env.example` (`VITE_` önekiyle) → `vite-env.d.ts` → kullanan dosya |

## Ne zaman ne eklenir

| Parça | Tetikleyici |
|---|---|
| Durum kütüphanesi | Aynı sunucu verisi üç veya daha fazla sayfada elle eşitleniyorsa |
| Form kütüphanesi | Beş alandan büyük, alanlar arası kurallı ikinci form gelince |
| Bileşen kütüphanesi | `ui/` içinde erişilebilirliği zor bir bileşen (açılır liste, tarih seçici) gerekince; yalnız o bileşen için |
| Uçtan uca tarayıcı testi | Sayfalar arası bir akış birim testle doğrulanamıyorsa |

## Test

- `tests/pages/<ad>.test.tsx`: sayfanın dört durumu; sahte arka uç `tests/helpers.tsx` içindeki `mockApi` ile kurulur.
- `tests/features/<ad>/`: form ve feature bileşenleri.
- Test, kişinin gördüğüne bakar: rol, etiket ve metin. Bileşenin iç durumuna bakmaz.

## Denetim

Bütün denetimler tek dosyadadır: `frontend/scripts/check.sh`.

| Komut | Ne yapar |
|---|---|
| `scripts/check.sh` | Tam denetim: yapı, üretilen dosyalar, tip denetimi, bütün testler, derleme |
| `scripts/check.sh --static` | Yalnız yapı denetimi; bir saniyenin altında |
| `scripts/check.sh <test...>` | Yapı denetimi ve yalnız verilen testler |

| Kural | Nasıl denetlenir |
|---|---|
| Import yönü, feature izolasyonu, `ui/index` kapısı | `scripts/boundaries.mjs` |
| `tokens.css`, `tokens.json` ile aynı | `gen-tokens.mjs --check` |
| `schema.d.ts`, arka uçla aynı | `gen-api.sh --check` |
| Ham renk yok | Metin araması |
| `fetch` yalnız `api/client.ts` içinde | Metin araması |
| Ortam değeri yalnız `VITE_` önekiyle okunur | Metin araması |
| `frontend/` altında `.env` yok | Dosya araması |
| Tipler tutarlı | `tsc --noEmit` |
| Derlenmiş pakette `APP_` veya `DEPLOY_` anahtarı yok | Derleme çıktısında arama |

Makineyle denetlenemeyenler incelemede bakılır:

- Sayfa dört durumu gerçekten gösteriyor mu?
- Aynı bileşen iki yerde kopyalanmış mı?
- Görünüm güzel mi, örnek ekrana uyuyor mu? Bunu makine söyleyemez; kişi görür.
