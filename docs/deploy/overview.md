# Dağıtım standardı

Bu belge nightshift'in `deploy/` klasörü standardının insan için özetidir: senaryolar, dosya ağacı, komutlar ve denetim kodları. Projeyi sunucuya çıkaracak ve dağıtım dosyalarını nightshift'in deployer ajanıyla yazdıracak herkes için. Tam başvuru: [`standards/deploy/README.md`](../../standards/deploy/README.md). Adım adım süreç: [workflow.md](workflow.md).

## Temel fikir

**Bir dosyanın adı, hangi senaryoda olursa olsun aynıdır;** senaryo yalnız hangi dosyaların var olacağını söyler. Örneğin production compose dosyası her zaman `deploy/docker/compose.production.yaml`'dır. Standart şu düzeni varsayar: Docker Compose, GitHub Actions, ortam başına bir sunucu; nginx ve cloudflare isteğe bağlı kenardır. Başka bir CI ya da barındırma kullanan proje `deploy:` bloğunu yazmaz; o zaman P4 (sır dosyası) hata verir; blok yokken P4 dışındaki kodlar (P0 ve yanlış yerdeki dosya bulguları) yalnız uyarı olarak sürer; blok yazılınca ilgili kodlar hata olur.

Senaryo `deploy:` bloğunda yazılıdır (`arch/system.yaml` varsa orada, yoksa `arch/architecture.yaml` içinde) ve bir mimari karardır:

```yaml
deploy:
  scenario: staged                                 # single | local-prod | staged
  environments: [development, staging, production]
  edge: [nginx, cloudflare]                        # isteğe bağlı
  monitoring: true                                 # isteğe bağlı
  apps: [backend, frontend]                        # Dockerfile'ı olan uygulama klasörleri
```

## Senaryolar

