# crew

Claude Code için bir eklenti: bir fikri ya da var olan bir projeyi, konuşarak tasarlanan, fazlara bölünen ve denetimli yazılan bir sürece çevirir.

- **Önce sorar, sonra yazar.** İstek, kod yazılmadan önce sorularla ürün ya da özellik tanımına ve fazlara çevrilir; onayın olmadan dosya açılmaz.
- **Mimari bilgisi projede kalır.** Envanter, akışlar, kararlar ve paket kartları projenin `arch/` klasöründe durur; ajanlar dosya gezmek yerine haritayı okur.
- **Roller ayrıdır.** Yazan (writer; dağıtım dosyalarında deployer), koşan (tester), inceleyen (reviewer) ve belgeye yabancı gözle bakan (outsider) ayrı ajanlardır.
- **Kurallar metinde kalmaz.** Dosya kilidi, kapsam sınırı, katman sırası, faz sırası ve kapanış kapıları script ve hook'larla zorlanır.

Adım adım kullanım: [docs/guide.md](docs/guide.md) · İç yapı: [docs/architecture.md](docs/architecture.md) · Değişiklikler: [CHANGELOG.md](CHANGELOG.md)

## Gereksinimler

- Claude Code
- Python 3.10 ya da üstü (yalnız standart kütüphane; kurulacak paket yok)
- git (her iş ayrı bir worktree'de yürür; ana kopyada kurulu `node_modules` worktree'ye bağlanır, yeniden kurulmaz; sonradan kurulursa `crew claim` ya da `crew rescope` bağlar)

## Kurulum

Claude Code içinde:

```text
/plugin install crew --marketplace Arslanex/saas-crew
```

Eski sürümlerde iki adım:

```text
/plugin marketplace add Arslanex/saas-crew
/plugin install crew@saas-crew
```

Yerel kopyadan denemek için:

```bash
claude --plugin-dir /path/to/saas-crew
```

Kurulumdan sonra `/crew:discover`, `/crew:shape`, `/crew:start`, `/crew:work`, `/crew:health`, `/crew:describe` ve `/crew:issue` komutları görünür. Doküman sunucusu (Context7) eklentiyle gelir; ayrıca kurulum ya da anahtar gerekmez.

## Hızlı başlangıç

### Sıfırdan proje

```text
/crew:shape girişimciler için mentor eşleştirme platformu
```

crew isteği özetler, en çok dört turda sorar (sorun ve ölçü, özellikler, ilk sürümün davranışı), `arch/product.md` belgesini yazar ve fazları önerir. Onayından sonra iskeleti kurar ve ilk fazın görevlerini çıkarır. Ardından:

```text
/crew:start <ilk görev>
```

### Var olan proje

```text
/crew:discover
```

crew projeyi koddan okur, bulduklarını özetler, cevaplayamadığını sana sorar ve onayınla `arch/` haritasını, taban listesini ve risk alanları taslağını yazar. Sonra:

```text
/crew:shape <ilk istek>
```

İlk kullanımda crew risk alanlarını, özellik haritasını ve ürün belgesini seninle bir kez doğrular; sonra isteği işler.

### Var olan özelliklerin sağlığı

```text
/crew:health            # tüm özellikler
/crew:health billing    # tek özellik
```

Her akış kullanıcının gözünden bir senaryo olarak anlatılır; sana yalnız ürün kararı olan durumlar seçenekli sorulur. Değiştirmek istediğin davranış düzeltme görevine dönüşür.

## Komutlar

| Komut | Ne yapar |
|---|---|
| `/crew:discover` | Var olan projeyi okur, sorar, onayla `arch/` haritasını yazar |
| `/crew:shape <istek>` | İsteği sorularla tanıma, fazlara ve onaya çevirir; kod yazmaz |
| `/crew:start <istek> [--plan]` | İşi açar, yazdırır, test ettirir, gerekirse incelemeye ve onaya götürür, kapatır; onaylı planı sormadan sonuna kadar yürütür |
| `/crew:work` | Açık işleri, engelleri ve bekleyen onayları özetler |
| `/crew:health [özellik]` | Var olan akışları seninle gözden geçirir |
| `/crew:describe <özellik>` | Akışlara insan dilinde açıklama yazar (her akışa özet, her adıma cümle); davranışa dokunmaz |
| `/crew:issue [ne oldu]` | crew'un kuralı ya da aracı işi engellediğinde "issue olarak açayım mı?" diye sorar; evet dersen temizlenmiş metinle crew deposunda açar (ajanlar da kendiliğinden kullanır) |

