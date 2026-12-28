# Proje düzeni, ortam ve dağıtım

Bu belge üç parçanın bir arada nasıl durduğunu anlatır: arka uç ([mode1.md](mode1.md)), ön yüz ([mode1-frontend.md](mode1-frontend.md)) ve dağıtım. Çalışan hali `templates/mode1/` altındadır.

## Ağaç

```
<proje>/
├── .env                          # tek ortam dosyası; depoya girmez
├── .env.example                  # her anahtarın adı, açıklaması ve örnek değeri
├── backend/                      # Dockerfile burada
├── frontend/                     # Dockerfile burada
├── deploy/
│   ├── compose.dev.yml           # yerel: veritabanı ve sahte posta kutusu
│   ├── compose.yml               # canlı: web (nginx ve ön yüz), api, db, migrate
│   ├── docker/                   # ortak kapsayıcı dosyaları (veritabanı ilk kurulumu)
│   ├── nginx/                    # nginx ayarı
│   └── scripts/                  # check.sh, smoke.sh, preflight.sh, release.sh, migrate.sh, backup.sh, restore.sh
└── .nightshift/                  # plan ve durum
```

Kurallar:

- `Dockerfile` ait olduğu parçanın dizinindedir. Bütün `compose` dosyaları `deploy/` altındadır.
- `backend`, `frontend` ve `deploy` birbirinin dosyasını import etmez. Aralarındaki bağ ikidir: API sözleşmesi ve kök `.env`.
- Proje kökünde uygulama kodu durmaz.

## Kök `.env`

Tek ortam dosyası vardır ve üç parça da onu okur.

| Parça | Nasıl okur |
|---|---|
| `backend` | Yalnız `config/settings.py`. Yerelde kök `.env`'den, kapsayıcıda `compose` dosyasının verdiği ortamdan. |
| `frontend` | Vite'ın ortam dizini proje köküdür (`envDir: ".."`). Değerler derleme anında pakete gömülür. |
| `deploy` | `compose` komutları `--env-file .env` ile çalışır. |

Kurallar:

- Önek anahtarın sahibini söyler: `APP_` arka uç, `VITE_` ön yüz, `DEPLOY_` dağıtım. Öneksiz anahtar olmaz.
- Bir ayarın tek adı vardır: `Settings.database_url` ↔ `APP_DATABASE_URL`.
- `VITE_` ile başlayan her değer tarayıcıda herkese açıktır. Secret bu öneki almaz.
- `.env.example` her anahtarı taşır: `.env`'deki, `Settings`'teki, `compose` dosyalarındaki ve ön yüzün okuduğu her anahtar.
- `backend/`, `frontend/` ve `deploy/` altında `.env` dosyası olmaz.
- Secret'ın varsayılanı olmaz; eksikse uygulama açılmaz.

## Yerel geliştirme

```
cp .env.example .env
docker compose --env-file .env -f deploy/compose.dev.yml up -d --wait
(cd backend && uv sync && uv run alembic upgrade head)
(cd backend && PYTHONPATH=src uv run uvicorn app.main:create_app --factory --port 8000)
(cd frontend && npm ci && npm run dev)
```

`compose.dev.yml` yalnız yardımcı servisleri açar: veritabanı (`app` ve testler için `app_test`) ve sahte posta kutusu (`http://localhost:8025`). Arka uç ve ön yüz yerelde doğrudan çalışır. Portlar kök `.env` içindedir (`DEPLOY_DB_PORT`, `DEPLOY_MAIL_PORT`, `DEPLOY_MAIL_UI_PORT`); `ns init` varsayılan port doluysa boş olan ilk portu yazar ve testler veritabanı adresini aynı dosyadan okur.

## Canlı düzen

| Servis | Ne | Dışarıya açık mı |
|---|---|---|
| `web` | `nginx`; ön yüzün derlenmiş dosyalarını sunar, `/api` yolunu `api`'ye iletir | Evet; tek açık servis |
| `api` | Arka uç | Hayır |
| `db` | PostgreSQL | Hayır |
| `worker` | Arka plan işleri; yalnız Mode 2 | Hayır |
| `migrate` | Tek seferlik: `alembic upgrade head` | Hayır; yalnız istenince çalışır |

Kurallar:

- Dışarıya açık tek servis `web`'dir. Veritabanı ve arka uç port yayınlamaz.
- Migration ayrı adımdır (`deploy/scripts/migrate.sh`). Uygulama açılırken kendiliğinden çalışmaz.
- Kapsayıcı kök kullanıcıyla çalışmaz. Her servis `<<: *app` ile başlar: dosya sistemi salt okunur, ek yetkisi yok, bellek, süreç ve log sınırlı.
- `web` yalnız sunucunun kendi içinden açılır (`DEPLOY_HTTP_BIND=127.0.0.1`). İstemcinin adresi yalnız `DEPLOY_TRUSTED_PROXY`'nin yazdığı başlıktan okunur; istek sınırı ve log ona dayanır.
- Oturumsuz çağrılan form uçları `nginx/default.conf` içindeki `open_write` listesindedir: adres başına dakikada 20.
- `api` hazır sayılmadan `web` açılmaz; hazırlık `GET /health` ile ölçülür ve veritabanına da bakar. Açılış, dış servisi (e-posta) beklemez.
- Sertifika ve alan adı bu düzenin dışındadır; sunucunun önündeki katmanda çözülür.

