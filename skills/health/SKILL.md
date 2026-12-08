---
name: health
description: Var olan özelliklerin sağlığını kullanıcıyla konuşarak gözden geçirir: her akış tamam mı, testleri geçiyor mu, davranış doğru mu. Argüman olarak özellik adı alabilir; yoksa tümünü özetler.
argument-hint: "[özellik]"
disable-model-invocation: true
---
Hedef: $ARGUMENTS

Üç soru var ve üçünün cevabı ayrı yerden gelir. "Tamam mı" ve "testler geçiyor mu" sorularını script cevaplar; "doğru mu" sorusunu yalnız kullanıcı cevaplar. Keşifle gelen projede akışlar koddan çıkarılmıştır: kod ne yapıyorsa niyet diye yazılmıştır, koddaki hata da. Bu yüzden doğrulamanın yeşil olması davranışın doğru olduğunu göstermez. Bu beceride kod yazılmaz.

1. **Tablo.** `crew layout verify --run` (tüm akışlar; çıktı yalnız eksikleri basar) ve `crew layout packages` (kartların durumu) çalıştır. Test komutu koşmuyorsa (ortam kurulu değil) bunu açıkça söyle ve `--run` olmadan devam et; "testler geçiyor" deme. Kullanıcıya özellik başına tek satır göster: akış sayısı, tam olanlar, testi eksik ya da kırmızı dallar, kart durumu (onaylandı, bekliyor, bayat). İç terim kullanma.
2. **Sıra.** Hedef verilmediyse en sorunlu özellikten başlamayı öner; kullanıcı seçer.
3. **Akış akış anlat.** `crew layout anchor features/<özellik>` ve `crew layout errors <özellik>` ile oku; her akışı düz dille, YAML göstermeden anlat: nasıl başlar, sırayla ne olur, hangi durumda hangi hata döner, hangi durumun testi yok. Bir seferde en çok üç akış.
4. **Her akış için tek cevap iste** (`AskUserQuestion`): "doğru", "yanlış: şöyle olmalı", "eksik: şu durum da var", "bilmiyorum: sonra bakarız". Kullanıcı yanlış ya da eksik derse nedenini bir kez sor; tartışma, kaydet.
5. **Sonucu yaz.**
   - Hepsi doğru çıkan özellik: `crew layout review features/<özellik>` kartı onaylı işaretler. Bu kullanıcının kararıdır; yalnız onun sözüyle çalıştır. Kod ya da akış dosyası sonradan değişirse kart kendiliğinden bayatlar.
   - Yanlış ya da eksik akış: düzeltme, etkin faza görev olarak önerilir (`crew plan add`); etkin faz yoksa `/crew:shape <düzeltme>` öner. Akış dosyasını burada değiştirme: niyet değişikliği onay ister ve görevin işidir.
   - Testi eksik ya da kırmızı dal: test görevi olarak ayrıca önerilir; davranış doğru olsa da kart onaylanmaz.
   - "Bilmiyorum" denen akış: kart bekliyor kalır; listele.
6. **Kapanış.** Özellik başına üç satır: onaylanan akışlar, açılan görev önerileri, bekleyenler. Geri alınması pahalı bir karar konuşulduysa (veriyi kim görür, silinince ne olur, para) kullanıcıya sor ve yalnız onayladığını `arch/decisions.yaml`'a yaz.
