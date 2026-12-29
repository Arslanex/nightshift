# smoke.sh bunu içine alır: canlı düzeni açar ve her modda geçerli olanlara bakar. Tek başına çalıştırılmaz.
[ -f .env ] || { echo "HATA: .env yok. Önce: cp .env.example .env"; exit 2; }
free_port() {  # rastgele başlar: aynı makinede iki proje aynı anda denenebilir
  local port=$((20000 + RANDOM % 10000))
  while (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; do port=$((port + 1)); done
  echo "$port"
}
DEPLOY_HTTP_PORT="${SMOKE_HTTP_PORT:-$(free_port)}"
export DEPLOY_HTTP_PORT
# İmajlar projeye özgüdür ve her seferinde derlenir; başka projenin eski imajı denenmez.
project="$(sed -n 's/^DEPLOY_PROJECT=//p' .env)-smoke"
export COMPOSE_PROJECT_NAME="$project"  # release, backup ve restore da bu deneme düzeniyle çalışır
dc() { docker compose --env-file .env -f deploy/compose.yml "$@"; }
sql() { dc exec -T db sh -c 'psql -At -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1"' sh "$1"; }
work="$(mktemp -d)"
before="$(ls backups 2>/dev/null || true)"
cleanup() {
  docker rm -f "$project-mail" "$project-hold" >/dev/null 2>&1 || true
  dc --profile migrate down -v --remove-orphans >/dev/null 2>&1 || true
  comm -13 <(echo "$before" | sort) <(ls backups 2>/dev/null | sort) | sed "s#^#backups/#" | xargs rm -f  # yalnız bu denemenin yedekleri
  rm -rf "$work"
}
trap cleanup EXIT

base="http://localhost:$DEPLOY_HTTP_PORT"
fail=0
bad() { echo "İHLAL: $1"; fail=1; }
expect() { grep -q "$3" <<<"$2" || bad "$1"; }  # `| grep -q` yazılmaz: pipefail altında ara sıra yanlış cevap verir

./deploy/scripts/release.sh --smoke >"$work/release" 2>&1 || { cat "$work/release"; echo "İHLAL: canlı düzen açılmadı"; exit 1; }

expect "ön yüz tek adresten açılmıyor"  "$(curl -fsS "$base/")"            '<div id="root">'
expect "sayfa yolu ön yüze düşmüyor"    "$(curl -fsS "$base/bir/sayfa")"   '<div id="root">'
expect "sağlık ucu cevap vermiyor"      "$(curl -sS "$base/api/health")"   '"status":"ok"'
for path in / /api/health /api/yok /assets/yok.js; do
  headers="$(curl -sS -D - -o /dev/null "$base$path")"
  for name in Content-Security-Policy Strict-Transport-Security X-Content-Type-Options Referrer-Policy Cache-Control; do
    [ "$(echo "$headers" | grep -ci "^$name:")" = 1 ] || bad "$path cevabında $name yok veya iki kez var"
  done
done
expect "API cevabı saklanabiliyor"      "$(curl -sS -D - -o /dev/null "$base/api/health")" '^Cache-Control: no-store'

# Örnek değerlerle canlıya çıkılamaz; doldurulmuş dosya geçer.
./deploy/scripts/preflight.sh .env.example >/dev/null && bad "preflight örnek parolaları kabul ediyor"
sed -E -e "s/^([A-Z0-9_]*(PASSWORD|TOKEN|SECRET|_KEY))=.+/\1=$(openssl rand -hex 24)/" -e 's#^APP_SITE_URL=.*#APP_SITE_URL=https://ornek.com#' \
  -e 's/^APP_SMTP_HOST=.*/APP_SMTP_HOST=smtp.ornek.com/' -e 's/^APP_FROM_EMAIL=.*/APP_FROM_EMAIL=site@ornek.com/' .env.example >"$work/env"
chmod 600 "$work/env"
./deploy/scripts/preflight.sh "$work/env" >"$work/preflight" || { cat "$work/preflight"; bad "preflight doğru ayarı reddediyor"; }

smoke_end() {
  # Arka uç yenilenince adresi değişir; nginx yeniden başlatılmadan bulmalı.
  dc rm -sf api >/dev/null 2>&1
  expect "arka uç yokken hata tek biçimde değil" "$(curl -sS "$base/api/health?token=SMOKEGIZLI")" '"code":"unavailable"'
  dc run -d --rm --no-deps --name "$project-hold" api sleep 60 >/dev/null 2>&1  # boşalan adresi tutar
  dc up -d --wait api >/dev/null 2>&1
  local answer=""
  for _ in $(seq 15); do answer="$(curl -sS "$base/api/health")"; [[ "$answer" != *ok* ]] || break; sleep 1; done
  expect "arka uç yenilenince ulaşılamıyor" "$answer" '"status":"ok"'

  # Loga sorgu metni düşmez; arka uç yokken de (yukarıdaki istek). Yalnız nginx ayarı değişse de yeni sürümde geçerlidir.
  curl -sS "$base/api/yok?token=SMOKEGIZLI" >/dev/null
  dc logs api web 2>&1 | grep SMOKEGIZLI >/dev/null && bad "sorgu metni loga yazılıyor"
  local web; web="$(dc ps -q web)"

  # Yedek ve geri dönüş: yedekten sonra yazılan gider, bozuk yedek hiçbir şeyi değiştirmez.
  sql "CREATE TABLE smoke_restore (id int)" >/dev/null
  ./deploy/scripts/backup.sh >"$work/restore" 2>&1 || bad "yedek alınamadı"
  local dump; dump="$(ls -t backups/*.dump | head -1)"
  sql "INSERT INTO smoke_restore VALUES (1)" >/dev/null
  head -c 1000 "$dump" >"$work/broken.dump"
  ./deploy/scripts/restore.sh "$work/broken.dump" >>"$work/restore" 2>&1 && bad "bozuk yedekten dönüldü"
  expect "bozuk yedek veriyi değiştirdi" "$(sql 'SELECT count(*) FROM smoke_restore')" '^1$'
  dc exec -d db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT pg_sleep(120)"'  # unutulmuş oturum engellememeli
  ./deploy/scripts/restore.sh "$dump" >>"$work/restore" 2>&1 || { grep -v " Container " "$work/restore" | tail -20; bad "yedekten dönülemedi"; }
  expect "yedekteki hal gelmedi" "$(sql 'SELECT count(*) FROM smoke_restore')" '^0$'
  expect "geri dönüşten sonra uygulama açılmadı" "$(curl -sS "$base/api/health")" '"status":"ok"'

  ./deploy/scripts/release.sh --smoke >"$work/release" 2>&1 || { tail -5 "$work/release"; bad "ikinci yayın başarısız"; }
  [ "$(dc ps -q web)" != "$web" ] || bad "nginx ayarı yeni sürümde yenilenmiyor"
  expect "güncellemeden önce yedek alınmıyor" "$(cat "$work/release")" '^- yedek:'

  # Aynı adresten art arda deneme yavaşlatılır. En sonda: sınır dolunca bu adres bir süre bekler.
  local codes; codes="$(for _ in $(seq 40); do curl -sS -o /dev/null -w '%{http_code}\n' -X POST -H 'Content-Type: application/json' -d '{}' "$base/api/$1"; done)"
  expect "açık uçta adres başına sınır yok" "$codes" '^429$'
  expect "sınır cevabı tek biçimde değil"  "$(curl -sS -X POST -d '{}' "$base/api/$1")" '"code":"too_many_requests"'

  local published; published=$(dc ps --format '{{.Service}} {{.Publishers}}' | grep -v '^web ' | grep -E 'PublishedPort:[1-9]' || true)
  [ -z "$published" ] || bad "web dışında dışarıya açık servis var: $published"
  [ "$fail" -eq 0 ] && echo "smoke: tamam ($base)"
  exit "$fail"
}
