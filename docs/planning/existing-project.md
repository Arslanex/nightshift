# Senaryo: var olan projeyi bağlama

Bu belge kodu zaten olan bir projeyi nightshift'e bağlamayı anlatır: keşif, sorular, harita ve ilk `/nightshift:shape`'in bir kerelik bağlama adımı. Var olan bir backend'i nightshift ile geliştirmeye başlayacak kişi için. Terimler: [../concepts.md](../concepts.md).

## 1. Keşif

```text
/nightshift:discover
```

Ön koşul: proje bir git deposu olmalı. `arch/architecture.yaml` varsa keşif yapılmıştır; tekrar çalışmaz. Commit'lenmemiş değişiklik varsa nightshift uyarır (keşfin yazdığı dosyaları ayırt etmek zorlaşır); karar senindir.

Keşif projeyi standarda uyduğunu varsaymadan koddan okur ve sonucu altı satırı geçmeyen bir özetle anlatır:

- **Kapsam:** kaç dosya, özellik, giriş noktası, test.
- **Düzen:** katmanlar arası ters bağımlılık ya da döngü var mı.
- **Veri sızıntısı:** bir özelliğin başka bir özelliğin verisine doğrudan eriştiği yerlerin sayısı.
- **Standarda fark:** hata ve uyarı sayısı. Bunlar dondurulur; seni engellemez, yalnız yeni ihlaller engellenir.

Monorepo'da birden çok kök adayı çıkabilir; seçtiğin kök haritaya girer, diğeri (ör. `frontend/`) dışında kalır.

## 2. Sorular

Kodun cevaplayamadığı yerler sana seçenekli soru olarak gelir. Çoğu "bu dosya ya da tablo hangi özelliğe ait" sorusudur ve **"ortak" her zaman bir seçenektir**. nightshift önce dosyaya ya da tablonun yazarlarına bakıp önerir: iki özelliğin konusunu birlikte taşıyan dosya ya da birden çok özelliğin yazdığı tablo ortaktır. Bu kararlar geri alınabilir: cevap değişir, harita yeniden üretilir.

```text
nightshift:  Karar: users_audit tablosu kimin olsun?
       1. ortak (iki özellik yazıyor; öneri)
       2. identity
       3. billing
sen:   1
```

Aynı adımlar terminalden de yürütülebilir:

```bash
nightshift discover run
nightshift discover questions
nightshift discover answer <soru> <cevap> --why "<neden>"
nightshift discover finalize
```

Başvuru: [../commands/discover.md](../commands/discover.md).

## 3. Haritayı yazma

nightshift yazmadan önce ne yazacağını söyler ve **senden onay alır**. `finalize` şunları yazar:

- `arch/` haritası: envanter, veri sahipliği, akış taslakları, kararlar, paket kartları;
- taban listesi: bugünkü ihlaller donar;
- risk alanları taslağı (`.claude/ownership.yaml`).

Sonra test komutu (`tests.run`) tek bir testle denenir, `nightshift layout check` temiz çıkmalıdır ve `nightshift layout audit` haritanın ne kadar güvenilir olduğunu söyler (kodla aynı akış, teste bağlı dal, testsiz dal).

Üç uyarı:

- **Akışlar taslaktır.** Koddan çıkarıldılar: kod ne yapıyorsa niyet diye yazıldı, koddaki hata da. Doğrulamanın yeşil olması davranışın doğru olduğunu göstermez; bunun için [health.md](../execution/health.md).
- **Risk alanları tahmindir.** Paket adlarından çıkarıldı; adı masum ama içeriği hassas bir paketi kaçırabilir.
- **Dağıtım.** `deploy/` varsa `nightshift layout deploy` senaryo tahminini verir; senaryoyu keşif seçmez, `/nightshift:shape` sorar.

Dosyaları gözden geçirip commit'lemek **senin** işindir.

## 4. İlk `/nightshift:shape`: bir kerelik bağlama

```text
/nightshift:shape <ilk istek>
```

İlk kullanımda bağlama adımı çalışır:

1. **Risk alanları.** Hangi bölümlere dokunan işin onayını isteyeceği gösterilir; eksik ya da fazlayı düzeltirsin.
2. **Özellik haritası.** Her özelliğin özellik kartı koddan doldurulur; sana yalnız amaç satırları toplu gösterilir.
3. **Ürün belgesi.** Koddan çıkmayanlar tek turda sorulur: kim için, başarı ölçüsü, bilerek yapılmayanlar, sıradaki yön.
4. **Dağıtım.** `nightshift layout check` P0 uyarısı veriyorsa dağıtım senaryosu konuşulur.
5. **Veri modeli** (SQL projede). `nightshift layout draft --data` koddaki tablolardan planlı veri modeli taslağı çıkarır; sana düz dille gösterilir ("kodda şu kayıtlar var …") ve kişisel veri olan alanlar sorulur. Onaylanınca `arch/data.yaml`'a yazılır; o andan sonra kodla plan arasındaki fark `nightshift layout data-diff` ile görünür. Gereksinim listesi (`arch/requirements.yaml`) burada yazılmaz; ilk yeni özellikle başlar.
6. **Eski kararlar.** Koddan görünen geri alınmaz kararlar tek tek sorulur: "Kod şunu yapıyor; bu bilinçli bir karar mı?" Yalnız onayladığın gerekçesiyle `arch/decisions.yaml`'a yazılır.
7. **Onay.** Belgeyi, risk alanlarını ve veri modelini sen onaylarsın.

Sonra isteğin normal şekillendirme akışından geçer: [../execution/feature-implementation.md](../execution/feature-implementation.md).

## Eski kod seni engellemez

Taban listesi sayesinde eski ihlaller dondurulmuştur. Yeni dosya yazan iş taban listesinin dışında kalan hatayla karşılaşırsa kapanmaz. Taban listesini büyütmek istersen `nightshift layout baseline --accept-growth` gerekir ve kapanışta onay ister.

## İlgili

[health.md](../execution/health.md), [../execution/feature-implementation.md](../execution/feature-implementation.md), [../before-you-start.md](../before-you-start.md).
