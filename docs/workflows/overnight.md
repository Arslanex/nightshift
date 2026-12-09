# Senaryo: gece yürütme

Bu belge planı onaylayıp bilgisayarı başında olmadan işin yürümesini anlatır: ön koşullar, plan onayı, ajanın kendi yaptıkları, sabaha bıraktıkları, kenara alınan iş ve sabah raporu. Fazlı planı olan ve geceye iş bırakmak isteyen herkes için.

## Ön koşullar (akşam, yatmadan önce)

- Plan hazır ve fazlar planlanmış (`crew plan`, `crew plan check P<n>` hatasız).
- **Claude Code izin ayarı** açık: `crew`, `git` ve test komutları izin listesinde, push/PR için `deny` kuralları yazılı ([../getting-started.md](../getting-started.md#claude-code-izin-ayarı)). İzin yoksa her komut onay penceresi açar ve döngü sabaha kadar bekler.
- **Veritabanı ve servisler ayakta** ve `.env` dolu ([../getting-started.md](../getting-started.md#veritabanı)). `crew env check` temiz olsun.
- Dal kararı verilmiş: biten işlerin birleşeceği dal seçilmiş. Karar verilmediyse crew şu anki dalda kalır ve bunu sabah raporuna yazar.
- Makine uyumuyor.

## Plan onayı

Plan gösterilirken onay isteyen görevler (mimari, ödeme, kimlik, yetki, şema) ayrıca listelenir:

```text
onay   P0-F01: risk C3 (sensitive) — onay bekliyor: crew plan approve P0 (onaysız kapanışta kullanıcıya sorulur)
onay   P0-I01: mimari görev (akış/paket/karar yazar) — onay bekliyor: crew plan approve P0 (onaysız kapanışta kullanıcıya sorulur)
```

Önce dal kararı alınır (onay o dala bağlanır). Sonra her faz için:

```bash
crew plan approve P0 --why "planı onaylıyorum"
```

```text
P0 planı onaylandı: 3 görev
  onaylı riskli görev P0-F01: risk C3 (sensitive)
  onaylı riskli görev P0-I01: mimari görev (akış/paket/karar yazar)
```

Onay, listelenen riskli görevlerin kapanıştaki insan onayının yerine geçer. **Reviewer yine inceler.** Onaydan sonra eklenen görev onaysızdır ve yeniden onay ister. Onayı yalnız sen verirsin; ana oturum `crew plan approve`'ı kendiliğinden çağırmaz.

## Yürütme

```text
/crew:start planı yürüt
```

Ana oturum şu döngüyü sormadan yürütür:

1. `crew next`: başlatılabilir görevleri verir; her biri için `crew take`, devam ettirilebilir işler için `crew claim`.
2. Writer yazar, tester koşar, gerekirse reviewer inceler; kırmızıysa düzeltme turu açılır.
3. `crew close <iş> --merge --remove-worktree`: iş kapanır, dalı yerelde seçtiğin dala birleşir.
4. Faz bitince `crew plan advance`: biten fazın dallarını birleştirir, fazı arşivler, sıradaki **onaylı** fazı etkinleştirir.
5. Yapacak bir şey kalmayınca durur ve `crew digest` raporunu verir.

## Ajanın kendi yaptıkları ve sabaha bıraktıkları

| Ajan kendisi yapar | Sabaha bırakır (kenara alır ya da durur) |
|---|---|
| `crew next`, `crew take`, `crew claim` | Planı değiştirmek (`crew plan add/phase/drop/approve`) |
| writer, tester, reviewer çağırmak | Onaysız fazı planlamak ya da etkinleştirmek |
| Düzeltme turları | Plan dışı mimari değişiklik ve `arch/decisions.yaml` |
| İş dalında commit | `git push`, PR, sürüm etiketi |
| `crew close --merge` (yerel birleştirme) | Deploy, production ya da dışa açık sisteme dokunmak |
| Birleşmeden sonra türetilen dosyaların yenilenmesi ve yerel commit'i | Veri silmek, `git reset --hard`, dal ya da worktree silmek (`crew close` dışında) |
| `crew plan advance` (yalnız onaylı faza) | Bağımlılık eklemek, ağdan kurmak |
| Takılan işi `crew block` ile kenara almak | İş kaydı dışına yazmak |
| Sonunda `crew digest` | `crew cancel` (yalnız insan) |

## Kenara alınan iş

Takılan iş döngüyü durdurmaz. Şu durumlarda iş kenara alınır (`crew block <iş> dogrulama-basarisiz "<soru>"`):

- tur sınırı aşıldı (`crew round` çıkış 3);
- süre bütçesi doldu (`crew beat` çıkış 4);
- kapanış "insan onayı yok" diyor (iş plan dışı): `karar-celiskisi` durumuyla kenara alınır, soru "ne onaylanacak" olur;
- bir kapı geçmiyor ve ajan gideremiyor (`dogrulama-basarisiz`).

Kenardaki işin paketi ve ona bağlı görevler bekler; `crew next` bağımsız olanları vermeye devam eder. **Bir görev kenarda kalırsa faz bitmez ve sonraki fazlar sabaha kalır.** Writer bir `crew flag` açtıysa öneri senin onayını ister; iş zaten bekler ve sabah raporuna kalır. Birleşmeyen (çakışan) iş çözülene kadar `crew next` yeni görev vermez.

## Sabah: `crew digest`

```bash
crew digest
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

Rapor biten işleri (birleşme durumu, onay türü), kenara alınanları ve sorularını, bekleyen görevleri, onay bekleyen önerileri, sıradaki fazın onay durumunu ve kesik işleri verir. Sonundaki numaralı "senden beklenen" listesi bütün kararlarını tek yerde toplar. Soruyu cevaplayınca `crew claim <iş>` işi geri alır ve döngü sürer. Ayrıntı: [../commands/plan.md](../commands/plan.md).

## Sabah yapacakların

1. `crew digest` oku, "senden beklenen" listesini cevapla.
2. Biten işlerin dalını gözden geçir; push, PR ve sürüm senin kararındır.
3. Kesik ya da takılan işi çöz ([../troubleshooting.md](../troubleshooting.md)).

## İlgili

[../safety.md](../safety.md), [../concepts.md](../concepts.md), [../agents.md](../agents.md).
