---
name: describe
description: Bir özelliğin akışlarına insan dilinde açıklama yazar: her akışa tek cümlelik özet, her adıma ne yapıldığını söyleyen cümle. Davranışa dokunmaz; değişikliğin yalnız açıklama olduğunu script doğrular. Argüman olarak özellik adı alır.
argument-hint: "<özellik>"
disable-model-invocation: true
---
Hedef: $ARGUMENTS

Akış dosyaları (`arch/flows/<özellik>/*.yaml`; `nightshift discover` ya da `/nightshift:shape` yazar) davranışı kod adlarıyla anlatır: hangi metot, hangi paket, hangi hata kodu. Bu beceri yanlarına okuyanın tek bakışta anlayacağı cümleleri ekler: "kişiden ne gelir, nereden ne okunur, ne yazılır, ne gönderilir". Okuyan önce sen ve sonraki ajanlardır, sonra kullanıcı: çatışırsa doğruluk ve kaynak-hedef bilgisi önce gelir, sadelik sonra. Davranış değişmez: yalnız aşağıdaki üç alan yazılır ya da değiştirilir; tek istisna, akışın üstündeki `#` yorum satırının `summary`'ye çevrilip silinmesidir.

Hedef boşsa ya da `nightshift layout anchor features/<hedef>` "envanterde yok" derse dur ve kullanıcıya özellik adını sor (`nightshift layout audit` tablosundaki adlar).

## Yazılan alanlar

| Yer | Alan | Ne anlatır |
|---|---|---|
| akış | `summary` | Her akışta. Akışın tamamı, en çok iki cümle: kim neyi başlatır, sonunda ne olur. |
| adım (`steps` satırı) | `do` | Her adımda, tek cümle. O adımda ne olur: ne okunur ya da yazılır, ne kontrol edilir, ne gönderilir. |
| dal (`outcomes` altındaki her ad) | `summary` | İsteğe bağlı, tek cümle. Dalın adı ve hata kodu kişinin ne gördüğünü söylemiyorsa yaz (ör. sessiz dal: hata yok ama başka yanıt döner). |

Bu üç alan gözden geçirme kayıtlarını bayatlatmaz ve `nightshift layout verify` bunları kodla karşılaştırmaz. Bu yüzden cümlenin doğruluğunu hiçbir script denetlemez: yalnız kodda okuduğunu yaz.

Örnek:

```yaml
create_plan:
  summary: "Yönetici yeni ücretli plan taslağı açar; plan kümede yoksa ya da aynı adda plan varsa reddedilir, yoksa taslak kaydedilir."
  entry: POST /v1/admin/billing/catalog/plans
  service: CatalogAdminService.create_plan
  steps:
    - {check: "data.slug not in paid_plan_slugs()", raises: "PLAN_SET_CLOSED", do: "Planın adı tanımlı ücretli planlardan biri mi diye bakılır; değilse reddedilir."}
    - {call: "CatalogRepo.plan_by_slug, CatalogRepo.by_key", uses: "infra/database:billing_catalog", do: "Katalogdan aynı adda ya da anahtarda plan var mı diye okunur."}
  outcomes:
    ok: {returns: "PlanOut", test: test_create_plan_opens_draft}
    closed: {error: PLAN_SET_CLOSED, test: eksik, summary: "Kümede olmayan bir plan adı verildi; ekranda hata görünür."}
```

## Adımlar

