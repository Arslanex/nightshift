# Test ve tester

Bu belge nightshift'te bir işin nasıl test edildiğini anlatır: kapılar, tester ajanının ne yaptığı ve ne yapmadığı, test komutunun nereden geldiği, bir test kırmızı kalınca ne olduğu ve projeni buna nasıl hazırlayacağın.

## Temel fikir

Kodu yazan ajan kendi işini "geçti" diye kapatamaz. Testleri ayrı bir ajan, **tester**, koşar ve sonucu işin son commit'ine bağlı bir rapor olarak yazar. Kapanış bu raporu ister: rapor yoksa, kırmızıysa ya da raporun commit'inden sonra kod değiştiyse iş kapanmaz.

Tester **dosya değiştiremez**. Kırmızı bir testi düzeltmez, atlamaz, komutu değiştirmez; yalnız koşar ve yazar.

## Kapılar

Kapı, işin kapanabilmesi için geçmesi gereken otomatik denetimdir.

| Kapı | Ne koşar | Nereden gelir |
|---|---|---|
| `lint` | Alanın lint komutları, genellikle `nightshift layout check` (mimari kurallar) ve projenin lint aracı | `.claude/ownership.yaml` içindeki alanın `lint:` satırı |
| `test` | Alanın test komutu | `.claude/ownership.yaml` içindeki alanın `test:` satırı; taslağın yazdığı `test: app` komutu `arch/architecture.yaml` `tests.run`'dan alır (`{ids}` test kökü olur) |
| `flows` | İşin akışlarının her dalının testi; niyet, kod ve testin birbirini tutması | İş `--flow` ile açıldıysa eklenir |

İş açılırken nightshift dosyaların düştüğü bütün alanların kapılarını toplar ve iş kaydına yazar. `nightshift open` çıktısındaki `kapılar:` satırı bunları gösterir:

```text
W-0001 açıldı
  ...
  kapılar: lint (nightshift layout check), test (python -m pytest -q tests)
```

Kapı komutu `ownership.yaml`'dan **iş açılırken kopyalanır**. Komutu sonradan değiştirirsen açık iş eskisini kullanır; yenisini almak için `nightshift rescope W-xxxx`.

## Tester ne yapar

1. Worktree'nin temiz olduğunu ve hangi commit'te olduğunu doğrular. Ağaç kirliyse kapı koşmaz, işi kenara alır.
2. Her kapıyı **tam bir kez** koşar: `nightshift gate W-xxxx lint`, `nightshift gate W-xxxx test`, akışlı işte `nightshift gate W-xxxx flows`.
3. Geçen, kalan ve atlanan test sayılarını yazar. Atlanan her testin nedenini çıktıdan alır.
4. Kırmızı kapıda ilk hatanın dosya:satır ve mesajını kopyalar. Mimari denetimde işin kendi hatalarını önceden kalmış hatalardan ayırır.
5. Raporu son commit'e bağlar: `nightshift report W-xxxx --role tester --gate test=pass ...`.

Yorum, öneri ve hüküm yazmaz; bu inceleyicinin işidir.

## Süre sınırı

Her kapı komutu süre sınırıyla koşar: `gate_timeout_minutes`, varsayılan 20 dakika. Asılı kalan test (örneğin cevap vermeyen bir veritabanı bağlantısı) durdurulur ve kapı "süre aşıldı" ile düşer. Sınırı `ownership.yaml`'da değiştirebilirsin.

`flows` kapısında toplam sınır yoktur; her dalın testinin kendi sınırı vardır.

## Kapı kırmızı kalırsa

```text
tester: test kapısı kırmızı → yazar düzeltir → tester yeniden koşar
```

- İlk hata yazara verilir, yazar düzeltir, tester bütün kapıları yeniden koşar. Bu bir **düzeltme turudur**.
- En çok iki tur yapılır. İkinci turdan sonra da kırmızıysa iş sana döner (çıkış 3); onaylı plan gece yürütülürken iş kenara alınır ve sabah raporuna düşer.
- Aynı hata art arda iki koşuda çıkarsa tester işi kenara alır (`dogrulama-basarisiz`); yeni tur açılmaz.

