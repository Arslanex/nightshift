# crew mimarisi

## İki parça
- **Paket (bu repo, genel):** roller, skill'ler, hook'lar, `bin/crew`, şemalar.
- **Proje (`.claude/` altında, özel):** `ownership.yaml`, kural ve kontrol dosyaları, iş kayıtları.
- Paket hiçbir projeye bağlı değildir: bağımsızlık testi izlenen dosyalarda projeye özgü ad ya da yol bırakmaz. Bağlama adımları ve örnekler: README ve `examples/`.
- Projeden projeye değişen bilgi projede, değişmeyen pakette durur.

## Roller
| Rol | Model | Yetki |
|---|---|---|
| writer | sonnet | yazar; yalnız iş kaydındaki dosyalar |
| tester | haiku | kapıları koşar; dosya değiştirmez |
| reviewer | opus | hüküm verir; dosya değiştirmez; bulguları must fix / should fix / nice to have diye gruplar (en fazla 10, dışarıda kalanın sayısı yazılır) |

Ekip bir ajan değil, parametredir: projedeki `.claude/ownership.yaml` yola göre alanı, kural dosyasını, kontrol dosyasını ve risk sınıfını verir.

## Akış
`/crew:start` → `crew open` (iş kaydı, atomik kilit, iş başına git worktree) → writer → tester → risk gerektiriyorsa reviewer (en fazla 2 düzeltme turu) → gerekiyorsa insan onayı → `crew close`. Reviewer hükmü yalnız must fix (hata, güvenlik, veri kaybı, kural ihlali, kapsam dışı dosya, bayat kanıt) varsa "düzeltilmeli" olur.

`crew cancel <iş> <not>` işi iptal eder, kilidi bırakır, olay yazar. Yalnız insan çağırır: writer, tester ve reviewer için guard engeller, skill metinleri ajana çağırmamasını söyler.

Akışı ana oturum yürütür; orkestratör ajanı yoktur.

## Durum
- İş kayıtları projede: `.claude/work/W-*.yaml` ve `events.jsonl` (git'te), `locks/` (git dışı).
- Eklenti klasörüne durum yazılmaz.

## Zorlama
- `guard_bash.py`: tester ve reviewer'ın yazan Bash komutlarını engeller.
- `guard_scope.py`: writer'ın iş kaydı dışına yazmasını engeller.
- `crew close`: kanıt commit'i HEAD ile aynı değilse, gereken inceleme/onay olayı yoksa ya da iş branch'inin taban commit'ine göre değişen dosyalardan biri iş kaydının dışındaysa (dosyaları listeler) ya da kayıtta taban yoksa kapatmaz.
- CI: `crew scope` aynı kapsam denetimini PR'da yapar.

Sınır: writer'ın Bash'ini hook yakalamaz (`sed -i` gibi bir komut iş kaydı dışına yazabilir). Bunu `crew close` ve CI kapsam adımı yakalar.

Koruma bağlantısı (belgeden ve canlı denemeden doğrulandı): hook girdisi alt ajan çağrısında `agent_type` taşır (`crew:tester` gibi); eklenti ajanları frontmatter'da hook tanımlayamaz. Bu yüzden korumalar `hooks/hooks.json`'dadır ve script `agent_type`'a göre süzer; ana oturuma karışmaz.

## Takılma önlemleri
- 2 tur sınırı; aynı hata ikinci kez çıkarsa dur.
- İş başına süre ve tur bütçesi.
- Dört engel durumu: eksik bağlam, yetki yok, karar çelişkisi, doğrulama başarısız.
- Yaşam sinyali kesilen kilit düşer.

## İlkeler
- Kuralı script ya da CI zorlar.
- Her bilginin tek kaynağı vardır.
- Rol dosyaları kısadır ve eylem tarif eder.
- Yeni parça ancak ölçümle girer.
- Koruma hook'ları şüphede engeller; diğer hook'lar hata verince oturumu durdurmaz ve süre sınırı taşır.
