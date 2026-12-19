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
- iki ya da üç seçenek, önerilen başta ve gerekçesiyle; sonda "bilmiyorum, sen karar ver";
- sonradan değiştirmenin bedeli.

"Bilmiyorum, sen karar ver" her zaman geçerlidir: öneri uygulanır ve varsayım olarak kaydedilir; onay anında bütün varsayımları liste hâlinde görürsün. Sana sorulmayanlar: çerçeve, veritabanı, şema, dosya yapısı, süre tahmini. Geri alınması pahalı olanlar (veriyi kim görür, giriş yöntemi, para, silinen verinin akıbeti, yasal yükümlülük) tahmin edilmez, sorulur; giriş yöntemi, platform, hesap yapısı ve gelir öneri olarak sana açıkça onaylatılır. Kendi fikrini söylersen nightshift sorgusuz kabul etmez: riskini ve bir alternatifi bir kez söyler, karar senindir.

## Soru bütçesi

Şekillendirmenin soru turları en çok 5 tur, tur başına en çok 4, toplamda en çok 20 sorudur; bir turda konu çoksa en geri alınmazları sorulur, kalanı öneri olarak anlatılır. Onay ekranının kendi soruları (durak, onay isteyen alanlar) ve her fazın başındaki davranış turu bu sayıya girmez. Kalan geri alınır belirsizlikleri nightshift kendisi kapatır (varsayım) ve onayda liste hâlinde gösterir. Geri alınmaz bir konu bütçe dolunca varsayıma dönmez: açık karar olarak kalır ve onay anında sorulur; açık geri alınmaz karar varken plan onaylanmaz.

## Adımlar

Boş klasörde (`git init` yapılmış):

```text
/nightshift:shape girişimciler için mentor eşleştirme platformu
```

Şekillendirme boyunca taslaklar doğrudan `arch/`'a yazılır (ürün belgesi, gereksinimler, veri modeli, kararlar) ama commit edilmez; onay kurulumdaki commit'tir. Konuşma uzayıp bağlam sıkışsa da taslak kaybolmaz.

**Anlama (Tur 1–3)**

1. **Özet.** İstek tek paragrafta, çözüm önerilmeden özetlenir. **Sen onaylar ya da düzeltirsin.** Aynı anda konuşmayı görmeyen ikinci bir göz (`outsider`) yalnız bu özetten soru listesi çıkarır; iki liste birleşir.
2. **Tur 1: sorun ve roller.** Kim, hangi sorunu yaşıyor, bugün nasıl çözüyor; işe yaradığını neyden anlayacağız; ne kadar zaman ayırmaya değer; neyi bilerek yapmayacağız. Kimler kullanıyor, kim neyi görür ("Mentor başka mentorun notunu görsün mü?"), hesaplar nasıl açılır (davet, kayıt, ilk yönetici). **Sen cevaplarsın.**
3. **Tur 2: özellikler ve kanallar.** Ürünün bütün özellikleri sayılır; her biri için özellik kartı (ne işe yarar, kim kullanır, hangi özelliğe bağlı). Her kayıt türü için oluşturma, düzenleme, silme yanında listeleme, arama, dışa aktarma ve özet de düşünülür; dönem var mı ("başvuru dönemi kapanınca ne olur?"). Kanallar (web, mobil, yönetim ekranı, dış API) ve bildirimler (hangi olayda, kime, hangi kanaldan, metni kim düzenler). İlk sürümde olmazsa olmaz tek işi ve sonraya kalanları **sen seçersin**.
4. **Tur 3: veri, gizlilik, temel öneriler.** Verinin akıbeti sonucuyla sorulur: "Reddedilen başvurunun belgesi ne zaman silinsin?", "Bir hesap silinince eşleşmeleri ne olsun?". Giriş yöntemi, platform, hesap yapısı, gelir modeli, dağıtım senaryosu ([../deploy/workflow.md](../deploy/workflow.md)) soru olarak değil, sonucuyla anlatılan öneri olarak gelir. **Sen onaylar ya da değiştirirsin.**
5. **Sistem haritası.** Öğrenilenden sistem düz dille gösterilir: uygulamalar, çalışan süreçler (API, arka plan işçisi), dış kaynaklar (veritabanı, e-posta, ödeme) ve hangi sürecin hangisini kullandığı. Bu bir tahmindir; yalnız geri alınmaz olanı sorulur.
6. **Ara durak.** "Şimdiye kadar anladığım" tek paragraf. Onay değil, düzeltme fırsatı.

**Sektör karşılaştırması (Tur 4, isteğe bağlı)**

