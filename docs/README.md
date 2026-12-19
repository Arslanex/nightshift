# nightshift belgeleri

nightshift'i ilk kez kullanıyorsan sırayla **Başlamadan önce** ve **Kullanım rehberi**'ni oku; gerisi ihtiyaç duydukça.

```text
docs/
├── before-you-start.md          Başlamadan önce: kurulum, izinler, veritabanı, .env
├── user-guide.md                Kullanım rehberi: gerçek projede baştan sona
├── concepts.md                  Sözlük: iş, kapı, risk sınıfı, faz, görev, akış
├── troubleshooting.md           Sorun giderme: ret mesajları, çıkış kodları, takılan iş
│
├── planning/                    PLANLAMA (kod yazılmadan önce)
│   ├── new-project.md           Proje planlama: boş klasörden ürün tanımı ve fazlar
│   ├── existing-project.md      Var olan projeye bağlama: keşif ve arch/ haritası
│   └── feature-planning.md      Özellik planlama: davranış soruları, akış, dilim, önizleme
│
├── execution/                   UYGULAMA (kod yazılırken)
│   ├── feature-implementation.md  Özellik uygulama: görev döngüsü, onay, kapanış
│   ├── testing.md               Test ve tester: kapılar, süre sınırı, kırmızı kapı
│   ├── overnight.md             Gece yürütme: onaylı planı bırakmak, sabah raporu
│   └── health.md                Özelliklerin sağlığı
│
├── commands/                    KOMUTLAR
│   ├── README.md                Komut listesi: hepsi tek sayfada, backend/frontend
│   ├── slash.md                 /nightshift: komutları
│   ├── nightshift.md            İş komutları
│   ├── plan.md                  Plan komutları
│   ├── layout.md                Mimari komutları
│   └── discover.md, env.md, issue.md, shape.md
│
├── backend/                     BACKEND STANDARDI
│   └── overview.md …            katmanlar, kurallar, kiracı, sözleşme, olaylar
├── frontend/overview.md         FRONTEND STANDARDI
├── deploy/                      DAĞITIM
│   ├── overview.md              Dağıtım standardı
│   └── workflow.md              Dağıtım senaryosu, adım adım
│
├── architecture/                NIGHTSHIFT'İN İÇ YAPISI
│   ├── skills.md                Beceri mimarisi: beceri, ajan, CLI, hook
│   ├── agents.md                Ajanlar ve yetkileri
│   ├── safety.md                Hook'lar, guard'lar, gizlilik
│   ├── internals.md             Durum dosyaları, testler, sürüm düzeni
│   └── engines.md               Motor yükleme haritası: cephe, gövde, tanım yeri
│
└── arch-files.md                Projendeki arch/ dosyalarının biçimi
```

## Başla

| Belge | Ne anlatır |
|---|---|
| [before-you-start.md](before-you-start.md) | Gereksinimler, kurulum, güncelleme, izin ayarı, veritabanı, `.env`, elle bağlama |
| [user-guide.md](user-guide.md) | Gerçek projede adım adım: hazırlık, bağlama, ilk iş, birleştirme, plan, gece, onay, takılınca |
| [concepts.md](concepts.md) | Terimler sözlüğü |
| [troubleshooting.md](troubleshooting.md) | Ret mesajları, çıkış kodları, kesik ve engelli iş |

## Planlama

| Belge | Ne anlatır |
|---|---|
| [planning/new-project.md](planning/new-project.md) | Proje planlama: boş klasörden `/nightshift:shape` ile ürün tanımı, fazlar, iskelet |
| [planning/existing-project.md](planning/existing-project.md) | Var olan projeye bağlama: `/nightshift:discover`, sorular, harita, taban listesi |
| [planning/feature-planning.md](planning/feature-planning.md) | Özellik planlama: riske göre süreç, davranış turu, akış, dilim, önizleme, onay |

## Uygulama

| Belge | Ne anlatır |
|---|---|
| [execution/feature-implementation.md](execution/feature-implementation.md) | Özellik uygulama: görev döngüsü, sıra, onay, kapanış sonrası |
| [execution/testing.md](execution/testing.md) | Test ve tester: kapılar, süre sınırı, düzeltme turu, akış testleri, projeni hazırlamak |
| [execution/overnight.md](execution/overnight.md) | Gece yürütme: plan onayı, döngü, kenara alınan iş, sabah raporu |
| [execution/health.md](execution/health.md) | Var olan özelliklerin sağlığını gözden geçirmek |

## Komutlar

| Belge | Ne anlatır |
|---|---|
| [commands/README.md](commands/README.md) | **Komut listesi**: bütün komutlar tek sayfada, kim çalıştırır, backend ve frontend'de hangisi var |
| [commands/slash.md](commands/slash.md) | Slash komutları ayrıntılı |
| [commands/nightshift.md](commands/nightshift.md) | İş komutları: open, close, approve, gate, status … |
| [commands/plan.md](commands/plan.md) | Plan komutları: plan, next, take, digest … |
| [commands/layout.md](commands/layout.md) | Mimari komutları: check, verify, anchor, impact … |
| [commands/discover.md](commands/discover.md), [commands/env.md](commands/env.md), [commands/issue.md](commands/issue.md), [commands/shape.md](commands/shape.md) | Keşif, `.env`, issue, şekillendirme kaynağı |

## Standartlar

| Belge | Ne anlatır |
|---|---|
| [backend/overview.md](backend/overview.md) | Backend mimarisi: katmanlar ([core](backend/core.md), [lib](backend/lib.md), [infra](backend/infra.md), [features](backend/features.md), [interface](backend/interface.md)), [kurallar](backend/rules.md) |
| Backend SaaS konuları | [tenancy](backend/tenancy.md), [contracts](backend/contracts.md), [events](backend/events.md), [health-and-ops](backend/health-and-ops.md), [saas-patterns](backend/saas-patterns.md), uçtan uca örnek [walkthrough](backend/walkthrough.md) |
| [frontend/overview.md](frontend/overview.md) | Frontend standardı (React, TypeScript, Vite) |
| [deploy/overview.md](deploy/overview.md) | Dağıtım standardı (Docker Compose, nginx, Cloudflare Tunnel) |
| [deploy/workflow.md](deploy/workflow.md) | Dağıtım senaryosu adım adım |
| [arch-files.md](arch-files.md) | Projendeki `arch/` dosyalarının biçimi |

## nightshift'in iç yapısı

| Belge | Ne anlatır |
|---|---|
| [architecture/skills.md](architecture/skills.md) | **Beceri mimarisi**: beceri, ajan, CLI ve hook nasıl birlikte çalışır |
| [architecture/agents.md](architecture/agents.md) | Ajanlar, modelleri, rol başına izin tablosu |
| [architecture/safety.md](architecture/safety.md) | Guard'lar, ana oturumun izin tablosu, gizlilik |
| [architecture/internals.md](architecture/internals.md) | Durum dosyaları, klasör düzeni, testler, sürüm düzeni; katkı verecekler için |
| [architecture/engines.md](architecture/engines.md) | Motor yükleme haritası: her script’in türü, cephesi ve alınan adın tanım yeri |

Kökteki dosyalar: [README.md](../README.md) (tanıtım), [CHANGELOG.md](../CHANGELOG.md) (değişiklikler), [PRIVACY.md](../PRIVACY.md) (gizlilik).
