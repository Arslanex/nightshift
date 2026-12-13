# Proje planlama: boş klasörden başlamak

Bu belge boş bir klasörden çalışan ilk fazın bitişine kadar olan yolu adım adım anlatır: sen nerede karar verirsin, nightshift neyi kendisi yapar. Boş klasörde başlayan ve fikri ürüne çevirmek isteyen herkes için. Terimler için [../concepts.md](../concepts.md).

## Temel fikir

nightshift'te iş iki aşamadır ve ikisi ayrı komuttur:

| Aşama | Komut | Kim | Çıktı |
|---|---|---|---|
| Tasarım | `/nightshift:shape` | Sen ve ana oturum | Onaylı tanım ve plan; kod yok |
| Yazım | `/nightshift:start` | Ajanlar | Kod, testler, kapatılmış iş |

## Sana nasıl sorulur

Her soru tek bir karardır ve hep aynı biçimdedir:

- neye karar verildiği, günlük dille tek cümle;
- iki ile dört seçenek, önerilen başta ve gerekçesiyle;
- sonradan değiştirmenin bedeli.

"Bilmiyorum, sen karar ver" her zaman geçerlidir: öneri uygulanır ve varsayım olarak kaydedilir; onay anında bütün varsayımları liste hâlinde görürsün. Sana sorulmayanlar: çerçeve, veritabanı, şema, dosya yapısı, süre tahmini. Geri alınması pahalı olanlar (veriyi kim görür, giriş yöntemi, para, silinen verinin akıbeti, yasal yükümlülük) tahmin edilmez, sorulur. Kendi fikrini söylersen nightshift sorgusuz kabul etmez: riskini ve bir alternatifi bir kez söyler, karar senindir.

## Adımlar

Boş klasörde (`git init` yapılmış):

```text
/nightshift:shape girişimciler için mentor eşleştirme platformu
```

1. **Özet.** İstek tek paragrafta, çözüm önerilmeden özetlenir. **Sen onaylar ya da düzeltirsin.**
2. **Tur 1: sorun ve ölçü.** Kim, hangi sorunu yaşıyor, bugün nasıl çözüyor; işe yaradığını neyden anlayacağız; ne kadar zaman ayırmaya değer. **Sen cevaplarsın.**
3. **Tur 2: özellikler.** Ürünün bütün özellikleri sayılır. Her biri için bir özellik kartı doldurulur: ne işe yarar, kim kullanır, hangi özelliğe bağlı. Hangi veriyi tuttuğu ve hangi dış servisi istediği de sorulur; bunlar karta değil mimari kayda yazılır (veri sahipliği `architecture.yaml`'a, dış servis `system.yaml`'a). Kartın çoğunu nightshift senin anlattığından doldurur; yalnız boş kalanı sorar. İlk sürümde olmazsa olmaz tek işi ve bilerek sonraya bırakılanları **sen seçersin**.
4. **Tur 3: ilk sürümün davranışı.** Yalnız ilk fazın akışı için: nasıl başlar, kullanıcı ne alır, boşken, hata olunca, sınır aşılınca ne olur. Giriş yöntemi, platform, hesap yapısı, roller ve gelir modeli soru olarak değil, sonucuyla anlatılan öneri olarak gelir. **Sen onaylar ya da değiştirirsin.**
5. **Sistem haritası.** Tur 2 ve Tur 3'te öğrenilenden sistem düz dille gösterilir: uygulamalar, çalışan süreçler (API, arka plan işçisi), dış kaynaklar (veritabanı, e-posta, ödeme), hangi sürecin hangisini kullandığı, ortak altyapı ve veri sahipliği. Her dış kaynak Tur 3'te onaylanan bir karara bağlanır. Bu bir tahmindir. **Yalnız geri alınmaz olanı sorulur.** Onaydan sonra harita `arch/system.yaml`'a yazılır ve `nightshift layout map` ile çizilip sana gösterilir.
6. **Dağıtım senaryosu.** Canlıya çıkmadan önce deneme ortamı olup olmayacağı sorulur (bkz. [../deploy/workflow.md](../deploy/workflow.md)).
7. **Ürün belgesi.** `arch/product.md` bir sayfa, düz dille yazılır.
8. **Taze göz.** `outsider` ajanı belgeyi tek başına okur ve boşlukları listeler. Yalnız geri alınması pahalı boşluklar (en çok 4) sana soru olarak döner.
9. **Onay.** Ürün paragrafı, fazlar ve senin yerine verilen varsayımlar gösterilir. **Sen onaylarsın.** Onaydan önce belge ve karar kaydı dışında hiçbir dosya yazılmaz.
10. **Kurulum.** İskelet kurulur (`nightshift layout init backend --profile <sql|nosql>`), risk alanları taslağı yazılır (`nightshift layout ownership --write`), plan açılır ve ilk faz etkinleşir; yalnız o fazın görevleri çıkar. Görevleri görev başına tek satırla görürsün.

