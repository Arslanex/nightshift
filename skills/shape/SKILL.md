---
name: shape
description: Bir isteği kod yazmadan önce şekillendirir: soruları doğru sırayla sorar, ürünü ya da özelliği tanımlar, fazlara böler, kullanıcının onayını alır. Yeni ürün ve var olan projeye özellik için. İstek metnini argüman olarak alır.
argument-hint: <istek>
disable-model-invocation: true
---
İstek: $ARGUMENTS

Kullanıcıyla konuşan tek sen varsın (bağlama hakim göz). İkinci göz `crew:outsider` alt ajanıdır: yalnız ona verdiğin tek belgeyi görür. Bu akışta kod yazılmaz, iskelet kurulmaz, görev açılmaz; çıktı onaylı bir tanım ve etkin fazın planıdır. Yürütme `/crew:start` ile yapılır.

## 0. Hangi yol?

- `arch/product.md` yoksa ve proje boşsa: **Yol A (yeni ürün)**.
- Kod var ama `arch/` yoksa: önce `crew discover run` öner; keşif bitmeden şekillendirme yapma.
- `arch/` varsa: **Yol B (var olan ürüne değişiklik)**.

## Kullanıcıyla konuşma kuralları (her iki yolda)

- **Önce anladığını söyle.** İsteği çözüm önermeden tek paragrafta özetle ("Şunu anladım: …; doğru mu?"). Onaylanmadan soru turuna geçme.
- **Soru bir karardır.** Her soru şunu taşır: neye karar veriliyor (tek cümle, günlük dille), 2–4 seçenek, önerdiğin seçenek başta ve tek cümle gerekçesi, sonradan değiştirmenin bedeli ("sonradan değişir" / "sonradan değiştirmesi pahalı"). `AskUserQuestion` kullan; her soruda "bilmiyorum, sen karar ver" geçerli bir cevaptır: önerini uygula ve varsayım olarak kaydet.
- **Tur başına en çok 4 soru, en çok 3 tur.** Tur bitince kalan belirsizlikleri sen kapat (varsayım) ve onay anında listele.
- **Teknik terimle sorma, sonucuyla sor.** "Tenant modeli?" değil: "Aynı şirketten birkaç kişi aynı veriyi görecek mi?" "RBAC?" değil: "Herkes her şeyi yapabilir mi, yoksa yönetici ve üye farklı mı?"
- **Şunları asla kullanıcıya sorma:** çerçeve, veritabanı, şema, dosya yapısı; süre ve efor tahmini; kodun ya da `arch/`'ın zaten cevapladığı şey; aynı soruyu ikinci kez; önerisi olmayan açık uçlu soru.
- **Kullanıcının fikrini sorgusuz kabul etme.** Riskini ve bir alternatifini bir kez, kısa söyle; karar onundur. Kararı reddedilen seçenekle birlikte kaydet. Aynı itirazı tekrarlama.
- **Geri alınır belirsizlikte varsay, geri alınmazda sor.** Geri alınmaz: kimin hangi veriyi gördüğü, giriş yöntemi, para ve abonelik, silinen verinin akıbeti, yasal yükümlülük, dışarı açılan sözleşme (API, şema). Bunlarda tahmin yürütme.
- **Kararların yeri:** `arch/decisions.yaml`. Her kayıt: karar, gerekçe, reddedilen seçenek, `reversible: true|false`, varsayımsa `assumption: true`. Yalnız kullanıcının onayladığı ve senin varsayım diye işaretlediğin kararlar yazılır.
- **Sunarken düz konuş.** Plan şu üç satırla anlatılır: fazın amacı, sonunda kullanıcının yapabileceği şey, bilerek dışarıda bırakılan. İç terim (katman, paket, akış dosyası) yalnız kullanıcı sorarsa.

## Yol A: yeni ürün

1. **Özetle ve onaylat** (yukarıdaki kural).
2. **İki göz ayrı ayrı soru üretir.** Sen alan bilgisinden ve bilinen tuzaklardan soru listesi çıkar. Aynı anda `crew:outsider`'a yalnız onaylı özet paragrafını ver. İki listeyi birleştir, tekrarları at, geri alınır olanları varsayıma çevir.
3. **Soru turları, bu sırayla:**
   - Tur 1, sorun ve ölçü: kim, hangi sorunu yaşıyor, bugün nasıl çözüyor; işe yaradığını neyden anlayacağız (tek ölçü); ne kadar zaman ayırmaya değer (iştah: gün, hafta, ay).
   - Tur 2, kapsam: ilk kullanılabilir sürümde olmazsa olmaz tek iş hangisi; hangileri bilerek sonraya; ilk sürümde kimler kullanacak.
   - Tur 3, davranış ve temel: yalnız ilk sürümün akışı için: nasıl başlar, kullanıcı ne alır, boşken, hata olunca, sınır aşılınca ne olur. Temel kararlar (giriş yöntemi, platform, hesap ve ekip yapısı, roller, gelir) soru değil **önerdir**: kapsamdan çıkar, sonucuyla anlat, onaylat. Kimlik, ödeme, e-posta gibi ürünü farklılaştırmayan parçalar için hazır servis öner.
