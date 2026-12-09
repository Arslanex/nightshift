# Senaryo: yeni özellik ekleme

Bu belge crew'a bağlı bir projeye yeni özellik eklemeyi anlatır: şekillendirme, riske göre sürecin ağırlığı, her görevin yazım döngüsü ve senin devreye girdiğin yerler. Çalışan bir projede özellik ekleyecek herkes için. Terimler: [../concepts.md](../concepts.md).

## 1. Şekillendirme

```text
/crew:shape <özellik>
```

crew önce değişikliğin nereye dokunduğunu söyler (`crew layout anchor`, `crew layout impact` ve eski kararlara bakarak), sonra riske göre sürecin ağırlığını seçer. Risk önce tahmin edilir, iş açılınca gerçek dosyalardan yeniden hesaplanır ve yükselebilir.

| İş | Örnek | Süreç |
|---|---|---|
| Düşük | Metin, görsel, var olan davranışta düzeltme | Soru yok; doğrudan `/crew:start` |
| Orta | Var olan yapıya yeni özellik, ekran ya da akış | Tek davranış turu, "şu durumda şu olur" listesiyle onay |
| Yüksek | Müşteri verisi, ödeme, yetki, veri şeması | Taze göz, teknik tasarım, geri dönüş planı, kod öncesi açık onay |

Yeni özellik, riski düşük görünse de en az bir davranış turu alır.

Orta ve yüksek işte özellik tanımı akışın `intent` alanına yazılır: `problem`, `who`, `success`, `out_of_scope`. Başarı ölçüsü yazılamıyorsa özellik hazır değildir ve crew bunu söyler.

Örnek kesit:

```text
crew:  Bu değişiklik şuralara dokunuyor: identity özelliği (kayıt akışı), users tablosu.
       Risk: yüksek (kimlik verisi). Önce davranışı konuşalım.
crew:  Karar: Kayıtlı bir e-postayla yeniden kayıt denenirse ne olsun?
       1. "Bu adres kayıtlı" de (öneri: anlaşılır; kimin kayıtlı olduğu dışarıdan öğrenilir)
       2. Ekranda bir şey değişmesin, hesabın sahibine posta gitsin
       3. Bilmiyorum, sen karar ver
```

Sonra davranışlar "şu durumda şu olur" listesi olarak gösterilir ve **sen onaylarsın**. Onaydan sonra akış dosyası (`arch/flows/<özellik>/<kavram>.yaml`) yazılır; niyet değişikliği senin onayını ister.

## 2. Görevler plana eklenir

Onaydan sonra görevler alttan üste dizilir: planlı bir paketi açan görev önce gelir ve `arch` türündedir. Plana eklemek (`crew plan add`) senin onayına bağlıdır. Her görev tek pakete dokunur.

## 3. Her görevin döngüsü

```text
/crew:start <görev ya da istek>
```

1. **İş açılır.** Dosyalar kilitlenir; işe ayrı bir worktree açılır (`crew open` ya da `crew take`).
2. **Writer yazar.** Görev kartını ve haritayı okur (`crew plan show`, `crew layout anchor`); yalnız iş kaydındaki dosyalara yazar. Başka pakette değişiklik gerekirse yazmaz, bayrak açar.
3. **Tester koşar.** `crew gate` ile lint ve testler, `crew layout verify --run` ile akış doğrulaması.
4. **Reviewer inceler** (risk gerektiriyorsa): kural ve kontrol dosyalarına göre diff'e bakar, bulguları üç grupta verir. En çok iki düzeltme turu olur.
5. **Sen onaylarsın** (yalnız hassas sınıfta): "W-xxxx: değişikliğin özeti, risk C3, commit abc1234" gibi tek cümleyle sorulur. `crew approve W-xxxx --why "..."`.
6. **İş kapanır** (`crew close`). Rapor eksikse, kapı kırmızıysa ya da commit değiştikten sonra rapor bayatsa kapanmaz.

Görevler katman sırasıyla ilerler. Aynı sıradaki farklı paketler paralel yürür. Planı görmek için `crew plan`, sıradakileri görmek için `crew next`, görev kartı için `crew plan show P1-F01`.

## Senin devreye girdiğin yerler

1. Özeti onaylamak.
2. Davranış sorularını cevaplamak.
3. "Şu durumda şu olur" listesini onaylamak.
4. Hassas alanda işin kendisini onaylamak.

Bunların dışında sana üç durumda dönülür: bir kural isteğinle çelişirse, iki düzeltme turu yetmezse ya da başka bir pakette değişiklik gerekip yeni görev onayı istenirse. Bekleyenleri görmek için `/crew:work`.

## Kapanış sonrası

Kapanan işin commit kimliği ve dalı (`crew/W-xxxx`) sana bildirilir. Plansız işte birleştirme, push ve PR senin kararındır. Push yalnız söylediğin dala yapılır.

## İlgili

[overnight.md](overnight.md), [health.md](health.md), [../agents.md](../agents.md).
