# Başlangıç

Bu belge nightshift'i ilk kez kuran geliştirici içindir. Gereksinimleri, kurulumu, Claude Code izin ayarını, veritabanının hazırlanmasını, `.env` dosyasının doldurulmasını ve ilk projenin adımlarını anlatır. Sonunda, otomatik kurulumun yetmediği durumlar için "Elle bağlama" bölümü vardır.

## Gereksinimler

- **Claude Code.** nightshift bir Claude Code eklentisidir.
- **Python 3.10 ya da üstü.** nightshift yalnız standart kütüphaneyi kullanır; kurulacak paket yoktur.
- **git.** Her iş ayrı bir worktree'de yürür. Worktree, aynı depodan ayrı bir klasöre açılan ikinci çalışma kopyasıdır; iş orada kendi dalında ilerler ve ana kopyanı bozmaz. Ana kopyada kurulu `node_modules` worktree'ye bağlanır, yeniden kurulmaz; sonradan kurulursa `nightshift claim` ya da `nightshift rescope` bağlar.
- **Docker** (yalnız projen veritabanı ya da başka servis kullanıyorsa): testler bu servislere bağlanır. Aşağıda "Veritabanı".

## Kurulum

Terminalde:

```bash
claude plugin install nightshift --marketplace Arslanex/nightshift
```

Alternatif olarak Claude Code içinde iki adımda:

```text
/plugin marketplace add Arslanex/nightshift
/plugin install nightshift@nightshift
```

Yerel kopyadan denemek için:

```bash
claude --plugin-dir /path/to/nightshift
```

Kurulumdan sonra `/nightshift:discover`, `/nightshift:shape`, `/nightshift:start`, `/nightshift:work`, `/nightshift:health`, `/nightshift:describe` ve `/nightshift:issue` komutları görünür. Doküman sunucusu (Context7) eklentiyle gelir; ayrıca kurulum ya da anahtar gerekmez. Dışarı giden iki yol vardır: Context7 ve yalnız senin onayınla açılan nightshift issue'ları (ayrıntı ve kapatma: [safety.md](architecture/safety.md#gizlilik)).

Proje bir git deposu olmalıdır. nightshift durumunu projenin kendi klasöründe tutar (`arch/`, `.claude/work/`, `.claude/plan/`); eklenti klasörüne bir şey yazılmaz.

## Güncelleme

Yeni sürüme geçmek için:

```bash
claude plugin marketplace update nightshift
```

```bash
claude plugin update nightshift@nightshift
```

Sonra Claude Code'u yeniden başlatın. Terminaldeki `nightshift` komutu kurulu eklentinin `bin/` klasöründen gelir; eklenti güncellenmezse eski sürüm çalışmaya devam eder. Sürümü `claude plugin list` gösterir.

### Eski adla (crew) kurduysanız

1.1.0'dan önce eklentinin adı `crew`, kataloğun adı `saas-crew` idi. Eski kurulumu kaldırıp yenisini kurun:

```bash
claude plugin uninstall crew@saas-crew
```

```bash
claude plugin marketplace remove saas-crew
```

```bash
claude plugin marketplace add Arslanex/nightshift
```

```bash
claude plugin install nightshift@nightshift
```

Sonra Claude Code'u yeniden başlatın. Beceriler artık `/nightshift:` önekiyle çağrılır (`/crew:start` yerine `/nightshift:start`). Projelerinizdeki kayıtlar olduğu gibi kalır: `.claude/work/`, `.claude/plan/` ve `arch/` aynıdır, `.claude/crew/issues/` taslakları ilk `nightshift issue` çağrısında `.claude/nightshift/issues/` altına taşınır. Terminalde `crew` komutu ve `CREW_WHO`, `CREW_ISSUE_REPO` değişkenleri bir sonraki büyük sürüme kadar çalışır. Projenin `.claude/settings.json` izin listesinde `Bash(crew *)` varsa `Bash(nightshift *)` ekleyin, elle verdiğiniz `mcp__plugin_crew_context7__*` izni varsa `mcp__plugin_nightshift_context7__*` yapın; yoksa gece akışı her komutta onay bekler. 1.1 öncesi açılmış işlerin `crew/W-xxxx` dalları bağımlılık birleştirmesinde ve sabah raporunda tanınır.

## Claude Code izin ayarı

nightshift sürekli `nightshift`, `git` ve test komutları çalıştırır. Bunlar Claude Code'un izin listesinde değilse her biri onay penceresi açar ve akış, sen cevap verene kadar bekler. Gece bıraktığın bir plan için bu kabul edilemez, gündüz de can sıkar. İzni projenin `.claude/settings.json` dosyasında sen verirsin; nightshift izin modunu kendisi değiştirmez.