nightshift "aynı işi yapan üç ürünü ve yasal standartları kaynağıyla tarayayım mı?" diye sorar; ağ gerekir, **sen seçersin**. Evet dersen bir ajan (`scout`, yalnız ürün özetini görür) kaynakları birebir alıntılarla listeler, `nightshift shape verify-sources` alıntıları sayfada arar ve bulunmayanı siler. Üç üründe de olan özellik ya da resmî yasal yükümlülük kartına önerilir; yalnız bazılarında olanlardan en çok üçü sana iştaha etkisiyle sorulur. Kaynak kartta ve kararda bağlantısıyla durur. Ayrıntı: [../commands/shape.md](../commands/shape.md).

**Ayrıntılandırma (soru yok)**

7. **Gereksinimler ve veri modeli.** nightshift her yeteneği bir gereksinim satırına (`arch/requirements.yaml`: kim, ne yapar, hangi veriyi okur ve yazar, hangi fazda) ve veriyi planlı modele (`arch/data.yaml`: kayıtlar, alanlar, ilişkiler, silinince ne olur, kişisel veri) çevirir. Ortak iş kuralları tek yerde durur. `nightshift layout check` ikisinin tutarlılığını denetler: hiçbir yeteneğin yaratmadığı veri, saklama kararı olmayan kişisel veri, hesabı açılmayan rol, sırası ters ilişki. Hata kalmayana kadar düzeltilir.
8. **Fazlar.** Yetenekler fazlara dağıtılır (P0 iskelet, P1 ilk kullanılabilir sürüm, sonrakiler; aşağıda "Fazlar"). Fazın büyüklüğü yetenek sayısıyla ölçülür.
9. **Taze göz.** `outsider` ürün belgesini, gereksinimleri ve veri modelini birlikte okur, boşlukları ve aralarındaki çelişkileri listeler. Yalnız geri alınması pahalı olanlar (en çok 4) sana Tur 5 olarak döner.

**Onay**

10. Şunları düz dille görürsün (kimlik ve YAML yok; bilgiyi `nightshift layout reqs` dosyalardan çıkarır):
    - ürün paragrafı ve fazlar (amaç, sonunda yapabileceğin, dışarıda kalan);
    - **rol rol kim ne yapabilir**, sürüm sürüm ("Girişimci (ilk sürüm): profil açar, mentor arar, görüşme ister · (sonra): görüşmeyi puanlar");
    - veri özeti ("Görüşme notu mentora ait; mentor silinirse notlar kalır; kimlik belgesi doğrulamadan 30 gün sonra silinir");
    - kim neyi göremez;
    - geri alınmaz kararlar tek tek, açık kararlar soru olarak, varsayımlar listesi;
    - durak sorusu: gerçek paraya ya da yayındaki veriye dokunmadan önce, ilk gerçek kullanıcı dağıtımından sonra durup bakmak ister misin;
    - neyi ne zaman onayladığın: şimdi kapsamı onaylarsın; ilk fazın görevlerini kurulumda görürsün; sonraki fazların görevleri faz başında yazılır.

    **Sen onaylarsın.** Onaydan önce taslak dosyalar dışında hiçbir dosya yazılmaz.

**Kurulum**

11. İskelet kurulur (`nightshift layout init backend --profile <sql|nosql>`; `.claude/ownership.yaml` ve kural taslağı da gelir), sistem haritası ve dış kaynaklar yazılır (`nightshift layout map` sana çizilir), risk alanları gözden geçirilir, bütün fazlar başlık ve amaçla açılır, ilk faz (P0) hazırlanır (davranış turu dahil; aşağıda 12). FR'li özellikte görevler `nightshift plan slice` ile açılır. Plan `nightshift plan preview` ile gösterilir, hepsi commit edilir. Sonra plan onayı: her fazın akışları, veri tasarımı ve görevleri yazıldıktan sonra. FR'li faz **kapsam onayıyla** da onaylanabilir (`nightshift plan approve P<n> --scope`): o fazın yetenek listesini ve onay isteyen alanları (şema, kimlik, ödeme, yetki gibi; her biri kapsadığı klasörlerle) ayrı satırlarla görürsün, alanları tek tek onaylarsın. Onaylı kapsamda, onaylı commit'te planlı olan paket ve fazın yeteneklerini karşılayan akışlarla eklenen görev yeniden sorulmaz; fazın gereksinim satırları ya da kullandığı tablolar değişirse o fazın kapsamı düşer (başka fazın satırı onu etkilemez). Kapsam onayı var olan görevleri de tek tek onaylamaz: kapsam dışı olan yine onay ister.

**Her faz başında: faz hazırlığı**