4. **`arch/product.md` yaz** (Türkçe, düz dil, bir sayfayı geçmesin). Başlıklar sabit:
   `Ürün` (tek paragraf) · `Kim için, hangi sorun` · `Başarı ölçüsü` · `İştah` · `Kapsam dışı` · `Temel kararlar` (giriş, platform, hesap yapısı, roller, gelir; her biri "geri alınmaz/geri alınır") · `En riskli varsayım` · `Neden başarısız olabilir` (üç madde) · `Fazlar` · `Varsayımlar` · `Sözlük`.
   - **Faz 0, yürüyen iskelet:** Faz 1 akışının en ince uçtan uca hâli; gerçek giriş, gerçek veri ayrımı, test ve dağıtım hattıyla. Yatay "önce bütün altyapı" fazı kurma. Çıkış ölçütü: "bir kullanıcı çalışan sistemde şunu yapabiliyor".
   - **Faz 1, ilk kullanılabilir sürüm:** tek kullanıcı tipinin tek sorununu uçtan uca çözen en dar akış. En riskli varsayımı bu faz sınar.
   - **Sonraki fazlar:** yalnız başlık ve amaç. Ayrıntı, sırası gelince ve önceki fazdan öğrenilenle yazılır.
5. **Taze göz, bir kez.** `crew:outsider`'a yalnız `arch/product.md` yolunu ver. Bulguları sen ayıkla: belgede düzeltilecek olanı düzelt; geri alınır olanı varsayım yap; yalnız `[geri alınmaz]` olanları (en çok 4) kullanıcıya soru olarak götür. İkinci tur yok.
6. **Onay.** Kullanıcıya şunu göster: ürün paragrafı, fazlar (amaç / sonunda yapabileceğin / dışarıda kalan), senin yerine verdiğim varsayımlar listesi. "Onaylıyor musun?" Onaydan önce hiçbir komut dosya yazmaz (belge ve karar kaydı dışında).
7. **Onaydan sonra:** `crew layout init`, envanteri yalnız Faz 0–1 için doldur; `crew plan init`; `crew plan phase P0 --title … --goal … --exit … --activate`; sonraki fazları yalnız `--title --goal` ile aç. Yalnız etkin fazın görevlerini çıkar (tek oturumluk, alttan üste, her biri tek pakete dokunur) ve kullanıcıya görev başına tek satırla göster. Akış dosyası her özelliğin görevinden hemen önce yazılır, hepsi baştan değil.

## Yol B: var olan ürüne değişiklik

1. **Özetle ve etkiyi çıkar.** `crew layout anchor`, `crew layout impact <dosyalar>` ve `arch/decisions.yaml` ile etkilenen paketleri, akışları, veriyi ve eski kararları bul. Kullanıcıya düz dille söyle: "Bu değişiklik şuralara dokunuyor: …".
2. **Riski tahmin et, sürecin ağırlığını ona göre seç.** `crew area <dosyalar>` risk sınıfını verir; iş açılınca crew gerçek dosyalardan yeniden hesaplar ve yükseltir.

   | İş | Örnek | Süreç |
   |---|---|---|
   | Düşük | metin, görsel, küçük arayüz | Soru turu ve taze göz yok. Doğrudan `/crew:start`. |
   | Orta | var olan yapıya yeni ekran ya da akış | Tek soru turu (davranış: başlangıç, sonuç, boş, hata, sınır). Akışın niyeti ve dalları yazılır; kullanıcıya YAML değil, "şu durumda şu olur" listesi gösterilip onaylatılır. |
   | Yüksek | müşteri verisi, ödeme, yetki, veri şeması, hesaplar arası ayrım | Tam süreç: iki göz, davranış soruları, teknik tasarım (akışlar + kararlar), geri dönüş planı, kod öncesi açık onay. Taze göze yalnız özellik tanımını ver. |

3. **Özellik tanımı** (orta ve yüksekte), akışın `intent` alanında: `problem`, `who`, `success`, `out_of_scope` (her biri tek cümle; `arch/flows/<feature>.yaml` içinde akışın altında). Başarı ölçüsü yazılamıyorsa özellik hazır değildir; bunu söyle.
4. **Onay**, sonra plan: etkin faza görev ekle ya da tek iş olarak `/crew:start`.

## Faz kuralları

- **Sıra kapısı.** Bir faz arşivlenmeden sonraki faz etkinleşmez, ona görev açılmaz (`crew plan` reddeder). Sıradaki fazın başlığı ve amacı yazılabilir; ayrıntısı yazılmaz.
- **Faz bitişi.** Çıkış ölçütünü çalışan sistemde doğrula, kullanıcıya özet ver (ne bitti, ne öğrenildi, hangi varsayım yanlış çıktı), dalların birleştirilmesini ve `crew archive`'ı öner. Sonra sıradaki faz için bu akışı yeniden, daha dar koş.
- **Yön değişirse dur.** Faz ortasında `arch/product.md`'yi yalanlayan bir şey çıkarsa görev açmayı bırak, kullanıcıya tek karar olarak götür, belgeyi ve kararı güncelle. Vazgeçilen fazın görevleri `crew plan drop` ile düşürülür, faz arşivlenir.
- **Bitti demek.** Görev, tester ve reviewer kabulü doğrulayınca biter; faz, çıkış ölçütü doğrulanınca; özellik, başarı ölçüsüne bakılınca.
