# Kullanım rehberi

Bu rehber crew'u ilk kez kullanan biri içindir. Dört durumu anlatır: sıfırdan proje, var olan projeyi bağlama, yeni özellik ekleme ve var olan özelliklerin sağlığını görme. İç yapı için: [architecture.md](architecture.md).

## Temel fikir

crew'da iş iki aşamadır ve ikisi ayrı komuttur:

| Aşama | Komut | Kim | Çıktı |
|---|---|---|---|
| Tasarım | `/crew:shape` | Sen ve ana oturum | Onaylı tanım ve plan; kod yok |
| Yazım | `/crew:start` | Ajanlar | Kod, testler, kapatılmış iş |

Küçük ve düşük riskli işte (metin, küçük arayüz düzeltmesi) tasarım aşaması atlanır; doğrudan `/crew:start` kullanılır.

## Sana nasıl sorulur

Her soru tek bir karardır ve hep aynı biçimdedir:

- neye karar verildiği, günlük dille tek cümle;
- iki ile dört seçenek, önerilen başta ve gerekçesiyle;
- sonradan değiştirmenin bedeli.

"Bilmiyorum, sen karar ver" her zaman geçerlidir: öneri uygulanır ve varsayım olarak kaydedilir; onay anında bütün varsayımları liste hâlinde görürsün.

Sana sorulmayanlar: çerçeve, veritabanı, şema, dosya yapısı, süre tahmini. Bunlar kapsamdan çıkarılır. Geri alınması pahalı olanlar ise (veriyi kim görür, giriş yöntemi, para, silinen verinin akıbeti, yasal yükümlülük) tahmin edilmez, sorulur.

Kendi fikrini söylediğinde crew sorgusuz kabul etmez: riskini ve bir alternatifi bir kez söyler. Karar senindir.

## 1. Sıfırdan proje

Boş bir klasörde:

```text
/crew:shape <fikrin, bir iki cümle>
```

1. **Özet.** İstek tek paragrafta, çözüm önerilmeden özetlenir. Sen onaylar ya da düzeltirsin.
2. **Tur 1: sorun ve ölçü.** Kim, hangi sorunu yaşıyor, bugün nasıl çözüyor; işe yaradığını neyden anlayacağız; ne kadar zaman ayırmaya değer.
3. **Tur 2: özellikler.** Ürünün bütün özellikleri sayılır. Her biri için bir kart doldurulur: ne işe yarar, kim kullanır, hangi veriyi tutar, hangi dış servisi ister, hangi özelliğe bağlı. Bu turda davranış ayrıntısı konuşulmaz.
4. **Taslak onayı.** Kartlardan çıkan ortak altyapı, ortak kütüphane ve veri sahipliği düz dille gösterilir. Bu bir tahmindir.
5. **Tur 3: ilk sürümün davranışı.** Yalnız ilk fazın akışı için: nasıl başlar, kullanıcı ne alır, boşken, hata olunca, sınır aşılınca ne olur. Giriş yöntemi, platform, hesap yapısı, roller ve gelir modeli soru olarak değil, sonucuyla anlatılan öneri olarak gelir.
6. **Ürün belgesi.** `arch/product.md` bir sayfa, düz dille yazılır.
7. **Taze göz.** `outsider` ajanı belgeyi tek başına okur. Yalnız geri alınması pahalı boşluklar sana döner.
8. **Onay.** Ürün paragrafı, fazlar ve senin yerine verilen varsayımlar gösterilir.
9. **Kurulum.** İskelet kurulur, plan açılır, ilk faz etkinleşir ve yalnız o fazın görevleri çıkar.

### Fazlar

| Faz | Ne | Çıkış ölçütü |
|---|---|---|
| Faz 0, yürüyen iskelet | İlk akışın en ince uçtan uca hâli; gerçek giriş, test ve dağıtım hattıyla | "Bir kullanıcı çalışan sistemde şunu yapabiliyor" |
| Faz 1, ilk kullanılabilir sürüm | Tek kullanıcı tipinin tek sorununu çözen en dar akış | En riskli varsayım sınanmış |
| Sonrakiler | Yalnız başlık ve amaç | Sırası gelince yazılır |

