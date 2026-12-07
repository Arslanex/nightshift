# crew

Claude Code için rol tabanlı iş akışı eklentisi. Üç rol (writer, tester, reviewer), iş kaydı, atomik kilit, iş başına git worktree ve kapanış kapıları sağlar. Projeye özgü bilgi projenin `.claude/` klasöründe durur; paket genel kalır. Ayrıntı: [docs/architecture.md](docs/architecture.md).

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
| 4 | `start` ve `work` skill'leri | tamam |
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

İş kaydı, kilit ve olay dosyaları `.claude/work/` altına yazılır; `crew cancel` yalnız insan içindir.

## Ölçüm
`benchmarks/` altında deneme deposu, beş görev, gizli kabul testleri ve koşturucu bulunur: [benchmarks/tasks.md](benchmarks/tasks.md). `python3 benchmarks/run.py --selftest` API'ye gitmeden her görevin kabul testini sınar.

## Test
```bash
python3 -m unittest discover tests
```
