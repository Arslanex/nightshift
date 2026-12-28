# Kayıt biçimleri

Her kaydın üstünde düz `anahtar: değer` satırları, ilk boş satırdan sonra Markdown gövde vardır. Üst kısmı `ns` okur, gövdeyi yazar ajan.

## Sayfa kaydı — `.nightshift/design/pages/<ad>.md`

```
route: /issues/:id
audience: ziyaretçi
layout: tek-sutun
feature: issues
data: GET /issues/{issue_id} → IssueOut
shared: PageHeader, ErrorState, LoadingState
ref: yok
from: /

## Amaç
Yayınlanmış bir bülteni okutmak.

## Bölümler
1. Başlık ve yayın tarihi
2. Gövde
3. Listeye dönüş bağlantısı

## Durumlar
- Yükleniyor: "Yükleniyor…"
- Bulunamadı: "Bu bülten yok." ve listeye dönüş bağlantısı
- Hata: "Bülten yüklenemedi. Sayfayı yenileyin."

## Metinler
Düğme ve başlık metinleri, birebir.
```

- `layout`: `tek-sutun`, `ust-gezinme` veya `yan-menu`.
- `data`: virgülle ayrılmış uçlar, arka uçtaki yol biçimiyle (`{issue_id}`). Her uç ya iskelette vardır ya da bir arka uç işinin gövdesinde aynı yazımla geçer. Veri yoksa `yok`.
- `shared`: `design.md` içindeki Ortak bileşenler listesinden adlar.
- `ref`: `refs/<dosya>.png` veya `yok`.
- `from`: sayfanın nereden açıldığı, virgülle: başka sayfaların rotası, `menü` veya `dış` (e-postadaki bağlantı, elle yazılan yönetim girişi). `ns` kaynak sayfayı yazan ajana bu bağlantıyı koymasını söyler.

## İş kaydı — `.nightshift/jobs/NN-<kisa-ad>.md`

```
id: 03
area: frontend
phase: tags
depends: 02
scenario: yeni sayfa
risk: normal
reads: design/pages/tag-detail.md, design/design.md
touches: frontend/src/pages/tag-detail.tsx, frontend/src/features/tags/
tests: bulunamayan etiket "yok" durumunu gösterir; etiketin bültenleri listelenir

## Amaç
Bir etikete ait yayınlanmış bültenleri listeleyen sayfa.

## Kabul
- `/tags/:slug` rotası sayfayı açar
- Dört durum gösterilir
- Liste `IssueSummary` bileşenini kullanır
```

| Alan | Anlamı |
|---|---|
| `id` | İki haneli sıra. Dosya adının başıyla aynı. |
| `area` | `arch.json` içindeki alanlardan biri; Mode 1'de `backend`, `frontend` veya `deploy`. Tek alan; iki alana dokunan iş ikiye bölünür. |
| `phase` | Fazın adı. Feature fazı feature'ın adını taşır. |
| `depends` | Bu işten önce bitmesi gereken işler. Yoksa alanı yazma. |
| `scenario` | Aşağıdaki tablodan biri. Bağlantı dosyalarına yazma iznini bu belirler. |
| `risk` | `normal` veya `yüksek`. |
| `reads` | Yazarın açacağı dosyalar: `.nightshift/` altına göre veya proje köküne göre yol. |
| `touches` | Yazarın yazacağı dosya ve dizinler, proje köküne göre. Dizin `/` ile biter. |
| `tests` | Yazılacak testler, noktalı virgülle. Dağıtım işinde `yok`. |
| `waits` | Değeri kök `.env` içinde olmadan başlamayacak anahtarlar. |

Senaryolar ve kendiliğinden izinli bağlantı dosyaları (Mode 1; projenin geçerli listesi `.nightshift/arch/arch.json` içindeki `scenarios`):

| `scenario` | Ne zaman | İzinli bağlantı dosyaları |
|---|---|---|
| `yeni feature` | Arka uçta yeni kayıt ve yeni feature | `main.py`, `infra/database/uow.py`, yeni migration |
| `yeni iş` | Var olan feature'a yeni use case veya uç | `main.py`, `domain/`, `interface/http/api/` |
| `yeni ayar` | Yeni ortam anahtarı veya dış servis | kök `.env.example`, `config/settings.py`, `main.py`, `ports.py` |
| `yeni sayfa` | Yeni rota | `frontend/src/app/router.tsx` |
| `yeni ortak bileşen` | `ui/` altına yeni bileşen | `frontend/src/ui/index.ts`, `frontend/src/ui/ui.css` |
| `yeni komut` | Yalnız Mode 2: komut satırı işi | `interface/cli/` |
| `yeni arka plan işi` | Yalnız Mode 2: istek dışında yapılacak veya zamanlanmış iş | `domain/job.py`, `domain/access.py`, `workers/handlers.py`, `uow.py`, yeni migration |
| `yetki değişikliği` | Yalnız Mode 2: rol veya yetki kuralı | `domain/access.py`, `domain/user.py`, `features/auth/`, yeni migration |
| `diğer` | Hiçbiri uymuyorsa | Yok; her dosya `touches` içinde yazılır |

Her iş ayrıca kendi alanının `tests/` dizinine yazabilir.

Arka uçta `yeni feature` işinin `touches` alanı tipik olarak şudur:
`backend/src/app/domain/<kayıt>.py, backend/src/app/features/<ad>/, backend/src/app/interface/http/api/<ad>.py`

Kayda alan ekleyen `yeni iş` işinin `touches` alanına `backend/src/app/domain/<kayıt>.py` ve `backend/migrations/versions/` yazılır. Kayıt tek sınıftır; ayrı tablo modeli ve arayüz dosyası yoktur.

Kaydın depo sınıfı aynı `domain/<kayıt>.py` dosyasındadır. Hiçbir iş `infra/database/base.py` dosyasına dokunamaz; ortak taban korunur. Bir iş bunlara ihtiyaç duyuyorsa plan aşamasında kişiyle birlikte değiştirilir.

## Ortam anahtarı — `.nightshift/env.md`

```
| Anahtar | Sahibi | Secret | Değer | Açıklama |
|---|---|---|---|---|
| `APP_STORAGE_KEY` | backend | evet | yok | Kapak görseli saklama servisi |
```

Aynı anahtar kök `.env.example` içine açıklamasıyla eklenir. Değeri `yok` olan anahtara ihtiyaç duyan iş `waits: APP_STORAGE_KEY` taşır; kişi değeri `.env` içine yazana kadar o iş "kişiyi bekliyor" kalır.

## Örnek ekran — `.nightshift/design/refs/refs.md`

```
## bulten-liste.png
Sayfa: issue-list
Tarif: tek sütun, üstte ince çubuk, başlıklar büyük ve aralıklı, tarih başlığın altında soluk.
Alınacak: sütun genişliği, başlık ile tarih arasındaki hiyerarşi, geniş satır aralığı
Alınmayacak: logo, renkler, kenar çubuğundaki reklam alanı
```
