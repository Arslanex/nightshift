# Senaryo: gece yürütme

Bu belge planı onaylayıp bilgisayarı başında olmadan işin yürümesini anlatır: ön koşullar, plan onayı, ajanın kendi yaptıkları, sabaha bıraktıkları, kenara alınan iş ve sabah raporu. Fazlı planı olan ve geceye iş bırakmak isteyen herkes için.

## Ön koşullar (akşam, yatmadan önce)

- Plan hazır ve fazlar planlanmış (`nightshift plan`, `nightshift plan check P<n>` hatasız).
- **Claude Code izin ayarı** açık: `nightshift`, `git` ve test komutları izin listesinde, push/PR için `deny` kuralları yazılı ([../before-you-start.md](../before-you-start.md#claude-code-izin-ayarı)). İzin yoksa her komut onay penceresi açar ve döngü sabaha kadar bekler.
- **Veritabanı ve servisler ayakta** ve `.env` dolu ([../before-you-start.md](../before-you-start.md#veritabanı)). `nightshift env check` temiz olsun.
- Dal kararı verilmiş: biten işlerin birleşeceği dal seçilmiş. Karar verilmediyse nightshift şu anki dalda kalır ve bunu sabah raporuna yazar.
- Makine uyumuyor.

## Plan onayı

Plan, onaydan önce yazılır: akışlar, `nightshift plan slice` ile görevler, `nightshift plan preview` ile tek ekran. Onay isteyen görevler (mimari, ödeme, kimlik, yetki, şema) ayrıca listelenir:

```text
onay   P0-F01: risk C3 (sensitive) — onay bekliyor: nightshift plan approve P0 (onaysız kapanışta kullanıcıya sorulur)
onay   P0-I01: mimari görev (akış/paket/karar yazar) — onay bekliyor: nightshift plan approve P0 (onaysız kapanışta kullanıcıya sorulur)
```

Önce dal kararı alınır (onay o dala bağlanır). Sonra durak fazı dışındaki her faz için (durak fazı önceden onaylanmaz, `plan advance` orada durur; [shape "Faz neyi ayırır"](../../skills/shape/SKILL.md)):

```bash
nightshift plan approve P0 --why "planı onaylıyorum"
```

```text
P0 planı onaylandı: 3 görev
  onaylı riskli görev P0-F01: risk C3 (sensitive)
  onaylı riskli görev P0-I01: mimari görev (akış/paket/karar yazar)
```

Onay, listelenen riskli görevlerin kapanıştaki insan onayının yerine geçer. **Reviewer yine inceler.** Onaydan sonra eklenen görev onaysızdır ve yeniden onay ister. Onayı yalnız sen verirsin; ana oturum `nightshift plan approve`'ı kendiliğinden çağırmaz.

## Yürütme

```text
/nightshift:start planı yürüt
```

Ana oturum şu döngüyü sormadan yürütür:

1. `nightshift next`: başlatılabilir görevleri verir; her biri için `nightshift take`, devam ettirilebilir işler için `nightshift claim`.
2. Writer yazar, tester koşar, gerekirse reviewer inceler; kırmızıysa düzeltme turu açılır.
3. `nightshift close <iş> --merge --remove-worktree`: iş kapanır, dalı yerelde seçtiğin dala birleşir.
4. Faz bitince `nightshift plan advance`: biten fazın dallarını birleştirir, bütün testleri ana dalda koşar (atlanan test kullanıcı kabul etmedikçe geçişi durdurur), faz kapısını koşar (veri kıyası ve FR akışları; açık farkta faz `active`'e döner, çıkış 3, sabah raporunun "senden beklenen" listesine girer; `nightshift next` "dur, kullanıcıya sor" diyorsa döngü durur), fazı arşivler, sıradaki **onaylı** fazı etkinleştirir. Durma biçimi `taslak` ise faz arşivlenince durur; sıradaki faz kendiliğinden başlamaz.
5. Yapacak bir şey kalmayınca durur ve `nightshift digest` raporunu verir. `taslak` iken rapor yazılan akışları, notları ve "bunlardan değiştirmek istediğin var mı?" sorusunu da taşır.

## Ajanın kendi yaptıkları ve sabaha bıraktıkları

| Ajan kendisi yapar | Sabaha bırakır (kenara alır ya da durur) |
|---|---|
| `nightshift next`, `nightshift take`, `nightshift claim` | Planı değiştirmek (`nightshift plan add/phase/drop/approve`) |
| writer, tester, reviewer çağırmak | Onaysız fazı planlamak ya da etkinleştirmek |
| Düzeltme turları | Plan dışı mimari değişiklik ve `arch/decisions.yaml` |
| İş dalında commit | `git push`, PR, sürüm etiketi |
| `nightshift close --merge` (yerel birleştirme) | Deploy, production ya da dışa açık sisteme dokunmak |
| Birleşmeden sonra türetilen dosyaların yenilenmesi ve yerel commit'i | Veri silmek, `git reset --hard`, dal ya da worktree silmek (`nightshift close` dışında) |
| `nightshift plan advance` (yalnız onaylı faza) | Bağımlılık eklemek, ağdan kurmak |
| Takılan işi `nightshift block` ile kenara almak | İş kaydı dışına yazmak |
| Sonunda `nightshift digest` | `nightshift cancel` (yalnız insan) |

## Kenara alınan iş

Takılan iş döngüyü durdurmaz. Şu durumlarda iş kenara alınır (`nightshift block <iş> dogrulama-basarisiz "<soru>"`):

- tur sınırı aşıldı (`nightshift round` çıkış 3);
- süre bütçesi doldu (`nightshift beat` çıkış 4);
- kapanış "insan onayı yok" diyor (iş plan dışı): `karar-celiskisi` durumuyla kenara alınır, soru "ne onaylanacak" olur;
- bir kapı geçmiyor ve ajan gideremiyor (`dogrulama-basarisiz`).

Kenardaki işin paketi ve ona bağlı görevler bekler; `nightshift next` bağımsız olanları vermeye devam eder. **Bir görev kenarda kalırsa faz bitmez ve sonraki fazlar sabaha kalır.** Writer bir `nightshift flag` açtıysa öneri senin onayını ister; iş zaten bekler ve sabah raporuna kalır. Birleşmeyen (çakışan) iş çözülene kadar `nightshift next` yeni görev vermez.

## Sabah: `nightshift digest`

```bash
nightshift digest
```

```text
plan:
  P0   active   Yürüyen iskelet — …
       lib, infra: 0/1 · features: 0/2 · çıkış akışı 0/1
kenara alınan işler:
  W-0001 P0-I01   (karar-celiskisi): Posta sağlayıcısı belirsiz: hangisi?
bekleyen görevler:
  P0-F01   katman sırası: alt katman bitmedi (P0-I01)
senden beklenen:
  1. W-0001 (P0-I01): Posta sağlayıcısı belirsiz: hangisi?
```

Rapor biten işleri (birleşme durumu, onay türü), kenara alınanları ve sorularını, bekleyen görevleri, onay bekleyen önerileri, sıradaki fazın onay durumunu ve kesik işleri verir. Sonundaki numaralı "senden beklenen" listesi bütün kararlarını tek yerde toplar. Soruyu cevaplayınca `nightshift claim <iş>` işi geri alır ve döngü sürer. Ayrıntı: [../commands/plan.md](../commands/plan.md).

## Sabah yapacakların

1. `nightshift digest` oku, "senden beklenen" listesini cevapla.
2. Biten işlerin dalını gözden geçir; push, PR ve sürüm senin kararındır.
3. Kesik ya da takılan işi çöz ([../troubleshooting.md](../troubleshooting.md)).

## İlgili

[../architecture/safety.md](../architecture/safety.md), [../concepts.md](../concepts.md), [../architecture/agents.md](../architecture/agents.md).
