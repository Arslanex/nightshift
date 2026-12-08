# Değişiklik günlüğü

## 0.4.0 — 2026-12-08

### Değişti (geriye uyumsuz)
- Akış dosyalarında feature başına tek klasör var; alt klasör açılmaz. İç içe alt paketin akışları noktalı dosya adına yazılır: `features/billing/catalog/admin/` → `arch/flows/billing/catalog.admin.yaml`. Kimlikler değişmez (`billing.catalog.admin.create_plan`); kimlikten dosya: ilk parça klasör, son parça akışın adı, aradakiler noktalı dosya adı. Alt klasördeki akış dosyası F0 hatasıdır.

### Eklendi
- `crew layout audit [<feature>] [--details] [--write-tests]`: haritanın kalitesini script ile ölçer (token harcamaz): yapı, kapsam (her giriş bir akışta mı), akışların kodla uyumu, teste bağlı dallar, bağsız dalların kaçının aslında test edildiği (servis metodunu çağıran ve dalın hata kodunu söyleyen test) ve kaçının gerçekten testsiz olduğu, yanlış teste bağlı (şüpheli) ve aynı adlı teste bağlı (belirsiz) dallar, kart durumu. `--write-tests` tek kanıtlı bağları akış dosyalarına yazar; ajanlara kapalıdır. `/crew:health` tabloyu, `/crew:discover` doğrulamayı, `/crew:start` faz planlamayı bununla yapar; yazar bitirmeden, inceleyici incelerken işin feature'ında çalıştırır.
- Keşif, bir testin birkaç dalı sınadığı yerde (ör. tek test iki hata kodunu dener) bağı artık kurar; önce yalnız bir dala veriyordu ve diğer dallar "test: eksik" kalıyordu.
- Aynı adlı test birden çok dosyadaysa `verify`, `anchor`, `flow`, `impact` ve `errors` artık alfabetik ilk dosyayı değil akışa en yakın testi kullanır (servisin alt paketinin test klasörü, sonra feature, sonra feature'ı import eden test; smoke gibi canlı gruplar en son); eşit yakınlıkta birden çoksa `verify --run` hepsini koşar.
- `crew layout flow <kimlik> [--part intent|entry|steps|outcomes]`: tek akışı dosya açmadan verir: niyet, giriş ve servis (kodda dosya:satır), adımlar, dallar ve her dalın testi (dosya:satır). Kısa ad tek akışa denk gelirse yeter; dosya adı verilirse içindeki akışları listeler. Yazar, inceleyici, `/crew:start` ve `/crew:health` akışı bununla okur; dosyayı yalnız değiştirirken açar. Tester ve reviewer da kullanabilir.
- `crew layout flows-migrate` 0.3.0'ın iç içe klasörlerini noktalı dosya adlarına taşır; içerik ve kimlik aynı kalır, taban listesindeki yollar çevrilir, boşalan klasörler silinir. Hedef dosya zaten varsa hiçbir şey yazmaz. Taşıma onaylı paket kartlarını bayatlatmaz.

## 0.3.1 — 2026-12-08

### Değişti
- `/crew:health` akışı toptan "doğru mu?" diye sormaz. Akışı kullanıcının gözünden numaralı bir senaryo olarak anlatır, koddaki adları kelime kelime çevirmez (challenge "sınav" değil, robot doğrulaması), sonra yalnız ürün kararı olan durumları tek tek sorar: neye karar verileceği, bugün ne olduğu, seçenekler ve sonuçları. Teknik dallar sorulmaz.
- Akış kaydı ile kod çelişiyorsa `/crew:health` önce koddan bugünkü davranışı bulur ve onu söyler; kullanıcıya kaynakları tartıştırmaz. Her soru aynı dört satırlık kalıpla, kod adı ve İngilizce terim olmadan sorulur.
- Türetilen dosyalarda yalnız satır numarası kaydığında "kodla uyuşmuyor" (AR) uyarısı çıkmaz.

## 0.3.0 — 2026-12-08

### Değişti (geriye uyumsuz)
- Akış dosyaları tek standarda geçti: her feature bir klasör, dosya yolu koddaki alt paket yolunu izler (`arch/flows/<feature>/<kavram yolu>.yaml`; düz feature `arch/flows/<feature>/<feature>.yaml`). Dosyadaki ad noktasız kısa addır; kimlik `<feature>.<kavram yolu>.<ad>`, kimlikten dosya: son parçayı at, noktayı `/` yap. Böylece büyük feature tek dev dosyada toplanmaz ve okuyan yalnız ilgili kavramın dosyasını açar.
- Eski tek dosya düzeni (`arch/flows/<feature>.yaml`) ve noktalı anahtar F0 hatasıdır. Düz feature'ların kimliği bir parça uzar (`identity.login` → `identity.identity.login`).

### Eklendi
- `crew layout flows-migrate`: eski dosyaları yeni düzene böler, yorumları korur, taban listesindeki yolları ve kimlikleri çevirir, eski kimliği hâlâ geçiren dosyaları listeler.
- Bir dosyada 12'den çok akış FS uyarısı verir.
- Akış dosyası servisin koddaki alt paketinden başka yerdeyse FP uyarısı verir; standart artık denetleniyor.
- `crew layout plan` ve görev kartı, kodu olmayan servisin açılacağı yeri akış dosyasının yolundan söyler (`features/<feature>/<kavram>/service.py`).
- `crew layout find` akışı kısa adıyla da bulur.
- İki alt pakette aynı adlı servis sınıfı olduğunda akış, dosya yolunun gösterdiği alt paketin koduna bağlanır (verify, anchor, FP uyarısı ve taslak).
- `crew open --flow` iki parçalı backend kimliğini (eski biçim) baştan reddeder; yardım ve hata metni yeni biçimi gösterir.
- `flows-migrate`, iki eski anahtar aynı yeni ada düşüyorsa hiçbir şey yazmadan durur.
- Keşif ve `crew layout draft` taslağı kavram başına ayrı dosya olarak üretir; feature kartının özeti feature'ın bütün akış dosyalarını kapsar.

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
