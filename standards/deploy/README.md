# Dağıtım standardı (deploy/)

**Dosya adları her senaryoda aynıdır; senaryo yalnız hangi dosyaların var olacağını söyler.** Proje büyüdükçe dosya eklenir, var olanın adı değişmez (tek istisna: single'dan çıkarken `compose.yaml` ikiye bölünür).

Senaryo `arch/architecture.yaml` içindeki `deploy:` bloğunda yazılıdır. Bu blok bir mimari karardır: `/crew:shape` kullanıcıya sorar, `crew layout deploy-init` yazar. Blok yoksa denetim yalnız uyarır (P0).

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
| `single` | ilk sürüm, küçük proje | `compose.yaml` (aynı dosya) | `compose.yaml`, farklı `.env` |
| `local-prod` | tek sunucu, hızlı geliştirme | uygulama doğrudan (`uvicorn`, `npm run dev`); docker yalnız servisler | `compose.production.yaml` |
| `staged` | canlıdan önce deneme ortamı | aynı | `compose.staging.yaml`, `compose.production.yaml` (servisler `compose.base.yaml`'dan `extends` ile) |

Test ayrı bir ortam değildir: testler development servislerini (`scripts/dev/start-services.sh`) kullanır. Ayrı bir QA sunucusu yalnız staged'de, `--env qa` ile eklenir.

## Dosya ağacı (staged, nginx + cloudflare + izleme)

```
<uygulama>/Dockerfile            tek dosya; geliştirme ve canlı farkı build target ile
.env.example                     değişken adları (gerçek .env depoda durmaz)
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
    compose.<ortam>.yaml         development, qa, staging, production; tek başına çalışır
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

Zorunlu dosyalar senaryodan türetilir: `crew layout deploy` hepsini ✓/✗ ile listeler. Her senaryoda: `README.md`, `scripts/dev/start-services.sh`, `scripts/dev/start-dev.sh`, `scripts/server/deploy-release.sh`, `test.yml`, `apps`'teki her uygulamanın `Dockerfile`'ı; artı senaryonun compose dosyaları, sunucu ortamlarının workflow'ları, seçilen kenarın ortam dosyaları.

## Komutlar

| Komut | Ne yapar | Kim |
|---|---|---|
| `crew layout deploy` | senaryo, dosyaların durumu, doğrulama komutları, kurala uymayanlar, taşıma önerileri | herkes (yazmaz) |
| `crew layout deploy-init <senaryo> [--env qa] [--edge nginx] [--edge cloudflare] [--monitoring] [--app X] [--dry-run]` | bloğu yazar, eksik zorunlu dosyaların iskeletini açar; var olan dosyaya ve taşınınca gelecek dosyaya dokunmaz | ana oturum, kullanıcı onayıyla |
| `crew layout check` | aşağıdaki P kurallarını backend/frontend kurallarıyla birlikte denetler | herkes |

İçeriği `crew:deployer` ajanı yazar: resmi dokümana göre yazar, dosyaları doğrular (`docker compose ... config --quiet`, `cloudflared tunnel ingress validate`, `bash -n`, `shellcheck`), sunucuya dokunmaz. Container başlatmak ve `nginx -t` tester'ın ya da kullanıcının işidir.

## Zorunlu denetim (P kodları)

| Kod | Anlamı |
|---|---|
| P0 | deploy/ var ama `deploy:` bloğu yok (uyarı) |
| P1 | senaryonun zorunlu dosyası yok |
| P2 | dosya kapalı yerleşimin dışında (doğru yer biliniyorsa `→` ile gösterilir) |
| P3 | bildirilmemiş ortam, kenar ya da izleme dosyası |
| P4 | sır dosyası depoda (`.env`, `.env.production`; `.example` hariç) |
| P5 | seed verisi deploy/ altında (blok yokken uyarı) |
| P6 | betik adı küçük harf ve tireyle değil |
| P7 | `Dockerfile.<x>`: tek Dockerfile ve build target (uyarı) |
| P8 | iskelet doldurulmamış: `crew:todo` işareti duruyor (uyarı) |
| P9 | `deploy:` bloğu geçersiz |

Dağıtım hataları taban listesine girmez: blok bir tercihtir, seçildiğinde kurallar tam uygulanır. Var olan projede: `crew layout deploy` taşıma önerilerini verir; senaryo onaylanınca `deploy-init` bloğu yazar (taşınınca gelecek dosyaya iskelet açmaz); yerinde olmayan dosyalar o andan P2 hatasıdır, bu yüzden taşımalar ilk deployer görevidir. `deploy-init` yeniden koşulunca verilmeyen seçenekler (`--edge`, `--monitoring`, `--app`, `--env`) eski bloktan gelir; kenarı kaldırmak için `--edge none`, izlemeyi kaldırmak için `--no-monitoring`.
