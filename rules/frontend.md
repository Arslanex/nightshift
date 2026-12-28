# Ön yüz kartı (Mode 1)

**Parça nereye gider** (ilk uyan satır):
- Rota → `app/router.tsx`; yerleşimi sayfa değil router seçer (`Shell layout=...`)
- Rota başına bir sayfa → `pages/<ad>.tsx`; feature'ları birleştirir
- Bir feature'ın veri çağrıları ve bileşenleri → `features/<ad>/` (arka uçtaki adla aynı)
- İki veya daha fazla sayfanın kullandığı kavramsız bileşen → `ui/` ve `ui/index.ts`
- Arka uç çağrısı → `features/<ad>/api.ts`, yalnız `api/client.ts`; editör anahtarı `api(yol, {editorKey})`

**Import yönü:** `pages → features, ui, api` · `features → ui, api` (yalnız kendi feature'ı) · `ui → styles` · `api → hiçbiri`. `ui` yalnız `ui/index` üzerinden import edilir.

**Yazmadan önce sor:** Gerekli mi? `ui/` içinde var mı? Tarayıcı veya HTML öğesi zaten yapıyor mu? Var olan dosyaya sığar mı? Sayfa kaydındaki `shared` bileşenleri kullan; aynı işi yapan yenisini yazma. Yeni paket ekleme.

**Asla kesilmez:**
- Veri gösteren her sayfa dört durumu gösterir: yükleniyor, boş, hata, dolu (`LoadingState`, `EmptyState`, `ErrorState`).
- Tipler `api/schema.d.ts`'ten gelir (`Schemas["IssueOut"]`); elle tip yazma, cevabın biçimini tahmin etme.
- Renk, boşluk, yazı boyutu yalnız `var(--...)` ile. İhtiyacın olan değer yoksa uydurma; raporuna "eksik değer" yaz.
- Her girdinin etiketi vardır; her eylem `button` veya `a`'dır; klavyeyle kullanılır; hata `role="alert"` ile duyurulur.
- Her sayfanın ve her formun testi vardır: `tests/pages/<ad>.test.tsx`, `tests/features/<ad>/`.

**Yapma:**
- `fetch` çağırma; ham renk (`#abc`, `rgb()`) yazma; `import.meta.env` içinde `VITE_` öneksiz anahtar okuma.
- `schema.d.ts` ve `tokens.css` dosyalarını elle değiştirme; `ns done` yeniler.
- Örnek ekrandan marka, görsel, metin kopyalama.
- Kısayol aldıysan satıra `// shortcut: neden` yaz.

**Bitiş:** yalnız kendi testlerini koş (`cd frontend && npx vitest run tests/...`), sonra `ns done <id>`. Kırmızıda yalnız onu düzelt.