Terminalde `crew` komutu (ajanların ve senin kullandığın araçlar):

| Komut | Ne yapar |
|---|---|
| `crew layout init backend --profile <sql\|nosql>` / `crew layout init frontend` | Boş projede mimari iskeletini ve `arch/architecture.yaml` dosyasını kurar (kodu olan proje: `/crew:discover`) |
| `crew layout scaffold <katman> <ad> [--purpose "…"]` | Paketi doğru yerde açar ve envantere yazar |
| `crew layout check` | Yerleşim, ad, import yönü ve feature sözleşmesini denetler |
| `crew layout anchor [katman/paket]` | Tek ekran proje haritası ya da paketin ayrıntısı |
| `crew layout audit [özellik] [--details]` | Harita ne kadar doğru: kapsam, kodla uyum, teste bağlı dallar, gerçekten testsiz dallar (script; `--write-tests` var olan testleri eşler) |
| `crew layout flow <akış> [--part ...]` | Tek akışın girişi, adımları, dalları ve testleri (dosya açmadan) |
| `crew layout verify [akış] [--run]` | Akış, kod ve testler birbirini tutuyor mu |
| `crew layout impact <dosyalar>` | Değişikliğin etkilediği paketler, akışlar ve testler |
| `crew layout ownership [--write]` | Haritadan risk alanları taslağı |
| `crew layout deploy` | Dağıtım senaryosu, zorunlu dosyaların durumu, doğrulama komutları ve standarda taşıma önerileri |
| `crew layout deploy-init <senaryo>` | Dağıtım senaryosunu (`single`, `local-prod`, `staged`) yazar ve eksik dosyaların iskeletini açar |
| `crew discover run` / `finalize` | Var olan projeyi okur ve `arch/` üretir |
| `crew plan`, `crew next`, `crew archive` | Fazlar, görevler, sıradaki iş, biten fazın arşivi. Frontend ya da dağıtım görevi `--touch side/frontend`, `--touch side/deploy` alır (sırası `--after` ile) |
| `crew plan approve P<n>`, `crew plan advance`, `crew digest` | Planı (riskli görevleriyle) onayla; faz bitince birleştir, arşivle, sıradaki onaylı faza geç; sabah raporu |
| `crew status` | Açık işler, kilitler, engeller |
| `crew env` / `check` / `set` / `unset` | .env ile değer görmeden çalışma: anahtar adları, dolu/boş, `.env.example`'daki açıklama, eksik ve fazla anahtarlar; tek anahtar yazma (sır için `--stdin`). Alt ajanlar yalnız okur, `.env`'i doğrudan okuyamaz |
| `crew issue draft` / `show` / `send` / `list` / `drop` | crew'un kendi engeli (kural, yapı, araç hatası) için issue taslağı; metin temizlenir, sana gösterilir, yalnız onayınla crew deposunda açılır |

## Projede neler oluşur

| Yer | İçerik | Kim yazar |
|---|---|---|
| `arch/product.md` | Ürün tanımı, özellik kartları, fazlar | Sen onaylarsın |
| `arch/architecture.yaml` | Katmanlar, paket envanteri, planlı paketler, veri sahipliği, dağıtım senaryosu (`deploy:`) | Sen onaylarsın |
| `arch/flows/<özellik>/<kavram>.yaml` | Her akışın girişi, adımları, dalları ve testleri | Sen onaylarsın |
| `arch/decisions.yaml` | Onayladığın kararlar ve gerekçeleri | Sen onaylarsın |
| `arch/packages/`, `entries`, `auth`, `tests`, `runtime` | Koddan türetilen harita | Script |
| `.claude/ownership.yaml`, `.claude/rules/` | Risk alanları ve kurallar | Taslağı script, onayı sen |
| `.claude/work/`, `.claude/plan/` | İş kayıtları, kilitler, plan | Script |

