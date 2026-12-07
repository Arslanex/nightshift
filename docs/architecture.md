# crew mimarisi

## İki parça
- **Paket (bu repo, genel):** roller, skill'ler, hook'lar, `bin/crew`, şemalar.
- **Proje (`.claude/` altında, özel):** `ownership.yaml`, kural ve kontrol dosyaları, iş kayıtları.
- Projeden projeye değişen bilgi projede, değişmeyen pakette durur.

## Roller
| Rol | Model | Yetki |
|---|---|---|
| writer | sonnet | yazar; yalnız iş kaydındaki dosyalar |
| tester | haiku | kapıları koşar; dosya değiştirmez |
| reviewer | opus | hüküm verir; dosya değiştirmez |

Ekip bir ajan değil, parametredir: projedeki `.claude/ownership.yaml` yola göre alanı, kural dosyasını, kontrol dosyasını ve risk sınıfını verir.

## Akış
`/crew:start` → `crew open` (iş kaydı, atomik kilit, iş başına git worktree) → writer → tester → risk gerektiriyorsa reviewer (en fazla 2 düzeltme turu) → gerekiyorsa insan onayı → `crew close`.

Akışı ana oturum yürütür; orkestratör ajanı yoktur.

## Durum
- İş kayıtları projede: `.claude/work/W-*.yaml` ve `events.jsonl` (git'te), `locks/` (git dışı).
- Eklenti klasörüne durum yazılmaz.

## Zorlama
- `guard_bash.py`: tester ve reviewer'ın yazan Bash komutlarını engeller.
- `guard_scope.py`: writer'ın iş kaydı dışına yazmasını engeller.
- `crew close`: kanıt commit'i HEAD ile aynı değilse ya da gereken inceleme/onay olayı yoksa kapatmaz.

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
