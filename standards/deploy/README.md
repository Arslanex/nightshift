# Dağıtım standardı (deploy/)

**Bir dosyanın adı, hangi senaryoda olursa olsun aynıdır; senaryo yalnız hangi dosyaların var olacağını söyler.** Örneğin production compose dosyası local-prod'da da staged'de de `deploy/docker/compose.production.yaml`'dır; local-prod'dan staged'e geçince yalnız `compose.staging.yaml` ve `compose.base.yaml` eklenir. Tek istisna single'dan çıkmaktır: single'ın tek `compose.yaml`'ı, `compose.production.yaml`'a (ve staged'de ortak kısmı `compose.base.yaml`'a) bölünür.

Bu standart şu düzeni varsayar: Docker Compose, GitHub Actions, ortam başına bir sunucu; nginx ve cloudflare isteğe bağlı kenardır. Başka bir CI ya da barındırma kullanan proje `deploy:` bloğunu yazmaz; o zaman yalnız P0 uyarısı ve P4 (sır dosyası) hatası kalır.

Senaryo `deploy:` bloğunda yazılıdır (`arch/system.yaml` varsa orada, yoksa `arch/architecture.yaml` içinde). Bu blok bir mimari karardır: nightshift'in şekillendirme adımı (`/nightshift:shape`) kullanıcıya sorar, `nightshift layout deploy-init` komutu yazar. Blok yoksa P4 dışındaki bütün kurallar yalnız uyarır.

```yaml
deploy:
  scenario: staged                                 # single | local-prod | staged
  environments: [development, staging, production] # staged'de qa eklenebilir
  edge: [nginx, cloudflare]                        # isteğe bağlı
  monitoring: true                                 # isteğe bağlı
  apps: [backend, frontend]                        # Dockerfile'ı olan uygulama klasörleri
```

## Senaryolar

| Senaryo | Ne zaman | Yerelde | Sunucuda |
|---|---|---|---|
| `single` | ilk sürüm, küçük proje | `compose.yaml` (aynı dosya) | `compose.yaml`, farklı `.env`; kurulum sunucuda elle `deploy-release.sh` ile |
| `local-prod` | tek sunucu, hızlı geliştirme | uygulama doğrudan (`uvicorn`, `npm run dev`); docker yalnız servisler | `compose.production.yaml` |
| `staged` | canlıdan önce deneme ortamı | aynı | `compose.staging.yaml`, `compose.production.yaml` (servisler `compose.base.yaml`'dan `extends` ile) |

Test ayrı bir ortam değildir: testler development servislerini (`scripts/dev/start-services.sh`) kullanır. Ayrı bir QA sunucusu yalnız staged'de, `--env qa` ile eklenir.

## Dosya ağacı (staged, nginx + cloudflare + izleme)

```
<uygulama>/Dockerfile            tek dosya; geliştirme ve canlı farkı build target ile
.env.example                     değişken adları; kodun okuduğu her değişken burada (P11; gerçek .env depoda durmaz)
seed/                            ürün verisi (deploy/ altında değil)
.github/workflows/
  test.yml                       her push'ta lint ve testler                  (her senaryo)
  deploy.yml                     ortak kurulum adımları (workflow_call)       (staged)
  <ortam>.yml                    elle tetiklenir, o ortama kurar              (local-prod, staged)
deploy/
  README.md                      ortamlar, komutlar, kurulum
  docker/
    compose.yaml                 (yalnız single) bütün servisler
    compose.base.yaml            (yalnız staged) ortak servis tanımları
    compose.<ortam>.yaml         development, qa, staging, production; tek -f ile çalışır (staged'de base'i extends ile kendisi çeker)
    compose.monitoring.yaml      (monitoring: true)
  edge/
    nginx/nginx.conf, conf.d/<ortam>.conf, conf.d/<ad>.conf, snippets/<ad>.conf
    cloudflare/tunnel.<ortam>.yaml
  data/                          veritabanı kurulumu, yedek (serbest)
  monitoring/                    izleme yapılandırması (serbest; monitoring: true)
  scripts/
    dev/      start-services.sh, start-dev.sh, ...      (geliştirici bilgisayarı)
    ci/       ...                                        (GitHub Actions'ta çalışır)
    server/   deploy-release.sh, ...                     (sunucuda çalışır)
    setup/ checks/ load/ lib/ monitoring/
```

Zorunlu dosyalar senaryodan türetilir: `nightshift layout deploy` hepsini ✓/✗ ile listeler. Her senaryoda: `README.md`, `scripts/dev/start-services.sh`, `scripts/dev/start-dev.sh`, `scripts/server/deploy-release.sh`, `test.yml`, `apps`'teki her uygulamanın `Dockerfile`'ı; artı senaryonun compose dosyaları, sunucu ortamlarının workflow'ları, seçilen kenarın ortam dosyaları.

## Komutlar

| Komut | Ne yapar | Kim |
|---|---|---|
| `nightshift layout deploy` | senaryo, dosyaların durumu, doğrulama komutları, kurala uymayanlar, taşıma önerileri | herkes (yazmaz) |
| `nightshift layout deploy-init <senaryo> [--env qa] [--edge nginx] [--edge cloudflare] [--monitoring] [--app X] [--dry-run]` | bloğu yazar, eksik zorunlu dosyaların iskeletini açar; var olan dosyaya ve taşınınca gelecek dosyaya dokunmaz | ana oturum, kullanıcı onayıyla |
| `nightshift layout check` | aşağıdaki P kurallarını projenin öbür yerleşim kurallarıyla (backend, frontend) birlikte denetler; hata varsa 1 ile çıkar | herkes |

İçeriği nightshift'in dağıtım yazarı (`nightshift:deployer` ajanı) yazar: resmi dokümana göre yazar, dosyaları doğrular (`docker compose ... config --quiet`, `cloudflared tunnel ingress validate`, `bash -n`, `shellcheck`), sunucuya dokunmaz. Container başlatmak ve `nginx -t` kullanıcının işidir (projenin `ownership.yaml`'ında bir alanın test komutu olarak yazılırsa tester da koşar).