Mimari standardı (katmanlar, dosya adları, feature sözleşmesi): [standards/backend/README.md](standards/backend/README.md) ve `standards/frontend/`. Dağıtım standardı (senaryolar, `deploy/` dosya adları): [standards/deploy/README.md](standards/deploy/README.md). Örnek projeler: [examples/projects/](examples/projects/) (kimlik servisi, indirici, React arayüzü).

## Elle bağlama (ayrıntı)

Keşif ve şekillendirme aşağıdakilerin çoğunu senin yerine üretir; elle kurmak ya da düzeltmek istersen:

1. **`.claude/ownership.yaml`.** Taslağı `crew layout ownership --write` haritadan üretir (keşif kendisi yazar); gözden geçir. Alanlar (yollar, kural dosyası, kontrol dosyaları, risk, test ve lint komutları, kaynak kilitleri), `unowned` listesi ve risk tablosu. Örnek: [examples/.claude/ownership.yaml](examples/.claude/ownership.yaml). Kontrol: `crew area <yol>...` ve `crew unowned`.
2. **Kural dosyaları** (`.claude/rules/*.md`): yerleşim, yasaklar, test kuralı. Örnek: [examples/.claude/rules/api.md](examples/.claude/rules/api.md).
3. **Kontrol dosyaları** (`.claude/rules/checks/*.md`): reviewer'ın diff'e uyguladığı maddeler. Örnek: [examples/.claude/rules/checks/security.md](examples/.claude/rules/checks/security.md).
4. **`AGENTS.md` satırları:** örnek [examples/AGENTS.snippet.md](examples/AGENTS.snippet.md).
5. **CI kapsam adımı:** PR'da `crew scope --base origin/<taban>` iş kaydı dışındaki dosyada kırmızı olur. Örnek: [examples/ci/crew-scope.yml](examples/ci/crew-scope.yml).

`crew cancel` yalnız insan içindir; ajanlar işi iptal edemez ve onay veremez.

Ana oturum da aynı çizgide durur: crew projesinde her oturumun başında eklenti bir izin tablosu verir. Okuma ve ölçme sorulmadan yapılır. Akış ve karar dosyaları, test bağlarının yazılması, kart onayı, plan değişikliği, ana çalışma dalına commit ve her push senin onayını ister. `/crew:` becerilerini yalnız sen başlatırsın; ajan gerektiğinde hangisini yazacağını söyler. Sessizlik onay sayılmaz.

Onaylı plan bunun tek istisnasıdır: planı (onay isteyen görevleri ayrıca listelenmiş hâliyle) `crew plan approve` ile onayladıysan `/crew:start planı yürüt` sana sormadan yazar, test eder, inceletir, kapatır, yerel dala birleştirir ve sıradaki onaylı faza geçer. Takılan işi kenara alıp bağımsız işlere devam eder; sabah `crew digest` raporu kararlarını tek listede toplar. Push, PR, deploy, plan değişikliği, mimari karar ve dışa açık işlemler yine sana sorulur.

## Geliştirme

```bash
python3 -m unittest discover tests            # yaklaşık 75 saniye
python3 scripts/guard_bash.py --self-test
python3 scripts/guard_scope.py --self-test
claude plugin validate .
```

Düzenlemeden sonra açık oturumda `/reload-plugins`. Ölçüm düzeneği: [benchmarks/tasks.md](benchmarks/tasks.md).

## Gizlilik

crew kendi başına veri toplamaz ve göndermez; bütün durum projenin klasöründe durur. Dışarıya iki yol var: writer ajanının kütüphane dokümanı için kullandığı Context7 sunucusu (kapatılabilir) ve crew'un kendi engeli için yalnız senin onayınla, temizlenmiş metinle açılan crew issue'ları. Ayrıntı: [PRIVACY.md](PRIVACY.md).

## Lisans

[MIT](LICENSE). Üçüncü taraf bildirimleri: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