Sonraki fazların paketleri haritada "planlı" olarak durur; kodu görevi gelince açılır. Planlı paket söz değil tahmindir.

**Kural:** bir faz arşivlenmeden sonraki etkinleşmez. Sonraki fazlar önceden planlanıp onaylanabilir.

**Planı onaylayıp bırakmak:** plan gösterilirken onay isteyen görevler (mimari, ödeme, kimlik, yetki, şema) ayrıca listelenir. Fazları `crew plan approve P<n>` ile onaylarsan `/crew:start planı yürüt` sana sormadan çalışır: görevleri dağıtır, yazar, test eder, inceletir, kapatır, kapanan işi yerel dala birleştirir, faz bitince sıradaki onaylı faza geçer. Takılan iş kenara alınır, bağımsız işler sürer. Sabah `crew digest` biten işleri, kenara alınanları ve senden beklenen kararları tek listede verir. Push, PR, deploy, planı değiştirmek, mimari karar ve dışa açık işlemler yine sana sorulur. Gece kesintisiz yürümesi için `crew`, `git` ve test komutlarının Claude Code izin ayarında açık olması gerekir. Geniş bir `git` izni `git push`'u da kapsar; o yüzden izinlerin yanına ret kuralları yaz, örneğin `.claude/settings.json` içinde `"deny": ["Bash(git push *)", "Bash(gh pr *)", "Bash(gh release *)"]` ve kullandığın dağıtım araçları. Bu kurallar komutun yazılışına bakar (`git -C . push` eşleşmez); asıl güvence ana oturumun izin tablosudur, alt ajanlarda guard ayrıca engeller. Bir görev kenarda kalırsa fazı bitmez ve sonraki fazlar sabaha kalır; bağımsız görevler sürer.

## 2. Var olan projeyi bağlama

```text
/crew:discover
```

Keşif projeyi standarda uyduğunu varsaymadan koddan okur ve sonucu kısa bir özetle anlatır: kapsam, düzen, veri sızıntıları, standarda fark. Kodun cevaplayamadığı yerler sana seçenekli soru olarak gelir; çoğu "bu dosya ya da tablo hangi özelliğe ait" sorusudur ve "ortak" her zaman bir seçenektir. Onayından sonra harita yazılır.

Aynı adımlar terminalden de yürütülebilir:

```bash
crew discover run
crew discover questions
crew discover answer <soru> <cevap> --why "<neden>"
crew discover finalize
```

`finalize` şunları yazar: `arch/` haritası (envanter, veri sahipliği, akış taslakları, paket kartları), bugünkü ihlallerin dondurulduğu taban listesi ve risk alanları taslağı (`.claude/ownership.yaml`). Taban listesi sayesinde eski kod seni engellemez; yalnız yeni ihlaller engellenir.

İlk `/crew:shape` kullanımında bir kerelik **bağlama** adımı çalışır:

1. **Risk alanları.** Hangi bölümlere dokunan işin onayını isteyeceği gösterilir; eksik ya da fazlayı düzeltirsin. Taslak paket adlarından tahmin edilir: adı masum ama içeriği hassas bir paketi kaçırabilir.
2. **Özellik haritası.** Her özelliğin kartı koddan doldurulur; sana yalnız amaç satırları toplu gösterilir.
3. **Ürün belgesi.** Koddan çıkmayanlar tek turda sorulur: kim için, başarı ölçüsü, bilerek yapılmayanlar, sıradaki yön.
4. **Eski kararlar.** Koddan görünen geri alınmaz kararlar tek tek sorulur: "Kod şunu yapıyor; bu bilinçli bir karar mı?"

## 3. Yeni özellik ekleme

```text
/crew:shape <özellik>
```

crew önce değişikliğin nereye dokunduğunu söyler, sonra riske göre sürecin ağırlığını seçer:

