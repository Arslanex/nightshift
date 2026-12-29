---
name: plan
description: nightshift akşam planı. Kişiyle ürünü, sayfaları, görünümü ve dağıtımı konuşur, formu doldurur, iş listesini çıkarır ve onay alır. Kullanıcı "/nightshift:plan" dediğinde veya nightshift ile yeni bir ürün planlamak istediğinde kullanılır.
---

# Akşam planı

Amaç: gece kimseye soru sorulamayacak. Gece gereken her bilgi şimdi alınır ve `.nightshift/` altına yazılır. Plan `ns plan-check` yeşil olunca ve kişi onaylayınca biter.

Biçimler ve örnekler: bu dizindeki [formats.md](formats.md). Kayıt yazmadan önce oku.

## 0. Zemin

- Dizinde `.nightshift/` varsa: `.nightshift/project.md` dosyasını oku ve kaldığın yerden devam et.
- Yoksa önce konuş (1), mimariyi seç (2), sonra kur. Kurulum moda bağlıdır.

## 1. Serbest anlatım

Kişiden ürünü kendi cümleleriyle anlatmasını iste: ne yapar, kim kullanır, hangi sayfalar var. Varsa beğendiği ekranların görüntülerini istediğini söyle. Araya girme.

## 2. Mimariyi seç

Anlatımdan şunların cevabını çıkar; çıkmayanı sor:

1. Yeni bir müşteri gelince ne olacak: ayrı kurulum mu, aynı sisteme giriş mi, yoksa böyle bir ayrım yok mu?
2. Giriş yapan kullanıcı veya rol var mı?
3. Kişinin uyulmasını istediği kendi klasör yapısı, mimarisi veya var olan bir deposu var mı?

| Cevap | Mimari | Durum |
|---|---|---|
| Müşteri ayrımı ve giriş yapan kullanıcı yok | `mode1` | Hazır |
| Tek kurum, kullanıcılar ve roller | `mode2` | Hazır |
| Aynısı, ama her müşterinin kendi sunucusuna kurulur (on-prem) | `mode2-onprem` | Hazır; `mode2` ile aynı kod, ek olarak internetsiz kurulum paketi |
| Bütün müşteriler aynı sistemde (multitenant) | `mode3` | Hazır |
| Kişinin kendi yapısı veya var olan deposu | `ozel` | Hazır; yapıyı kişiyle birlikte kurarsın |

Seçimini nedeniyle söyle ve onay al. Mode 1 iskeletine kullanıcı ve rol, Mode 2 iskeletine kurum ayrımı eklemeye çalışma; doğru modu baştan kur. `mode3` seçildiyse her kaydın kuruma ait olup olmadığını `data.md`'ye yaz (varsayılan: kuruma ait) ve üye kurumdan çıkarılınca o kayda ne olacağını sor. `mode2-onprem` seçildiyse kişiye müşteri sunucusunun işlemcisini (amd64 veya arm64), HTTPS ve e-posta sunucusu olup olmadığını sor; cevapları `deploy.md`'ye yaz.

Sonra kur: `ns init . --mode <mode1|mode2|mode2-onprem|mode3|ozel>`. Seçimi ve nedenini `project.md` Mod bölümüne yaz.

**Kişinin kuralları.** Şunu sor: "Klasör yapısında veya kurallarda değiştirmek istediğiniz bir şey var mı?" Yoksa geç. Varsa veya mod `ozel` ise [arch.md](arch.md) dosyasını oku ve uygula. Kural yazıda kalmaz: makineyle denetlenebilen her kuralın denetimi ve bilerek ihlal denemesi olur. `ns arch-check` yeşil olunca kişiye üç satırla göster: ne değişti, hangi kuralı makine tutuyor, hangisini yalnız inceleyici görüyor.

Kişi isterse bile değişmeyenler: gece dağıtım yapılmaz, uzak depoya gönderilmez, ajan kendi kurallarını ve denetimini değiştiremez.

## 3. Formu doldur, yalnız eksikleri sor

Anlatımdan çıkarabildiğin her şeyi yaz, sonra yalnız boş veya belirsiz kalanları sor. Soruları seçenekli sor; önerin ilk sırada olsun. En çok on soru.

| Dosya | İçerik | Zorunlu |
|---|---|---|
| `project.md` | Ürün, Mod, Dil ve ton, Kararlar, Bekleyenler | Evet |
| `data.md` | Kayıtlar: alanlar, durumlar, kurallar | Evet |
| `design/design.md` | Yerleşim, İlkeler, Ortak bileşenler | `arch.json` içinde `ui` varsa |
| `design/tokens.json` | Renk, yazı, boşluk | Varsayılan var |
| `design/pages/<ad>.md` | Sayfa başına bir kayıt | `ui` varsa |
| `design/refs/` | Ekran görüntüleri ve `refs.md` | Hayır |
| `env.md` ve kök `.env.example` | Dış servis anahtarları | Varsa |
| `deploy.md` | Hedef, alan adı | Varsayılan var |

Ürünün görünen adını kök `.env.example` içindeki `VITE_SITE_NAME` satırına yaz; üst çubuk ve sekme başlığı oradan gelir.

Mode 2 ve Mode 3'te iskelette olmayan güvenlik parçalarını kişiye tek soruda say ve hangisini istediğini sor: ikinci adımla giriş, hareketsizlikte oturum kapatma, kurum hesabıyla giriş (SSO), kişisel veriyi silme ve dışa aktarma. İstenen iş olur; istenmeyen `project.md` Kararlar bölümüne yazılır. Sağlık, finans veya başka hassas veri varsa ilk ikisini öner.

