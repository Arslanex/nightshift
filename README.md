# crew

Claude Code için rol tabanlı iş akışı eklentisi. Üç yürütme rolü (writer, tester, reviewer) ve şekillendirmede bir taze göz (outsider), iş kaydı, atomik kilit, iş başına git worktree ve kapanış kapıları sağlar. Projeye özgü bilgi projenin `.claude/` klasöründe durur; paket genel kalır. Ayrıntı: [docs/architecture.md](docs/architecture.md).

## Deneme
```bash
claude --plugin-dir /path/to/crew
```
Düzenlemeden sonra oturumda `/reload-plugins`. Doğrulama:
```bash
claude plugin validate .
```

## Fazlar
| Faz | Kapsam | Durum |
|---|---|---|
| 1 | İskelet, mimari notu | tamam |
| 2 | `bin/crew`, şemalar, testler | tamam |
| 3 | Roller, koruma hook'ları | tamam |
| 4 | `shape`, `start` ve `work` skill'leri | tamam |
| 5 | Bir projeye bağlama | tamam (bkz. aşağıda) |
| 6 | Ölçüm düzeneği ([benchmarks/](benchmarks/)) | hazır, koşu yok |

## Bir projeye bağlama
Paket genel kalır; projeye özgü her şey projenin kendi deposundadır. Örnekler [examples/](examples/) altındadır.

1. **Kurulum.** Projenin `.claude/settings.json` dosyasında eklentiyi aç (`enabledPlugins`) ve paketin bulunduğu katalogu `extraKnownMarketplaces` ile tanıt.
2. **`.claude/ownership.yaml`.** Alanlar (yollar, kural dosyası, kontrol dosyaları, risk, test ve lint komutları, kaynak kilitleri), `unowned` listesi ve risk tablosu. Örnek: [examples/.claude/ownership.yaml](examples/.claude/ownership.yaml). Kontrol: `crew area <yol>...` ve `crew unowned` (her izlenen dosya bir alanda ya da `unowned` içinde olmalı).
3. **Kural dosyaları** (`.claude/rules/*.md`): yerleşim, yasaklar, test kuralı. Her yasağın yanında onu zorlayan testin adı ya da `inceleme` yazar. Örnek: [examples/.claude/rules/api.md](examples/.claude/rules/api.md).
4. **Kontrol dosyaları** (`.claude/rules/checks/*.md`): reviewer'ın diff'e uyguladığı maddeler. Örnek: [examples/.claude/rules/checks/security.md](examples/.claude/rules/checks/security.md).
5. **`AGENTS.md` satırları:** ownership, kural ve kontrol dosyalarının yeri ile `crew status`. Örnek: [examples/AGENTS.snippet.md](examples/AGENTS.snippet.md).
6. **CI kapsam adımı:** PR'da `crew scope --base origin/<taban>` çalıştırır; iş kaydı dışındaki dosyada kırmızı olur. Örnek: [examples/ci/crew-scope.yml](examples/ci/crew-scope.yml).
7. **Deneme:** `/crew:start <istek> --plan` hiçbir şey yazmadan planı gösterir.
8. **Büyük iş:** yeni ürün ya da riskli özellik için `/crew:shape <istek>`: crew önce sorar (ne, kim için, ilk sürümde ne var, nasıl davranır), fazlara böler, onayını alır; kod ondan sonra `/crew:start` ile yazılır.

İş kaydı, kilit ve olay dosyaları `.claude/work/` altına yazılır; `crew cancel` yalnız insan içindir.

## Mimari standardı

Her projede aynı klasör iskeleti ve import yönü; değişen yalnız projenin `arch/architecture.yaml` envanteri.

```bash
crew layout init backend --profile nosql     # ya da: init frontend
crew layout scaffold features chat           # paketi doğru yerde aç, envantere yaz
crew layout check                            # yerleşim, ad ve import kuralları
```

- `standards/backend/` ve `standards/frontend/`: çekirdek kurallar, profiller (`nosql`, `sql`), şablonlar.
- Writer yeni dosyayı kapalı yerleşim dışına yazamaz (`guard_scope`); `crew close` aynı denetimi çalıştırır.
- `arch/architecture.yaml` değişirse iş onay ister (yapısal değişiklik).
- Örnekler: `examples/architecture/` (sohbet botu, mesajlaşma, indirici, React arayüzü).

Proje haritası (Python backend): elle tutulan yalnız `arch/architecture.yaml` (`owns`, `tests`), `arch/flows/<feature>.yaml` (akış niyeti, kod sırasıyla adımlar) ve `arch/decisions.yaml` (onaylı kararlar); geri kalanı (`entries`, `auth`, `tests`, `runtime`, `packages/` kartları) `crew layout facts` koddan üretir. Tablo: `docs/architecture.md`.

```bash
crew layout anchor [features/billing]     # tek ekran harita; paketin yüzeyi, kullananları, dosyaları, akışları, testleri
crew layout plan identity.register        # niyette olup kodda olmayanlar, inşa sırasıyla
crew layout verify identity --run         # akış kontrol listesi: giriş, servis, adımlar, dallar, her dalın testi
crew layout impact --base main            # değişen paketler, yüzeyi değişenler, etkilenen akışlar ve testler
crew layout baseline                      # var olan projede eski ihlalleri dondur (yalnız küçülür)
```

- `crew open --flow identity.register`: işe `flows` kapısı eklenir; kapanışta akış tam olmalı.
- Akış dosyasının değişmesi, taban listesinin büyümesi ya da bir akış testinin değişmesi insan onayı ister.
- Örnekler: `examples/projects/identity/` (kayıt, giriş, çıkış), `examples/projects/downloader/` (YouTube indirici: HTTP, worker, iki feature; sıfırdan kuruldu).

Sıfırdan: `init` → `scaffold` (amaç satırını yaz) → `arch/flows/<feature>.yaml` (niyet) → `plan` → kod ve testler → `verify --run`.
Var olan projede:

```bash
crew layout init backend --discover       # envanter, feature sırası, profil, veri sahipliği koddan
crew layout check && crew layout baseline # eski ihlaller donar; yenileri engellenir
crew layout draft downloads               # dokunulan feature için akış taslağı; TODO'lar doldurulmadan geçmez
```

## Ölçüm
`benchmarks/` altında deneme deposu, beş görev, gizli kabul testleri ve koşturucu bulunur: [benchmarks/tasks.md](benchmarks/tasks.md). `python3 benchmarks/run.py --selftest` API'ye gitmeden her görevin kabul testini sınar.

## Test
```bash
python3 -m unittest discover tests
```
