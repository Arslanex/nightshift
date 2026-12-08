---
name: health
description: Var olan özelliklerin sağlığını kullanıcıyla konuşarak gözden geçirir: her akış tamam mı, testleri geçiyor mu, davranış doğru mu. Argüman olarak özellik adı alabilir; yoksa tümünü özetler.
argument-hint: "[özellik]"
disable-model-invocation: true
---
Hedef: $ARGUMENTS

Üç soru var ve üçünün cevabı ayrı yerden gelir. "Tamam mı" ve "testler geçiyor mu" sorularını script cevaplar; "doğru mu" sorusunu yalnız kullanıcı cevaplar. Keşifle gelen projede akışlar koddan çıkarılmıştır: kod ne yapıyorsa niyet diye yazılmıştır, koddaki hata da. Bu yüzden doğrulamanın yeşil olması davranışın doğru olduğunu göstermez. Bu beceride kod yazılmaz.

1. **Tablo.** Önce `crew layout audit` çalıştır (hedef verildiyse `crew layout audit <özellik>`; script, birkaç saniye): özellik başına akış sayısı, kodla aynı olanlar, teste bağlı dallar, bağlanabilir ve gerçekten testsiz dallar, kart durumu. "Bağlanabilir" dal varsa (dalı sınayan test var ama akış kaydında yazmıyor) kullanıcıya "kayıtlarımızda N durumun testi var ama eşleşmemiş; eşleyeyim mi?" diye sor; evet derse `crew layout audit --write-tests` çalıştır, sonra `git diff arch/flows` özetini göster ve `crew layout facts`. Ardından `crew layout verify --run <özellik>` (hedef verildiyse yalnız onun akışları; hedef yoksa argümansız, tümü; çıktı yalnız eksikleri basar) ve `crew layout packages` (kartların durumu) çalıştır. Çıktıda "ortam hazır değil" yazıyorsa testler veritabanına ya da bir servise bağlanamamıştır: bu dallar kırmızı değil, koşulamamıştır. Bunu kullanıcıya böyle söyle, "testler geçiyor" da "testler kalıyor" da deme, kendin ayrıca test koşup sebep arama; servisleri başlatıp yeniden koşmayı öner ve devam et. Hangi servisin kapalı olduğunu yalnız çıktıdaki "bağlanılamayan adres" satırından söyle (adres ve varsa yanındaki servis adı); orada adı geçmeyen bir servisi (ör. Redis) tahminle ekleme. Kullanıcıya özellik başına tek satır göster: akış sayısı, tam olanlar, testi eksik ya da kırmızı dallar, kart durumu (onaylandı, bekliyor, bayat). İç terim kullanma. Sayıları tek kaynaktan ver: tablo `audit`'in sayılarıdır; `verify` yalnız hangi dalın neden eksik olduğunu bulmak içindir. "Kodla aynı" satırında ayrılan akış sayısını ayrı yaz, sebepleri onun altında ver ("72 akışın 68'i kodla aynı; ayrılan 4 akış: 3'ünde hata kodu, 1'inde adım farkı"); sebep sayıları akış sayısıdır ve bir akışta birden çok sebep olabilir. İki komut aynı şeyi farklı sayarsa (biri yalnız bu özelliği, öteki tüm projeyi; biri adımları, öteki yalnız şemayı) ikinci bir sayı söyleme; söyleyeceksen neyi saydığını yaz.
2. **Sıra.** Hedef verilmediyse en sorunlu özellikten başlamayı öner; kullanıcı seçer.
3. **Akışı senaryo olarak anlat.** `crew layout anchor features/<özellik> <kavram>` akışları listeler; her akışı `crew layout flow <kimlik>` (giriş, adımlar, dallar ve testleri) ve `crew layout errors <özellik>` ile oku, akış dosyasını açma. Kullanıcı koddaki adları bilmez; YAML, akış kimliği, sınıf ya da hata kodu gösterme. Bir seferde tek akış:
   - **Başlık, ne işe yaradığıyla:** "Hesap açma" gibi; akışın kod adıyla değil.
   - **Senaryo, numaralı adımlarla, kullanıcının gözünden:** "1. Kişi e-posta ve parolasını girer. 2. Sistem robot olmadığını kontrol eder (CAPTCHA kutusu). 3. …". Teknik terimi kelime kelime çevirme; ne yaptığını söyle ve gerekirse yaygın adını paranteze yaz (challenge "sınav" değil, "robot doğrulaması (CAPTCHA)"; rate limit "çok sık denemeyi engelleme"). Ne olduğunu koddan anlayamadığın bir adı uydurma: "kodda X adıyla geçen bir kontrol var, ne olduğunu çıkaramadım" de.
   - **Sonra dallar, tek tek:** "Bu e-posta zaten kayıtlıysa: …", "Parola zayıfsa: …".
   - **Teknik dallar ayrı:** kullanıcının yargılayamayacağı dallar (yeniden deneme, kuyruk, iç zaman aşımı) tek satırda "teknik; senden karar gerekmiyor" diye geçer, soru olmaz.
   - **Testi olmayan dal:** "bu durum hiç denenmemiş" diye söyle.