| İş | Örnek | Süreç |
|---|---|---|
| Düşük | Metin, görsel, var olan davranışta düzeltme | Soru yok; doğrudan `/crew:start` |
| Orta | Var olan yapıya yeni özellik, ekran ya da akış | Tek davranış turu, "şu durumda şu olur" listesiyle onay |
| Yüksek | Müşteri verisi, ödeme, yetki, veri şeması | Taze göz, teknik tasarım, geri dönüş planı, kod öncesi açık onay |

Yeni özellik, riski düşük görünse de en az bir davranış turu alır.

Onaydan sonra görevler plana eklenir ve her görev aynı döngüden geçer:

1. **İş açılır.** Dosyalar kilitlenir; işe ayrı bir çalışma kopyası açılır.
2. **Writer yazar.** Görev kartını ve haritayı okur; yalnız iş kaydındaki dosyalara yazabilir. Başka pakette değişiklik gerekirse durur ve bayrak açar.
3. **Tester koşar.** Lint, testler ve akış doğrulaması.
4. **Reviewer inceler** (risk gerektiriyorsa); en çok iki düzeltme turu.
5. **Sen onaylarsın** (yalnız hassas alanlarda).
6. **İş kapanır.** Eksik rapor ya da kırmızı kapı varsa kapanmaz.

Görevler katman sırasıyla ilerler: altyapı ve kütüphane bitmeden özellik, özellik bitmeden giriş başlamaz. Aynı sıradaki farklı paketler paralel yürür.

### Senin devreye girdiğin yerler

1. Özeti onaylamak.
2. Davranış sorularını cevaplamak.
3. "Şu durumda şu olur" listesini onaylamak.
4. Hassas alanda işin kendisini onaylamak.

Bunların dışında sana üç durumda dönülür: bir kural isteğinle çelişirse, iki düzeltme turu yetmezse ya da başka bir pakette değişiklik gerekip yeni görev onayı istenirse. Bekleyenleri görmek için `/crew:work`.

## 4. Var olan özelliklerin sağlığı

```text
/crew:health
```

Üç soru ayrı yerden cevaplanır:

| Soru | Kim cevaplar |
|---|---|
| Akış tamam mı? | Script: akış dosyası kodla karşılaştırılır |
| Testler geçiyor mu? | Script: her dalın testi koşulur |
| Davranış doğru mu? | Yalnız sen |

Üçüncü soru önemlidir: keşifle gelen projede akışlar koddan çıkarıldığı için doğrulama her zaman tutar; koddaki hata da niyet olarak kaydedilmiştir. Bu yüzden her akış sana kullanıcının gözünden, numaralı bir senaryo olarak anlatılır; kod adı ve teknik terim gösterilmez. Sonra yalnız ürün kararı olan durumlar tek tek sorulur: önce neye karar vermen istendiği, sonra bugün ne olduğu, sonra seçenekler ("böyle kalsın", bir iki alternatif ve sonuçları, "bilmiyorum"). Teknik ayrıntılar sana sorulmaz.

- Hepsi doğru çıkan özelliğin kartı onaylı işaretlenir. Kod ya da akış dosyası sonradan değişirse kart kendiliğinden "bayat"a düşer.
- Yanlış ya da eksik çıkan, düzeltme görevi olarak önerilir.
- Testi eksik ya da kırmızı olan dal ayrı bir test görevi olur.

Test komutu `arch/architecture.yaml` içindeki `tests.run` alanından okunur; projenin test ortamı kurulu değilse testler koşmaz ve crew bunu söyler.

## Takıldığında

| Durum | Ne yapılır |
|---|---|
| İş bekliyor, neden belli değil | `/crew:work` |
| İşi bırakmak istiyorsun | `crew cancel <iş> <not>` (yalnız sen çağırabilirsin) |
| Sonraki faz açılmıyor | Etkin fazı bitir; onaylı planda `crew plan advance`, değilse `crew archive` sonra `crew plan phase P<n> --activate`. Vazgeçtiysen görevlerini `crew plan drop` ile düşür |
| "Envanterde yok" hatası | Paketi `crew layout scaffold` ile aç; elle klasör açma |
| Eski kod ihlal veriyor | `crew layout baseline` bugünkü ihlalleri dondurur |
| Harita güncel değil | `crew layout facts` türetilen dosyaları yeniden üretir |