Örnek konuşma kesiti (kısaltılmış):

```text
nightshift:  Şunu anladım: girişimcileri deneyimli mentorlarla eşleştiren bir platform. Doğru mu?
sen:   Evet.
nightshift:  Karar: Aynı şirketten birkaç kişi aynı veriyi görecek mi?
       1. Hayır, her kullanıcı kendi verisini görür (öneri: ilk sürüm için yeterli; sonradan değiştirmesi pahalı)
       2. Evet, ekip hesabı
       3. Bilmiyorum, sen karar ver
sen:   1
```

## Fazlar

| Faz | Ne | Çıkış ölçütü |
|---|---|---|
| Faz 0, yürüyen iskelet | İlk akışın en ince uçtan uca hâli; gerçek giriş, test ve dağıtım hattıyla | "Bir kullanıcı çalışan sistemde şunu yapabiliyor" |
| Faz 1, ilk kullanılabilir sürüm | Tek kullanıcı tipinin tek sorununu çözen çekirdek akış ve sonraya bırakılmayan öteki iş (tanımı shape Yol A 4. adımda) | En riskli varsayım sınanmış |
| Sonrakiler | Yalnız başlık ve amaç | Sırası gelince yazılır |

Sonraki fazların paketleri haritada "planlı" olarak durur; kodu görevi gelince açılır. Planlı paket söz değil tahmindir. **Kural:** bir faz arşivlenmeden sonraki etkinleşmez. Sonraki fazlar önceden planlanıp onaylanabilir (durak fazları hariç; shape "Faz neyi ayırır").

## Sonra: görevleri yürütmek

Plan onaylanınca görevler `/nightshift:start` ile yazılır. Her görev aynı döngüden geçer (iş açılır, yazar ajan yazar, tester koşar, gerekirse inceleyici inceler, gerekirse sen onaylarsın, iş kapanır) ve görevler katman sırasıyla, alttan üste ilerler. İlk işten önce tek soru gelir: işler hangi dalda toplansın. Ayrıntı: [../execution/feature-implementation.md](../execution/feature-implementation.md).

## Planı onaylayıp bırakmak

Plan gösterilirken onay isteyen görevler (mimari, ödeme, kimlik, yetki, şema) ayrıca listelenir. Fazları `nightshift plan approve P<n>` ile onaylarsan `/nightshift:start planı yürüt` sana sormadan çalışır. Ayrıntı: [overnight.md](../execution/overnight.md).

## Faz bitişi

Faz bitince çıkış ölçütünü çalışan sistemde doğrularsın. Onaylı planda `nightshift plan advance` fazı birleştirir, arşivler ve sıradaki onaylı faza geçer; elle yürütülen fazda `nightshift archive`, sonra `nightshift plan phase P<n> --activate`. Faz ortasında ürün belgesini yalanlayan bir şey çıkarsa nightshift görev açmayı bırakır ve bunu sana tek karar olarak getirir.

## Karar noktaların

- Özeti, taslağı, ürün belgesini ve fazları onaylamak.
- Dağıtım senaryosu.
- Hassas alanda işin kendisini onaylamak.
- Planı onaylayıp bırakmak, dal kararı.
- push, PR, sürüm: hep sen.

## İlgili

[existing-project.md](existing-project.md), [../execution/feature-implementation.md](../execution/feature-implementation.md), [../troubleshooting.md](../troubleshooting.md).