## Zorunlu denetim (P kodları)

| Kod | Anlamı |
|---|---|
| P0 | deploy/ var ama `deploy:` bloğu yok (uyarı) |
| P1 | senaryonun zorunlu dosyası yok |
| P2 | dosya yukarıdaki ağacın dışında (doğru yer biliniyorsa `→` ile gösterilir). `data/` ve `monitoring/` içi serbesttir; `docker/`, `edge/`, `scripts/` içi ağaçtaki adlara uyar |
| P3 | bildirilmemiş ortam, kenar ya da izleme dosyası |
| P4 | sır dosyası depoda: `.env` ve her `.env.<ad>` (`.example`, `.sample`, `.template` hariç). Blok olsun olmasın hatadır. Dosyayı silmek yetmez: sır git geçmişinde kalır, değiştirilmesi (rotate) gerekir |
| P5 | seed verisi deploy/ altında (blok yokken uyarı) |
| P6 | betik adı küçük harf ve tireyle değil |
| P7 | `Dockerfile.<x>`: tek Dockerfile ve build target (uyarı) |
| P8 | iskelet doldurulmamış: `nightshift:todo` işareti duruyor (uyarı) |
| P9 | `deploy:` bloğu geçersiz |

Uyarı yazanlar dışındaki kodlar hatadır. Dağıtım hataları taban listesine (var olan hataları dondurup yalnız yenilerini sayan liste) girmez: blok bir tercihtir, seçildiğinde kurallar tam uygulanır. Var olan projede: `nightshift layout deploy` taşıma önerilerini verir; senaryo onaylanınca `deploy-init` bloğu yazar (taşınınca gelecek dosyaya iskelet açmaz); yerinde olmayan dosyalar o andan P2 hatasıdır, bu yüzden taşımalar ilk deployer görevidir. `deploy-init` yeniden koşulunca verilmeyen seçenekler (`--edge`, `--monitoring`, `--app`, `--env`) eski bloktan gelir; verilen seçenek eski değerin yerini alır (ör. `--app api` verilince apps yalnız `[api]` olur); senaryonun kendi ortamları her zaman vardır. Kenarı kaldırmak için `--edge none`, izlemeyi kaldırmak için `--no-monitoring`; qa'yı kaldırmak için blok elle düzeltilir.

Sunucudaki gerçek `.env`'i kullanıcı koyar (sunucuda ya da GitHub ortam sırlarında); nightshift ve ajanları ona dokunmaz. `<ortam>.yml` workflow'unu kimin tetikleyebileceği ve production'a onay gerekip gerekmediği GitHub'ın ortam koruma kurallarıyla (environment protection rules) ayarlanır; bu, depo sahibinin kararıdır.

## Sağlık denetimi ve kapanma

- Backend iskeleti iki uç açar: `/health/live` (süreç ayakta) ve `/health/ready` (bağımlılıklar hazır; değilse 503). Konteyner sağlık denetimi `ready`'ye, yeniden başlatma kararı `live`'a bakar; compose'da `healthcheck`, ters vekil arkasında `depends_on: condition: service_healthy`.
- Durdurma SIGTERM ile yapılır ve süreye (compose `stop_grace_period`) izin verilir: HTTP süren isteği, worker elindeki işi bitirir. Süre, en uzun işin süresinden kısa olmamalıdır; uzun işler parçalanır.

## Veritabanı rolleri

- Konteynerin kurulum kullanıcısı (`POSTGRES_USER`) superuser'dır ve RLS'yi her zaman aşar: uygulama onunla bağlanmaz.
- İki rol: göç rolü (tabloların sahibi; yalnız göç adımı `MIGRATION_DATABASE_URL` ile kullanır) ve uygulama rolü (`DATABASE_URL`; sahip, superuser ya da `BYPASSRLS` değil, yalnız gereken tablo yetkileri). Rolleri ilk kurulum betiği kurar: SQL projesinde `nightshift layout deploy-init` onu `deploy/data/postgres/initdb/01-roles.sh` olarak yazar (compose'da `/docker-entrypoint-initdb.d`'ye bağlanır; ad ve parolalar `.env`'de: `MIGRATION_DB_USER`, `MIGRATION_DB_PASSWORD`, `APP_DB_USER`, `APP_DB_PASSWORD`). Betik yeniden koşturulabilir; var olan veritabanında bir kez elle koşulur. Göç adımı `MIGRATION_DATABASE_URL` ile koşar; `nightshift layout check` bunları P10 ile uyarır.
- Backend'in `rls_problems()` denetimi bütünleşik testte uygulama rolüyle boş dönmelidir.
