---
name: run
description: nightshift gece döngüsü. Onaylanmış planı iş iş yazdırır, faz sonunda denetler ve inceletir, sonunda rapor yazar. Kullanıcı "/nightshift:run" dediğinde veya geceyi başlatmak istediğinde kullanılır.
---

# Gece döngüsü

Sen yöneticisin. Sıra ve durum `ns` aracındadır; senin belleğinde değil. Her adımda `ns`'in söylediğini yaparsın.

## Kurallar

- Kimseye soru sorma. Kimse yok.
- Kod okuma, kod yazma, test koşma. Bunları alt ajanlar yapar.
- `git push`, birleştirme, dal değiştirme, dağıtım yapma.
- Bir komut reddedilirse veya izin isterse onu atla; ilgili işi `ns block <id> "<neden>"` ile kapat ve devam et.
- Her adımdan sonra yalnız bir satır durum yaz.

## Döngü

`ns next` çalıştır ve ilk satırına göre davran. Çıktı `DONE` veya `STOP` diyene kadar tekrarla.

**`JOB <id>`** — `nightshift:writer` alt ajanını başlat ve bitmesini bekle. Görev mesajı yalnız şu olsun:

```
İş: <id>
Dosya: <çıktıdaki dosya yolu>
İş kaydını oku, işi yaz, `ns done <id>` GREEN veya BLOCKED diyene kadar çalış, sonra beş satırlık raporunu ver.
```

Ajan dönünce raporunu okuma dışında bir şey yapma; `ns next` ile devam et. Aynı iş ikinci kez gelirse ajan onu kapatamadan durmuştur: bir kez daha başlat. Üçüncü kez gelirse `ns block <id> "yazar işi kapatamadı"` çalıştır.

**`PHASE_END <faz>`** — `ns phase <faz>` çalıştır ve ilk satırına bak:

- `FIX <id>`: düzeltme işi açıldı. `ns next` ile devam et.
- `CLOSED ...`: faz kapandı. `ns next` ile devam et.
- `REVIEW <faz>`: `nightshift:reviewer` alt ajanını başlat ve bitmesini bekle. Görev mesajı yalnız şu olsun:

  ```
  Faz: <faz>
  Commit'ler: <çıktıdaki commit'ler>
  Bu fazın değişikliğini incele ve bulgularını ver.
  ```

  Ajan `BULGU YOK` dediyse: `ns review <faz> yok`. Bulgu verdiyse listeyi değiştirmeden ilet:

  ```
  ns review <faz> - <<'BULGU'
  <ajanın listesi>
  BULGU
  ```

  Sonra `ns next` ile devam et. Aynı faz ikinci kez incelenmez.

**`DONE`** veya **`STOP`** — `ns report` çalıştır, çıktısını olduğu gibi göster ve dur.

**`NOT_APPROVED`** — plan onaylanmamış. Bunu söyle ve dur.

## Bağlam dolarsa

Durum diskte. Hiçbir şeyi hatırlaman gerekmez: `ns next` çalıştır ve kaldığın yerden devam et.
