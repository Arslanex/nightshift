# Dağıtım kartı (Mode 2, on-prem)

**Parça nereye gider:**
- Bütün `compose` dosyaları → `deploy/` (`compose.dev.yml` yerel yardımcı servisler, `compose.yml` canlı düzen)
- Müşteri kurulumu → `deploy/onprem/` (compose, `KURULUM.md`); betikleri `deploy/scripts/onprem-*.sh`
- `nginx` ayarı → `deploy/nginx/`; ortak kapsayıcı dosyaları → `deploy/docker/`; betikler → `deploy/scripts/`
- `Dockerfile` → ait olduğu parçanın dizini (`backend/`, `frontend/`)
- Ortam anahtarı → yalnız kök `.env.example` ve `.env`; önek sahibini söyler: `APP_`, `VITE_`, `DEPLOY_`

**Yazmadan önce sor:** Gerekli mi? Var olan servis veya ayar bunu yapıyor mu?

**Asla kesilmez:**
- Dışarıya açık tek servis `web` (nginx). Veritabanı ve arka uç port yayınlamaz.
- Migration ayrı adımdır (`deploy/scripts/migrate.sh`); uygulama açılırken çalışmaz.
- Secret hiçbir dosyaya yazılmaz; `.env` depoya girmez. `VITE_` ile başlayan değer tarayıcıda herkese açıktır; secret bu öneki almaz.
- Her yeni anahtar `.env.example`'a açıklamasıyla eklenir.
- Müşteri sunucusunda hiçbir şey indirilmez veya derlenmez: yeni servis varsa imajı pakete girer (`onprem-package.sh`), `pull_policy: never` taşır.
- Kapsayıcı kök kullanıcıyla çalışmaz; imaj sürümü sabittir (`latest` yalnız yerel yardımcılarda).
- Canlıdaki her servis `<<: *app` ile başlar: salt okunur, ayrıcalıksız, belleği ve logu sınırlı.
- Oturumsuz çağrılan yeni form ucu `nginx` içindeki `open_write` listesine eklenir.

**Yapma:**
- Sunucuya bağlanma, imaj gönderme, alan adı veya sertifika işlemi yapma.
- `deploy/` dışında `compose` dosyası, `backend/` veya `frontend/` altında `.env` açma.
- Veri silen komut (`down -v`, `DROP`) betiklere koyma.

**Bitiş:** `./deploy/scripts/check.sh --static`, sonra `ns done <id>`. Kırmızıysa yalnız kırmızı satırı düzelt.
