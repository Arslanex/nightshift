# Frontend standardı

Bu belge nightshift'in frontend standardının (React, TypeScript, Vite) insan için özetidir: sayfa, widget ve şablon nasıl ayrılır, ne nereden gelir, hangi denetimler çalışır ve yeni bir widget'ı nasıl açarsın. Arayüz yazacak ya da arayüzü nightshift ile geliştirecek herkes için. Tam başvuru: [`standards/frontend/README.md`](../../standards/frontend/README.md).

## Temel fikir

Sayfa **veridir**, widget **tembel yüklenen parçadır**, şablon **slotlu iskelettir**. Yeni sayfa için yönlendirme ya da kayıt kodu yazılmaz: sayfa tek bir veri dosyasıdır.

## Katmanlar

| Katman | Yer | Kural |
|---|---|---|
| `app` | kabuk: kayıt defteri (klasörden doğar), PageRenderer, rotalar | |
| `shared` | api istemcisi, ui kiti, lib, hooks, page sözleşmesi | iş bilgisi yok |
| `widgets/<ad>/` | `meta.ts`, `View.tsx`, `api.ts`, `schema.ts` | yalnız `shared`'ı import eder |
| `templates/<ad>/` | `meta.ts`, `Template.tsx` | yalnız `shared`'ı import eder |
| `pages/<ad>/` | `page.ts` | yalnız veri: şablon ve slotlara widget kimlikleri |

Widget widget'ı, sayfa widget'ı import etmez. Birleştirmeyi sayfa verisi yapar:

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

Widget'ı başka sayfaya taşımak bir satırı başka slota yazmaktır; şablonu değiştirmek `template` alanını değiştirmektir.

## Performans (kod yazmadan gelen)

- Yalnız `meta.ts` ve `page.ts` hemen yüklenir; `View.tsx` ve `Template.tsx` tembel yüklenir.
- Ekran dışındaki widget yüklenmez: `defer: 'visible'` (varsayılan), `'idle'`, `'eager'`.
- `lodash` ve `moment` yasaktır; `axios` yalnız `shared/api`'de.
- Widget'ta `fetch` yasaktır; bütün ağ çağrıları `api.ts` üzerinden ortak istemciyle yapılır.

## Widget sözleşmesi

Veri kullanan her widget'ın bir `states.yaml` dosyası vardır. Sözleşme widget'ın hangi backend ucunu çağırdığını, o uç hangi hata kodlarını döndürebildiğini ve ekranın hangi hâlleri gösterdiğini söyler; her satır bir testle bağlıdır:

```yaml
calls:
  link:
    endpoint: GET /v1/library/{media_id}/link
    errors:
      media_not_found: {label: notFound, test: "video yoksa bulunamadı der"}
states:
  loading: {test: "bağlantı gelene kadar bekler"}
  ok:      {test: "videoyu bağlantıyla oynatır"}
  error:   {test: "ağ hatasında tekrar dener"}
```

Uçlar ve hata kodları backend'in akış dosyalarından (`arch/flows/`) gelir; kullanıcıya görünen metin `labels.ts` içinde, anahtarı hata kodudur. Widget'lar birbirini import etmez; haberleşmeleri gerekiyorsa olayla konuşurlar (`emits`/`listens`, kodda `emit` ve `useEvent`). Backend değişince frontend `check` yeni hata kodunu ya da kaldırılan ucu hemen gösterir; backend işi frontend'i sessizce bozamaz.

## Denetim kodları

`nightshift layout check` U kodlarıyla sözleşmeyi, B ve A kodlarıyla yerleşimi denetler.

| Kod | Yakalar |
|---|---|
| U0 | `states.yaml` bozuk, test eksik, `TODO` kalmış |
| U1 | çağrılan uç backend'de yok |
| U2 | backend bir hata kodu bildiriyor, widget karşılamıyor (ya da tersi) |
| U3 | karşılanan kodun `labels.ts`'te metni yok |
| U4 | `api.ts`'te sözleşmede olmayan çağrı ya da sözleşmedeki çağrı kodda yok |
| U5 | bağlanan test widget klasöründe yok; `--run` ile kalan test |
| U6 | sayfa verisinde olmayan şablon, slot ya da widget |
| U7 | `api.ts` uç çağırıyor ama `states.yaml` yok |
| U8 | hata kodunun testi o kodu üretmiyor ya da metni denetlemiyor (sezgisel) |
| U9, U10 | `emit`/`useEvent` ile `emits`/`listens` uyuşmuyor; hiçbir widget'ın yayınlamadığı olay dinleniyor |
| U12 | `shared/api` yanıtı `as T` ile şemasız kabul ediliyor; `zod`/`valibot` parse veya `schema.parse` gerekir |
| D3 | satır başı `/** */` biçimi (tek satır, çok satır, modül açıklamasından sonra boş satır). `//` yorumu denetlenmez |

## Yeni widget açmak

1. Kurulum (bir kez): `nightshift layout init frontend`; `arch/architecture.yaml` içindeki `api.backend` backend projesini gösterir.
2. `nightshift layout scaffold widgets <ad> --kind data` sözleşme, api, labels ve View iskeletini açar; `TODO`'lar dolana kadar `check` kırmızıdır. Yeni parçayı elle açma; `templates <ad>` ve `pages <ad>` de aynı yolla açılır.
3. Önce niyet: `states.yaml` yazılır (`nightshift layout anchor` backend uçlarını ve kodlarını gösterir), sonra `api.ts`, `labels.ts`, `View.tsx`, testler.
4. Teslimden önce `nightshift layout check` ve `nightshift layout verify widgets.<ad> --run` (her hâl ve kod için ✓ ya da ✗).
5. İş kapısı: `nightshift open --flow widgets.<ad>`; kapanışta sözleşme tam olmalıdır. `states.yaml` değişirse ya da test silinirse insan onayı gerekir.

Frontend görevi plana `--touch side/frontend` ile eklenir; sırası `--after` ile verilir (ekran görevi API görevinden sonra). Örnek proje: [`examples/projects/player`](../../examples/projects/player).

## İlgili

[../deploy/overview.md](../deploy/overview.md), [concepts.md](../concepts.md), [agents.md](../architecture/agents.md).