Sessizce varsayma. Bilmediğin şeyi ya sor ya da `project.md` içindeki Kararlar bölümüne "varsayılan: ..." diye yaz.

**Kayıt başına işlemler.** `data.md` içindeki her kayıt için listele, ekle, aç, düzenle ve geri çek işlemlerini tek tek geçir: kim yapar, hangi sayfada, oraya nereden gelinir. Yapılmayacak olanı `project.md` Kararlar bölümüne yaz. Yapılacak olanın sayfası, işi ve `from` alanı olur.

**Görünüm sırası:**

1. **Örnek ekranlar.** Kişi görüntü verdiyse her birini bir kez aç, `design/refs/` altına kopyala ve `refs.md` içine yaz: hangi sayfa için, yazılı tarif (yerleşim, yoğunluk, öne çıkan bileşenler), ne alınacak, ne alınmayacak. Kişiye "bundan şunu alıyorum, şunu almıyorum" de ve düzeltmesini bekle. Başka ürüne ait ekrandan marka, görsel ve metin alınmaz.
2. **Renkler.** Ana rengi sor. Verildiyse `tokens.json` içindeki `color.primary` değerini değiştir; zemin ve yazı rengini ona göre öner. Verilmediyse hazır palet kalır ve "varsayılan" diye yazılır. `ns` yazı ile zemin arasındaki karşıtlığı denetlemez; okunmayacak bir çift önerme.
3. **Yerleşim.** Üç stratejiden biri: `tek-sutun` (içerik siteleri), `ust-gezinme` (birkaç bölümlü siteler), `yan-menu` (yönetim ekranları). Ziyaretçi ve yönetim sayfaları farklı olabilir.
4. **Ortak bileşenler.** Sayfaları yan yana koy. İki veya daha fazla sayfada geçen her yapıyı `design.md` içindeki listeye yaz. İki feature'ın aynı etikete, biçimlendirmeye veya doğrulamaya ihtiyacı varsa (seviye adları, https adresi) onu da `ortak` fazda bir iş yap. İskelette olmayan her biri için bir iş açacaksın.
5. **Görünüm özeti.** Kişiye yazıyla göster: her rengin adı, kodu ve nerede kullanılacağı; her sayfanın yerleşimi ve bölümleri. Onayını al.

## 4. İşleri çıkar

Alan ve senaryo adları projenin `.nightshift/arch/arch.json` dosyasındadır; aşağıdaki sıra hazır modlar içindir, `ozel` projede fazları kişinin yapısına göre kur.

Her iş bir yazarın tek oturumda bitirebileceği kadar küçük olur: bir uç grubu, bir bileşen, bir sayfa. Sıra:

1. **Ortak ön yüz fazı** (`ortak`): iskelette olmayan her ortak bileşen için bir iş.
2. **Feature fazları:** her feature bir faz. Önce arka uç işleri, sonra o feature'ın sayfaları. Sayfa işi, verisini üreten arka uç işine `depends` ile bağlanır.
3. **Dağıtım fazı** (`dagitim`): yalnız iskeletteki dağıtım dosyaları değişecekse.

İskelette zaten olanı yeniden yazdırma. Mode 1'de: bülten listesi, abonelik, üç yerleşim, temel bileşenler. Mode 2'de: giriş, parola değiştirme ve sıfırlama, kullanıcı yönetimi, roller, sayfalama, arka plan işleri (`jobs`, `workers/`); kişiler (`contacts`) örnek feature'dır. Mode 3'te bunlara ek olarak: e-postayla hesap açma, kurum açma ve seçme, davet, üye ve rol sayfası, kurumu durdurma komutları, kurum başına zamanlanmış iş. Ürün örnek feature'ı kullanmıyorsa onu kaldıran bir iş konur; yenisi yazılırken bakılacak örnek olduğu için Mode 2 ve Mode 3'te bu iş son faza konur.

Mode 2 ve Mode 3'te roller ilk iştir: ürünün rolleri `sales`, `manager`, `admin` değilse ilk faza `yetki değişikliği` senaryosuyla bir iş koy. Her kayıt için kim görür, kim değiştirir, kim siler sorusunu kişiye sor ve iş kaydına yaz; yazarın tahminine bırakma.

Her iş kaydı yazarın tek başına anlayacağı kadar açık olur: amaç, kabul ölçütleri, uçlar, kurallar, kenar durumları. Kimlik, para veya veri silen değişiklik içeren işe `risk: yüksek` yaz.

## 5. Denetle ve onay al

1. `ns plan-check` çalıştır. Kırmızıysa eksikleri gider; gerekirse kişiye sor. Yeşil olana kadar tekrarla.
2. Kişiye iş listesini göster: her iş bir cümle, alanı, fazı, neye bağlı olduğu. Ayrıca kişiyi bekleyen değerleri ve kendi yazdığın varsayılanları göster.
3. Kişi açıkça onaylarsa `ns approve` çalıştır. "mimari dosyaları değişti" derse önce `ns arch-check` yeşil olmalı. Onaylamazsa düzelt ve yeniden göster.
4. Geceyi nasıl başlatacağını söyle: bu oturumda `/nightshift:run`, veya terminalde `ns night --hours 8 --budget 25`.

Kişi onaylamadan `ns approve` çalıştırma ve kod yazmaya başlama.