```json
{
  "permissions": {
    "allow": [
      "Bash(nightshift *)",
      "Bash(git *)",
      "Bash(python3 -m pytest *)"
    ],
    "deny": [
      "Bash(git push *)",
      "Bash(gh pr *)",
      "Bash(gh release *)"
    ]
  }
}
```

Test komutunu kendi projenin komutuyla değiştir (`uv run pytest`, `npm test` gibi; hangisi olduğunu `arch/architecture.yaml` içindeki `tests.run` alanında görürsün; `.claude/ownership.yaml` onu `test: app` ile anar). Dağıtım araçları kullanıyorsan (`docker`, `ssh`, `kubectl` gibi) onları da `deny` listesine ekle.

**Geniş `git` izni `git push`'u da kapsar.** `Bash(git *)` yazdığında push de izinli olur. Bu yüzden `deny` kuralları şarttır: push, PR açmak ve sürüm yayımlamak senin kararındır. Deny kuralları komutun yazılışına bakar; `git -C . push` gibi başka yazılış eşleşmez. Asıl güvence ana oturumun izin tablosudur ([safety.md](architecture/safety.md#ana-oturumun-izin-tablosu)); alt ajanlarda ayrıca guard push'u engeller.

## Veritabanı

Testler çoğu projede bir veritabanına (genellikle Postgres) bağlanır. nightshift testleri `nightshift gate` ve `nightshift layout verify --run` ile koşar. `verify --run` servis kapalıyken dalı kırmızı değil "koşulamadı" sayar ve şunu yazar:

```text
ortam hazır değil: testler bağlanamadı; bu dallar ne geçti ne kaldı, servisleri başlatıp --run'ı yeniden koş.
```

`nightshift gate test` böyle ayırmaz: kapı komutunun çıkış koduna bakar, servis kapalıysa test komutu hata verir ve kapı kırmızı olur. Bu yüzden akşam bir plan bırakacaksan veritabanını önceden ayağa kaldır ve çalıştığını doğrula. Gece yarısı kapanan bir Docker Desktop ya da başlamamış bir servis, bütün test kapılarını bir anda düşürür.

1. Docker'ı başlat (daemon çalışmalı; "Cannot connect to the Docker daemon" ortam hatası sayılır).
2. Servisleri başlat. Dağıtım standardını kullanan projede bunun betiği `deploy/scripts/dev/start-services.sh`'dir ([deploy/overview.md](deploy/overview.md)); sende başka bir yöntem varsa onu kullan. Bu betiği ve `docker compose` komutlarını ajanlar koşamaz, sen koşarsın.
3. `.env` içindeki bağlantı değişkenlerinin (`DATABASE_URL` gibi) doğru olduğunu `nightshift env check` ile gör (aşağıda).
4. Bir test komutunu elle bir kez koş; geçtiğini gör.
5. Gece bırakıyorsan makinenin uyumadığından emin ol.

Hangi servisin neden açılamadığını `nightshift layout verify --run` çıktısındaki "bağlanılamayan adres" ve "başlatmak için" satırları söyler. Orada adı geçmeyen bir servis için komut uydurulmaz.

## .env

`.env` gerçek sırları (parola, anahtar, bağlantı adresi) taşır ve depoya girmez. Kuralın özü: **değerleri sen girersin; nightshift ve ajanları değer görmez.** Alt ajanlar `.env` dosyasını `Read`, `cat` ya da `grep` ile okuyamaz (guard engeller); ana oturum da okumamayı tercih eder.

Değişken adları ve açıklamaları depodaki `.env.example` dosyasındadır:

```text
# Veritabanı bağlantısı (postgresql://...)
DATABASE_URL=
# Oturum çerezi imza anahtarı
SESSION_SECRET=
```

Kendi `.env` dosyanı bu örnekten oluştur ve değerleri doldur. Sonra durumu değer görmeden kontrol et:

```bash
nightshift env check
```

