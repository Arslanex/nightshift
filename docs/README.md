# nightshift belgeleri

Bu klasör nightshift'in bütün belgelerini toplar. nightshift, Claude Code için bir eklentidir: bir fikri ya da var olan bir projeyi, konuşarak tasarlanan, fazlara bölünen ve denetimli yazılan bir sürece çevirir. Bu sayfa belgelerin haritasıdır; kim olduğuna göre hangi sırayla okuyacağını gösterir. Nereden başlayacağını bilmiyorsan [user-guide.md](user-guide.md) ile başla: gerçek projede kullanımı baştan sona anlatır.

## Okuma yolları

### Yeni kullanıcı (nightshift'i ilk kez kuruyorsun)

1. [getting-started.md](getting-started.md): gereksinimler, kurulum, izin ayarı, veritabanı, `.env`.
2. [user-guide.md](user-guide.md): gerçek projede kullanım rehberi; hazırlık, ilk iş, birleştirme, plan, gece, takıldığında.
3. [concepts.md](concepts.md): iş, kilit, kapı, risk sınıfı, faz, görev gibi sözcükler.
4. Durumuna göre bir senaryo: [sıfırdan proje](workflows/new-project.md), [var olan proje](workflows/existing-project.md), [yeni özellik](workflows/new-feature.md).
5. [troubleshooting.md](troubleshooting.md): takıldığında.

### Geceye iş bırakacak kişi

1. [workflows/overnight.md](workflows/overnight.md): planı onaylayıp bırakmak, sabah ne bulacağın.
2. [getting-started.md](getting-started.md#claude-code-izin-ayarı): kesintisiz yürümesi için izin ayarı ve ret kuralları.
3. [safety.md](safety.md): ajanların neyi yapamadığı; push, PR ve dağıtım neden senin işin.
4. [troubleshooting.md](troubleshooting.md): kenara alınan ve takılan iş.

### Backend geliştiricisi

1. [concepts.md](concepts.md), sonra [backend/overview.md](backend/overview.md).
2. Katman katman: [core](backend/core.md), [lib](backend/lib.md), [infra](backend/infra.md), [features](backend/features.md), [interface](backend/interface.md); denetim kuralları [rules](backend/rules.md).
3. SaaS konuları: [tenancy](backend/tenancy.md), [contracts](backend/contracts.md), [events](backend/events.md), [health-and-ops](backend/health-and-ops.md), [saas-patterns](backend/saas-patterns.md); uçtan uca örnek: [walkthrough](backend/walkthrough.md).
4. `arch/` dosyaları: [arch-files.md](arch-files.md).
5. Arayüz yazıyorsan [frontend.md](frontend.md), dağıtım yazıyorsan [deploy.md](deploy.md).

### Katkı verecek kişi

1. [internals.md](internals.md): iki parça, durum dosyaları, zorlama, klasör düzeni, testler, sürüm düzeni.
2. [agents.md](agents.md) ve [safety.md](safety.md): roller ve korumalar.
3. [commands/nightshift.md](commands/nightshift.md) ve [commands/layout.md](commands/layout.md): komut başvurusu.
4. Standartlar: [`standards/backend/README.md`](../standards/backend/README.md), [`standards/frontend/README.md`](../standards/frontend/README.md), [`standards/deploy/README.md`](../standards/deploy/README.md).

## Belge haritası

| Konu | Dosya |
|---|---|
| Kullanım rehberi (gerçek proje) | [user-guide.md](user-guide.md) |
| Kurulum ve ilk adımlar | [getting-started.md](getting-started.md) |
| Sözlük | [concepts.md](concepts.md) |
| Senaryo: sıfırdan proje | [workflows/new-project.md](workflows/new-project.md) |
| Senaryo: var olan projeyi bağlama | [workflows/existing-project.md](workflows/existing-project.md) |
| Senaryo: yeni özellik | [workflows/new-feature.md](workflows/new-feature.md) |
| Senaryo: gece yürütme | [workflows/overnight.md](workflows/overnight.md) |
| Senaryo: özelliklerin sağlığı | [workflows/health.md](workflows/health.md) |
| Senaryo: dağıtım | [workflows/deploy.md](workflows/deploy.md) |
| Roller ve izinleri | [agents.md](agents.md) |
| Hook'lar, guard'lar, gizlilik | [safety.md](safety.md) |
| Hata, ret mesajı, takılan iş | [troubleshooting.md](troubleshooting.md) |
| İç yapı, testler, sürüm düzeni | [internals.md](internals.md) |
| Frontend standardı (özet) | [frontend.md](frontend.md) |
| Dağıtım standardı (özet) | [deploy.md](deploy.md) |
| Slash komutları | [commands/slash.md](commands/slash.md) |
| `nightshift` komutu | [commands/nightshift.md](commands/nightshift.md) |
| `nightshift layout` | [commands/layout.md](commands/layout.md) |
| `nightshift plan`, `next`, `take`, `digest` | [commands/plan.md](commands/plan.md) |
| `nightshift discover` | [commands/discover.md](commands/discover.md) |
| `nightshift issue` | [commands/issue.md](commands/issue.md) |
| `nightshift env` | [commands/env.md](commands/env.md) |
| Backend: genel bakış | [backend/overview.md](backend/overview.md) |
| Backend: katmanlar | [core](backend/core.md), [lib](backend/lib.md), [infra](backend/infra.md), [features](backend/features.md), [interface](backend/interface.md) |
| Backend: kurallar (denetim kodları) | [backend/rules.md](backend/rules.md) |
| Backend: kiracı, sözleşme, olay, işletme, SaaS kalıpları | [tenancy](backend/tenancy.md), [contracts](backend/contracts.md), [events](backend/events.md), [health-and-ops](backend/health-and-ops.md), [saas-patterns](backend/saas-patterns.md) |
| Backend: uçtan uca örnek | [backend/walkthrough.md](backend/walkthrough.md) |
| `arch/` dosyaları | [arch-files.md](arch-files.md) |

Kökteki dosyalar: [README.md](../README.md) (tanıtım), [CHANGELOG.md](../CHANGELOG.md) (değişiklikler), [PRIVACY.md](../PRIVACY.md) (gizlilik).
