# Senaryo: sıfırdan proje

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
3. **Tur 2: özellikler.** Ürünün bütün özellikleri sayılır. Her biri için bir kart doldurulur: ne işe yarar, kim kullanır, hangi veriyi tutar, hangi dış servisi ister, hangi özelliğe bağlı. Kartın çoğunu nightshift senin anlattığından doldurur; yalnız boş kalanı sorar. İlk sürümde olmazsa olmaz tek işi ve bilerek sonraya bırakılanları **sen seçersin**.
4. **Taslak onayı.** Kartlardan çıkan ortak altyapı, ortak kütüphane ve veri sahipliği düz dille gösterilir. Bu bir tahmindir. **Yalnız geri alınmaz olanı sorulur.**
5. **Tur 3: ilk sürümün davranışı.** Yalnız ilk fazın akışı için: nasıl başlar, kullanıcı ne alır, boşken, hata olunca, sınır aşılınca ne olur. Giriş yöntemi, platform, hesap yapısı, roller ve gelir modeli soru olarak değil, sonucuyla anlatılan öneri olarak gelir. **Sen onaylar ya da değiştirirsin.**
6. **Dağıtım senaryosu.** Canlıya çıkmadan önce deneme ortamı olup olmayacağı sorulur (bkz. [deploy.md](deploy.md)).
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
| Faz 1, ilk kullanılabilir sürüm | Tek kullanıcı tipinin tek sorununu çözen en dar akış | En riskli varsayım sınanmış |
| Sonrakiler | Yalnız başlık ve amaç | Sırası gelince yazılır |

Sonraki fazların paketleri haritada "planlı" olarak durur; kodu görevi gelince açılır. Planlı paket söz değil tahmindir. **Kural:** bir faz arşivlenmeden sonraki etkinleşmez. Sonraki fazlar önceden planlanıp onaylanabilir.

## Yazım: görev başına `/nightshift:start`

```text
/nightshift:start P0-I01
```

Her görev aynı döngüden geçer:

1. **İş açılır** (`nightshift open`/`nightshift take`). Dosyalar kilitlenir, ayrı worktree açılır.
2. **Writer yazar.** Görev kartını okur; yalnız iş kaydındaki dosyalara yazar.
3. **Tester koşar.** Lint, testler ve akış doğrulaması.
4. **Reviewer inceler** (risk gerektiriyorsa); en çok iki düzeltme turu.
5. **Sen onaylarsın** (yalnız hassas sınıfta).
6. **İş kapanır** (`nightshift close`). Eksik rapor ya da kırmızı kapı varsa kapanmaz.

Görevler katman sırasıyla ilerler: altyapı ve kütüphane bitmeden özellik, özellik bitmeden giriş başlamaz. Aynı sıradaki farklı paketler paralel yürür. Ayrıntı: [new-feature.md](new-feature.md).

İlk işten önce tek soru gelir: biten işler hangi dala birleşsin (şu anki dal mı, yeni bir dal mı). Cevabını **sen** verirsin.

## Planı onaylayıp bırakmak

Plan gösterilirken onay isteyen görevler (mimari, ödeme, kimlik, yetki, şema) ayrıca listelenir. Fazları `nightshift plan approve P<n>` ile onaylarsan `/nightshift:start planı yürüt` sana sormadan çalışır. Ayrıntı: [overnight.md](overnight.md).

## Faz bitişi

Faz bitince çıkış ölçütünü çalışan sistemde doğrularsın. Onaylı planda `nightshift plan advance` fazı birleştirir, arşivler ve sıradaki onaylı faza geçer; elle yürütülen fazda `nightshift archive`, sonra `nightshift plan phase P<n> --activate`. Faz ortasında ürün belgesini yalanlayan bir şey çıkarsa nightshift görev açmayı bırakır ve bunu sana tek karar olarak getirir.

## Karar noktaların

- Özeti, taslağı, ürün belgesini ve fazları onaylamak.
- Dağıtım senaryosu.
- Hassas alanda işin kendisini onaylamak.
- Planı onaylayıp bırakmak, dal kararı.
- push, PR, sürüm: hep sen.

## İlgili

[existing-project.md](existing-project.md), [new-feature.md](new-feature.md), [../troubleshooting.md](../troubleshooting.md).
