# Senaryo: var olan özelliklerin sağlığı

Bu belge `/nightshift:health` ile var olan akışları gözden geçirmeyi anlatır: hangi sorunun cevabı nereden gelir, sana ne sorulur, sonuç nereye yazılır. Keşifle bağlanmış projesi olan ve davranışın doğruluğundan emin olmak isteyen herkes için.

```text
/nightshift:health            # tüm özellikler
/nightshift:health billing    # tek özellik
```

## Üç soru, üç kaynak

| Soru | Kim cevaplar |
|---|---|
| Akış tamam mı? | Script: akış dosyası kodla karşılaştırılır (`nightshift layout verify`) |
| Testler geçiyor mu? | Script: her dalın testi koşulur (`verify --run`) |
| Davranış doğru mu? | Yalnız sen |

Üçüncü soru önemlidir: keşifle gelen projede akışlar koddan çıkarıldığı için doğrulama her zaman tutar; koddaki hata da niyet olarak kaydedilmiştir. Bu yüzden nightshift yeşil çıktıyı "doğru" saymaz ve seninle konuşur. Bu belgede nightshift kod yazmaz.

## Adımlar

1. **Tablo.** `nightshift layout audit` çalışır; özellik başına akış sayısı, kodla aynı olanlar, teste bağlı dallar, gerçekten testsiz dallar, kart durumu ve kaç akışa seninle birlikte bakıldığı gösterilir. Gerçek çıktıdan kısaltılmış (atlanan satırlar `…` ile gösterilir):

   ```text
   harita denetimi (script; kod ve testlerden ölçülür)
     …
     kapsam      3/3 giriş bir akışta
     niyet=kod   3/3 akış kodla aynı (%100)
     test bağı   6/6 dal bir teste bağlı (%100)
     kartlar     3 paket: 0 onaylı, 3 bekliyor, 0 bayat
     gözden geçirme 0/3 akış kullanıcıyla bakıldı: henüz yok
     …
   ```

   Dalı sınayan test var ama kayıtta yazmıyorsa nightshift "eşleyeyim mi?" diye sorar; evet dersen `nightshift layout audit --write-tests` yazar. Testler bir veritabanına ya da servise bağlanamıyorsa dallar "koşulamadı" sayılır (kırmızı değil); servisleri başlatıp yeniden koşman söylenir ([../before-you-start.md](../before-you-start.md#veritabanı)).
2. **Sıra.** Hedef verilmediyse en sorunlu özellikten başlamayı önerir; **sen seçersin**. Önce "bayat" olan (bakıldıktan sonra niyet ya da kod değişen) akışlar, sonra "bilmiyorum" denenler, sonra hiç bakılmayanlar gelir. "Doğru" kayıtlı ve bayat olmayan akış yeniden sorulmaz.
3. **Akış senaryo olarak anlatılır.** Kod adı ve teknik terim yoktur; kullanıcının gözünden, numaralı adımlar ve tek tek dallar:

   ```text
   Hesap açma
   1. Kişi e-posta ve parolasını girer.
   2. Sistem bu e-postanın kayıtlı olup olmadığına bakar.
   3. Kayıtlı değilse hesap yazılır ve parola özetlenir.
   Bu e-posta zaten kayıtlıysa: kayıt reddedilir.
   ```

   Yalnız okuyan ve ürün kararı olmayan akışlar beşer beşer gösterilir; para, silme, yetki ya da dış servise yazan akış her zaman tek başına anlatılır. Testi olmayan dal "bu durum hiç denenmemiş" diye söylenir.
4. **Sana karar sorulur, onay değil.** Yalnız ürün kararı olan dallar sorulur, her biri ayrı ve şu kalıpta:

   ```text
   Karar: Kayıtlı bir e-postayla yeniden kayıt denenirse ne olacağına karar ver.
   Ne zaman olur: Kişi zaten kayıtlı bir adresle kayıt olmaya çalışınca.
   Bugün ne oluyor: Ekranda "bu adres kayıtlı" yazıyor.
   Seçenekler: Böyle kalsın / Hesabın sahibine posta gitsin, ekran değişmesin / Bilmiyorum
   ```

   "Bugün ne oluyor" kodun sonuna kadar okunarak doğrulanır. Bugünkü davranış kişiye yanlış bilgi veriyorsa bu bir karar değil olası hatadır: kanıtıyla söylenir ve "düzeltme görevi olarak açayım mı?" diye sorulur. Teknik dallar (yeniden deneme, kuyruk) "senden karar gerekmiyor" diye geçer. Sonda tek soru: "Senaryoda yanlış ya da eksik gördüğün bir adım var mı?"
5. **Sonuç yazılır.**
   - Her akışın sonunda cevabın kaydedilir: `nightshift layout review <akış> --state doğru|yanlış|bilmiyorum --note "<kararların>"` (`arch/reviews.yaml`). Kayıt akışın niyet ve kod özetini taşır; biri değişirse akış "bayat" olur ve yeniden sorulur. Görmek için `nightshift layout reviews <özellik>`.
   - Hepsi doğru çıkan özelliğin kartı sana sorularak onaylı işaretlenir (`nightshift layout review features/<özellik>`). Kod ya da akış dosyası sonradan değişirse kart "bayat"a düşer.
   - Yanlış ya da eksik akış düzeltme görevi olarak önerilir (`nightshift plan add`); etkin faz yoksa `/nightshift:shape <düzeltme>` önerilir. Akış dosyasını bu adımda değiştirmez.
   - Testi eksik ya da kırmızı dal ayrı bir test görevi olur; davranış doğru olsa da kart onaylanmaz.
   - "Bilmiyorum" denen akış bekliyor kalır.
6. **Kapanış.** Özellik başına üç satır: onaylanan akışlar, açılan görev önerileri, bekleyenler.

## Test komutu

Test komutu `arch/architecture.yaml` içindeki `tests.run` alanından okunur. Projenin test ortamı kurulu değilse testler koşmaz ve nightshift bunu söyler.

## İlgili

[existing-project.md](../planning/existing-project.md), [../commands/layout.md](../commands/layout.md), [../concepts.md](../concepts.md#akış).