## Ek bir test istemek

Tester her kapıyı argümansız ve bir kez koşar; ona kapı dışında komut verilemez (ham `pytest`, ortam değişkeni, kapsam ölçümü), koruma reddeder. Belirli bir test dosyasını ya da klasörü koşturmak isteyen yazar ve inceleyicidir; kapı komutuna yol eklerler:

```bash
nightshift gate W-0001 test -- tests/unit/features/evaluations
```

`--` sonrasındaki argümanlar kapı komutunun sonuna olduğu gibi eklenir. `flows` kapısı ek argüman almaz.

## Akış testleri (`flows`)

Akışlı bir işte (`arch/flows/` altında akışı olan özellik) her dal bir teste bağlıdır. `flows` kapısı `nightshift layout verify <akışlar> --base <base> --run` koşar:

- İşin akışlarını ve değişiklikten etkilenen akışları denetler.
- Her dalın testini ayrı koşar; çıktı yalnız eksik ya da kırmızı satırları basar.
- Taban commit'te de kırık olan dal ("önceden de böyleydi") kapıyı kırmaz; raporda yalnız sayısı yazılır. Ad listesi yalnız kısaldıysa da öncedendir.

Veritabanı kapalıysa `verify --run` dalları kırmızı değil "koşulamadı" sayar ve "ortam hazır değil" der. `test` kapısı bu ayrımı yapmaz: servis kapalıysa test komutu hata verir ve kapı kırmızı olur.

## Projeni hazırlamak

- [ ] **Test komutu `tests.run`'da doğru.** Projenin gerçek komutunu `arch/architecture.yaml` `tests.run`'a yaz (`uv run pytest -q {ids}`, `npm test -- {ids}` gibi); `ownership.yaml` onu `test: app` ile anar. Bir alana başka komut gerekiyorsa o alanın `test:` satırına liste olarak elle yazılır.
- [ ] **Komut proje kökünden ve worktree'den çalışıyor.** nightshift komutu işin worktree'sinde koşar; mutlak yol ya da senin kabuğuna özgü takma ad kullanma.
- [ ] **Testler bugün geçiyor.** Önceden kırmızı olan bir test ilgisiz işleri de kırmızı gösterir. Düzeltilemiyorsa nightshift'e ayrı bir düzeltme işi olarak ver.
- [ ] **Testler hızlı.** Kapılar her turda yeniden koşar; yavaş bir paket her işi yavaşlatır ve pahalılaştırır.
- [ ] **Servisler ayakta** (veritabanı, kuyruk). Test bunlara bağlanıyorsa onları sen başlatırsın; ajanlar `docker compose` koşamaz.
- [ ] **`.env` tam.** `nightshift env check` eksikleri değer göstermeden söyler. Tester `.env`'i okuyamaz; eksik değişken kapıyı etkiliyorsa raporunda adıyla yazar.
- [ ] **`tests.run` tek komut.** Aynı alan görev kapısının (`test: app`), faz çıkışının ve `verify --run`'ın komutudur; değiştirince açık işler `nightshift rescope W-xxxx` ile yeni komutu alır.

## Yazar da test yazar

Testleri yazan, kodu yazan yazar ajandır; tester yalnız koşar. Yazarın kuralları:

- Para, yetki, silme ya da veri bütünlüğü mantığı eklediğinde aynı işte ona test yazar.
- Akışlı işte her dalın testini yazıp adını akış dosyasındaki `test:` alanına bağlar.
- Bitirmeden önce testi ve lint'i kapı komutuyla kendisi de koşar; sonuç kaydedilmez, tester ayrıca koşar.

İnceleyici, riskli mantığın testinin var olduğunu dosya adıyla doğrular; yoksa bulgu yazar.

## İlgili

[feature-implementation.md](feature-implementation.md), [../commands/nightshift.md](../commands/nightshift.md#nightshift-gate), [../commands/layout.md](../commands/layout.md#nightshift-layout-verify), [../architecture/agents.md](../architecture/agents.md), [../troubleshooting.md](../troubleshooting.md).
