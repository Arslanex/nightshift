# Senaryo: var olan projeyi bağlama

Bu belge kodu zaten olan bir projeyi crew'a bağlamayı anlatır: keşif, sorular, harita ve ilk `/crew:shape`'in bir kerelik bağlama adımı. Var olan bir backend'i crew ile geliştirmeye başlayacak kişi için. Terimler: [../concepts.md](../concepts.md).

## 1. Keşif

```text
/crew:discover
```

Ön koşul: proje bir git deposu olmalı. `arch/architecture.yaml` varsa keşif yapılmıştır; tekrar çalışmaz. Commit'lenmemiş değişiklik varsa crew uyarır (keşfin yazdığı dosyaları ayırt etmek zorlaşır); karar senindir.

Keşif projeyi standarda uyduğunu varsaymadan koddan okur ve sonucu altı satırı geçmeyen bir özetle anlatır:

- **Kapsam:** kaç dosya, özellik, giriş noktası, test.
- **Düzen:** katmanlar arası ters bağımlılık ya da döngü var mı.
- **Veri sızıntısı:** bir özelliğin başka bir özelliğin verisine doğrudan eriştiği yerlerin sayısı.
- **Standarda fark:** hata ve uyarı sayısı. Bunlar dondurulur; seni engellemez, yalnız yeni ihlaller engellenir.

Monorepo'da birden çok kök adayı çıkabilir; seçtiğin kök haritaya girer, diğeri (ör. `frontend/`) dışında kalır.

## 2. Sorular

Kodun cevaplayamadığı yerler sana seçenekli soru olarak gelir. Çoğu "bu dosya ya da tablo hangi özelliğe ait" sorusudur ve **"ortak" her zaman bir seçenektir**. crew önce dosyaya ya da tablonun yazarlarına bakıp önerir: iki özelliğin konusunu birlikte taşıyan dosya ya da birden çok özelliğin yazdığı tablo ortaktır. Bu kararlar geri alınabilir: cevap değişir, harita yeniden üretilir.

```text
crew:  Karar: users_audit tablosu kimin olsun?
       1. ortak (iki özellik yazıyor; öneri)
       2. identity
       3. billing
sen:   1
```

Aynı adımlar terminalden de yürütülebilir:

```bash
crew discover run
crew discover questions
crew discover answer <soru> <cevap> --why "<neden>"
crew discover finalize
```

Başvuru: [../commands/discover.md](../commands/discover.md).

## 3. Haritayı yazma

crew yazmadan önce ne yazacağını söyler ve **senden onay alır**. `finalize` şunları yazar:

- `arch/` haritası: envanter, veri sahipliği, akış taslakları, kararlar, paket kartları;
- taban listesi: bugünkü ihlaller donar;
- risk alanları taslağı (`.claude/ownership.yaml`).

Sonra test komutu (`tests.run`) tek bir testle denenir, `crew layout check` temiz çıkmalıdır ve `crew layout audit` haritanın ne kadar güvenilir olduğunu söyler (kodla aynı akış, teste bağlı dal, testsiz dal).

Üç uyarı:

- **Akışlar taslaktır.** Koddan çıkarıldılar: kod ne yapıyorsa niyet diye yazıldı, koddaki hata da. Doğrulamanın yeşil olması davranışın doğru olduğunu göstermez; bunun için [health.md](health.md).
- **Risk alanları tahmindir.** Paket adlarından çıkarıldı; adı masum ama içeriği hassas bir paketi kaçırabilir.
- **Dağıtım.** `deploy/` varsa `crew layout deploy` senaryo tahminini verir; senaryoyu keşif seçmez, `/crew:shape` sorar.

Dosyaları gözden geçirip commit'lemek **senin** işindir.

## 4. İlk `/crew:shape`: bir kerelik bağlama

```text
/crew:shape <ilk istek>
```

İlk kullanımda bağlama adımı çalışır:

1. **Risk alanları.** Hangi bölümlere dokunan işin onayını isteyeceği gösterilir; eksik ya da fazlayı düzeltirsin.
2. **Özellik haritası.** Her özelliğin kartı koddan doldurulur; sana yalnız amaç satırları toplu gösterilir.
3. **Ürün belgesi.** Koddan çıkmayanlar tek turda sorulur: kim için, başarı ölçüsü, bilerek yapılmayanlar, sıradaki yön.
4. **Dağıtım.** `crew layout check` P0 uyarısı veriyorsa dağıtım senaryosu konuşulur.
5. **Eski kararlar.** Koddan görünen geri alınmaz kararlar tek tek sorulur: "Kod şunu yapıyor; bu bilinçli bir karar mı?" Yalnız onayladığın gerekçesiyle `arch/decisions.yaml`'a yazılır.
6. **Onay.** Belgeyi ve risk alanlarını sen onaylarsın.

Sonra isteğin normal şekillendirme akışından geçer: [new-feature.md](new-feature.md).

## Eski kod seni engellemez

Taban listesi sayesinde eski ihlaller dondurulmuştur. Yeni dosya yazan iş taban listesinin dışında kalan hatayla karşılaşırsa kapanmaz. Taban listesini büyütmek istersen `crew layout baseline --accept-growth` gerekir ve kapanışta onay ister.

## İlgili

[health.md](health.md), [new-feature.md](new-feature.md), [../getting-started.md](../getting-started.md).
