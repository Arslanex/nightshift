---
name: plan
description: nightshift akşam planı. Kişiyle ürünü, sayfaları, görünümü ve dağıtımı konuşur, formu doldurur, iş listesini çıkarır ve onay alır. Kullanıcı "/nightshift:plan" dediğinde veya nightshift ile yeni bir ürün planlamak istediğinde kullanılır.
---

# Akşam planı

Amaç: gece kimseye soru sorulamayacak. Gece gereken her bilgi şimdi alınır ve `.nightshift/` altına yazılır. Plan `ns plan-check` yeşil olunca ve kişi onaylayınca biter.

Biçimler ve örnekler: bu dizindeki [formats.md](formats.md). Kayıt yazmadan önce oku.

## 0. Zemin

- Dizinde `.nightshift/` yoksa: `ns init .` çalıştır. İskeleti kopyalar, bağımlılıkları kurar, veritabanını açar.
- Varsa: `.nightshift/project.md` dosyasını oku ve kaldığın yerden devam et.

## 1. Serbest anlatım

Kişiden ürünü kendi cümleleriyle anlatmasını iste: ne yapar, kim kullanır, hangi sayfalar var. Varsa beğendiği ekranların görüntülerini istediğini söyle. Araya girme.

## 2. Mod kontrolü

Şunlardan biri varsa ürün Mode 1'e sığmaz: giriş yapan kullanıcılar, roller, birden fazla kurum veya çalışma alanı, ödeme. Açıkça söyle: "Bu ürün Mode 1'e sığmıyor; şu an yalnız Mode 1 destekleniyor." Sonra seçenek sun: kapsamı daralt (tek editör belirteci, herkese açık sayfalar) veya dur. Kişinin yerine karar verme.

## 3. Formu doldur, yalnız eksikleri sor

Anlatımdan çıkarabildiğin her şeyi yaz, sonra yalnız boş veya belirsiz kalanları sor. Soruları seçenekli sor; önerin ilk sırada olsun. En çok on soru.

| Dosya | İçerik | Zorunlu |
|---|---|---|
| `project.md` | Ürün, Mod, Dil ve ton, Kararlar, Bekleyenler | Evet |
| `data.md` | Kayıtlar: alanlar, durumlar, kurallar | Evet |
| `design/design.md` | Yerleşim, İlkeler, Ortak bileşenler | Evet |
| `design/tokens.json` | Renk, yazı, boşluk | Varsayılan var |
| `design/pages/<ad>.md` | Sayfa başına bir kayıt | Evet |
| `design/refs/` | Ekran görüntüleri ve `refs.md` | Hayır |
| `env.md` ve kök `.env.example` | Dış servis anahtarları | Varsa |
| `deploy.md` | Hedef, alan adı | Varsayılan var |

Ürünün görünen adını kök `.env.example` içindeki `VITE_SITE_NAME` satırına yaz; üst çubuk ve sekme başlığı oradan gelir.

Sessizce varsayma. Bilmediğin şeyi ya sor ya da `project.md` içindeki Kararlar bölümüne "varsayılan: ..." diye yaz.

**Kayıt başına işlemler.** `data.md` içindeki her kayıt için listele, ekle, aç, düzenle ve geri çek işlemlerini tek tek geçir: kim yapar, hangi sayfada, oraya nereden gelinir. Yapılmayacak olanı `project.md` Kararlar bölümüne yaz. Yapılacak olanın sayfası, işi ve `from` alanı olur.

**Görünüm sırası:**

1. **Örnek ekranlar.** Kişi görüntü verdiyse her birini bir kez aç, `design/refs/` altına kopyala ve `refs.md` içine yaz: hangi sayfa için, yazılı tarif (yerleşim, yoğunluk, öne çıkan bileşenler), ne alınacak, ne alınmayacak. Kişiye "bundan şunu alıyorum, şunu almıyorum" de ve düzeltmesini bekle. Başka ürüne ait ekrandan marka, görsel ve metin alınmaz.
2. **Renkler.** Ana rengi sor. Verildiyse `tokens.json` içindeki `color.primary` değerini değiştir; zemin ve yazı rengini ona göre öner. Verilmediyse hazır palet kalır ve "varsayılan" diye yazılır. `ns` yazı ile zemin arasındaki karşıtlığı denetlemez; okunmayacak bir çift önerme.
3. **Yerleşim.** Üç stratejiden biri: `tek-sutun` (içerik siteleri), `ust-gezinme` (birkaç bölümlü siteler), `yan-menu` (yönetim ekranları). Ziyaretçi ve yönetim sayfaları farklı olabilir.
4. **Ortak bileşenler.** Sayfaları yan yana koy. İki veya daha fazla sayfada geçen her yapıyı `design.md` içindeki listeye yaz. İki feature'ın aynı etikete, biçimlendirmeye veya doğrulamaya ihtiyacı varsa (seviye adları, https adresi) onu da `ortak` fazda bir iş yap. İskelette olmayan her biri için bir iş açacaksın.
5. **Görünüm özeti.** Kişiye yazıyla göster: her rengin adı, kodu ve nerede kullanılacağı; her sayfanın yerleşimi ve bölümleri. Onayını al.

## 4. İşleri çıkar

Her iş bir yazarın tek oturumda bitirebileceği kadar küçük olur: bir uç grubu, bir bileşen, bir sayfa. Sıra:

1. **Ortak ön yüz fazı** (`ortak`): iskelette olmayan her ortak bileşen için bir iş.
2. **Feature fazları:** her feature bir faz. Önce arka uç işleri, sonra o feature'ın sayfaları. Sayfa işi, verisini üreten arka uç işine `depends` ile bağlanır.
3. **Dağıtım fazı** (`dagitim`): yalnız iskeletteki dağıtım dosyaları değişecekse.

İskelette zaten olanı (bülten listesi, abonelik, üç yerleşim, temel bileşenler) yeniden yazdırma. Ürün bülten değilse örnek feature'ları kaldıran bir iş ilk faza konur.

Her iş kaydı yazarın tek başına anlayacağı kadar açık olur: amaç, kabul ölçütleri, uçlar, kurallar, kenar durumları. Kimlik, para veya veri silen değişiklik içeren işe `risk: yüksek` yaz.

## 5. Denetle ve onay al

1. `ns plan-check` çalıştır. Kırmızıysa eksikleri gider; gerekirse kişiye sor. Yeşil olana kadar tekrarla.
2. Kişiye iş listesini göster: her iş bir cümle, alanı, fazı, neye bağlı olduğu. Ayrıca kişiyi bekleyen değerleri ve kendi yazdığın varsayılanları göster.
3. Kişi açıkça onaylarsa `ns approve` çalıştır. Onaylamazsa düzelt ve yeniden göster.
4. Geceyi nasıl başlatacağını söyle: bu oturumda `/nightshift:run`, veya terminalde `ns night --hours 8 --budget 25`.

Kişi onaylamadan `ns approve` çalıştırma ve kod yazmaya başlama.
