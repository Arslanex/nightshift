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


## Mimari standardı (`crew layout`)

Kapalı yerleşim, projeden bağımsız bir motorla zorlanır (`scripts/layout.py`, yalnız stdlib).

- **Girdi:** projenin `architecture.yaml` dosyası (standart, profil, kaynak kökü, envanter, gerekçeli istisnalar) + `standards/<standart>/core.yaml` + isteğe bağlı profil.
- **Kurallar:** A1 kapalı yerleşim, A2 yasak adlar, A3 paket dosya kümeleri, A4 profil ve birim şekli, B1 katman matrisi, B2 yalıtım (lib paketleri, yüzeyler; çekirdek yüzey bilmez), B3 sıralı katman (yalnız paket kökü), B4 SDK hapsi, B5 kullanılmayan ya da yanlış katmandaki paket, C1 içerik kuralları (işleyicide `try` yok), S1 işleyici dosya adı = feature (webhooks'ta sağlayıcı), S2 zincir dosyası listede kayıtlı, S3 işleyici dosyası `HANDLERS`'ta kayıtlı.
- **Üç zorlama noktası:** `guard_scope` (yazma anında yalnız yerleşim ve ad kuralları), `crew close` (tüm kurallar; `architecture.yaml` değiştiyse insan onayı şart), CI (`crew layout check`).
- **Sınır:** Bash ile yazılan dosyayı hook görmez; `crew close` ve CI yakalar. "Mantık doğru katmanda mı" sorusunu makine yalnız kısmen yakalar (B5 gibi); kalanı reviewer'ın işidir.
- **Standartlar:** `backend` (core + `nosql`/`sql` profili) ve `frontend` (sayfa = veri, tembel widget, slotlu şablon). Yeni standart eklemek `standards/<ad>/core.yaml` yazmaktır; motor değişmez.

### Proje haritası (`scripts/archmap.py`)

Ajanın projeyi dosya dosya gezmeden bilmesi için. Elle tutulan iki şey var, geri kalanı koddan üretilir:

| Kaynak | Ne taşır | Kim değiştirir |
|---|---|---|
| `architecture.yaml` | envanter, `owns` (her veri tek feature'ın), `tests` (kök, gruplar, koşma komutu) | insan onayıyla |
| `features/<x>/[<kavram>/]flows.yaml` | akış niyeti: entry, service, steps (uses), outcomes (ok, hata ve sessiz dallar, her dalın testi) | insan onayıyla |
| paket `__init__.py` | ilk satır amaç, `__all__` yüzey | writer |

Denetimler:
- `check` (her zaman, kapıda): D1/D2 paket amacı ve yüzeyi; F0 akış şeması; F2 gizli bağımlılık (kod, adımlarda olmayan bir pakete gidiyor); F4 akışı olmayan giriş; F7 tanımsız dal (kod, outcomes'ta olmayan bir hata kodu atıyor); F8 HTTP'den giren akışın hata kodu `interface/http/errors.py` `STATUS`'ta yok; O1 başka feature'ın verisine doğrudan erişim. Kod henüz yoksa çelişki sayılmaz (sıfırdan projede eksikleri `plan` verir).
- `verify` (işin akışları için, kapanışta): yukarıdakilere ek olarak her adım kodda, her dal kodda, her dalın testi var (`--run` ile koşar).
- Bağımlılıklar tip ek açıklamalarından çözülür (kurucu parametreleri, alanlar, yerel atamalar), paket `__init__` yeniden dışa aktarımları izlenir. Tipsiz bağımlılık görünmez.
- `impact`: değişen paketin `__all__` imzaları tabana göre değiştiyse kullananlar da etkilenir; değişen paketi adım olarak kullanan akışların dal testleri her durumda koşar.
- Okuma araçları (dosya açmadan; ajanlar ve guard izinli): `anchor [<paket>]` harita ve paket kartı; `api <paket>` dışa açık yüzey imzalarıyla (kurucu, açık metotlar, alanlar, enum üyeleri; dosya:satır); `find <ad>` sınıf, fonksiyon, `Sınıf.metot`, uç yolu, akış, hata kodu, kayıt anahtarı ya da test nerede (en çok 20 satır); `errors <feature>` her hata kodu için değer → HTTP durumu → atıldığı satır → akış dalı → test.
- Taban listesi (`.claude/arch/baseline.json`): var olan projede eski ihlaller dondurulur; liste yalnız küçülür, büyütmek `--accept-growth` ve kapanışta onay ister. Writer bu komutu çalıştıramaz.

Akış girişleri, her biri kendi kayıt tablosunda doğrulanır (kayıt var ve servisin metodunu çağırıyor):

| Giriş | Yer | Tablo |
|---|---|---|
| `METOT /yol` | `interface/api/routes/<feature>.py` (ya da `admin`); yol = yüzey `PREFIX` + router `prefix` + uç | — (rota) |
| `webhook <sağlayıcı> <olay>` | `interface/webhooks/providers/<sağlayıcı>.py` | `EVENTS` |
| `ws <kanal>` | `interface/realtime/channels/*.py` | `CHANNELS` |
| `tool <ad>` | `interface/mcp/handlers/*.py` | `TOOLS` |
| `event <konu>` | `interface/events/topics/*.py` | `TOPICS` |
| `cli <komut>` | `interface/cli/commands/*.py` | `COMMANDS` |
| `job <tür>` / `schedule <ad>` | `worker/kinds.py` / `worker/schedules.py` | `KINDS` / `SCHEDULES` |
| `call` | başka feature'ın çağırdığı servis | sınıf paketin `__all__`'ında |

Hata kodu taşımayan dallar (aynı yanıtı dönen, sessizce atlayan) `returns` ile yazılır.

Giriş yüzeyleri kararı (ayrıntı `standards/backend/README.md`): `interface/http` taşıma çekirdeğidir, rota taşımaz; `api`, `admin`, `webhooks`, `realtime`, `mcp` onun yanında ayrı paketlerdir ve birbirini import etmez. Küçük projede `main.py` hepsini tek süreçte bağlar; büyüyünce aynı kod yüzey başına ayrı süreçte koşar. Ara katman üç seviyededir: çekirdek (her istek), yüzey (o yüzeyin kimliği), uç (`deps.py`). Hata → HTTP durumu tek tabloda. Şablonlar `standards/backend/surfaces/<ad>/`.

Benimseme (var olan proje):
1. `crew layout init backend --discover`: kaynak kökü, envanter, feature sırası (kullanan solda; döngü varsa bildirir), profil (sqlalchemy/alembic → sql) ve veri sahipliği (birden çok kullanan → shared ve not) koddan çıkar.
2. `crew layout check` → `crew layout baseline`: eski ihlaller donar.
3. Akışlar tembel eklenir: bir feature'a dokunan iş önce `crew layout draft <feature>` alır. Taslak girişleri, adımları ve hata dallarını koddan, hata dalı testlerini test gövdesindeki kod adından/değerinden bulur. "ok" dalında birden çok aday kalırsa biri büyük olasılıkla sessiz daldır. TODO kalan taslak şemadan geçmez.

## Plan: fazlar ve görevler (`crew plan`, `scripts/plan.py`)

Fazlı işin tek yeri `.claude/plan/`: `index.yaml` (faz başına tek satır), `P<n>.yaml` (amaç, çıkış akışları, görev başına tek satır), `backlog.yaml` (fazsız öneriler), `archive/` (biten fazlar). Görev kimliği `P<faz>-<katman kodu><sıra>` (ör. `P1-I01`); katman kodu ve sırası standardın `plan:` bloğundadır.

- **Durum tek kaynaktan:** görev satırındaki `status`, `work`, `on` alanlarını yalnız crew yazar; kaynak iş kaydıdır (`take` → taken, `block` → blocked, `flag` → waiting, `close` → done, iptal → failed). Faz, görevleri bitip çıkış akışlarının hepsi tamamlanmış görevlerce verify edilince kendiliğinden `done` olur.
- **Katman sırası:** fazda alt sıra (core/config → lib, infra → features → interface, worker) bitmeden üst sıranın görevi başlamaz; aynı sıradaki farklı paketler paralel yürür. Aynı pakete iki görev aynı anda dokunmaz; `after` açık bağımlılıktır. `crew next` başlatılabilecekleri ve bekleyenleri gerekçesiyle verir.
- **Katmanlı akış ve erteleme:** bir akış birden çok katmanın görevine bölünebilir (servis + dal testleri feature görevinde, uç üst katmanda, ayrı bir dal testi ayrı görevde). Alt katman görevinin kartı, üst görevin yazacağı eksikleri "→ P1-E01 yazar, sen yazma" diye işaretler; giriş dosyası ve `interface/` kayıtları o görevin dosyalarına girmez. `crew close` bu eksikleri (giriş, HTTP durumu, adıyla başka göreve verilmiş dal testi) teslim edecek açık görev varsa bekletmez, iş kaydına `deferred` olarak yazar. O görevlerin kapanışı akışı tam ister; teslim edecek görev düşürülürse faz `done` olmaz ve `crew plan check` hata verir.
- **Ortak kayıt dosyaları** (`HANDLERS`, `STATUS`, `KINDS`, `Container`, `SURFACES`): birçok görev aynı anda açabilir; her girdi kendi satırındadır, iş yalnız satır ekler (`crew close` değişen ya da silinen satırı reddeder), `.gitattributes` `merge=union` iki dalın eklemelerini yan yana birleştirir.
- **Bağımlılık dalları:** `crew take` tamamlanmış görevlerin dallarını yeni worktree'ye birleştirir ve tabanı oraya taşır; `crew claim` bekleyen işe beklediği görevin dalını birleştirir.
- **Bayrak:** writer kendi paketinin dışındaki değişikliği yazmaz; `crew flag W-xxxx <paket|akış> "<neden>"` önerilmiş bir görev açar (ya da fazdaki açık göreve bağlar) ve işi bekletir. Öneri ancak insan onayıyla (`crew plan approve`) dağıtıma girer. Reviewer `--backlog` ile birikime yazar.
- **Okuma araçları (kısa çıktı):** `crew plan`, `crew plan tasks [P] [--layer] [--kind] [--status] [--flow]`, `crew plan show <görev>` (görev kartı: paketin amacı ve yüzeyi, bağımlılık durumu, akış ve eksikleri, dosyalar, kayıt dosyaları, bitme ölçütü; en fazla 40 satır), `crew plan check`, `crew next`.
- **Yetki:** okuma herkese; `plan init|phase|add|approve|drop`, `take`, `archive` ana oturumun; `flag` writer'ın (reviewer yalnız `--backlog`); guard zorlar.
- **Arşiv:** `crew archive [--days N]` biten fazı `archive/` altına, kapanmış iş kayıtlarını olaylarıyla `.claude/work/archive/<yıl>.jsonl`'e taşır; kimlikler yeniden kullanılmaz.
