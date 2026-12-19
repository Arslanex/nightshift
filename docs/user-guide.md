# Kullanım rehberi: nightshift'i gerçek projede kullanmak

Bu rehber nightshift'i kendi projende ilk kez kullanacak kişi içindir. Hazırlıktan ilk işe, plana, gece yürütmeye ve bir şey takıldığında ne yapacağına kadar sırayla gider. Her bölüm "ne yaparsın, nightshift ne yapar, nerede durup sana sorar" sorularını cevaplar; ayrıntı için ilgili belgeye bağlantı verir.

İçindekiler:

1. [Başlamadan önce](#1-başlamadan-önce)
2. [Projeyi bağlamak](#2-projeyi-bağlamak)
3. [Bir işi yazdırmak](#3-bir-işi-yazdırmak)
4. [Net bir istek yazmak](#4-net-bir-istek-yazmak)
5. [Biten işi birleştirmek](#5-biten-işi-birleştirmek)
6. [Büyük özellik: önce şekillendir](#6-büyük-özellik-önce-şekillendir)
7. [Planı gece yürütmek](#7-planı-gece-yürütmek)
8. [Onay verirken neye bakmalı](#8-onay-verirken-neye-bakmalı)
9. [Bir şey takıldığında](#9-bir-şey-takıldığında)
10. [Günlük kullanılan komutlar](#10-günlük-kullanılan-komutlar)
11. [Maliyeti düşük tutmak](#11-maliyeti-düşük-tutmak)
12. [Yapmaman gerekenler](#12-yapmaman-gerekenler)

## 1. Başlamadan önce

nightshift'i gerçek projeye bağlamadan önce şunları bir kez yap:

- [ ] **Eklentiyi kur** ve Claude Code'u yeniden başlat ([README](../README.md#kurulum)). Terminaldeki `nightshift` komutu eklentiyle gelir; Claude Code içinde çalışır. Kendi terminalinde "command not found" alırsan [before-you-start.md](before-you-start.md#güncelleme)'ye bak.
- [ ] **Proje bir git deposu olsun ve çalışma ağacı temiz olsun.** nightshift her işi ayrı bir worktree'de açar; commit'lenmemiş değişikliklerin bu işlere girmez, ama birleştirme sırasında karışıklık çıkarabilir.
- [ ] **Testler bugün geçiyor olsun.** nightshift her işi test kapısıyla kapatır. Zaten kırmızı olan bir test, ilgisiz işleri de kırmızı gösterir.
- [ ] **Veritabanı ve servisler ayakta olsun** (projen kullanıyorsa). Testler onlara bağlanır.
- [ ] **`.env` dolu olsun.** Kontrol için `nightshift env check`: değerleri göstermeden eksik anahtarları söyler.
- [ ] **İzin ayarını yap.** `nightshift`, `git` ve test komutları Claude Code'un izin listesinde değilse her biri onay penceresi açar. Push, PR ve sürüm komutlarını yasak listesine ekle.

İzin dosyası örneği, veritabanı ve `.env` ayrıntısı: [before-you-start.md](before-you-start.md).

## 2. Projeyi bağlamak

Kodu olan bir projede bir kez:

```text
/nightshift:discover
```

**nightshift ne yapar:**

1. Kodu okur: paketleri, katmanları, giriş noktalarını, testleri, veritabanı erişimini.
2. Koddan çıkaramadığını sana sorar (örneğin "bu klasör iç kütüphane mi, özellik mi?").
3. Onayınla şunları yazar:
   - `arch/`: projenin mimari haritası (paketler, akışlar, kararlar);
   - `.claude/ownership.yaml`: hangi dosya hangi alanda, hangi risk sınıfında, hangi test ve lint komutuyla doğrulanır;
   - `.claude/rules/`: alan başına kurallar ve inceleme maddeleri;
   - taban listesi: bugün var olan kural ihlalleri. Bunlar seni engellemez; yalnız yeni ihlaller engellenir.

**Senin yapacağın:** yazılan dosyaları gözden geçirip commit'lemek. En çok `.claude/ownership.yaml`'daki risk sınıflarına bak, çünkü hangi işin senin onayını isteyeceğini bunlar belirler:

| Sınıf | Ne olur | Genelde hangi dosyalar |
|---|---|---|
| `C0` | Test yeter, inceleme ve onay yok | Belge, yorum |
| `C2` | İnceleyici ajan inceler | Uygulama kodu |
| `C3` | İnceleme ve senin onayın | Veri modeli, kimlik, yetki, ödeme, mimari, dağıtım, bağımlılıklar |

Bir klasörün sınıfı sana yanlış geliyorsa (örneğin ödeme kodu `C2` kalmışsa) dosyada düzelt ve commit'le. `C1` taslakta yoktur; istersen sen eklersin. Hiçbir alana düşmeyen dosyada iş açılmaz, nightshift durup sana sorar; alanı olup sınıfı tabloda bulunmayan dosya ise hem inceleme hem onay ister.

Keşif projenin büyüklüğüne göre birkaç dakika ile yarım saat sürer ve genelde birkaç tur soru sorar.

Ayrıntı: [planning/existing-project.md](planning/existing-project.md). Boş klasörden başlıyorsan bu adım yerine [planning/new-project.md](planning/new-project.md).

## 3. Bir işi yazdırmak

Küçük ama gerçek bir işle başla; nasıl çalıştığını görmenin en iyi yolu budur:

```text
/nightshift:start Program listesinde son başvuru günü bugün olan program da açık görünsün
```

**nightshift sırayla şunları yapar:**

1. Etkilenen dosyaları bulur (değişen fonksiyonu kullanan dosyalar ve testleri dahil).
2. `nightshift area` ile dosyaların alanını ve risk sınıfını hesaplar.
3. **Sana bir kez sorar:** işler hangi dalda toplansın, şu anki dalda mı, yeni bir dalda mı? Cevabın oturum boyunca geçerlidir. Plansız işte birleştirmeyi yine sen yaparsın (bölüm 5); bu karar onaylı plan yürütülürken kullanılır.
4. İşi açar (`W-0001`): ayrı bir worktree, `nightshift/W-0001` dalı ve dosyalar için kilit.
5. Yazar ajan (writer) kodu ve testleri yazar, commit'ler.
6. Tester ajan lint ve test kapılarını koşar ([execution/testing.md](execution/testing.md)).
7. Risk sınıfı gerektiriyorsa inceleyici ajan (reviewer) değişikliği kurallara göre inceler. "Düzeltilmeli" derse yazar düzeltir; en çok iki tur.
8. **Risk sınıfı onay gerektiriyorsa durur ve sorar:** "W-0001: <özet>, risk C3, commit abc1234. Onaylıyor musun?"
9. İşi kapatır. Kapanış, kayıt dışı dosya değişmişse, test kırmızıysa ya da inceleme eksikse reddeder.
10. Sonucu söyler: commit kimliği ve dal adı.

Tipik bir iş on ile otuz dakika sürer. Her işin bir süre bütçesi (varsayılan 120 dakika) ve her test kapısının bir zaman sınırı vardır; aşılırsa iş durur ve sana sorulur.

Hiçbir şey yazdırmadan önce ne olacağını görmek istersen sonuna `--plan` ekle:

```text
/nightshift:start Program listesinde son başvuru günü bugün olan program da açık görünsün --plan
```

Dosyaları, risk sınıfını ve hangi adımların inceleme ve onay isteyeceğini gösterip durur.

## 4. Net bir istek yazmak

İsteğin ne kadar net olursa nightshift o kadar az tur atar ve o kadar ucuza biter.

- **Tek bir davranış iste.** "Kapanış günü de açık sayılsın" iyi bir istektir; "program modülünü iyileştir" değildir.
- **Doğru sonucu tarif et.** "Bugün kapanan program listede görünsün, dün kapanan görünmesin."
- **Biliyorsan yeri söyle.** "`evaluations/helpers.py` içindeki tarih karşılaştırması." Bilmiyorsan söyleme; nightshift bulur.
- **Büyük işi böl.** Birden çok özelliğe dokunan ya da yeni bir veri modeli isteyen işi `/nightshift:shape` ile başlat (bölüm 6).
- **Kısıtı yaz.** "API yanıt biçimi değişmesin", "yeni bağımlılık ekleme".

## 5. Biten işi birleştirmek

Plansız işte (tek tek `/nightshift:start` ile verdiğin işler) nightshift kendiliğinden birleştirmez. Biten iş `nightshift/W-xxxx` dalında bekler. Aşağıda `<dalın>`, 3. bölümde seçtiğin dal (örneğin `main`).

1. Değişikliğe bak:

   ```bash
   git log --oneline <dalın>..nightshift/W-0001
   ```

   ```bash
   git diff <dalın>...nightshift/W-0001
   ```

2. Uygunsa ana kopyada `<dalın>` üzerindeyken birleştir:

   ```bash
   git merge --no-ff nightshift/W-0001
   ```

3. Türetilen harita dosyalarını (`arch/entries.yaml`, `arch/packages/` …) yenile ve commit'le; elle birleştirmede bunlar kendiliğinden yenilenmez:

   ```bash
   nightshift layout facts
   ```

4. Testleri bir kez koş; sonra push ve PR senin kararın.

Birleştirmeyi geri almak istersen birleştirme commit'ini `git revert -m 1 <commit>` ile geri al; iş dalı durur.

Arada bir `nightshift archive` ile temizle: kapanmış iş kayıtlarını `.claude/work/archive/` altına taşır, temiz worktree'leri siler; dal ana kopyanın şu anki dalına birleşmişse dalı da siler, birleşmemişse dal durur ve listelenir.

Onaylı plan yürütülürken (bölüm 7) her iş kapanınca nightshift onu seçtiğin dala yerelde kendisi birleştirir ve harita dosyalarını da yeniler; push yine yapmaz.

## 6. Büyük özellik: önce şekillendir

Yeni bir ürün, birden çok ekranı ya da tabloyu etkileyen bir özellik ya da para, yetki, kişisel veriye dokunan bir değişiklik için önce konuş:

```text
/nightshift:shape kurumlar program başvurularını toplu olarak dışa aktarabilsin
```

**nightshift ne yapar:**

1. İsteğini özetler ve en çok 5 turda (tur başına 4, toplam 20 soru) sorar: kim kullanacak, hangi durumda ne olacak, neyin olmaması gerekir.
2. Ürün ya da özellik tanımını yazar. Ayrı bir "yabancı göz" ajanı yalnız bu belgeyi okuyup belirsizlikleri ve çelişkileri listeler.
3. Akışları yazar. FR'li özellikte görevleri `nightshift plan slice` ile açar. Her görev tek bir pakete dokunur; sıra alttan üste (önce altyapı, sonra özellik, sonra API ya da worker).
4. Planı `nightshift plan preview` ile sana gösterir. Onaylamadan kod yazılmaz.

Plan onaylanınca görevleri tek tek `/nightshift:start <görev>` ile ya da hepsini birden `/nightshift:start planı yürüt` ile yürütürsün.

Ayrıntı: [planning/feature-planning.md](planning/feature-planning.md) ve [execution/feature-implementation.md](execution/feature-implementation.md).

## 7. Planı gece yürütmek

Onaylı bir planı sen yokken yürütmek nightshift'in en güçlü, ama en dikkat isteyen kullanımıdır. **İlk seferi küçük bir planla ve başında durarak dene.**

**Akşam, bırakmadan önce:**

- [ ] Plan onaylı: `nightshift plan` fazları ve görev durumlarını, `nightshift plan check P<n>` o fazın hatalarını ve onay isteyen görevlerini gösterir.
- [ ] **Planı onaylamak riskli görevleri de onaylamaktır.** Plan onayında listelenen `onay` satırları (ödeme, kimlik, şema, mimari) gece sana sorulmadan kapanır; inceleyici yine inceler. Onaylamadan önce bu listeyi oku.
- [ ] Dal kararı verildi (plan onayı o dala bağlanır).
- [ ] İzin ayarı tam: aksi hâlde ilk komutta onay penceresi açılır ve gece boyunca bekler.
- [ ] Veritabanı ve servisler ayakta, testler bir kez elle geçti.
- [ ] Makine uykuya geçmeyecek.

**Başlat:**

```text
/nightshift:start planı yürüt
```

**Gece nightshift ne yapar:**

- Aynı anda başlatılabilecek görevleri bulur, her biri için iş açar, yazdırır, test ettirir, inceletir.
- Biten işi kapatır ve seçtiğin dala yerelde birleştirir.
- Takılan işi (iki turda düzelmeyen test, karara aykırı bir değişiklik, cevap bekleyen bir soru) **kenara alır** (`blocked`) ve bağımsız işlerle devam eder. Kenarda görevi kalan faz kapanmaz; sonraki fazlar sabaha kalır.
- Yerel birleştirme çakışırsa çakışma çözülene kadar yeni görev başlatmaz; çakışmayı sabah sen çözersin.
- Faz bitince sıradaki onaylı faza geçer.

**Gece asla yapmaz:** push, PR, dağıtım, plan değiştirmek, onaysız faza geçmek, mimari karar yazmak, veri silmek, bağımlılık kurmak, dal ya da worktree silmek, işi iptal etmek. Bunlar sabah sana kalır.

**Sabah:**

```bash
nightshift digest
```

Rapor üç şey söyler: ne bitti, ne kenara alındı (ve neden), senden hangi karar bekleniyor. Soruları cevaplayınca nightshift kenardaki işi geri alır ve döngüye döner.

Ayrıntı: [execution/overnight.md](execution/overnight.md).

## 8. Onay verirken neye bakmalı

nightshift onay isterken sana tek cümlelik bir özet, risk sınıfı ve commit kimliği verir. Onaylamadan önce:

1. **Değişikliğe bak:** `git show <commit>` ya da `git diff <base>...nightshift/W-xxxx`.
2. **İnceleme raporunu oku:** `nightshift show W-xxxx` işin dosyalarını, kapı sonuçlarını ve inceleyicinin notunu gösterir.
3. **Kendine sor:** Bu değişiklik veri kaybına, yetki açığına ya da yanlış ücretlendirmeye yol açabilir mi? Testler bu durumu kapsıyor mu?

Onay sohbette senin sözündür ("evet, onaylıyorum"); nightshift bunu `nightshift approve W-xxxx --why "<senin sözün>"` olarak kayda geçirir. Reddedersen nedenini söyle; iş düzeltmeye döner. Onaydan sonra commit değişirse onay geçersiz olur ve yeniden sorulur.

## 9. Bir şey takıldığında

| Ne görüyorsun | Ne demek | Ne yaparsın |
|---|---|---|
| "yol kesişimi, iş açılmadı" (çıkış 5) | Aynı dosyada başka bir açık iş var | Önce diğerini bitir ya da `/nightshift:work` ile durumuna bak |
| İş `blocked` (engelli) | Ajan bir soruya ya da karara takıldı | `nightshift status` ya da `/nightshift:work` soruyu gösterir; cevabını sohbete yaz, nightshift işi `nightshift claim` ile geri alır |
| İş `stalled` (kesik) | 30 dakika yaşam sinyali gelmedi: oturum kapandı ya da makine uyudu | `nightshift claim W-xxxx` işi devralır; sonra nightshift'e kaldığı yerden sürdürmesini söyle |
| "tur sınırı aşıldı" (çıkış 3) | İki düzeltme turunda geçmedi | Bulguları oku; isteği netleştir ya da işi bırak |
| Kapanış reddi | Kapı eksik: test kırmızı, rapor bayat, onay yok, kayıt dışı dosya | Çıktı her eksiği tek tek yazar; nightshift giderir ya da sana sorar |
| "birleşmedi" | Yerel birleştirmede çakışma | Çakışmayı sen çözersin; nightshift çözmez |
| Test kapısı hep kırmızı | Ortam: veritabanı kapalı, `.env` eksik | Servisleri başlat, `nightshift env check` |
| nightshift'in kendisi yanlış davranıyor | nightshift hatası | `/nightshift:issue`: taslak yazar, yalnız senin onayınla gönderir |

İşi tamamen bırakmak istersen `nightshift cancel W-xxxx "<neden>"` komutunu kendin çalıştır; ajanlar iş iptal edemez.

Bütün ret mesajları ve çıkış kodları: [troubleshooting.md](troubleshooting.md).

## 10. Günlük kullanılan komutlar

Claude Code içinde:

| Komut | Ne zaman |
|---|---|
| `/nightshift:start <istek>` | Bir işi yazdırmak |
| `/nightshift:start <istek> --plan` | Yazdırmadan önce ne olacağını görmek |
| `/nightshift:shape <istek>` | Büyük özelliği önce tasarlamak |
| `/nightshift:start planı yürüt` | Onaylı planı sona kadar yürütmek |
| `/nightshift:work` | Açık işler, kilitler, bekleyen onaylar |
| `/nightshift:health [özellik]` | Özelliklerin akışları tamam mı, testleri geçiyor mu |

Terminalde:

| Komut | Ne gösterir ya da yapar |
|---|---|
| `nightshift status` | Açık, engelli, kesik ve onay bekleyen işler |
| `nightshift show W-0001` | Tek işin dosyaları, riski, kapıları, son raporları |
| `nightshift digest` | Sabah raporu |
| `nightshift plan` | Fazlar ve durumları |
| `nightshift env check` | `.env` eksikleri (değer göstermeden) |
| `nightshift approve W-0001 --why "..."` | Onay (genelde sohbette "evet" demen yeter) |
| `nightshift cancel W-0001 "..."` | İşi iptal etmek (yalnız sen) |
| `nightshift archive` | Kapanmış işleri ve birleşmiş dalları temizlemek |

Bütün komutlar tek sayfada: [commands/README.md](commands/README.md).

## 11. Maliyeti düşük tutmak

nightshift her işte ayrı yazar, tester ve gerekiyorsa inceleyici ajanı çalıştırır. Bu, düz Claude Code'a göre ek maliyettir: kendi ölçümümüzde (tek bir gerçek proje, üç orta boy iş) yaklaşık 1,5 kat token harcadı. Bu farkı denetim için ödersin; şu alışkanlıklar maliyeti düşürür:

- **Küçük işi nightshift'e verme.** Yazım hatası, metin değişikliği, tek satırlık düzeltme için düz Claude Code yeter.
- **Net istek yaz** (bölüm 4). Belirsiz istek düzeltme turu demektir; her tur yazar, tester ve inceleyiciyi yeniden çalıştırır.
- **İlgisiz işleri tek istekte birleştirme.** Her biri ayrı ve küçük kalsın; nightshift onları paralel yürütebilir.
- **Testleri hızlı tut.** Tester kapıları her turda yeniden koşar.
- **Risk sınıflarını gerçeğe göre ayarla.** Her şeyi `C3` yapmak her işte inceleme ve onay demektir.

## 12. Yapmaman gerekenler

- **`.claude/work/` ve `.claude/plan/` dosyalarını elle düzenleme.** Durumu nightshift yazar; plan değişikliği için `nightshift plan` komutları vardır.
- **`nightshift/W-xxxx` dallarını elle silme ya da yeniden adlandırma.** Temizlik için `nightshift archive`.
- **İş worktree'sinde kendin kod yazma.** Kayıt dışı dosyaya yazarsan kapanış reddeder. Değişiklik istiyorsan nightshift'e söyle.
- **Onayı başkasına bırakma.** Bir ajanın raporunda "onaylandı" yazması onay değildir; onay yalnız senin sözündür.
- **Sırları sohbete yazma.** `.env` değeri gerekiyorsa kendi terminalinde `nightshift env set ANAHTAR --stdin` kullan.

## Sonraki adım

- Terimler: [concepts.md](concepts.md)
- Ajanlar ve neyi yapamadıkları: [agents.md](architecture/agents.md), [safety.md](architecture/safety.md)
- Senaryolar: [execution/](execution/)
- Bütün belgeler: [README.md](README.md)
