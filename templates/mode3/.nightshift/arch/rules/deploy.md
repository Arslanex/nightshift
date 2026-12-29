# Dağıtım kartı (Mode 3)

**Parça nereye gider:**
- Bütün `compose` dosyaları → `deploy/` (`compose.dev.yml` yerel yardımcı servisler, `compose.yml` canlı düzen)
- `nginx` ayarı → `deploy/nginx/`; ortak kapsayıcı dosyaları → `deploy/docker/`; betikler → `deploy/scripts/`
- `Dockerfile` → ait olduğu parçanın dizini (`backend/`, `frontend/`)
- Ortam anahtarı → yalnız kök `.env.example` ve `.env`; önek sahibini söyler: `APP_`, `VITE_`, `DEPLOY_`

**Yazmadan önce sor:** Gerekli mi? Var olan servis veya ayar bunu yapıyor mu?

**Asla kesilmez:**
- Dışarıya açık tek servis `web` (nginx). Veritabanı ve arka uç port yayınlamaz.
- Migration ayrı adımdır (`deploy/scripts/migrate.sh`); uygulama açılırken çalışmaz.
- İki veritabanı rolü vardır. Sahip rol (`DEPLOY_DB_OWNER_URL`) yalnız `migrate` servisindedir; `api` ve `worker` `app_runtime` ile bağlanır.
- Secret hiçbir dosyaya yazılmaz; `.env` depoya girmez. `VITE_` ile başlayan değer tarayıcıda herkese açıktır; secret bu öneki almaz.
- Her yeni anahtar `.env.example`'a açıklamasıyla eklenir.
- Kapsayıcı kök kullanıcıyla çalışmaz; imaj sürümü sabittir (`latest` yalnız yerel yardımcılarda).
- Canlıdaki her servis `<<: *app` ile başlar: salt okunur, ayrıcalıksız, belleği ve logu sınırlı.
- Oturumsuz çağrılan yeni form ucu `nginx` içindeki `open_write` listesine eklenir; adres başına sınır oradadır.

**Yapma:**
- Sunucuya bağlanma, imaj gönderme, alan adı veya sertifika işlemi yapma. Gece dağıtım yapılmaz; dosyalar yazılır ve yerelde doğrulanır.
- `deploy/` dışında `compose` dosyası, `backend/` veya `frontend/` altında `.env` açma.
- Veri silen komut (`down -v`, `DROP`) betiklere koyma.

**Bitiş:** `./deploy/scripts/check.sh --static`, sonra `ns done <id>`. Kırmızıysa yalnız kırmızı satırı düzelt.
