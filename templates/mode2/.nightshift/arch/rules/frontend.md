# Ön yüz kartı (Mode 2)

**Parça nereye gider** (ilk uyan satır):
- Rota → `app/router.tsx`; yerleşimi sayfa değil router seçer (`Shell layout=...`)
- Rota başına bir sayfa → `pages/<ad>.tsx`; feature'ları birleştirir
- Oturum → `useSession()` (`features/auth/session`), yalnız sayfada; feature'a prop geçer
- Bir feature'ın veri çağrıları ve bileşenleri → `features/<ad>/` (arka uçtaki adla aynı)
- İki veya daha fazla sayfanın kullandığı kavramsız bileşen → `ui/` ve `ui/index.ts`
- Arka uç çağrısı → `features/<ad>/api.ts`, yalnız `api/client.ts`

**Import yönü:** `pages → features, ui, api` · `features → ui, api` (yalnız kendi feature'ı) · `ui → styles` · `api → hiçbiri`. `ui` yalnız `ui/index` üzerinden import edilir.

**Önce sor:** Gerekli mi? `ui/` içinde var mı? HTML öğesi yapıyor mu? Var olan dosyaya sığar mı? Sayfa kaydındaki `shared` bileşenleri kullan; aynı işi yapan yenisini yazma.

**Asla kesilmez:**
- Veri gösteren her sayfa dört durumu gösterir: yükleniyor, boş, hata, dolu (`LoadingState`, `EmptyState`, `ErrorState`).
- Tipler `api/schema.d.ts`'ten gelir (`Schemas["ContactOut"]`); elle tip yazma.
- Renk, boşluk, yazı boyutu yalnız `var(--...)` ile. Değer yoksa uydurma; raporla.
- Rolü yorumlama; yetkiyi oturumdaki `can_...` alanından oku. Değişiklik `version` gönderir; `stale_record` kullanıcıya söylenir.
- Her girdinin etiketi vardır; her eylem `button` veya `a`'dır; klavyeyle kullanılır; hata `role="alert"` ile duyurulur.
- Her sayfanın testi vardır: `tests/pages/<ad>.test.tsx`, `openApp(yol, rol, cevaplar)` ile.

**Yapma:**
- `fetch` çağırma; ham renk (`#abc`, `rgb()`) yazma; `import.meta.env` içinde `VITE_` öneksiz anahtar okuma.
- `schema.d.ts` ve `tokens.css` dosyalarını elle değiştirme; `ns done` yeniler.
- Örnek ekrandan marka, metin kopyalama.
- Kısayol: `// shortcut: neden`.

**Bitiş:** yalnız kendi testlerini koş (`cd frontend && npx vitest run tests/...`), sonra `ns done <id>`.