## Yayın, yedek ve geri dönüş

| Betik | Ne yapar |
|---|---|
| `preflight.sh` | `.env`'e bakar: örnek parola, HTTPS olmayan adres, boş ayar, `$` içeren tırnaksız değer |
| `release.sh` | İlk kurulum ve her güncelleme: ayar denetimi, derleme, yedek, migration, yeni sürüm |
| `backup.sh` | `backups/` altına yedek yazar. Zamanlaması ve başka yere kopyalanması sunucu sahibinin işidir |
| `restore.sh <dosya>` | Yedeği ayrı veritabanında açar, bugünkü şemaya taşır, sağlamsa adları değiştirir. O andaki hal önce yedeklenir |

Güncellemede uygulama birkaç saniye kapanır. Eski sürüm yeni tablolarla kısa süre çalışır; bu yüzden sütun silen değişiklik iki sürüme bölünür.

## Müşteri sunucusuna kurulum (on-prem)

Ayrı mod değildir; Mode 2 kodunun dağıtım ekidir (`ns init . --mode mode2-onprem`). Müşteri sunucusunda hiçbir şey indirilmez ve derlenmez.

| Dosya | Ne yapar |
|---|---|
| `deploy/scripts/onprem-package.sh <sürüm>` | Tek dosyalık paketi üretir: imajlar, ayar örneği, betik, anlatım, özet listesi. İnternet yalnız burada gerekir |
| `deploy/scripts/onprem-manage.sh` | Pakete `manage.sh` adıyla girer: kurulum, başlatma, yükseltme, yedek, geri dönüş |
| `deploy/onprem/compose.yml` | Müşterideki düzen; her servis `pull_policy: never` taşır |
| `deploy/onprem/KURULUM.md` | Müşterinin okuduğu anlatım |
| `deploy/scripts/smoke-onprem.sh` | Tam denetimde hepsini baştan sona dener |

Kurallar:

- **Yükseltme canlı veritabanına dokunmaz.** Uygulama durdurulur, yedek alınır, migration veritabanının kopyasında çalışır. Sağlamsa iki veritabanının adı tek transaction'da değişir ve uygulama denenir; değilse eski ad geri verilir. Bedeli: veritabanı kadar boş disk ve birkaç dakikalık kesinti.
- **Yarıda kalan işlem kendini toparlar.** Kenara konan veritabanının adı, ondan sonra gelecek sürümü taşır. O sürüm geçerli değilse sıradaki komut eskisini yerine koyar.
- Eski sürüme inilmez; yedeğe dönülür. Eski sürümün yedeği, dönüşte bugünkü sürüme taşınır.
- PostgreSQL ana sürümü yerinde yükseltilmez; betik reddeder.
- Yedekler silinmez ve sunucudan başka yere kopyalanmaz; ikisi de müşterinin işidir ve `KURULUM.md` söyler.

## Dağıtımı kim yapar

Dağıtımı kişi yapar. nightshift gece dağıtım yapmaz: dosyaları yazar ve canlı düzeni yerelde ayağa kaldırıp dışarıdan bakar (`smoke.sh`). Sunucuya bağlanmak, imaj göndermek ve alan adı işlemi kişinin kararıdır.

## Denetim

Bütün denetimler tek dosyadadır: `deploy/scripts/check.sh`.

| Komut | Ne yapar |
|---|---|
| `deploy/scripts/check.sh` | Yapı denetimi ve canlı düzenin yerelde ayağa kalkması |
| `deploy/scripts/check.sh --static` | Yalnız yapı denetimi; bir saniye civarı |

| Kural | Nasıl denetlenir |
|---|---|
| `compose` dosyaları yalnız `deploy/` altında | Dosya araması |
| Kök dışında `.env` yok | Dosya araması |
| `.env.example` her anahtarı taşır | `.env`, `Settings`, `compose` ve ön yüz kaynakları ile karşılaştırma |
| Her anahtar önekli; secret `VITE_` almaz | Ad denetimi |
| Migration açılışta çalışmaz | `backend/Dockerfile` içinde arama |
| `compose` dosyaları geçerli | `docker compose config` |
| `web` dışında açık servis yok | `compose` çıktısı ve çalışan kapsayıcılar |
| Canlıdaki her servis sınırlı | `compose` çıktısı: salt okunur, yetkisiz, bellek ve log sınırı |
| Güvenlik başlıkları, istek sınırı, loga sorgu metni düşmemesi, yedek ve geri dönüş | `smoke.sh` |
| Ön yüz tek adresten açılır, `/api` arka uca ulaşır, hata biçimi tek, editör ucu kapalı | `smoke.sh`: gerçek istekler |

Makineyle denetlenemeyenler incelemede bakılır:

- Yeni servis veya imaj gerçekten gerekli mi?
- Betiklerde veri silen komut var mı?
- Secret bir dosyaya veya loga yazılmış mı?
