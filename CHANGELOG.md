# Değişiklik günlüğü

## 0.2.3 — 2026-12-08

### Düzeltildi
- Akış taslağı, çalışan sunucu ya da yük isteyen test gruplarından (`smoke`, `load`, `perf`, `bench`, `stress`) dal testi seçmez; bu testler olağan koşuda çalışmaz.
- Adı sınır ya da durum kodu söyleyen test (`flood`, `rate_limited`, `locked`, `exceeds`, `429`, `503` ...) başarılı dalın testi sayılmaz.

## 0.2.2 — 2026-12-08

### Düzeltildi
- Test komutu artık projeden çıkarılıyor: keşif ve `crew layout init` kilit dosyasına bakar (`uv.lock`, alt klasörde de; kökte `poetry.lock`) ve `tests.run` satırını ona göre yazar. Önceden her projeye `python -m pytest` yazılıyordu.
- `crew layout verify --run`, test komutunun programı makinede yoksa bunu adıyla söyler; önceden her test "kaldı" görünüyordu.

## 0.2.1 — 2026-12-08

### Eklendi
- `/crew:discover`: var olan projeyi bağlama artık bir beceri; keşfi koşar, sonucu düz dille anlatır, soruları seçenekli sorar ve onayla haritayı yazar.

## 0.2.0 — 2026-12-08

### Eklendi
- `/crew:shape`: istek kod yazılmadan önce sorularla ürün ya da özellik tanımına, fazlara ve onaya çevrilir. Yeni ürün, keşifle bağlanan proje ve var olan ürüne değişiklik için ayrı yollar.
- `/crew:health`: var olan özelliklerin akışlarını kullanıcıyla tek tek gözden geçirir (tamam mı, testler geçiyor mu, doğru mu).
- `outsider` ajanı: yalnız verilen tek belgeyi okuyan taze göz.
- Fazlı plan (`crew plan`, `crew next`, `crew archive`) ve faz sıra kapısı: bir faz arşivlenmeden sonraki etkinleşmez.
- Mimari haritası `arch/` klasöründe: envanter, akışlar, kararlar, türetilen dosyalar, paket kartları.
- `crew discover`: var olan projeyi koddan okuyup `arch/` üretir; risk alanları taslağını (`.claude/ownership.yaml`) da yazar.
- `crew layout ownership`: haritadan risk alanları taslağı.
- Planlı paketler (`planned:`): tasarımda öngörülen, kodu henüz açılmamış paketler.
- Feature sözleşmesi denetimi (C2–C6): servis `*In` alır `*Out` döner, depo model alır ve döner.
- Akışlarda isteğe bağlı `intent` alanı.
- Context7 doküman sunucusu eklentiyle gelir; yalnız writer kullanır.

### Değişti
- Feature paket kartı, akış dosyası değişince de bayatlar.
- Örnek projeler `arch/` yerleşimine ve feature sözleşmesine göre yeniden yazıldı.

## 0.1.0
- İlk sürüm: writer, tester, reviewer; iş kaydı, kilit, worktree, kapanış kapıları; `crew layout` standardı.
