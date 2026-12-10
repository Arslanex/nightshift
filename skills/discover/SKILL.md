---
name: discover
description: Var olan bir projeyi nightshift'e bağlar: kodu okur, cevaplayamadığını kullanıcıya sorar, onayla mimari haritasını (arch/) yazar. Kodu olan ama arch/ klasörü olmayan projede bir kez kullanılır.
disable-model-invocation: true
---
Bu beceri terminal aracı `nightshift discover`'ı senin yerine yürütür ve sonucunu kullanıcıya düz dille anlatır. Kod değiştirilmez; yazılan yalnız `arch/` ve `.claude/` altındaki harita dosyalarıdır. Hiçbir şeyi commit'leme.

## 0. Ön koşul

- Proje bir git deposu olmalı (`git rev-parse --is-inside-work-tree`); değilse dur ve kullanıcıya söyle.
- `arch/architecture.yaml` varsa keşif yapılmış demektir: çalıştırma, `/nightshift:shape` ya da `/nightshift:health` öner.
- Commit'lenmemiş değişiklik varsa kullanıcıya söyle: keşfin yazdığı dosyaları ayırt etmek zorlaşır. Karar onun.

## 1. Keşfi koş

`nightshift discover run`. Birden çok kök adayı çıkarsa (monorepo) adayları kullanıcıya göster, seçtiğini `nightshift discover root <kök>` ile işle ve yeniden koş. Seçilmeyen kök (ör. `frontend/`) haritanın dışında kalır; bunu söyle.

## 2. Sonucu anlat

Altı satırı geçmeyen bir özet ver, iç terim kullanma:

- **Kapsam:** kaç dosya, kaç özellik, kaç giriş noktası, kaç test.
- **Düzen:** proje nasıl dizilmiş; katmanlar arası ters bağımlılık ya da döngü var mı.
- **Veri sızıntısı:** bir özelliğin başka bir özelliğin verisine doğrudan eriştiği yerlerin sayısı. Bunlar gerçek tasarım bulgusudur.
- **Standarda fark:** hata ve uyarı sayısı. Şunu açıkça söyle: bunlar dondurulacak, kullanıcıyı engellemeyecek; yalnız yeni ihlaller engellenir. En kalabalık iki kuralın ne dediğini tek cümleyle açıkla (kural kodlarının anlamı eklentinin `standards/backend/README.md` dosyasındaki "Zorunlu denetim" bölümündedir; bakmadan yorum yapma).

## 3. Soruları sor

`nightshift discover questions` açık soruları verir. Her soru için önce bak, sonra öner:

- Soru bir dosyaysa dosyayı aç (`nightshift discover files`, gerekirse dosyanın kendisi): içinde tek konu mu var, birden çok mu?
- Soru bir tabloysa kimin yazdığına, kimin yalnız okuduğuna bak (`nightshift discover group <alan>`).

Öneri kuralı:
- Dosya ya da tablo iki ya da daha çok özelliğin konusunu birlikte taşıyorsa, ya da birden çok özellik yazıyorsa: **ortak** (`-`). Soruda yalnız bir özelliğin adı geçiyor diye ona verme.
- Tek özellik yazıyor, diğerleri yalnız okuyorsa: yazan özelliğe.
- Karar veremiyorsan önerme; neye baktığını ve neden kararsız kaldığını söyle.

Soruları `AskUserQuestion` ile sor: en çok dördü bir arada, önerin başta ve tek cümle gerekçesiyle, "ortak" her zaman seçenekler arasında. Bu kararlar geri alınabilir (karar satırı değişir, harita yeniden üretilir); kullanıcıya öyle söyle. Cevabı gerekçesiyle işle: `nightshift discover answer <soru> <seçenek> --why "<kullanıcının ya da onayladığı gerekçe>"`. Kullanıcı onaylamadan cevap yazma.

## 4. Haritayı yaz

Yazmadan önce ne yazılacağını söyle ve onay al: `arch/` (envanter, veri sahipliği, akış taslakları, kararlar, paket kartları), taban listesi ve risk alanları taslağı (`.claude/ownership.yaml`). Sonra `nightshift discover finalize`. Geçici keşif klasörü silinir.

## 5. Yazılanı doğrula

1. **Test komutu.** Keşif `tests.run` satırını kilit dosyasından çıkarır (`uv.lock` → `uv run [--project <klasör>] pytest`, kökte `poetry.lock` → `poetry run pytest`, yoksa düz `pytest`). Tek bir test dosyasıyla dene (komuttaki `{ids}` yerine bir birim testinin yolu); çalışmıyorsa projenin kendi belgesindeki komuta göre düzelt, emin değilsen kullanıcıya sor. Programı bulunmayan komutu `nightshift layout verify --run` adıyla söyler, testleri "kaldı" saymaz.
2. `nightshift layout check`: taban listesi sayesinde temiz çıkmalı. Çıkmıyorsa nedenini söyle; taban listesini büyütme.
3. `nightshift layout anchor`: haritayı tek ekranda kullanıcıya göster.
4. `nightshift layout audit`: haritanın kalitesini ölç ve kullanıcıya özellik başına tek satır söyle: kaç akış kodla aynı, kaç dal bir teste bağlı, kaç dal gerçekten testsiz. Keşif, dalı sınayan tek test bulduğu yerde bağı kendisi yazar; "birden çok aday" ve "şüpheli bağ" kalanları `nightshift layout audit --details` dosya:satır ile listeler. Bunları sen düzeltme; `/nightshift:health` ve test görevleri içindir.

## 6. Kapanış

Üç şey söyle:
- **Akışlar taslaktır.** Koddan çıkarıldılar: kod ne yapıyorsa niyet diye yazıldı, koddaki hata da. Doğrulamanın yeşil olması davranışın doğru olduğunu göstermez; `/nightshift:health` özellik özellik geçer.
- **Risk alanları tahmindir.** Paket adlarından çıkarıldı; ilk `/nightshift:shape` kullanımında kullanıcıyla doğrulanır. Haritanın dışında kalan klasörler de alan alır: dağıtım ve CI `deploy` alanında; `package.json`'u olan kök klasör (ör. seçilmeyen frontend) kendi alanında, lint ve test komutları betiklerinden. Bunları kullanıcıya dosyayı okuyarak söyle; hiçbir alana girmeyenleri `nightshift unowned` verir.
- **Dağıtım.** `deploy/` klasörü varsa `nightshift layout deploy` dosyalardan senaryo tahminini ve standarda taşıma önerilerini verir; kaç dosyanın yerinde olduğunu ve en büyük üç taşımayı tek cümleyle söyle. Senaryoyu keşif seçmez: `/nightshift:shape` sorar.
- **Sıradaki adım:** dosyaları gözden geçirip commit'lemek kullanıcının işidir; ardından `/nightshift:shape <ilk istek>` (bir kerelik bağlama adımıyla başlar) ya da `/nightshift:health`.

## nightshift'in kendi engeli

nightshift'in kuralı, yapısı ya da aracı kullanıcının istediği işi yapmaya izin vermiyorsa, kendi içinde çelişiyorsa ya da yanlış davranıyorsa (projenin kendi hatası değil): işi kurallara uygun yoldan sürdür, sonra `/nightshift:issue` becerisini izle; kullanıcıya "bunu nightshift deposunda issue olarak açayım mı?" diye sor, yalnız evet derse gönder. Kapanışta `nightshift issue list --pending` boş değilse (alt ajanların taslakları) her biri için sor.
