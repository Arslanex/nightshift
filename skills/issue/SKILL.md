---
name: issue
description: nightshift'in kendi kuralı, yapısı ya da aracı kullanıcının verdiği işi yapmaya izin vermiyorsa, kendi içinde çelişiyorsa ya da yanlış davranıyorsa, kullanıcıya "bunu nightshift deposunda issue olarak açayım mı?" diye sorar; evet derse temizlenmiş metinle issue açar. Projenin kendi hatası için değildir.
argument-hint: "[ne oldu, kısaca]"
---
Konu: $ARGUMENTS

nightshift'in deposu herkese açıktır. Bu beceri yalnız **nightshift'in kendisinden** kaynaklanan engeli oraya taşır. Göndermek her zaman kullanıcının kararıdır.

## Ne zaman

Kullanıcının verdiği işi yaparken şunlardan biriyle karşılaştıysan:

| Tür | Ne demek | Örnek |
|---|---|---|
| `eksik` | nightshift'in kuralı ya da yapısı istenen işi yapmaya izin vermiyor | "plan yokken düzeltme görevi açılamıyor"; "guard bu komutu engelliyor ama iş için gerekli"; standart bu klasör düzenini tanımıyor |
| `çelişki` | nightshift'in iki kuralı ya da belgesi birbirini tutmuyor | beceri "X'i çalıştır" diyor, guard X'i engelliyor; README başka, beceri başka şey söylüyor |
| `hata` | nightshift'in bir komutu yanlış davranıyor | çıktı yanlış sayıyor, komut çöküyor, temiz projede uydurma yol öneriyor |
| `öneri` | nightshift'in standardında, komutunda ya da çıktısında daha iyi bir yol var (iş kurallara uygun yoldan bitti) | "standart lib aşamalarının ortak tipleri için yer tanımlamıyor; şu düzen önerilir"; bir kural her projede aynı yanlış pozitifi üretiyor |

**Ayırma ölçütü:** düzeltmesi nightshift'in dosyalarında mı (beceri, ajan, script, standart, guard, belge) yoksa projenin dosyalarında mı? nightshift'inkiyse buraya, projeninkiyse değil. Projenin standarttan sapması nightshift'in eksiği değildir; standardın meşru bir düzeni tanımaması eksiğidir.

**Buraya gelmeyenler:** projenin kendi mimari kusuru (paket sınırı, akış, katman yeri) kullanıcıya önerilir, onaylanırsa plan görevi ya da karar olur; projenin kendi hatası (bir servisteki iş kuralı, eksik test, yanlış akış) projenin planına görevdir (`nightshift plan add` ya da `/nightshift:shape`). Kullanıcının kendi kararı ya da tercihi de değildir. Emin değilsen gönderme; kullanıcıya iki ihtimali söyle.

## Adımlar

1. **Önce işe devam et.** Engeli aşmanın nightshift kurallarına uygun bir yolu varsa (zahmetli olsa da) onu kullan ve kullanıcıya söyle; yolun zahmetli olması `eksik` türünde bir issue olabilir ama işin yerine geçmez. Kuralı aşmak için guard'ı ya da kayıt dosyalarını elle değiştirme.
2. **Taslak yaz.** Gövdeyi şu bölümlerle yaz; her bölüm kısa ve somut:
   ```
   ## Ne istendi
   <kullanıcının işi, genel haliyle: "bir özelliğin akışlarını gözden geçirirken düzeltme görevi açmak">
   ## Ne engelledi
   <nightshift'in hangi kuralı, komutu ya da dosyası; nightshift'in mesajı aynen, ama içindeki proje yolu, kod ve veri çıkarılmış>
   ## Beklenen
   <nightshift'in ne yapmasını beklerdin>
   ## Yeniden üretme
   <genel adımlar; proje adı, kod ya da veri olmadan>
   ## Öneri
   <varsa: hangi kural ya da dosya nasıl değişmeli>
   ```
   ```bash
   nightshift issue draft --kind <eksik|çelişki|hata|öneri> --title "<kısa başlık>" --where "<nightshift'te nerede: ör. skills/health/SKILL.md adım 5>" --body "<gövde>"
   ```
   Türkçe yaz. Uzun gövde için dosyaya yaz ve `--body-file` ver. Taslak `.claude/nightshift/issues/I-xxxx.json` olarak kalır; kimlik çıktıda yazar. Alt ajansan (writer, tester, reviewer, deployer) `--by <rolün>` ekle ve burada dur; 3–6. adımlar yalnız ana oturumundur: taslağı raporunda tek satırla belirt ("nightshift issue taslağı: I-0003"); göstermek ve göndermek ana oturumun işidir.
