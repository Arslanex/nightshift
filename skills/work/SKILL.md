---
name: work
description: Açık nightshift işlerini, kilitleri, engelleri ve bekleyen onayları özetler; onay için ne yazılacağını söyler.
disable-model-invocation: true
---
1. `nightshift status` çalıştır.
2. Çıktıyı beş başlıkla özetle; boş başlığı yazma:
   - Açık işler: kimlik, başlık, durum, tur sayısı.
   - Kesik işler (kilidi düşmüş): her biri için `nightshift claim <W-xxxx>` komutunu yaz.
   - Engeller: kimlik, engel durumu, soru. Cevabı kullanıcıdan iste; cevap gelince `nightshift claim <W-xxxx>`.
   - Bekleyen onaylar: kimlik ve her biri için tek cümlelik "neyi onaylıyorsun".
   - Engel sayıları.
3. Bekleyen onay varsa kullanıcıya şunu yaz: "Onaylamak için `onay W-xxxx` yaz, reddetmek için `ret W-xxxx <neden>` yaz." Kullanıcı yazınca `nightshift approve W-xxxx --why "<kullanıcının sözü>"` ya da `nightshift reject W-xxxx --why "<neden>"` çalıştır, sonra `nightshift close W-xxxx` dene.
4. Hiçbir şeyi kullanıcının sözü olmadan onaylama.
5. İşi iptal etmek kullanıcının kararıdır: `nightshift cancel <W-xxxx> <not>` komutunu ajan çağırmaz, yalnız kullanıcıya yazarsın.

## nightshift'in kendi engeli

nightshift'in kuralı, yapısı ya da aracı kullanıcının istediği işi yapmaya izin vermiyorsa, kendi içinde çelişiyorsa ya da yanlış davranıyorsa (projenin kendi hatası değil): işi kurallara uygun yoldan sürdür, sonra `/nightshift:issue` becerisini izle; kullanıcıya "bunu nightshift deposunda issue olarak açayım mı?" diye sor, yalnız evet derse gönder. Kapanışta `nightshift issue list --pending` boş değilse (alt ajanların taslakları) her biri için sor.
