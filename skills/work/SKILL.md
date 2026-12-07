---
name: work
description: Açık crew işlerini, kilitleri, engelleri ve bekleyen onayları özetler; onay için ne yazılacağını söyler.
disable-model-invocation: true
---
1. `crew status` çalıştır.
2. Çıktıyı beş başlıkla özetle; boş başlığı yazma:
   - Açık işler: kimlik, başlık, durum, tur sayısı.
   - Kesik işler (kilidi düşmüş): her biri için `crew claim <W-xxxx>` komutunu yaz.
   - Engeller: kimlik, engel durumu, soru. Cevabı kullanıcıdan iste; cevap gelince `crew claim <W-xxxx>`.
   - Bekleyen onaylar: kimlik ve her biri için tek cümlelik "neyi onaylıyorsun".
   - Engel sayıları.
3. Bekleyen onay varsa kullanıcıya şunu yaz: "Onaylamak için `onay W-xxxx` yaz, reddetmek için `ret W-xxxx <neden>` yaz." Kullanıcı yazınca `crew approve W-xxxx --why "<kullanıcının sözü>"` ya da `crew reject W-xxxx --why "<neden>"` çalıştır, sonra `crew close W-xxxx` dene.
4. Hiçbir şeyi kullanıcının sözü olmadan onaylama.
5. İşi iptal etmek kullanıcının kararıdır: `crew cancel <W-xxxx> <not>` komutunu ajan çağırmaz, yalnız kullanıcıya yazarsın.