3. **Göster.** `nightshift issue show <kimlik>`. Çıktı gönderilecek metnin tamamıdır: temizleyicinin neyi çıkardığını ve benzer açık issue'ları da listeler. Metni kullanıcıya olduğu gibi göster; özetleme.
4. **Sor** (`AskUserQuestion`), tek soru:
   - Soru: "Bunu nightshift deposunda issue olarak açayım mı? Herkese açıktır, <hesap> GitHub hesabınla görünür; sonradan düzenlenebilir ama başkaları görmüş olabilir." (`show` çıktısındaki hesap adı). Yorum seçeneği de aynı şekilde herkese açık yazmadır.
   - Seçenekler: "Aç" · benzer issue varsa "#<no>'ya yorum olarak ekle" · "Açma".
   - Yalnız açık bir seçim onaydır ("Aç" ya da yorum seçeneği). "Olur herhalde", "sonra bakarız" gibi cevaplar onay değildir: gönderme, taslak bekler.
   - Kullanıcı metinde değişiklik isterse taslağı yeniden yaz (`nightshift issue draft`), eskisini bırak (`nightshift issue drop <eski>`), yeni taslağı yeniden göster ve yeniden sor.
5. **Gönder ya da bırak.**
   - "Aç": `nightshift issue send <kimlik>`; yorumsa `nightshift issue send <kimlik> --comment <no>`. Çıkan adresi kullanıcıya ver.
   - "Açma": `nightshift issue drop <kimlik>`.
   - `send` başarısız olursa (ağ, `gh` yok, giriş yok) taslak gönderilmemiş olarak kalır; nedeni ve metni kullanıcıya ver, sonra yeniden sor ya da bırak.
   - `send` yalnız `show` ile gösterilmiş ve o andan beri değişmemiş metni gönderir; reddederse yeniden göster ve yeniden sor. Kullanıcının o andaki cevabı olmadan `send` çalıştırma; önceki bir "evet" yeni taslağı kapsamaz.
6. **Bekleyen taslaklar (ana oturum).** Kullanıcının verdiği işin sonunda `nightshift issue list --pending` boş değilse (alt ajanların taslakları dahil) her biri için 3–5. adımları uygula.

## Gizlilik

- Temizleyici proje yolunu ve adını, ev dizinini, git uzak adresini, e-postaları, gizli anahtar biçimlerini, IP adreslerini, nightshift'te geçmeyen kod adlarını ve dosya yollarını çıkarır. Bu bir güvenlik ağıdır, izin değil: sade kelimeleri ("fatura", "bordro"), tireli ürün adlarını ve müşteri adlarını tanıyamaz. Gövdeye kod parçası, veri, müşteri ya da ürün bilgisi yazma; `show` çıktısını göndermeden önce bu gözle oku.
- nightshift deposuna `gh issue create`, `gh issue comment` ya da `gh api …/issues` ile doğrudan yazılmaz; guard engeller. Tek yol `nightshift issue send`.
- Issue makinede `gh`'ye giriş yapmış hesapla açılır. `gh` yoksa ya da giriş yapılmamışsa `send` söyler; o zaman metni kullanıcıya ver, isterse elle açar.

## Sıklık

- Aynı engel için bir oturumda bir kez sor. Kullanıcı "açma" dediyse aynı engeli o oturumda yeniden önerme.
- Kullanıcı "bunları bana sorma" derse oturumun geri kalanında taslak yazma ve sorma; bekleyenleri `nightshift issue drop` ile bırak.
- Soru kullanıcının işini bölmesin: işin ortasında değil, bir adım bittiğinde ya da işin sonunda sor.
