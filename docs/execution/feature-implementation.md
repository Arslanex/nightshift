# Özellik uygulama

Bu belge, planlanmış bir özelliğin görevlerinin yazılmasını anlatır: her görevin döngüsü, sıra, senin devreye girdiğin yerler ve kapanıştan sonrası. Özelliğin tasarımı (sorular, davranış listesi, akış dosyası, görevler) bir önceki aşamadır: [../planning/feature-planning.md](../planning/feature-planning.md). Terimler: [../concepts.md](../concepts.md).

## Başlatma

Planlanmamış, tek seferlik bir iş:

```text
/nightshift:start Program listesinde son başvuru günü bugün olan program da açık görünsün
```

Plandaki görevler: fazı onaylayıp `/nightshift:start planı yürüt` ([overnight.md](overnight.md)). Döngü sıradaki görevleri `nightshift take` ile işe çevirir; seni yalnız gerektiğinde durdurur.

## Her görevin döngüsü

```text
/nightshift:start <görev ya da istek>
```

1. **İş açılır.** Dosyalar kilitlenir; işe ayrı bir worktree açılır (`nightshift open` ya da `nightshift take`).
2. **Yazar ajan kodu yazar.** Görev kartını ve haritayı okur (`nightshift plan show`, `nightshift layout anchor`); yalnız iş kaydındaki dosyalara yazar. Başka pakette değişiklik gerekirse yazmaz, bayrak açar.
3. **Tester koşar.** `nightshift gate` ile lint ve testler, akışlı işte `flows` kapısıyla akış doğrulaması ([testing.md](testing.md)).
4. **İnceleyici inceler** (risk sınıfı gerektiriyorsa): kural ve kontrol dosyalarına göre diff'e bakar, bulguları üç grupta verir (must fix, should fix, nice to have); hüküm "uygun" ya da "düzeltilmeli"dir. En çok iki düzeltme turu olur.
5. **Sen onaylarsın** (yalnız hassas sınıfta): "W-xxxx: değişikliğin özeti, risk C3, commit abc1234" gibi tek cümleyle sorulur. `nightshift approve W-xxxx --why "..."`.
6. **İş kapanır** (`nightshift close`). Rapor eksikse, kapı kırmızıysa ya da rapordan sonra commit değiştiyse kapanmaz.

Görevler katman sırasıyla ilerler. Aynı sıradaki farklı paketler paralel yürür. Planı görmek için `nightshift plan`, sıradakileri görmek için `nightshift next`, görev kartı için `nightshift plan show P1-F01`.

## Senin devreye girdiğin yerler

1. İlk işten önce dal kararı: işler hangi dalda toplansın.
2. Hassas sınıfta işin kendisini onaylamak.
3. Plansız işte birleştirme, push ve PR.

Bunların dışında sana üç durumda dönülür: bir kural isteğinle çelişirse, iki düzeltme turu yetmezse ya da başka bir pakette değişiklik gerekip yeni görev onayı istenirse. Bekleyenleri görmek için `/nightshift:work`.

## Kapanış sonrası

Kapanan işin commit kimliği ve dalı (`nightshift/W-xxxx`) sana bildirilir. Plansız işte birleştirme, push ve PR senin kararındır. Push yalnız söylediğin dala yapılır.

## İlgili

[overnight.md](overnight.md), [testing.md](testing.md), [health.md](health.md), [../user-guide.md](../user-guide.md#5-biten-işi-birleştirmek), [../architecture/agents.md](../architecture/agents.md).
