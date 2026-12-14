---
name: shape
description: Bir isteği kod yazmadan önce şekillendirir: soruları doğru sırayla sorar, ürünü ya da özelliği tanımlar, fazlara böler, kullanıcının onayını alır. Yeni ürün ve var olan projeye özellik için. İstek metnini argüman olarak alır.
argument-hint: <istek>
disable-model-invocation: true
---
İstek: $ARGUMENTS

Kullanıcıyla konuşan tek sen varsın (bağlama hakim göz). İkinci göz `nightshift:outsider` alt ajanıdır: yalnız ona verdiğin belgeleri görür. Şekillendirmede kod yazılmaz; çıktı onaylı bir tanım, kurulum ve ilk fazın planıdır (sonraki fazların görevleri faz hazırlığında yazılır). Yürütme `/nightshift:start` ile yapılır.

## 0. Hangi yol?

- `arch/product.md` yoksa ve proje boşsa: **Yol A (yeni ürün)**.
- Kod var ama `arch/` yoksa: önce `/nightshift:discover` öner; keşif bitmeden şekillendirme yapma.
- `arch/` var ama `arch/product.md` yoksa (keşifle bağlanmış proje): önce **Bağlama** adımı, sonra Yol B.
- İkisi de varsa: **Yol B (var olan ürüne değişiklik)**.

## Kullanıcıyla konuşma kuralları (her iki yolda)

- **Önce anladığını söyle.** İsteği çözüm önermeden tek paragrafta özetle ("Şunu anladım: …; doğru mu?"). Onaylanmadan soru turuna geçme.
- **Soru bir karardır.** Her soru şunu taşır: neye karar veriliyor (tek cümle, günlük dille), 2–4 seçenek, önerdiğin seçenek başta ve tek cümle gerekçesi, sonradan değiştirmenin bedeli ("sonradan değişir" / "sonradan değiştirmesi pahalı"). `AskUserQuestion` kullan; her soruda "bilmiyorum, sen karar ver" geçerli bir cevaptır: önerini uygula ve varsayım olarak kaydet.
- **Soru bütçesi.** Yol A şekillendirmesi (aşama 1–5): en çok 5 tur, tur başına 4, toplam 20 (ayrıntı ve bütçe dışı kalanlar Yol A başında). Bağlama, Yol B ve faz hazırlığı: adımda yazan tur (tur başına en çok 4 soru). Tur bitince kalan geri alınır belirsizlikleri sen kapat (varsayım) ve onay anında listele.
- **Teknik terimle sorma, sonucuyla sor.** "Tenant modeli?" değil: "Aynı şirketten birkaç kişi aynı veriyi görecek mi?" "RBAC?" değil: "Herkes her şeyi yapabilir mi, yoksa yönetici ve üye farklı mı?"
- **Şunları asla kullanıcıya sorma:** çerçeve, veritabanı, şema, dosya yapısı; süre ve efor tahmini; kodun ya da `arch/`'ın zaten cevapladığı şey; aynı soruyu ikinci kez; önerisi olmayan açık uçlu soru.
- **Kullanıcının fikrini sorgusuz kabul etme.** Riskini ve bir alternatifini bir kez, kısa söyle; karar onundur. Kararı reddedilen seçenekle birlikte kaydet. Aynı itirazı tekrarlama.
- **Geri alınır belirsizlikte varsay, geri alınmazda sor.** Geri alınmaz: kimin hangi veriyi gördüğü, giriş yöntemi, para ve abonelik, silinen verinin akıbeti, yasal yükümlülük, dışarı açılan sözleşme (API, şema). Bunlarda tahmin yürütme. Yığın ve sağlayıcı önerilerin (veritabanı, barındırma, kimlik sağlayıcı, ödeme ve e-posta gibi dış sağlayıcılar) kullanıcıya teknik soru olarak sorulmaz ama `reversible: false` yazılır ve onay anında tek tek gösterilir. Backend'de "kimin hangi veriyi gördüğü" cevabı kiracı modeli kararıdır ve makinenin okuduğu satırla yazılır: `{subject: tenancy, choice: single|multi, reversible: false}` (RLS denetimi ve iskeletin RLS testi bunu okur).
- **Kararların yeri:** `arch/decisions.yaml`. Her kayıt: kimlik (`id: D-0001`, dosyadaki en büyük numaranın bir fazlası), karar, gerekçe, reddedilen seçenek, `reversible: true|false`, varsayımsa `assumption: true`. Geri alınmaz karar varsayım kalırsa faz planı onaylanmaz (`nightshift plan approve` reddeder): onu kullanıcıya sor. Karar değişirse eskisini silme: `status: superseded`, `superseded_by` ve bağlı `packages` ile bırak, yenisini ekle (`plan check` temizlik görevi önerir). Yalnız kullanıcının onayladığı ve senin varsayım diye işaretlediğin kararlar yazılır.
- **Sunarken düz konuş.** Plan şu üç satırla anlatılır: fazın amacı, sonunda kullanıcının yapabileceği şey, bilerek dışarıda bırakılan. İç terim (katman, paket, akış dosyası) yalnız kullanıcı sorarsa.

## Yol A: yeni ürün

