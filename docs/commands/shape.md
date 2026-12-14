# `nightshift shape` komut başvurusu

Bu belge şekillendirmenin araç komutunu anlatır. Komutu `/nightshift:shape` kendisi çalıştırır; ne zaman ve neden çalıştığını merak eden ya da kaynak listesini elle denetlemek isteyen okuyabilir. Akışın tamamı [../planning/new-project.md](../planning/new-project.md)'de.

## Genel bilgiler

- Git deposu ister, manifest istemez (kurulumdan önce çalışır).
- Dosya yolu göreliyse proje köküne göre çözülür.
- Hata çıkış kodu 2'dir; mesaj `nightshift shape: ...` biçimindedir.
- Rol izni: yalnız ana oturum ve insan. writer, tester, reviewer ve deployer için kapalıdır; `scout` ajanının Bash aracı yoktur.

## Komutlar

### nightshift shape verify-sources

**Ne yapar.** `scout` ajanının kaynak listesini doğrular: her bağlantıyı açar, birebir alıntıyı sayfanın ve aynı alan adındaki iç çerçevelerin (iframe; resmî mevzuat sayfaları metni çerçevede taşır) görünen metninde arar (betik ve stil atılır; boşluk, tırnak/tire türü ve büyük/küçük harf farkı sayılmaz). Başlıkta kodlama yoksa sayfanın kendi (meta) kodlaması kullanılır. Bulunan satır `verified`; sayfası açılmayan ya da metni okunamayan (PDF, betikle ya da başka alan adındaki çerçevede yüklenen) satır `unverified` olur ve hiçbir sayıya girmez. Okunan sayfada alıntısı bulunmayan, alıntısı 20–300 karakter dışında olan ya da ürünü listede olmayan satır silinir. Hiçbir dosya yazılmaz (YAML standart girdiden okunur). Çıktı her başlığı kanıtıyla (iddia, bağlantı, alıntı) verir:

- **masa bedeli:** en az üç ürünün hepsinde doğrulanmış ve çıkarım olmayan özellik, ya da resmî alan adındaki (devlet, AB, standart kuruluşu) yasal kaynak;
- **karar adayı:** geri kalan doğrulanmış özellikler; sayı yalnız çıkarım olmayan satırları sayar, çıkarımla görülen ürün ayrıca yazılır (resmîliği belirsiz yasal kaynak da burada).

Üç ürün yoksa ya da bir ürünün hiç doğrulanmış satırı yoksa `uyarı:` satırı basılır. Ağ yalnız herkese açık `http(s)` adreslerine gider; yerel ve özel ağ adresleri ve oraya yönlendirmeler reddedilir ([../../PRIVACY.md](../../PRIVACY.md)).

**Kim çalıştırır.** Ana oturum (`/nightshift:shape` aşama 2).

**Söz dizimi.**

```bash
nightshift shape verify-sources -
```

YAML standart girdiden okunur, hiçbir dosya yazılmaz; `/nightshift:shape` scout'un bloğunu heredoc ile verir (silinecek geçici dosya kalmaz). Elle denetlemek için: `nightshift shape verify-sources - < kaynaklar.yaml`.

Dosya biçimi `scout`'un çıktısıdır ([../../agents/scout.md](../../agents/scout.md)); `feature` aynı özellik için her üründe aynı yazılır.

**Örnek.**

```text
$ nightshift shape verify-sources - <<'NS_SOURCES'
…scout'un YAML bloğu…
NS_SOURCES
kaynaklar: 10 satır · doğrulandı 8 · doğrulanamadı 1 · silindi 1
  silindi: B · puanlama: alıntı sayfada bulunamadı (https://b.example/help)
  doğrulanamadı (sayılmaz): C · SSO: HTTP 503
masa bedeli (bütün ürünlerde doğrulanmış ve çıkarım değil, ya da resmî yasal kaynak):
  belge yükleme (A, B, C)
      A: PDF ve JPG — https://a.example/docs "Applicants can upload documents in PDF & JPG."
      B: belge yüklenir — https://b.example/help "Upload documents (PDF only)."
      C: belge yüklenir — https://c.example/features "Upload documents with drag and drop."
  saklama süresi (yasal)
      legal: amaç için gerekli süre — https://www.mevzuat.gov.tr/kvkk "işlendikleri amaç için gerekli olan süre kadar muhafaza edilir"
karar adayı (kullanıcıya en çok 3, iştaha etkisiyle):
  fiyat (A; 1/3)
      A: koltuk başına aylık — https://a.example/docs "Price $10/mo per seat"
  puanlama (A; 1/3; yalnız çıkarım: C)
      A: rubrikle puanlama — https://a.example/docs "Reviewers score each application on a rubric."
      C: rubrikle puanlama — https://c.example/features "Reviewers score — blind review." (çıkarım)
  silme talebi (yasal, resmîliği belirsiz; 0/3)
      legal: istekle silme — https://blog.example/gdpr "Data must be erased without undue delay"
```

**Çıkış kodları.** 0 · 2 girdi boş ya da biçimi yanlış (kök `products` ve `rows` taşımalı), ya da `-` yerine dosya verildi. Açılamayan sayfa hata değildir: satır `unverified` kalır.

**İlgili.** [/nightshift:shape](slash.md#nightshiftshape), [../architecture/agents.md](../architecture/agents.md#scout).
