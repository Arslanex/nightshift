# Senaryo: dağıtım

Bu belge dağıtım dosyalarının (compose, nginx, Cloudflare Tunnel, betikler, GitHub workflow'ları, Dockerfile) nightshift ile nasıl hazırlandığını ve hangi adımların her zaman sende kaldığını anlatır. Projeyi canlıya çıkaracak herkes için. Standardın kendisi: [overview.md](overview.md).

## Önce karar: senaryo

Nerede ve nasıl çalışacağı bir mimari karardır; nightshift onu sana sorar (`/nightshift:shape` içinde, yeni üründe temel kararlar turunda; var olan projede dağıtıma dokunan istekte). Soru sonucuyla sorulur: "Canlıya çıkmadan önce değişiklikleri deneyeceğin ayrı bir ortam olacak mı?"

| Senaryo | Ne zaman |
|---|---|
| `single` | İlk sürüm, küçük proje: her yerde aynı `compose.yaml` |
| `local-prod` | Tek sunucu; yerelde uygulama doğrudan çalışır, sunucuda docker (öneri: ilk sürüm ve tek geliştirici) |
| `staged` | Canlıdan önce bir deneme sunucusu (staging); ödeme, müşteri verisi ya da birden çok kişi canlıya çıkarıyorsa |

Ayrıca kenar (nginx, Cloudflare Tunnel ya da ikisi) ve izleme istenip istenmediği sorulur; bilinmiyorsa nginx önerilir, tünel ve izleme sonraya bırakılır. Büyümek (single → local-prod → staged) dosya eklemektir; yalnız single'dan çıkarken tek compose dosyası ikiye bölünür. Karar `arch/decisions.yaml`'a kaydedilir.

## Adımlar

1. **Önizleme.** Ne yazılacağını görürsün (bu komut hiçbir şey yazmaz):

   ```bash
   nightshift layout deploy-init local-prod --edge nginx --dry-run
   ```

   ```text
   yeni blok:
     deploy:
       scenario: local-prod
       environments: [development, production]
       edge: [nginx]
   iskelet (yazılacak): .github/workflows/production.yml
   iskelet (yazılacak): deploy/docker/compose.production.yaml
   …
   var olan dosyalara dokunulmadı
   ```
2. **Onay ve yazma.** Sen onaylarsan aynı komut `--dry-run` olmadan koşar: `deploy:` bloğu yazılır (`arch/system.yaml` varsa oraya, yoksa `arch/architecture.yaml`'a) ve eksik dosyaların iskeleti açılır.
3. **Var olan projede taşıma.** `nightshift layout deploy` dosyaların nerede olması gerektiğini önerir. Blok yazılınca yerinde olmayan dosya `P2` hatasıdır; bu yüzden taşımalar ilk deployer görevi olur.
4. **İçeriği deployer yazar.** `/nightshift:start` dağıtım dosyalarını `nightshift:deployer` ajanına verir. Deployer resmi dokümana (Docker, nginx, Cloudflare, GitHub Actions) göre yazar, dosyaları statik doğrular ve commit'ler. Detay: [../architecture/agents.md](../architecture/agents.md#deployer).
5. **Doğrulama.** Deployer yalnız şunları koşar: `docker compose ... config --quiet`, `cloudflared tunnel ... ingress validate`, `bash -n`, `shellcheck`, `actionlint`, `hadolint`, `yamllint`, `nightshift layout check` (işinin dosyalarında P1–P9 hatası kalmamalı).
6. **Senin koşacakların.** Container başlatmak, `nginx -t`, betik koşmak ve test koşmak deployer'a kapalıdır (kendi yazdığı dosyalarla kod koşturmak olurdu). Deployer raporunda hangi doğrulamanın sana kaldığını yazar; `nightshift layout deploy` komutları verir.

## Her zaman sende kalanlar

Sunucuya bağlanmak (ssh, scp, rsync), uzak docker, container başlatmak, `docker push/login`, workflow tetiklemek (`gh`), tünel açmak, `git push`, PR, sürüm ve production'a her dokunuş. Sunucudaki gerçek `.env`'i de sen koyarsın (sunucuda ya da GitHub ortam sırlarında); nightshift ve ajanları ona dokunmaz. `<ortam>.yml` workflow'unu kimin tetikleyebileceği ve production'a onay gerekip gerekmediği GitHub'ın ortam koruma kurallarıyla ayarlanır; bu depo sahibinin kararıdır.

## Sık takılanlar

- **P4: `.env` depoda.** Dosyayı silmek yetmez; sır git geçmişinde kalır, değiştirmek (rotate) gerekir.
- **P8: iskelet doldurulmamış.** `nightshift:todo` işareti durdukça uyarı verir; deployer doldurunca siler.
- **P0: `deploy/` var, blok yok.** Senaryo kararını ver ve `deploy-init` ile yaz.

Bütün kodlar: [overview.md](overview.md#denetim-kodları-p).

## İlgili

[overview.md](overview.md), [../architecture/safety.md](../architecture/safety.md), [new-project.md](../planning/new-project.md).
