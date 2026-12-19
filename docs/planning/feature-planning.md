# Özellik planlama

Bu belge, nightshift'e bağlı bir projeye yeni bir özellik eklemeden önceki tasarım aşamasını anlatır: nightshift ne sorar, riske göre süreç nasıl hafifler ya da ağırlaşır, sonunda elinde ne olur. Kod bu aşamada yazılmaz. Yazım aşaması: [../execution/feature-implementation.md](../execution/feature-implementation.md).

Proje henüz bağlı değilse önce [existing-project.md](existing-project.md) (kodu olan proje) ya da [new-project.md](new-project.md) (boş klasör).

## Başlatma

```text
/nightshift:shape kurumlar program başvurularını toplu olarak dışa aktarabilsin
```

## 1. Etki ve risk

nightshift önce isteğini tek paragrafta özetler ve onayını alır. Sonra değişikliğin nereye dokunduğunu söyler: hangi özellik, hangi veri, hangi eski karar. Bunu haritadan bulur (`nightshift layout anchor`, `nightshift layout impact`, `arch/decisions.yaml`), dosya gezmez.

Ardından riske göre sürecin ağırlığını seçer:

| Risk | Örnek | Süreç |
|---|---|---|
| Düşük | Metin, görsel, var olan davranışta küçük düzeltme | Soru yok; doğrudan `/nightshift:start`. Yeni özellik düşük sayılmaz |
| Orta | Var olan yapıya yeni özellik, ekran ya da akış | Tek davranış turu ve "şu durumda şu olur" listesiyle onay |
| Yüksek | Müşteri verisi, ödeme, yetki, veri şeması, hesaplar arası ayrım | Taze göz, teknik tasarım, geri dönüş planı, kod öncesi açık onay |

Risk burada tahmindir. İş açılınca nightshift gerçek dosyalardan yeniden hesaplar ve gerekirse yükseltir.

## 2. Davranış turu

Orta ve yüksek riskte tek bir tur, en çok dört soru:

- Özellik nasıl başlar, kullanıcı sonunda ne alır?
- Liste boşken, hata olunca, sınır aşılınca ne olur?
- Yetkisi olmayan biri denerse ne olur?

Her soru bir karardır: seçenekler, önerilen seçenek ve gerekçesi, sonradan değiştirmenin bedeli. "Bilmiyorum, sen karar ver" geçerli bir cevaptır; öneri varsayım olarak kaydedilir.

```text
nightshift:  Bu değişiklik şuralara dokunuyor: identity özelliği (kayıt akışı), users tablosu.
       Risk: yüksek (kimlik verisi). Önce davranışı konuşalım.
nightshift:  Karar: Kayıtlı bir e-postayla yeniden kayıt denenirse ne olsun?
       1. "Bu adres kayıtlı" de (öneri: anlaşılır; kimin kayıtlı olduğu dışarıdan öğrenilir)
       2. Ekranda bir şey değişmesin, hesabın sahibine posta gitsin
       3. Bilmiyorum, sen karar ver
```

## 3. "Şu durumda şu olur" listesi

Cevaplardan özelliğin bütün dalları çıkarılır ve düz dille gösterilir:

```text
- Geçerli başvurular varsa: CSV dosyası iner, her başvuru bir satır.
- Hiç başvuru yoksa: "Dışa aktarılacak başvuru yok" mesajı, dosya inmez.
- Kullanıcı kurum yöneticisi değilse: 403, dosya inmez.
- 10.000'den fazla başvuru varsa: dosya e-postayla gönderilir.
```

**Sen onaylarsın.** Bu liste özelliğin sözleşmesidir: her dal bir teste bağlanır ve kapanışta her dalın testinin geçmesi istenir.

## 4. Akış dosyası

Onaydan sonra liste bir akış dosyasına yazılır: `arch/flows/<özellik>/<kavram>.yaml`. Dosyada akışın niyeti (`intent`: sorun, kim için, başarı ölçüsü, kapsam dışı), giriş noktası, kod adımları ve her dalın testi bulunur. Başarı ölçüsü yazılamıyorsa özellik hazır değildir; nightshift bunu söyler.