Gerçek bir koşudan kısaltılmış çıktı (`.env`'de bir anahtar eksik, bir anahtar fazla, bir anahtar boş):

```text
.env ↔ .env.example
  eksik: MAIL_FROM
  fazla (örnekte yok): OLD_KEY
  boş: SESSION_SECRET
```

Yalnız **eksik** anahtar çıkış kodu 1 verir; fazla ve boş anahtarlar yalnız listelenir (çıkış 0). `.env` dosyası yoksa çıkış kodu 2'dir. `nightshift env keys` her anahtarı `dolu` ya da `boş` ve örnekteki açıklamasıyla listeler, değeri basmaz. Bir sırrı `.env`'e yazmak istersen değeri sohbete yazma; kendi terminalinde `nightshift env set ANAHTAR --stdin` koş, değeri oraya yaz. Ayrıntı: [commands/env.md](commands/env.md).

Yeni bir değişken gerekirse ajan adını ve açıklamasını `.env.example`'a yazar ya da raporunda ister; değeri yine sen girersin.

## İlk proje, adım adım

nightshift'i iki durumda kullanırsın: boş klasörde sıfırdan, ya da kodu olan bir projede.

### Boş klasör

1. Klasörü aç, `git init` yap, Claude Code'u başlat.
2. `/nightshift:shape girişimciler için mentor eşleştirme platformu` yaz. nightshift isteği özetler, en çok 5 turda (tur başına 4, toplam 20 soru) sorar, `arch/product.md` belgesini yazar ve fazları önerir.
3. Özeti, ürün belgesini ve fazları onayla. Onaydan sonra iskelet kurulur ve ilk fazın görevleri çıkar.
4. `/nightshift:start <ilk görev>` yaz. Ajanlar yazar, test eder, gerekirse inceler; onay gereken yerde sana sorulur.
5. `/nightshift:work` açık işleri ve bekleyen onayları gösterir.

Ayrıntı: [planning/new-project.md](planning/new-project.md).

### Kodu olan proje

1. `/nightshift:discover` yaz. nightshift projeyi koddan okur, bulduklarını özetler, cevaplayamadığını sana sorar ve onayınla `arch/` haritasını yazar.
2. Dosyaları gözden geçir ve commit'le (commit senin işindir).
3. `/nightshift:shape <ilk istek>` yaz. İlk kullanımda risk alanları, özellik haritası ve ürün belgesi seninle bir kez doğrulanır.

Ayrıntı: [planning/existing-project.md](planning/existing-project.md).

Küçük ve düşük riskli işte (metin, küçük düzeltme) şekillendirme atlanır; doğrudan `/nightshift:start` kullanılır.

## Elle bağlama

Keşif ve şekillendirme aşağıdakilerin çoğunu senin yerine üretir. Elle kurmak ya da düzeltmek istersen:

1. **`.claude/ownership.yaml`.** Taslağı `nightshift layout init` ve keşif kendisi yazar; haritadan yeniden üretmek için `nightshift layout ownership --write` (dosya yoksa) ya da `--refresh` (üretilmiş taslak). Gözden geçir. Dosya alanları (yollar, kural dosyası, kontrol dosyaları, risk, test ve lint komutları, kaynak kilitleri), `unowned` listesini ve risk tablosunu içerir. Örnek: [`examples/.claude/ownership.yaml`](../examples/.claude/ownership.yaml). Kontrol: `nightshift area <yol>...` yolu alana, kural dosyasına ve riske çözer; `nightshift unowned` hiçbir alana girmeyen dosyaları listeler.
2. **Kural dosyaları** (`.claude/rules/*.md`): yerleşim, yasaklar, test kuralı. Her yasağın yanında onu kimin zorladığı yazılır: bir test adı ya da `inceleme`. Örnek: [`examples/.claude/rules/api.md`](../examples/.claude/rules/api.md).
3. **Kontrol dosyaları** (`.claude/rules/checks/*.md`): reviewer'ın diff'e uyguladığı maddeler. Maddeyi diff'te bir satıra bağlayamayan reviewer bulgu yazmaz. Örnek: [`examples/.claude/rules/checks/security.md`](../examples/.claude/rules/checks/security.md).
4. **`AGENTS.md` satırları.** "Ne nerede" tablosu ajanların proje dosyalarını bulmasına yardım eder. Örnek: [`examples/AGENTS.snippet.md`](../examples/AGENTS.snippet.md).
5. **CI kapsam adımı.** Pull request'te `nightshift scope --base origin/<taban>` iş kaydı dışındaki dosyada kırmızı olur. Örnek workflow: [`examples/ci/nightshift-scope.yml`](../examples/ci/nightshift-scope.yml) (`NIGHTSHIFT_REPOSITORY` ve `NIGHTSHIFT_REF` depo değişkenleri her durumda tanımlı olmalıdır; workflow yoksa kırmızı olur).

Risk sınıfları ve kapılar için [concepts.md](concepts.md#risk-sınıfı) bölümüne bak. `nightshift cancel` yalnız insan içindir; ajanlar işi iptal edemez ve onay veremez.

## Sonraki adım

- Sözlük: [concepts.md](concepts.md)
- Sorun çıkarsa: [troubleshooting.md](troubleshooting.md)
- Gece bırakmak istiyorsan: [execution/overnight.md](execution/overnight.md)
- Gerçek projede adım adım kullanım: [user-guide.md](user-guide.md)