| Senaryo | Ne zaman | Yerelde | Sunucuda |
|---|---|---|---|
| `single` | ilk sürüm, küçük proje | `compose.yaml` | aynı `compose.yaml`, farklı `.env`; kurulum sunucuda elle `deploy-release.sh` ile |
| `local-prod` | tek sunucu, hızlı geliştirme | uygulama doğrudan; docker yalnız servisler | `compose.production.yaml` |
| `staged` | canlıdan önce deneme ortamı | aynı | `compose.staging.yaml`, `compose.production.yaml` (ortak servisler `compose.base.yaml`'dan `extends` ile) |

Test ayrı bir ortam değildir: testler development servislerini (`scripts/dev/start-services.sh`) kullanır. Ayrı bir QA sunucusu yalnız staged'de eklenir. Büyümek dosya eklemektir; yalnız `single`'dan çıkarken tek compose dosyası bölünür.

## Dosya ağacı (staged, nginx + cloudflare + izleme)

```text
<uygulama>/Dockerfile            tek dosya; geliştirme ve canlı farkı build target ile
.env.example                     değişken adları (gerçek .env depoda durmaz)
seed/                            ürün verisi (deploy/ altında değil)
.github/workflows/
  test.yml                       her push'ta lint ve testler
  deploy.yml                     ortak kurulum adımları (staged)
  <ortam>.yml                    elle tetiklenir, o ortama kurar
deploy/
  README.md
  docker/   compose.yaml | compose.base.yaml | compose.<ortam>.yaml | compose.monitoring.yaml
  edge/     nginx/ (nginx.conf, conf.d/, snippets/) · cloudflare/tunnel.<ortam>.yaml
  data/     veritabanı kurulumu, yedek (serbest)
  monitoring/                    (serbest)
  scripts/  dev/ ci/ server/ setup/ checks/ load/ lib/ monitoring/
```

Zorunlu dosyalar senaryodan türetilir; `nightshift layout deploy` hepsini ✓ (var), ✗ (yok), … (iskelet doldurulmamış) ile listeler. Her senaryoda: `README.md`, `scripts/dev/start-services.sh`, `scripts/dev/start-dev.sh`, `scripts/server/deploy-release.sh`, `test.yml` ve `apps`'teki her uygulamanın `Dockerfile`'ı.

## Komutlar

| Komut | Ne yapar | Kim |
|---|---|---|
| `nightshift layout deploy` | senaryo, dosyaların durumu, doğrulama komutları, kurala uymayanlar, taşıma önerileri | herkes (yazmaz) |
| `nightshift layout deploy-init <senaryo> [--env qa] [--edge nginx] [--edge cloudflare] [--monitoring] [--app X] [--dry-run]` | bloğu yazar, eksik zorunlu dosyaların iskeletini açar; var olan dosyaya dokunmaz | ana oturum, senin onayınla |
| `nightshift layout check` | P kurallarını backend ve frontend kurallarıyla birlikte denetler | herkes |

`deploy-init` yeniden koşulunca verilmeyen seçenekler eski bloktan gelir; verilen seçenek eski değerin yerini alır. Kenarı kaldırmak için `--edge none`, izlemeyi kaldırmak için `--no-monitoring`. Başvuru: [commands/layout.md](../commands/layout.md).

İçeriği `nightshift:deployer` ajanı yazar ([agents.md](../architecture/agents.md#deployer)): resmi dokümana göre yazar, dosyaları statik doğrular, sunucuya dokunmaz. Container başlatmak ve `nginx -t` senin işindir.

## Denetim kodları (P)

| Kod | Anlamı |
|---|---|
| P0 | `deploy/` var ama `deploy:` bloğu yok (uyarı) |
| P1 | senaryonun zorunlu dosyası yok |
| P2 | dosya ağacın dışında (doğru yer biliniyorsa `→` ile gösterilir) |
| P3 | bildirilmemiş ortam, kenar ya da izleme dosyası |
| P4 | sır dosyası depoda (`.env`, `.env.<ad>`; `.example`, `.sample`, `.template` hariç). Dosyayı silmek yetmez: sır git geçmişinde kalır, değiştirilmesi gerekir |
| P5 | seed verisi `deploy/` altında (blok yokken uyarı) |
| P6 | betik adı küçük harf ve tireyle değil |
| P7 | `Dockerfile.<x>`: tek Dockerfile ve build target (uyarı) |
| P8 | iskelet doldurulmamış: `nightshift:todo` işareti duruyor (uyarı) |
| P9 | `deploy:` bloğu geçersiz |
| P10 | SQL projesinde: iki veritabanı rolünü kuran betik yok (ilk göçte `CREATE ROLE` da sayılır) ya da betik compose'daki postgres servisine `/docker-entrypoint-initdb.d` ile bağlanmamış; `.env.example`'da `DATABASE_URL` var ama `MIGRATION_DATABASE_URL` yok; `alembic upgrade`/`downgrade` koşan dağıtım dosyası ya da Dockerfile `MIGRATION_DATABASE_URL` kullanmıyor (göçün `env.py`'si onu okuyorsa uyarılmaz) (uyarı) |
| P11 | Kodla uyum: kodun okuduğu ortam değişkeni (`os.environ[...]`, `environ.get`, `getenv`, `os.environ.pop`, `"X" in os.environ`; `request.environ` gibi başka nesneler, atama, yorum, testler ve `HOME`/`CI`/`PYTEST_*` gibi platform değişkenleri hariç; yalnız Python) hiçbir `.env.example`'da (`deploy/` dahil) yok; `arch/runtime.yaml`'da iş ya da zamanlanmış iş var ama `deploy/docker` compose dosyalarında (development hariç) worker süreci yok (uyarı) |

Uyarı yazanlar dışındakiler hatadır. Dağıtım hataları taban listesine girmez: blok bir tercihtir, seçildiğinde kurallar tam uygulanır. Var olan projede blok yazılınca yerinde olmayan dosya P2 hatasıdır; bu yüzden taşımalar ilk deployer görevidir.

## Sağlık denetimi, kapanma ve veritabanı rolleri

- Backend iskeleti iki uç açar: `/health/live` (süreç ayakta) ve `/health/ready` (bağımlılıklar hazır; değilse 503). Konteyner sağlık denetimi `ready`'ye, yeniden başlatma `live`'a bakar.
- Durdurma SIGTERM ile yapılır ve compose `stop_grace_period` süresine izin verilir; süre, en uzun işin süresinden kısa olmamalıdır.
- Konteynerin kurulum kullanıcısı (`POSTGRES_USER`) superuser'dır ve RLS'yi (satır düzeyi güvenlik) her zaman aşar: uygulama onunla bağlanmaz. İki rol kullanılır: göç rolü (tabloların sahibi; `MIGRATION_DATABASE_URL`) ve uygulama rolü (`DATABASE_URL`; sahip, superuser ya da `BYPASSRLS` değil).
- SQL projesinde `nightshift layout deploy-init` iki rolü kuran betiği yazar: `deploy/data/postgres/initdb/01-roles.sh`. Compose'da bu klasör Postgres konteynerinin `/docker-entrypoint-initdb.d` klasörüne bağlanır; betik ilk açılışta bir kez koşar. Ad ve parolalar `.env`'den gelir (`MIGRATION_DB_USER`, `MIGRATION_DB_PASSWORD`, `APP_DB_USER`, `APP_DB_PASSWORD`). Sonraki göçlerin açtığı tablolar da uygulama rolüne varsayılan yetkiyle açılır. Betik yeniden koşturulabilir: initdb yalnız boş veri klasöründe koşar, var olan veritabanında betiği bir kez elle koşun (`docker compose exec db bash /docker-entrypoint-initdb.d/01-roles.sh`); `public`'teki var olan tablolar (`alembic_version` dahil), görünümler, bağımsız diziler ve enum tipleri göç rolüne geçer, uygulama rolü onlarda da veri yetkisi alır. Göç adımı `MIGRATION_DATABASE_URL` ile koşar.

Sunucudaki gerçek `.env`'i sen koyarsın (sunucuda ya da GitHub ortam sırlarında); nightshift ve ajanları ona dokunmaz.

## İlgili

[workflow.md](workflow.md), çok uygulamalı depo yerleşimi ([layout init](../commands/layout.md#nightshift-layout-init)), [../frontend/overview.md](../frontend/overview.md), [backend/health-and-ops.md](../backend/health-and-ops.md), [safety.md](../architecture/safety.md).