4. **Karar iste, onay değil** (`AskUserQuestion`). "Bu akış doğru mu?" diye toptan sorma. Senaryodan yalnız ürün kararı olan dalları seç (bir akışta genelde 1–3 tane) ve her biri ayrı soru olsun, `/crew:shape`'teki biçimle:
   - ilk cümle **neye karar vermesini istediğin**: "Kayıtlı bir e-postayla yeniden kayıt denenirse ne olacağına karar vermeni istiyorum.";
   - bugün ne olduğu, tek cümle: "Şu an: ekranda hata gösterilmiyor, hesabın sahibine 'biri bu adresle kayıt denedi' postası gidiyor.";
   - seçenekler: "Böyle kalsın" (bugünkü davranış), bir ya da iki gerçek alternatif (her birinin sonucuyla, ör. "ekranda 'bu adres kayıtlı' yaz: daha anlaşılır ama kimin kayıtlı olduğu dışarıdan öğrenilebilir"), ve "Bilmiyorum, sonra bakarız".
   **İki kaynak çelişiyorsa** (akış dosyası bir şey, koddaki not ya da kodun kendisi başka şey söylüyor): kullanıcıya iki kaynağı tartıştırma. Önce kodu okuyup bugün gerçekte ne olduğunu bul ve onu "bugün" olarak söyle; dosyadaki öteki dal keşfin tahminiyse bunu tek cümleyle belirt ("bu durum kayıtlarda var ama kod bugün böyle davranmıyor"). Soru yine ürün kararıdır: "Kişi bu sınırı aşınca ne görmeli?"
   **Dil.** Kısa, günlük Türkçe cümleler; kişiyi özne yap ("kişi kodu tekrar ister", "ekranda şu yazar"). Ters tırnak içinde kod adı, İngilizce terim ya da hata kodu yazma (`rate_limited`, "sessiz", "akış tanımı" değil: "çok sık istedi", "ekranda hiçbir şey değişmez", "kayıtlarımız"). Her soru şu kalıpla, ayrı satırlarda:
   ```
   Karar: <tek cümle, ne seçeceği>
   Ne zaman olur: <durum, kişinin gözünden>
   Bugün ne oluyor: <kişinin gördüğü>
   Seçenekler: <böyle kalsın / alternatif ve bedeli / bilmiyorum>
   ```
   Akışın geri kalanı için en sonda tek soru: "Senaryoda yanlış ya da eksik gördüğün bir adım var mı?" Kullanıcı bir şeyi anlamadığını söylerse aynı soruyu tekrarlama; o adımı daha basit, örnekle anlat. Yanlış ya da eksik denirse nedenini bir kez sor; tartışma, kaydet.
5. **Sonucu yaz.**
   - Hepsi doğru çıkan özellik: `crew layout review features/<özellik>` kartı onaylı işaretler. Bu kullanıcının kararıdır; yalnız onun sözüyle çalıştır. Kod ya da akış dosyası sonradan değişirse kart kendiliğinden bayatlar.
   - Yanlış ya da eksik akış: düzeltme, etkin faza görev olarak önerilir (`crew plan add`); etkin faz yoksa `/crew:shape <düzeltme>` öner. Akış dosyasını burada değiştirme: niyet değişikliği onay ister ve görevin işidir.
   - Testi eksik ya da kırmızı dal: test görevi olarak ayrıca önerilir; davranış doğru olsa da kart onaylanmaz.
   - "Bilmiyorum" denen akış: kart bekliyor kalır; listele.
6. **Kapanış.** Özellik başına üç satır: onaylanan akışlar, açılan görev önerileri, bekleyenler. 3. adımdaki dil kuralı burada da geçer: akış kimliği, paket yolu, hata kodu, komut adı ya da "kart", "e2e", "gizli bağımlılık" gibi iç terim yazma. Akışı yaptığı işle an ("iade", "abonelik başlatma"), kayıt hatasını ne olduğuyla söyle ("kayıtlarımızda bir not yanlışlıkla hata gibi yazılmış"), kart yerine "bu özelliğin onayı" de. Kullanıcının çalıştıracağı bir komut varsa onu ayrı bir kod bloğunda ver. Geri alınması pahalı bir karar konuşulduysa (veriyi kim görür, silinince ne olur, para) kullanıcıya sor ve yalnız onayladığını `arch/decisions.yaml`'a yaz.
