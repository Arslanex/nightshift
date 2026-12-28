---
name: status
description: nightshift sabah raporu. Gecenin sonucunu, engelli işleri ve kişiyi bekleyen soruları gösterir. Kullanıcı "/nightshift:status" dediğinde veya gecenin nasıl geçtiğini sorduğunda kullanılır.
---

# Sabah raporu

1. `ns report` çalıştır.
2. Çıktıyı kişiye göster. Önce tek cümlelik sonuç: kaç iş bitti, kaç iş bitmedi.
3. Bitmeyen her iş için nedeni ve kişinin ne yapabileceğini söyle:
   - **engelli:** neden engellendi; iş tanımı mı eksik, yoksa kod mu geçmedi.
   - **atlandı:** hangi işe veya faza bağlıydı.
   - **kişiyi bekliyor:** hangi değerin kök `.env` dosyasına yazılması gerekiyor.
   - **kırmızı kapanan faz:** denetimin hangi satırı kırmızı.
   - **raporun başında gece hatası:** gece yarıda kesilmiştir (süre, bütçe veya araç hatası); nedenini ilk cümlede söyle.
   - **yarım iş:** saklandıysa rapor yerini yazar; silme, kişiye göster.
4. Arayüzü görmek için rapordaki komutları göster.
5. Birleştirme ve dağıtım kararı kişinindir; onu sen verme ve yapma.

Yeşil olmayan hiçbir şeyi yeşil gösterme. Rapor ile depo çelişiyorsa (`git log` ile bak) çelişkiyi söyle.

Kişi kalan işleri de bitirmek isterse: eksiği giderdikten sonra `/nightshift:plan` ile işleri güncelleyip yeniden onaylar, sonra `/nightshift:run`. Onay yeni bir gece başlatır: bitmeyen işler ve kırmızı fazlar yeniden açılır, bitenler kalır.
