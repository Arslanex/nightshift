# Frontend standardı (React + TypeScript + Vite)

Sayfa **veridir**, widget **tembel yüklenen parçadır**, şablon **slotlu iskelettir**. Yeni sayfa için yönlendirme ya da kayıt kodu yazılmaz.

## Katmanlar

```
app        kabuk: kayıt defteri (klasörden doğar), PageRenderer, rotalar
shared     api istemcisi, ui kiti, lib, hooks, page sözleşmesi (iş bilgisi yok)
widgets/   <ad>/meta.ts  View.tsx  api.ts  schema.ts  [parts/]     yalnız shared'ı import eder
templates/ <ad>/meta.ts  Template.tsx                              yalnız shared'ı import eder
pages/     <ad>/page.ts                                            yalnız veri: şablon + slotlara widget kimlikleri
```

Widget widget'ı, sayfa widget'ı import etmez. Birleştirmeyi sayfa verisi yapar: `slots: { main: [{ widget: 'chat-list' }] }`.

## Sayfa nasıl yönetilir

```ts
export default definePage({
  route: '/inbox',
  template: 'two-column',
  slots: {
    main: [{ widget: 'chat-list', props: { limit: 50 } }],
    side: [{ widget: 'stats', defer: 'idle' }],
  },
})
```

Widget'ı başka sayfaya taşımak: bir satırı başka slota yazmak. Şablonu değiştirmek: `template` alanı.

## Performans (kod yazmadan gelen)

| Önlem | Nasıl |
|---|---|
| Küçük ilk paket | Yalnız `meta.ts` ve `page.ts` (küçük veri) hemen yüklenir |
| Widget başına bölme | `View.tsx` ve `Template.tsx` `import.meta.glob` ile tembel; `React.lazy` önbellekli |
| Ekran dışı yüklenmez | `defer: 'visible'` (varsayılan, ekrana 200px kala), `'idle'`, `'eager'` |
| Ağır paket yasağı | `lodash`, `moment` yasak; `axios` yalnız `shared/api` |
| Ağ tek kapıdan | Widget'ta `fetch` yasak; `api.ts` ortak istemciyi kullanır |

## Ne nereden gelir (sözleşmeler)

```
backend arch/flows ──(entry: METHOD /yol, outcomes.*.error)──┐
                                                             ▼
pages/<ad>/page.ts ─► templates/<ad> ─► widgets/<ad>/states.yaml ◄─► api.ts ─► shared/api (tek ağ kapısı)
   (rota + slot verisi)   (slot iskeleti)     │  niyet                 kod
                                              ├─► labels.ts  (her hata kodunun metni)
                                              └─► *.test.tsx (her hâlin ve kodun kanıtı)
```

| Ne | Nerede | Kaynağı |
|---|---|---|
| Rota, hangi widget hangi slotta | `pages/<ad>/page.ts` | yalnız veri (`definePage`) |
| Sayfa iskeleti, slot adları | `templates/<ad>/meta.ts` + `Template.tsx` | |
| Backend çağrıları | `widgets/<ad>/api.ts` | yalnız `shared/api` yardımcıları (`get/post/put/patch/del`) |
| Uçlar ve hata kodları | backend `arch/flows/<feature>/*.yaml` | `arch/architecture.yaml → api.backend` |
| Widget sözleşmesi | `widgets/<ad>/states.yaml` | insan/ajan niyeti; değişmesi onay ister |
| Kullanıcıya görünen metin | `widgets/<ad>/labels.ts` | hata kodu = anahtar (ya da `label`) |
| Veri yükleme hâlleri | `shared/hooks/useLoad.ts` | loading → ok \| error |
| Widget'lar arası haber | `shared/events` (`emit`, `useEvent`) | sözleşmede `emits` / `listens` |
| Testler | `widgets/<ad>/*.test.tsx` | vitest + Testing Library; ağ `fetch` taklidiyle |

### Widget sözleşmesi (`states.yaml`)

```yaml
calls:
  link:
    endpoint: GET /v1/library/{media_id}/link     # backend akışının entry'si
    errors:                                       # backend'in bu uç için bildirdiği HER kod (tel değeri)
      media_not_found: {label: notFound, test: "video yoksa bulunamadı der"}
states:                                           # ekranın gösterdiği hâller; her biri bir test
  loading: {test: "bağlantı gelene kadar bekler"}
  ok:      {test: "videoyu bağlantıyla oynatır"}
  error:   {test: "ağ hatasında tekrar dener"}
```