Akışın niyetini sonradan değiştirmek (dal eklemek, hata kodunu değiştirmek, girişi değiştirmek) senin onayını ister. Yalnız açıklamayı ya da adımları koda eşitlemek onay istemez.

Projede gereksinim listesi (`arch/requirements.yaml`) varsa özelliğin yetenekleri önce oraya satır olarak, yeni verisi `arch/data.yaml`'a yazılır (`nightshift layout check` tutarlılığı denetler); akış hangi gereksinimi karşıladığını `satisfies` ile söyler.

Akış dosyasının biçimi: [../arch-files.md](../arch-files.md).

## 5. Yüksek riskte ek adımlar

Ödeme, yetki, müşteri verisi ya da veri şemasına dokunan özellikte:

- **Taze göz.** Konuşmayı görmemiş ayrı bir ajan (outsider) yalnız özellik tanımını okur, belirsizlikleri ve çelişkileri listeler. Geri alınması pahalı olanlar sana soru olarak döner.
- **Geri dönüş planı.** Değişiklik geri alınırsa veri ne olur, yazılır.
- **Kod öncesi açık onay.** Bu adım atlanmaz.

## 6. Görevler, önizleme, onay

Akışlar yazıldıktan sonra plan onaydan önce biter. Sıra şudur: görevler, denetim, önizleme, senin onayın, sonra yazım.

FR'li özellikte görevler `nightshift plan slice P<n> <feature>` ile akışlardan kurulur. Aynı özelliğin akışları tek feature görevinde toplanır. Akışın andığı depo ve kütüphane ayrı görev olur. HTTP girişi `interface/api` ya da `/admin` yolunda `interface/admin` görevini açar. `job` ve `schedule` girişi `worker` görevini açar. `cli`, `event`, `webhook`, `ws` ve `tool` kendi yüzey görevini açar. `nightshift plan add` dilimin açmadığı iş içindir: FR'siz iskelet, ekran, düzeltme, bakım şeridi.

- Her görev tek bir pakete dokunur.
- Sıra alttan üste: önce altyapı ve kütüphane, sonra özellik, sonra API, worker ya da ekran.
- Yeni bir paket açılacaksa onu açan görev önce gelir ve `arch` türündedir (mimariyi değiştirdiği için onay ister).
- Kaynak kökü dışındaki işler (frontend, dağıtım) `side/<alan>` görevleridir ve sırası `--after` ile verilir.
- Planlı veri modeli varsa önce veri görevi gelir: eksikleri `nightshift layout data-diff --phase P<n>` verir. Gereksinim listesi varsa `nightshift plan check` fazın her gereksiniminin bir görevde karşılandığını denetler.

Plan, onaydan önce `nightshift plan preview P<n>` ile gösterilir: iş, kararlar, akışlar, veri, modüller, duraklar. Lib görevi varsa modül satırının altında tür ve dosya ağacı durur; kayıt `arch/libs.yaml` içindedir. İnceleme derinliğini `nightshift plan review` tutar; yazılmadıysa `önemli`. Plan bitmeden, `karar yok` dururken, `karar lib'de olmalı` dururken, lib ağacı yokken ya da kusurluyken, yüzey görevi açılmadan, yüzey envanterde yokken, giriş tanınmadığında ve geri alınmaz karar açıkken onay verilmez. Onay senin sözünledir: `nightshift plan approve P<n> --why "..."`.

Görev kartı `nightshift plan show P1-F01` yazarın okuyacağı çıktıdır.

## Bu aşamanın sonunda elinde olanlar

- Onaylanmış davranış listesi ve akış dosyası
- `arch/decisions.yaml`'da kararlar ve varsayımlar
- Dilimle açılmış, sıralı görevler
- Önizlemede görülen ve onaylanmış faz planı

Sıradaki adım görevleri yürütmek: [../execution/feature-implementation.md](../execution/feature-implementation.md).

## İlgili

[new-project.md](new-project.md), [existing-project.md](existing-project.md), [../commands/slash.md](../commands/slash.md#nightshiftshape), [../concepts.md](../concepts.md#akış).
