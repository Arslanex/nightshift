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
| 6 | Ölçüm | bekliyor |

## Test
```bash
python3 -m unittest discover tests
```