### Widget'lar arası haber (olaylar)

Widget'lar birbirini import etmez; birinin işi bittiğinde diğerinin bilmesi gerekiyorsa olayla konuşur:

```yaml
# widgets/add-download/states.yaml
emits:
  library.changed: {test: "indirme bitince kitaplığa haber verir"}
# widgets/library-grid/states.yaml
listens:
  library.changed: {test: "kitaplık değişince listeyi yeniler"}
```

Kodda `emit('library.changed', {mediaId})` ve `useEvent('library.changed', res.reload)`. Olay adı `<alan>.<olay>` ve sabit dizedir; yük düz veridir. Dinleyenin testi olayı yayınlar (`emit`), yayınlayanın testi olayı bekler (`listen`).

Kurallar: `states.ok` her zaman; GET çağıran widget `loading`, `ok`, `error` hâllerini gösterir. Veri kullanmayan widget sözleşme taşımaz.

## Denetim kodları (sözleşme)

| Kod | Yakalar |
|---|---|
| U0 | `states.yaml` şeması bozuk, test eksik, `TODO` kalmış |
| U1 | çağrılan uç backend'de yok (yanlış yol/metot ya da backend akışı silinmiş) |
| U2 | backend bir hata kodu bildiriyor, widget karşılamıyor; ya da widget backend'in bilmediği kodu bekliyor |
| U3 | karşılanan kodun `labels.ts`'te metni yok |
| U4 | `api.ts`'te sözleşmede olmayan çağrı (gizli bağımlılık) ya da sözleşmedeki çağrı kodda yok |
| U5 | bağlanan test widget klasöründe yok; `--run` ile kalan test |
| U6 | sayfa verisi: olmayan şablon, slot ya da widget |
| U7 | `api.ts` uç çağırıyor ama `states.yaml` yok |
| U9 | `emit`/`useEvent` çağrıları ile `emits`/`listens` uyuşmuyor ya da olay adı sabit değil |
| U10 | hiçbir widget'ın yayınlamadığı olay dinleniyor (ölü dinleme, hata); dinleyeni olmayan yayın uyarıdır |
| U8 | hata kodunun testi o kodu üretmiyor ya da metni denetlemiyor; olay testi olayın adını kullanmıyor (sezgisel) |

## Test ve takip planı

1. **Kurulum:** `nightshift layout init frontend`; `arch/architecture.yaml → api.backend` backend projesini gösterir.
2. **Yeni widget:** `nightshift layout scaffold widgets <ad> --kind data` sözleşme, api, labels ve View iskeletini açar; `TODO`'lar dolana kadar `check` kırmızıdır.
3. **Önce niyet:** `states.yaml` yazılır (`nightshift layout anchor` backend uçlarını ve kodlarını gösterir), sonra `api.ts`, `labels.ts`, `View.tsx`, testler.
4. **Teslimden önce:** `nightshift layout check` (statik: U0–U7) ve `nightshift layout verify widgets.<ad> --run` (testleri koşar, her hâl ve kod için ✓/✗).
5. **İş kapısı:** `nightshift open --flow widgets.<ad>`; kapanışta sözleşme tam olmalı. `states.yaml` değiştiyse ya da test silindiyse insan onayı gerekir.
6. **Backend değişince:** frontend `check` yeni hata kodunu (U2) ya da kaldırılan ucu (U1) hemen gösterir; backend işi frontend'i sessizce bozamaz.

## Denetim

`nightshift layout check`: B1 katman matrisi, B2 widget/şablon/sayfa yalıtımı, B4 paket hapsi, A1–A3 kapalı yerleşim, C1 içerik kuralları (default export, `meta.ts` View'u import etmez, sayfa `definePage` kullanır).

Yeni parça elle açılmaz: `nightshift layout scaffold widgets <ad>`, `templates <ad>`, `pages <ad>`.
Kurulum: `nightshift layout init frontend` (çalışma zamanı dosyalarını `src/` altına koyar).

Not: çalışma zamanı dosyaları (`template/src/`) Vite + React + react-router-dom varsayar. `examples/projects/player` ile React 19, react-router 7, vitest 5 üzerinde derlendi, test edildi ve tarayıcıda denendi (sahte backend: `dev/fake-backend.ts`).