Aşama 1–6 şekillendirmedir, kod yazılmaz; 7 kurulum; 8 her faz etkinleşmeden önce yinelenir ("Faz hazırlığı"). Git deposu yoksa önce `git init` (`nightshift layout check` ve `layout reqs` git deposu ister). **Taslaklar dosyadadır:** `arch/product.md`, `arch/requirements.yaml`, `arch/data.yaml`, `arch/decisions.yaml` onaydan önce doğrudan yazılır, commit edilmez; bağlam sıkışırsa kaldığın yeri dosyalardan oku (`nightshift layout reqs`), konuşmadan değil. Onay, kurulumdaki commit ve `plan approve` kaydıdır. Biçimler: [arch-files.md](../../docs/arch-files.md#archrequirementsyaml).

**Soru bütçesi (aşama 1–5): en çok 5 tur, tur başına en çok 4 soru, toplam en çok 20.** Tur planı: Tur 1 sorun ve roller · Tur 2 özellikler ve kanallar · Tur 3 veri, gizlilik, temel öneriler · Tur 4 sektör karşılaştırmasının kararları (aşama 2 atlanırsa boş) · Tur 5 taze göz ve denetim bulgularından yalnız geri alınmazlar, toplu. Bir turda sorulacak konu dörtten çoksa en geri alınmazları sor, kalanını öneri olarak anlat ("böyle varsaydım, itirazın var mı?"); öneri soru sayılmaz. Kalan geri alınır belirsizlik varsayım olur ve onayda listelenir. Geri alınmaz konu bütçe dolunca varsayıma dönmez: `status: open` karar olarak kalır ve onay anında sorulur (açık geri alınmaz karar varken `nightshift plan approve` reddeder). Onay ekranının kendi soruları (durak, onay isteyen alanlar) ve her fazın davranış turu bütçenin dışındadır.

### Aşama 1. Anlama (Tur 1–3)

1. **Özetle ve onaylat** ("Şunu anladım: …; doğru mu?").
2. **İki göz ayrı ayrı soru üretir.** Sen alan bilgisinden ve bilinen tuzaklardan soru listesi çıkar; aynı anda `nightshift:outsider`'a yalnız onaylı özet paragrafını ver. İki listeyi birleştir, tekrarları at, geri alınır olanları varsayıma çevir.
3. **Tur 1, sorun ve roller:** kim, hangi sorunu yaşıyor, bugün nasıl çözüyor; işe yaradığını neyden anlayacağız (tek ölçü); iştah (gün, hafta, ay); kapsam dışı. Kimler kullanıyor, kim neyi görür, sonucuyla ("Değerlendirici başkasının puanını görsün mü?"); hesap yapısı; hesaplar nasıl açılır (davet, kayıt, ilk yönetici). Roller `requirements.yaml` `actors`'a, kim-neyi-görür cevabı kiracı kararına (konuşma kuralları) gider.
4. **Tur 2, özellikler ve kanallar (genişlik):** bütün özellikleri say; her biri için **özellik kartı** (amaç, kullanan, slug: feature paketinin adı, küçük harf; bağlı olduğu özellik). Kartın çoğunu anlatılandan sen doldur, yalnız boş kalanı sor. Her varlık için yetenek kontrolü: oluştur, düzenle, sil, **listele, ara, dışa aktar, özet**; **dönemsellik** ("başvuru dönemi var mı, kapanınca ne olur?"). Kanallar: web, mobil, yönetim ekranı, dış API, webhook; **bildirimler: olay → alıcı → kanal → metni kim düzenler**. İlk kullanılabilir sürümde olmazsa olmaz tek iş ve bilerek sonraya kalanlar bu turda kesinleşir. Davranış ayrıntısı (dal, hata, sınır) sorma: faz hazırlığında sorulur.
5. **Tur 3, veri, gizlilik ve temel öneriler:** veri ve gizlilik sonucuyla ("Reddedilen öğrencinin gelir belgesi ne zaman silinsin?", "Bir hesap silinince başvuruları ne olsun?") → kararlar `subject: retention:<varlık>` ve `delete:<varlık>`. Temel kararlar (giriş yöntemi, platform, hesap ve ekip yapısı, gelir) soru değil **önerdir**: sonucuyla anlat, onaylat; kimlik, ödeme, e-posta gibi ürünü farklılaştırmayan parçalar için hazır servis öner. İşletme (ölçek, yedek, dil, saat dilimi, dağıtım senaryosu: aşağıda "Dağıtım senaryosu") öneridir; yalnız geri alınmazı sor.
6. **Sistem haritası** (soru turu değil): Tur 2–3'ten sistemi çıkar ve düz dille göster: uygulamalar (API, web, mobil), süreçler (istekleri karşılayan API, arka plan işçisi, zamanlanmış iş), dış kaynaklar (veritabanı, e-posta, dosya deposu, ödeme) ve hangi sürecin hangisini kullandığı; ortak altyapı, ortak kütüphane ve veri sahipliği ("Üç özellik de e-posta gönderiyor: tek e-posta paketi"). Her dış kaynak onaylanan bir karara bağlanır. Bu bir tahmindir; öyle söyle. Harita kurulumda dosyaya yazılır.
7. **Ara durak:** "Şimdiye kadar anladığım" tek paragraf; onay değil, düzeltme fırsatı.
8. **`arch/product.md` yaz** (Türkçe, düz dil, bir sayfayı geçmesin). Başlıklar sabit: `Ürün` (tek paragraf) · `Kim için, hangi sorun` · `Başarı ölçüsü` · `İştah` · `Kapsam dışı` · `Özellikler` (kart başına: amaç, kullanan, slug, bağlı olduğu özellik, varsa kaynak; faz ve yetenek kartta yazılmaz: yetenekler FR'dedir, fazları FR'lerin `phase`'i) · `Ekranlar` (frontend varsa düz liste; rol adları `actors`'tan) · `Temel kararlar` (her biri "geri alınmaz/geri alınır") · `En riskli varsayım` · `Neden başarısız olabilir` (üç madde) · `Fazlar` (kimlik ve başlık: `P1 İlk kullanılabilir sürüm`; aşama 4'te taslak amaç ve durak notu satırın sonuna eklenir, kurulumda `plan phase --goal`'a taşınınca silinir) · `Varsayımlar` · `Sözlük`.

### Aşama 2. Sektör karşılaştırması (isteğe bağlı)

Aynı işi yapan üç yaşayan ürünün ve konunun yasal standartlarının kaynaklı listesi: masa bedelini (herkeste olan) ve karar adaylarını gösterir. Ağ gerekir.

1. **Sor** (Tur 4'ün ilk sorusu): "Aynı işi yapan üç ürünü ve yasal standartları kaynağıyla tarayayım mı? Birkaç dakika sürer." Hayır derse ya da ağ yoksa atla: `{subject: research, choice: skipped, reversible: true, why: "<kullanıcı istemedi | ağ yok>"}`; Tur 4 biter.
2. **`nightshift:scout` çağır.** Mesaja yalnız şunları yaz: ürünün tek paragraflık özeti (kişi, şirket ve proje adı çıkarılmış), roller (`actors`), özellik kartlarının adları, kullanılacağı ülke ve bugünün tarihi. Kod, dosya yolu, konuşma verme.
3. **Doğrulat.** Scout'un YAML bloğunu değiştirmeden tek komutla standart girdiden ver: `nightshift shape verify-sources - <<'NS_SOURCES'` … `NS_SOURCES` (dosya yazma; silinecek bir şey kalmaz). Çıktı masa bedelini ve karar adaylarını kanıtıyla (iddia, bağlantı, alıntı) verir; dosyayı açma, satırları elle sayma. Çıktıdaki `uyarı:` satırlarını (üç ürün yok, bir ürün hiç doğrulanmadı) kullanıcıya söyle.
4. **Masa bedeli:** kartlarda olmayanı karta **öner** (soru değil); kabul edilen kartın sonuna çıktıdaki kanıtla `Kaynak: <bağlantı> "<alıntı>"`. Yasal satır ilgili kararın (`retention:`, `delete:` …) `why` alanına girer.
5. **Tur 4'ün kalanı:** karar adaylarından en çok 3 soru, her biri iştaha etkisiyle ("MVP'yi yaklaşık bir hafta büyütür"); kalanı varsayım listesine. Cevap karta ya da kararın `why`'ına kaynağıyla girer. "Üründe yok" deme, "kaynakta görülmedi" de; davranış örnek alınır, marka ve arayüz metni alınmaz.

### Aşama 3. Ayrıntılandırma (sen çıkarırsın, soru yok)

1. **FR'ler** (`arch/requirements.yaml` `requirements`): her yetenek bir FR (`does` kullanıcıya gösterilen düz cümledir); durum geçişleri birer FR (`writes: [başvuru.status=submitted]`); bildirimler `actor: system` FR'si (`trigger: "event:…"` ya da `"schedule:…"`); metni düzenlenebilen bildirimde şablon varlığı ve onu düzenleyen FR; `scope: assigned` kullanan rol için atamayı yazan FR; kişisel veriye dokunan her FR'de `scope`; dış kaynak ihtiyacı `uses: [mail|storage|…]`. Hesabı açan yol: `user.role` enum'u varsa her insan rolü bir FR'nin `writes`'ında `user.role=<rol>` olarak geçer.
2. **Veri** (`arch/data.yaml`): varlıklar, alanlar, ilişkiler (`on_delete`, Tur 3'ün silme kararından), tekillik, sahip (`feature`); kişisel ya da role göre görünürlüğü kısıtlı alan `pii: true`; ilerideki fazların varlıkları da. Çoklu belge kendi varlığıdır (dosyanın kendisi depoda).
3. **Ortak iş kuralları** `rules`'a (`R-0001`); kullanan FR'ler `rules: [R-0001]` ile anar.
4. **Kapı:** `nightshift layout check` (RQ ve DM kodları; manifest olmadan da koşar). Bulguyu taslakta düzelt. Kullanıcının cevabını bekleyen hata (ör. açık saklama kararı yüzünden "saklama kararı yok") Tur 5'e ya da onaya kadar kalabilir; öteki RQ ve DM hataları sıfırlanır.

### Aşama 4. Mimari eşleme ve fazlama

1. **Paketler:** özellik → features; dış kaynak → infra; ortak kural → lib adayı; kanal → interface; `system` FR'leri → worker. Bağımlılık sırası döngüsüz.
2. **Fazlar** ("Faz kuralları"): P0 yürüyen iskelet; P1 ilk kullanılabilir sürüm; sonrakiler durak ve büyüklükle. Her FR'ye `phase` yaz. Büyüklüğün vekili faz başına FR sayısıdır: `nightshift layout reqs` en sonda `fazlar: P1 14 FR · …` satırını verir (elle sayma).
   - **Faz 0, yürüyen iskelet:** Faz 1 akışının en ince uçtan uca hâli; gerçek giriş, gerçek veri ayrımı, test ve dağıtım hattıyla. Servisi olan projede Faz 0 faz çıkışının ortam kapısını da kurar: `arch/architecture.yaml` `tests.env` (`--kind arch` görevi, servis betiği yazıldıktan sonra; sql'de `migrate` adımı `alembic check` ile biter). Yatay "önce bütün altyapı" fazı kurma.
   - **Faz 1, ilk kullanılabilir sürüm:** tek kullanıcı tipinin tek sorununu uçtan uca çözen çekirdek akış ve sonraya bırakılmayan öteki iş. En riskli varsayımı bu faz sınar.
3. Her fazın amacı kullanıcı cümlesiyle ("bir kullanıcı çalışan sistemde şunu yapabiliyor"); `arch/product.md` `Fazlar` satırına taslak olarak yaz. Kontrol ve yayın durağı sorusu onayda sorulur.
4. **Kapı:** `nightshift layout check` (RQ faz sırası: ref hedefi önce gelir). Paket ve sistem harita kuralları kurulumdan sonra koşar.

### Aşama 5. Taze göz, bir kez

`nightshift:outsider`'a üç dosyanın yolunu ver: `arch/product.md`, `arch/requirements.yaml`, `arch/data.yaml`. Bulguları sen ayıkla: dosyada düzeltilecek olanı düzelt ve `nightshift layout check`'i yeniden koş; geri alınır olanı varsayım yap; yalnız `[geri alınmaz]` olanları Tur 5'e (en çok 4) götür. İkinci tur yok.

### Aşama 6. Onay

`nightshift layout reqs` onay ekranının ham bilgisini verir (rol başına yetenekler fazıyla, veri özeti, kişisel veriyi kim görür, geri alınmaz ve açık kararlar, varsayımlar); dosyaları elle okuyup derleme. Kullanıcıya düz dille yaz, kimlik ve YAML gösterme:
- ürün paragrafı;
- **role göre "kim ne yapabilir"**, sürüm sürüm: "Öğrenci (ilk sürüm): başvuru oluşturur, belge yükler, gönderir · (sonra): sonucu görür";
- fazlar: amaç, sonunda yapabileceği, bilerek dışarıda kalan;
- veri özeti: "Başvuru öğrenciye ait; öğrenci silinirse başvuru kalır; gelir belgesi dönem bitince 6 ay sonra silinir";
- kim neyi göremez ("Değerlendirici yalnız kendine atanan başvuruyu görür");
- geri alınmaz kararlar ve yığın önerileri tek tek; açık kararlar soru olarak; varsayımlar listesi;
- kontrol ve yayın durağı sorusu ("Faz neyi ayırır");
- **neyi ne zaman onaylayacağı:** "Şimdi kapsamı onaylıyorsun. İlk fazın görevlerini kurulumda görürsün; sonraki fazların görevleri faz başında yazılır: ister sana gösteririm, ister kapsam onayıyla gece kendiliğinden hazırlanır."

Onaylananın kaydından `assumption` alanını kaldır, onaylanmayan geri alınmazı `status: open` bırak (alanlar: "Kararların yeri"). Onaydan önce hiçbir komut dosya yazmaz (taslak dosyalar dışında).

### Aşama 7. Kurulum (onaydan sonra)

1. `nightshift layout init backend --profile <sql|nosql>` (profil onaylanan veri kararından gelir; verilmezse komut durur) ya da `nightshift layout init frontend`. Kodu olan projede init çalışmaz; o proje `/nightshift:discover` ile bağlanır. `arch/architecture.yaml`'da `inventory` yalnız Faz 0–1'in paketlerini taşır, sonraki fazların paketleri `planned:` bloğuna yazılır (`planned: {infra: [mail], features: [calendar]}`). Veri sahipliği `arch/data.yaml`'dadır (init'in yazdığı boş `owns: {}`'a satır ekleme). Planlı paketin kodu ve klasörü açılmaz: görevi gelince `nightshift layout scaffold` onu envantere taşır. Planlı paket tahmindir; yanlış çıkarsa satırı değiştir ve kullanıcıya tek karar olarak götür.
2. Sistem haritasını yaz: `arch/system.yaml` `apps` (uygulama başına `{standard, dir}`; kodu henüz olmayan frontend de yazılır, `ownership` ve `deploy-init` onu buradan alır) ve `processes` (süreç başına `{app, runs: [<paket ya da klasör>], calls: [<süreç>]}`; HTTP süreci `api`, işçi `worker`) ([arch-files.md](../../docs/arch-files.md#archsystemyaml)). Dış kaynak başına `nightshift layout resource add <ad> --kind <tür> --via <infra paketi> --env <bağlantı anahtarı> --decision <D-xxxx>`; FR'lerin `uses`'u bu adları anar. Sonra `nightshift layout map` (Mermaid) kullanıcıya; `SY` hatalarını temizle (kodu henüz olmayan sürecin `SY` uyarısı beklenir).
3. Init bağımlılık dosyası ya da `.gitignore` yok derse araç zincirini kur: onaylanan yığınla `pyproject.toml` (test aracı dahil) ve `.gitignore` yaz, kurulumu (ör. `uv sync`) kullanıcının onayıyla yap, `arch/architecture.yaml` `tests.run`'ı o araçla düzelt; test komutu koşmuyorsa tester hiçbir kapıyı geçemez.
4. `nightshift layout ownership --write` (alanlar, kural dosyası, lint ve test kapıları; çıktıyı kullanıcıya göster); `nightshift layout check` hatasız (RQ, DM, yerleşim, SY). Taze kurulumda uyarılar beklenir: kodu henüz olmayan süreç, kaynak ve planlı varlık (kod yazıldıkça kalkar).
5. `nightshift plan init`; bütün fazları `nightshift plan phase P<n> --title … --goal "<product.md'deki taslak amaç>"` ile aç (P0 `--activate`) ve product.md `Fazlar` satırlarında yalnız kimlik ve başlığı bırak. FR'si olan fazda `--exit` yazılmaz (reddedilir): çıkış FR'lerini karşılayan akışlardan türer. FR'si olmayan faz (ör. yalnız iskelet olan P0) çıkış akışını `--exit <akış kimliği>` ile alır; çıkışsız faz görevleri bitince sınanmadan kapanır.
6. P0'ın hazırlığı ("Faz hazırlığı"); kullanıcıya görev başına tek satır.
7. Commit (şekillendirme dosyaları, manifest, harita, plan); kapsam onayı bu commit'i anar.
8. Plan onayı ("Faz kuralları" → "Plan onayı"): P0 görevleriyle, sonraki fazlar kapsamıyla.

## Dağıtım senaryosu

Nerede ve nasıl çalışacağı bir temel karardır; Yol A'da Tur 3'ün temel kararlarına, Bağlama'da 4. adıma girer, Yol B'de yalnız istek dağıtıma dokunuyorsa sorulur. `nightshift layout deploy` bloğun durumunu, var olan dosyalardan tahmini ve taşıma önerilerini verir; standart eklentinin `standards/deploy/README.md` dosyasındadır.

- **Soru (sonucuyla):** "Canlıya çıkmadan önce değişiklikleri deneyeceğin ayrı bir ortam olacak mı?" Seçenekler: tek ortam, her yerde aynı docker dosyası (`single`); bilgisayarında doğrudan çalışır, sunucuda docker (`local-prod`); canlıdan önce bir deneme sunucusu, staging (`staged`). Öneri: ilk sürüm ve tek geliştiricide `local-prod`; ödeme, müşteri verisi ya da birden çok kişi canlıya çıkarıyorsa `staged`. Var olan projede tahmini öner.
- **Önden ne var:** "Site doğrudan sunucudan mı açılacak (nginx), Cloudflare tüneli arkasında mı, ikisi birden mi?" ve izleme (metrik, log panoları) isteniyor mu. Bilinmiyorsa nginx'i öner, tüneli ve izlemeyi sonraya bırak (sonradan eklenir).
- **Sonradan değişir mi:** büyümek (single → local-prod → staged, QA eklemek) dosya eklemektir, geri alınabilir; yalnız single'dan çıkarken tek docker dosyası ikiye bölünür.
- **Onaydan sonra:** `nightshift layout deploy-init <senaryo> [--edge ...] [--monitoring] --dry-run` ile ne yazılacağını göster, onayla yaz. Kararı `arch/decisions.yaml`'a kaydet (senaryo, gerekçe, reddedilen seçenek, `reversible: true`). Var olan projede taşıma önerileri ve doldurulacak iskeletler (`…`) `nightshift:deployer` görevleridir; taşımalar ilk görev olur, çünkü blok yazılınca yerinde olmayan dosya `nightshift layout check` hatasıdır (P2). Ortam kapısının biçimi: [plan advance](../../docs/commands/plan.md#nightshift-plan-advance).
- Senaryoyu büyütmek de aynı karardır: yeniden sor, `deploy-init` ile yaz, kaydet. Deployer senaryoyu değiştirmez.

## Bağlama: keşifle gelen projede bir kez

Keşif yapıyı çıkarır, ürünü çıkarmaz. İlk istekten önce bu adım bir kez yapılır; amaç var olanı yeniden tasarlamak değil, yazıya dökmektir. İsteği bekletme: adım kısa tutulur, istek hemen ardından Yol B'den geçer.

1. **Risk alanları.** `.claude/ownership.yaml` yoksa `nightshift layout ownership --write` taslağı yazar (keşif bunu kendisi yapar). Taslak, hassas paketleri ad ve katmandan tahmin eder. Kullanıcıya düz dille göster: "Şu bölümlere dokunan iş senin onayını ister: …; şunlar yalnız incelemeden geçer: …. Eksik ya da fazla var mı?" Düzeltmeyi dosyaya yaz. `nightshift unowned` hiçbir alana girmeyen dosyaları verir; kök yapılandırma, CI ve dağıtım dosyalarını hangi alana koyacağını sor.
2. **Özellik haritası.** `nightshift layout anchor` özellikleri, verilerini ve bağlantılarını verir. Her özellik için özellik kartını koddan sen doldur (amaç, kullanan, slug, bağlı olduğu özellik); kullanıcıya yalnız amaç satırlarını toplu göster ve yanlışı düzelttir. Özellik başına soru sorma.
3. **Ürün belgesi.** `arch/product.md`'yi aynı başlıklarla yaz. Koddan çıkmayanı tek turda sor (en çok 4 soru): kim için ve hangi sorun, başarı ölçüsü, bilerek yapılmayanlar, sıradaki yön. `Fazlar` bölümüne geçmişi yazma: "bugünkü durum" tek satır, ardından sıradaki fazın kimliği ve başlığı (amacı planda).
4. **Dış kaynaklar.** kaynak kaydı (`arch/system.yaml` varsa `resources` bölümü, yoksa `arch/resources.yaml`) yoksa `nightshift layout system` kaynak olabilecek infra paketlerini ve koddaki ortam anahtarlarını listeler; kaydı bundan yaz, türü ve hangi anahtarın hangi kaynağa ait olduğunu koddan çıkar, kullanıcıya "proje şunlarla konuşuyor: …; eksik ya da artık kullanılmayan var mı?" diye tek soruda göster, onaylananı yaz. Kullanılmayan kaynağı `status: removed` ve kararıyla yaz; `RS` uyarısı temizlik görevini gösterir.
5. **Dağıtım.** `nightshift layout check` P0 uyarısı veriyorsa (deploy/ var, senaryo yazılı değil) "Dağıtım senaryosu" adımını yap; tahmini ve taşıma önerilerini düz dille göster ("Dosyaların çoğu yerinde; nginx ayarları ve veritabanı betikleri başka klasöre taşınacak, seed verisi kök klasöre çıkacak").
6. **Veri modeli.** Proje sql ise ve `arch/data.yaml` yoksa ya da alansızsa `nightshift layout draft --data` taslağı basar. Yorumlu satırları (okunamayan alan, desteklenmeyen `on_delete`) koda bakıp sen tamamla. Kullanıcıya YAML gösterme, düz dille özetle: "Kodda şu kayıtlar var: başvuru (öğrenci, dönem, durum: taslak/gönderildi), öğrenci (e-posta, tekil) …; kişisel veri hangileri?" Kişisel veri denenleri `pii: true` yap; sahibi boş kalan varlığın sahibini koddan çıkar, çıkmıyorsa sor. Onaylananı Write ile `arch/data.yaml`'a yaz (çıktıyı dosyaya yönlendirme), sonra `architecture.yaml`'da `owns` varsa `nightshift layout migrate` (sahiplik tek yere iner) ve `nightshift layout data-diff` temiz.
7. **Eski kararlar.** `arch/decisions.yaml` keşiften yalnız keşif cevaplarıyla gelir. Koddan görünen geri alınmaz kararları (giriş yöntemi, veriyi kim görür, hesap ve ekip yapısı, para) birer cümleyle listele: "Kod şunu yapıyor: …; bu bilinçli bir karar mı?" Kullanıcının onayladığını gerekçesiyle kaydet; "bilmiyorum" denen yazılmaz.
8. **Onay.** Belgeyi, risk alanlarını ve veri modelini kullanıcı onaylar. Var olan akışların doğruluğu burada sorulmaz: `/nightshift:health` özellik özellik geçer. Taze göz bu adımda çağrılmaz; ilk yüksek riskli özellikte çağrılır.

## Faz hazırlığı ve özellik tasarımı (Yol A aşama 8; her faz etkinleşmeden önce)

Fazın görevleri faz başında yazılır, baştan değil: önceki fazdan öğrenilen yeni bilgi böyle girer. Yeni özellik, riski düşük görünse de bu adımı atlamaz. Kapsam onaylı faz gece de hazırlanabilir; o zaman soru sorulmaz ve durma kuralları `/nightshift:start` plan.md döngüsündedir.

1. **Önceki fazı oku** (P0'da yok). `.claude/plan/archive/P<n-1>.summary.md` kapanış bölümü (karşılanan FR'ler, veri farkı, plan değişiklikleri, sonraki faza taşınanlar). Bayat FR, varlık ya da özellik kartı varsa düzelt ve kullanıcıya söyle. Fazın FR'leri ve dokundukları varlıklar: `nightshift layout reqs --phase P<n>`.
2. **Davranış turu** (özellik başına, en çok 4 soru): nasıl başlar, kullanıcı ne alır, boşken, hata olunca, sınır aşılınca, yetkisi olmayan denerse ne olur. Cevaplardan dalları çıkar, "şu durumda şu olur" diye düz dille göster, onaylat. YAML gösterme.
3. **Dış kaynak gerekiyor mu?** Özellik yeni bir dış kaynak istiyorsa akıştan önce: kararı yaz (sağlayıcı seçimi geri alınmazsa tek soru), sonra `nightshift layout resource add <ad> --kind .. --via .. --env .. --decision <D-xxxx>`. Kaynağı kaldıran değişiklik satırı `status: removed` yapar ve kaldırma kararının `resources` alanına kaynağı yazar.
4. **Akışları yaz:** `arch/flows/<özellik>/<kavram>.yaml` (kavram = servisin yazılacağı alt paket; tek servisli özellikte `<özellik>/<özellik>.yaml`; iç içe alt pakette klasör açılmaz, ad noktayla birleşir: `<özellik>/<kavram>.<alt>.yaml`; dosyada noktasız kısa ad, en çok 12 akış; kimlik `<özellik>.<kavram>.<ad>`). Her akışta `intent`, giriş, adımlar, dallar, her dalın testi ve **`satisfies: [FR-…]`** (requirements.yaml varsa; fazın çıkışı buradan türer). Kapı: `nightshift layout check` (F ve RQ).
5. **Yapıyı sen çıkar:** hangi planlı paket şimdi açılacak, taslak hâlâ doğru mu, yeni paket gerekiyor mu. Kullanıcıya yalnız geri alınmaz olanı sor. Sapma varsa `planned` satırlarını ve `arch/data.yaml`'ı güncelle (yeni varlık, alan ya da tablo kullanıcıya tek karar).
6. **Risk yüksekse** (müşteri verisi, ödeme, yetki, şema): özellik tanımını `nightshift:outsider`'a ver, geri dönüş planını yaz, kod öncesi açık onay al.
7. **Görevler**, şu sırayla ve araçtan (elle çıkarma): `nightshift layout data-diff --phase P<n>` eksikleri (veri görevi, önce); açılacak planlı paketler (`--kind arch`; scaffold `arch/architecture.yaml`'ı değiştirir; kapsam onaylı fazda yalnız onaylı commit'te `planned:`'da duran paket kapsam içidir); `nightshift layout plan <akış>` eksikleri. Paketi açan mimari görevi, o pakete dokunan akış görevine `--after` ile bağla (akışsız görev ancak böyle kapsam içi olur). Alttan üste, her görev tek pakete dokunur; ayrıntı `/nightshift:start` plan.md "Faz planlama".
8. **Kapı:** `nightshift plan check P<n>`: fazın her FR'si bir görevin akışında `satisfies` ile var olmalı; eksik FR onaydan önce hatadır. Kalan FR'ler ve görevleri: `nightshift plan tasks P<n> --reqs`.

## Yol B: var olan ürüne değişiklik

1. **Özetle ve etkiyi çıkar.** `arch/product.md`'deki özellik kartlarından isteğin hangi özelliğe ait ya da hangisine bağlı olduğunu bul. `nightshift layout anchor`, `nightshift layout impact <dosyalar>` ve `arch/decisions.yaml` ile etkilenen paketleri, akışları, veriyi ve eski kararları bul. Kullanıcıya düz dille söyle: "Bu değişiklik şuralara dokunuyor: …".
2. **Riski tahmin et, sürecin ağırlığını ona göre seç.** `nightshift area <dosyalar>` risk sınıfını verir; iş açılınca nightshift gerçek dosyalardan yeniden hesaplar ve yükseltir.

   | İş | Örnek | Süreç |
   |---|---|---|
   | Düşük | metin, görsel, küçük arayüz, var olan davranışta düzeltme | Soru turu ve taze göz yok. Doğrudan `/nightshift:start`. Yeni özellik düşük sayılmaz. |
   | Orta | var olan yapıya yeni özellik, ekran ya da akış | "Faz hazırlığı ve özellik tasarımı" (yukarıda), yalnız bu özellik için. Ürün belgesi varsa özellik kartı; requirements.yaml varsa yalnız bu özelliğin FR satırları ve varlıkları eklenir (`nightshift layout check` temiz). |
   | Yüksek | müşteri verisi, ödeme, yetki, veri şeması, hesaplar arası ayrım | Tam süreç: iki göz, davranış soruları, teknik tasarım (akışlar + kararlar), geri dönüş planı, kod öncesi açık onay. Taze göze yalnız özellik tanımını ver. |

3. **Özellik tanımı** (orta ve yüksekte), akışın `intent` alanında: `problem`, `who`, `success`, `out_of_scope` (her biri tek cümle; `arch/flows/<feature>/<kavram>.yaml` içinde akışın altında). Başarı ölçüsü yazılamıyorsa özellik hazır değildir; bunu söyle.
4. **Onay**, sonra "Faz kuralları"ndaki "Yeni işin yeri" sırası; yeni faz açılırsa kontrol ve yayın durağı sorusu ("Faz neyi ayırır").

## Faz kuralları

- **Faz neyi ayırır.** Faz, kullanıcının ya da işletenin gözleyebildiği yeni bir sonuçtur; `--goal` bunu düz cümleyle söyler. Uygulama, katman ya da iş türü adıyla faz açılmaz (backend, frontend, test, altyapı fazı yok): API, veri ve ekran aynı fazın görevleridir, sırayı katman sırası ve `--touch side/frontend --after <uç görevi>` verir. Her faz sınırı ortam kapısı, göç ve bütün testlerle gelir; kenarda kalan tek görev de sonraki fazları bekletir. Bu yüzden Faz 0 ile Faz 1'in ayrımı (Yol A aşama 4) ve var olan ürüne yeni iş (aşağıda "Yeni işin yeri") dışında, bir fazı bölmek ya da yeni faz eklemek yalnız iki durumda olur. Şekillendirmede sonraya bırakılan özellikler, aralarına durak ya da büyüklük girmedikçe tek fazdır.
  1. **Durak:** kullanıcının bakması gereken yer. Durak fazı (kullanıcı adıyla onaylamadıkça) önceden onaylanmaz; `--goal` sonuna `(durak: <tür> — <neden>)` yazılır. Türler:
     - **öğrenme:** Faz 1'in (bölündüyse son parçasının) hemen ardındaki faz, çünkü en riskli varsayım Faz 1'de sınanır; nedende neyin öğrenileceği yazılır. Sonraki bir faz ancak biçimi hemen önceki fazın sonucuna bağlıysa öğrenme durağı olur.
     - **kontrol:** yayındaki veriyi dönüştüren ya da silen göç, veri taşıma ya da gerçek para; etiket riskli fazın kendisine yazılır. Yalnız ekleyen göç (yeni tablo, yeni sütun) ve test anahtarıyla ödeme, yayından sonra da kontrol değildir.
     - **yayın:** gerçek kullanıcıya açılan ilk dağıtımın ya da dış sözleşmenin yayımlanmasının hemen ardındaki faz. Cevap dağıtımın yerini söylemiyorsa Faz 1'in sonu sayılır.

     Bir faza birden çok tür uyarsa sırayla ilki yazılır: kontrol, yayın, öğrenme. Kontrol ve yayın durağının var olup olmadığı tahmin edilmez; kullanıcıya tek soru olarak sorulur (Yol A aşama 6, Yol B'de yeni faz açılırken): "Yayındaki veriyi değiştiren ya da silen ya da gerçek paraya dokunan bir adımdan önce, ya da ilk gerçek kullanıcı dağıtımından sonra durup bakmak ister misin?" Bu iki türden cevapta anılmayan durak değildir.
  2. **Büyüklük:** faz `plan check` sınırını (40 görev) aşıyorsa ve görünür bir ara sonuç varsa o sonuçta bölünür. Büyüklükle açılan faz durak sayılmaz ve önceden onaylanabilir. Kontrol fazı büyüklük yüzünden bölünmez.

  Örnek (abonelik ürünü, kullanıcı "gerçek ödemeyi açmadan önce bakacağım" dedi): P0 iskelet (giriş, en ince akış, Postgres, ortam kapısı) · P1 kaydolur, plan seçer, test kartıyla abone olur, yeniler, iptal eder, içeriğe erişir (API, veri, ekran birlikte) · P2 gerçek ödeme açılır (durak: kontrol — gerçek para) · P3 sonraya bırakılan kupon ve fatura, tek faz. Kötü bölünüş: P1 backend API / P2 frontend / P3 testler.
- **Yeni işin yeri.** Sıra şöyledir: (1) Yol B 2. adımdaki tabloda Düşük ise fazsız tek iştir; (2) etkin faz amacına uyuyorsa ona eklenir, etkin faz onaylıysa eklenen görev yeniden onay ister (kapsam onaylı fazda kapsam içi görev istemez; `nightshift plan check` söyler); (3) etkin faz yoksa ya da uymuyorsa ve ilk onaysız faz uyuyorsa ona eklenir; (4) hiçbiri uymuyorsa kendi fazını açar, yeni faz planın sonuna eklenir.
- **Kullanıcının onayı.** Kullanıcı durak fazını adıyla açıkça önceden onaylarsa sözü geçer; o faz durak olmaktan çıkar ve etiket silinir (`nightshift plan phase P<n> --goal`). "Bütün planı onaylıyorum" sözü durak fazını onaylamaz.
- **Sıra kapısı.** Bir faz bitip arşivlenmeden sonraki faz etkinleşmez (`nightshift plan` reddeder). Sonraki fazlar önceden planlanabilir ve onaylanabilir; kullanıcı bütün planı bir kerede onaylarsa yürütme fazdan faza sormadan geçer (`nightshift plan advance`); durak fazları hariç: onaylanmadıkları için `plan advance` orada çıkış 3 ile durur.
- **Plan onayı.** Önce dal kararını al (`/nightshift:start` 3. adım; onay o dala bağlanır). Planı gösterirken `nightshift plan check` çıktısındaki `onay` satırlarını (mimari görevler, ödeme, kimlik, yetki, şema gibi onay isteyen sınıflar) açıkça göster; kullanıcı onaylarsa `nightshift plan approve P<n> --why "<kullanıcının sözü>"`. Bu onay o görevlerin kapanıştaki insan onayının yerine geçer; reviewer yine inceler. Onaydan sonra eklenen görev ve plan dışı mimari değişiklik yeniden sorulur. Görevleri henüz yazılmamış FR'li faz **kapsamıyla** onaylanır: `nightshift plan approve P<n> --scope --preview` çıktısını düz dille göster (fazın yetenekleri, onay isteyen her alan kapsadığı yollarla, gece hazırlığının takası), alanları ayrı ayrı sor (yeni özelliğin akış ve mimari dosyaları genellikle mimari alandadır: o alan onaylanmazsa gece hazırlığı her görevde durur; bunu düz dille söyle), sonra `nightshift plan approve P<n> --scope [--class <onaylanan alan>]... --why "<söz>"`. Kapsam onayı commit'lenmiş taslağı ister (ana checkout, commit'siz requirements/data yok); o fazın hazırlığında eklenen kapsam içi görev yeniden onay istemez, kapsam dışını `nightshift plan check` nedeniyle söyler.
- **Faz bitişi.** Onaylı planda `/nightshift:start` döngüsü fazı birleştirir, arşivler ve sıradaki onaylı faza geçer; sonunda `nightshift digest` ile özet verir. Elle yürütülen fazda çıkış ölçütünü çalışan sistemde doğrula, kullanıcıya özet ver (ne bitti, ne öğrenildi, hangi varsayım yanlış çıktı), dalların birleştirilmesini ve `nightshift archive`'ı öner.
- **Yön değişirse dur.** Faz ortasında `arch/product.md`'yi yalanlayan bir şey çıkarsa görev açmayı bırak, kullanıcıya tek karar olarak götür, belgeyi ve kararı güncelle. Vazgeçilen fazın görevleri `nightshift plan drop` ile düşürülür, faz arşivlenir.
- **Bitti demek.** Görev, tester ve reviewer kabulü doğrulayınca biter; faz, çıkış ölçütü doğrulanınca; özellik, başarı ölçüsüne bakılınca.

## nightshift'in kendi engeli

nightshift'in kuralı, yapısı ya da aracı kullanıcının istediği işi yapmaya izin vermiyorsa, kendi içinde çelişiyorsa ya da yanlış davranıyorsa (projenin kendi hatası değil): işi kurallara uygun yoldan sürdür, sonra `/nightshift:issue` becerisini izle; kullanıcıya "bunu nightshift deposunda issue olarak açayım mı?" diye sor, yalnız evet derse gönder. Kapanışta `nightshift issue list --pending` boş değilse (alt ajanların taslakları) her biri için sor.