1. **Durum.** `nightshift layout audit $ARGUMENTS` çalıştır; `açıklama` satırı kaç akışta özet ya da adım cümlesi eksik olduğunu söyler. `git status --short arch/flows` boş değilse dur ve kullanıcıya hangi dosyaların değiştiğini söyle; `flow-diff` commit'lenmemiş her değişikliği karşılaştırır, başka bir değişiklik varsa senin değişikliğin ondan ayrılamaz. Kullanıcı o değişikliği commit'ler ya da "devam" derse devam et. Projenin geri kalanındaki değişiklikler engel değildir. Sonra `nightshift layout reviews $ARGUMENTS --rehash`: eski sürümün yazdığı gözden geçirme kayıtları yeni özete çevrilir, yoksa ilk açıklama onları bayatlatır.
2. **Sırayla, dosya dosya.** `nightshift layout anchor features/$ARGUMENTS` akış dosyalarını ve akış kimliklerini (`<özellik>.<dosya adı>.<anahtar>`) listeler. Her dosya için:
   - Dosyayı aç. Her akış için `nightshift layout flow <kimlik>` (giriş, adımlar, dallar) oku. Adımın ne yaptığı satırdan anlaşılmıyorsa servis metodunu ve adımın `call`'unu kodda oku (bir kat; daha derine yalnız cümle için gerekiyorsa) (`nightshift layout flow` giriş ve servisin dosya:satırını verir). Akışın üstündeki `#` yorum satırı (discover koddaki açıklamadan yazar) iyi bir başlangıçtır; onu `summary`'ye çevir, yorumu sil. Çevirirken yorumdaki bilgiyi kaybetme: belge atıfları (`§ 3`, `docs/...`), sayılar, adlar ve gerekçeler ("…çünkü", "…: yayıma kadar hukuki anlamı yoktur") özete aynen girer. Özete sığmayan gerekçe varsa yorumu silme, yerinde bırak. Dalların ya da adımların yanındaki yorumlara (`# … test adayları`, `# diğer ok adayları`) hiç dokunma.
   - Var olan `do` metinleri discover'ın koddan kopyaladığı açıklamalardır. İngilizce ya da kod dilinde olanları aşağıdaki dil kurallarına göre yeniden yaz. Türkçe ve doğru olan `do`'ya dokunma: biri (kullanıcı ya da önceki `/nightshift:describe`) onu bilerek yazmıştır; yalnız yanlışsa düzelt ve kapanışta hangisini neden değiştirdiğini söyle.
   - Yalnız `summary`, `do` ve dal `summary` alanlarını ekle ya da değiştir; `summary` satırını akışın ilk satırı olarak ekle. Var olan alanların değerine, akışların ve adımların sırasına, test adlarına dokunma. Metni her zaman çift tırnak içinde yaz (iki nokta ve virgül YAML'ı bozmasın); metnin içinde çift tırnak kullanma.
   - Dosya bitince argümansız `nightshift layout flow-diff` çalıştır (son commit'le çalışma ağacını karşılaştırır). Her satır `yalnız açıklama` demeli. `niyet değişti` ya da `adımlar koda eşitlendi` görürsen kendi değişikliğini düzelt (`git diff` neyin kaydığını gösterir) ve tekrar koş; geçmeden sonraki dosyaya geçme.
3. **Kapanış.** `nightshift layout check` (şema hatası yok) ve `nightshift layout audit $ARGUMENTS` (`açıklama` satırı). Kullanıcıya kısa özet ver: kaç akış açıklandı, koddan anlaşılamayıp "kodda X adıyla geçen…" diye bırakılanlar (audit bunları açıklanmış sayar; listesi senin özetindir, kullanıcı ya da sonraki `/nightshift:describe` düzeltir). Commit'leme; kullanıcı ister.

## Dil

- Kısa, günlük Türkçe; edilgen ya da özneli cümle: "Kişinin aboneliği okunur.", "Kişiye onay postası gönderilir.", "Ödeme sağlayıcısına iade isteği gider."
- Kaynağı ve hedefi söyle: neyden okunur (veritabanı tablosu, önbellek, dış servis), nereye yazılır, kime gönderilir. Tablo ya da servis adı anlamayı kolaylaştırıyorsa parantezde ver: "abonelik kaydı (subscriptions) güncellenir".
- Teknik ayrıntıyı (oturum açma, savepoint, kilit) tek kelimeyle geç ya da hiç yazma: "veritabanı işlemi açılır" yeter.
- Koddan çıkaramadığın şeyi uydurma: "kodda `_creating` adıyla geçen hazırlık adımı; ne yaptığını çıkaramadım" yaz.
- Kontrol adımı neyi yasakladığını söyler ("plan kümede değilse reddedilir"); hata kodunu cümleye koyma, satırda zaten var.
- Kod adı yalnız iki yerde: parantezde veri adı (tablo, servis) ve çıkaramadığın adımı söylerken. Hata kodu, sınıf ve metot adı cümleye girmez; satırda zaten var.
- Var olan `do` İngilizce ya da kod diliyse Türkçe cümleye çevrilir; doğru ve Türkçe ise dokunma.
- Belge atıfı (`§ 3`, `docs/x.md`) ve gerekçe, yorumdan ya da var olan metinden geliyorsa korunur; sadelik için silinmez.

## nightshift'in kendi engeli

nightshift'in kuralı, yapısı ya da aracı kullanıcının istediği işi yapmaya izin vermiyorsa, kendi içinde çelişiyorsa ya da yanlış davranıyorsa (projenin kendi hatası değil): işi kurallara uygun yoldan sürdür, sonra `/nightshift:issue` becerisini izle; kullanıcıya "bunu nightshift deposunda issue olarak açayım mı?" diye sor, yalnız evet derse gönder. Kapanışta `nightshift issue list --pending` boş değilse (alt ajanların taslakları) her biri için sor.