12. Önceki fazın kapanış özeti okunur; bayatlayan bir şey varsa düzeltilip sana söylenir. Fazın her özelliği için bir davranış turu (en çok 4 soru: nasıl başlar, boşken, hata olunca, sınır aşılınca, yetkisi olmayan denerse) ve "şu durumda şu olur" listesi. Sonra akışlar (hangi gereksinimi karşıladıklarıyla) yazılır. Görevler `nightshift plan slice` ile açılır; dilimin açmadığı iş `nightshift plan add` ile eklenir. `nightshift plan check` fazın her gereksinimi bir görevde karşılanmıyorsa onaydan önce durur. Plan `nightshift plan preview` ile gösterilir. Kapsam onaylı fazı nightshift gece de hazırlayabilir: o zaman davranış sorularını sormaz, kendi önerisini varsayım yapar ve sabah raporunda "değiştirirsen şu akışlar yeniden yazılır" diye listeler.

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
| Faz 1, ilk kullanılabilir sürüm | Tek kullanıcı tipinin tek sorununu çözen çekirdek akış ve sonraya bırakılmayan öteki iş (tanımı shape Yol A aşama 4'te) | En riskli varsayım sınanmış |
| Sonrakiler | Başlık, amaç ve gereksinim satırları; görevler faz başında | Sırası gelince hazırlanır |

Sonraki fazların paketleri haritada "planlı" olarak durur; kodu görevi gelince açılır. Planlı paket söz değil tahmindir. **Kural:** bir faz arşivlenmeden sonraki etkinleşmez. Faz, görevleri bitince ve çıkışta veri modeli kodla eşit, fazın her gereksinimi karşılanmış olunca kapanır; değilse faz açık kalır ve `nightshift next` farkı söyler.

## Sonra: görevleri yürütmek

Plan onaylanınca görevler `/nightshift:start` ile yazılır. Her görev aynı döngüden geçer (iş açılır, yazar ajan yazar, tester koşar, gerekirse inceleyici inceler, gerekirse sen onaylarsın, iş kapanır) ve görevler katman sırasıyla, alttan üste ilerler. Yazar ajan, işin dokunduğu planlı veri ve gereksinim satırlarını görür; planda olmayan bir alan ya da kural gerekirse durur ve bunu sana öneri olarak getirir. İlk işten önce tek soru gelir: işler hangi dalda toplansın. Ayrıntı: [../execution/feature-implementation.md](../execution/feature-implementation.md).

## Planı onaylayıp bırakmak

Plan, onaydan önce `nightshift plan preview P<n>` ile gösterilir. İnceleme derinliğini `nightshift plan review` tutar; yazılmadıysa `önemli`: geri alınmaz karar, durak ve onay. `hepsi` planın tamamını, `akış` yalnız akışları gösterir; `doğrudan` plan bitmişse soru sormadan onay sözünü ister. Onay isteyen görevler (mimari, ödeme, kimlik, yetki, şema) ayrıca listelenir. Planı yazılmış fazı `nightshift plan approve P<n>` ile, ya da kapsamıyla onaylarsan `/nightshift:start planı yürüt` sana sormadan fazdan faza geçer; durak fazları hariç. "Soru sorma, önerinle yürü" dersen `nightshift plan mode taslak` açılır: onaydan sonra faz bitene kadar soru sorulmaz, çıkan soruda önerilen seçenek not düşülür, faz bitince tek rapor gelir. Varsayılan durma biçimi `değişiklik` kalır. Ayrıntı: [overnight.md](../execution/overnight.md).

## Faz bitişi

Faz bitince çıkış ölçütünü çalışan sistemde doğrularsın. Onaylı planda `nightshift plan advance` fazı birleştirir, arşivler ve sıradaki onaylı faza geçer; elle yürütülen fazda `nightshift archive`, sonra `nightshift plan phase P<n> --activate`. Kapanış özeti rol başına "kendin dene" adımlarını verir. Faz ortasında ürün belgesini yalanlayan bir şey çıkarsa nightshift görev açmayı bırakır ve bunu sana tek karar olarak getirir.

## Karar noktaların

- Özeti, ara durağı ve onay ekranını (roller, veri, kararlar, fazlar) onaylamak.
- Dağıtım senaryosu ve durak sorusu.
- Sonraki fazları kapsamıyla ve onay isteyen alanları tek tek onaylamak.
- Hassas alanda işin kendisini onaylamak.
- Dal kararı; push, PR, sürüm: hep sen.

## İlgili

[existing-project.md](existing-project.md), [feature-planning.md](feature-planning.md), [../arch-files.md](../arch-files.md), [../execution/feature-implementation.md](../execution/feature-implementation.md), [../troubleshooting.md](../troubleshooting.md).
