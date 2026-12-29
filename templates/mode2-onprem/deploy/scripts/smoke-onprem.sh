#!/usr/bin/env bash
# Müşteri kurulumunu baştan sona dener: paket, kurulum, yükseltme, bozuk yükseltme, yedekten dönüş.
# Yalnız kendi açtığı geçici dizin, kapsayıcı ve birimle çalışır.
set -euo pipefail
cd "$(dirname "$0")/../.."
root="$(pwd)"
[ -f .env ] || { echo "HATA: .env yok"; exit 2; }

work="$(mktemp -d)"
project="$(sed -n 's/^DEPLOY_PROJECT=//p' .env)-onprem-smoke"
free_port() {  # rastgele başlar: aynı makinede iki proje aynı anda denenebilir
  local port=$((20000 + RANDOM % 10000))
  while (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; do port=$((port + 1)); done
  echo "$port"
}
port="${SMOKE_ONPREM_PORT:-$(free_port)}"
site="$work/site"
export PACKAGE_PLATFORM="$(docker version --format '{{.Server.Os}}/{{.Server.Arch}}')" PACKAGE_OUT="$work"
images() { docker images --format '{{.Repository}}:{{.Tag}}' | grep "^$project-" || true; }
cleanup() {
  docker ps -aq --filter "label=com.docker.compose.project=$project" | xargs docker rm -f >/dev/null 2>&1 || true
  docker volume rm "${project}_db-data" >/dev/null 2>&1 || true
  docker network rm "${project}_default" >/dev/null 2>&1 || true
  images | xargs docker rmi -f >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT

fail=0
bad() { echo "İHLAL: $1"; fail=1; }
expect() { grep -q "$3" <<<"$2" || bad "$1"; }
quiet() { "$@" >>"$work/log" 2>&1; }

# Üç sürüm: 1.0.0 bugünkü kod; 1.1.0 yarıda hata veren migration; 1.2.0 sağlam migration ve yeni ayar.
head_revision="$(cd backend && uv run --quiet alembic heads | awk '{print $1}')"
source_tree() {  # $1: sürüm, $2: migration gövdesi
  local tree="$work/src-$1"
  mkdir -p "$tree"
  tar -C "$root" --exclude node_modules --exclude .venv --exclude dist --exclude .git -cf - backend frontend deploy .env .env.example | tar -C "$tree" -xf -
  sed -i.bak "s/^DEPLOY_PROJECT=.*/DEPLOY_PROJECT=$project/" "$tree/.env"
  if [ -n "$2" ]; then
    printf 'from alembic import op\nrevision = "smoke"\ndown_revision = "%s"\n\n\ndef upgrade():\n%s\n' "$head_revision" "$2" \
      >"$tree/backend/migrations/versions/9999_smoke.py"
    echo "APP_SMOKE_NEW=1" >>"$tree/.env.example"  # varsayılanı olmayan yeni ayar
    sed -i.bak 's/^    session_hours: int = 12$/&\n    smoke_new: int/' "$tree/backend/src/app/config/settings.py"
    grep -q "smoke_new: int" "$tree/backend/src/app/config/settings.py"
  fi
  (cd "$tree" && ./deploy/scripts/onprem-package.sh "$1" >>"$work/log-$1" 2>&1) || { cat "$work/log-$1"; return 1; }
  tar -C "$work" -xf "$work/$project-$1.tar"
}
source_tree 1.0.0 ""
source_tree 1.1.0 $'    op.execute("DELETE FROM contacts")\n    op.execute("COMMIT")\n    op.execute("bozuk")' & one=$!
source_tree 1.2.0 '    op.execute("CREATE TABLE smoke (id int)")' & two=$!
wait $one; wait $two
images | xargs docker rmi -f >/dev/null  # bundan sonra imajlar yalnız paketten gelebilir

package() { "$work/$project-$1/manage.sh" "${@:2}"; }
manage() { "$site/manage.sh" "$@"; }

cp -R "$work/$project-1.0.0" "$work/tampered"; echo "#" >>"$work/tampered/compose.yml"
quiet "$work/tampered/manage.sh" install "$work/x" && bad "değiştirilmiş paket kuruldu"

quiet package 1.0.0 install "$site"
grep -q '^DEPLOY_DB_PASSWORD=[0-9a-f]\{48\}$' "$site/.env" || bad "veritabanı parolası rastgele değil"
sed -i.bak -e "s/^DEPLOY_HTTP_PORT=.*/DEPLOY_HTTP_PORT=$port/" -e 's/^APP_COOKIE_SECURE=.*/APP_COOKIE_SECURE=false/' "$site/.env"
quiet manage start
password=$(head -c 18 /dev/urandom | base64)
echo "$password" | quiet manage run create-user --email smoke@example.com --name Smoke --role admin

base="http://localhost:$port"
call() { curl -sS --retry 10 --retry-all-errors --retry-delay 1 -b "$work/cookies" -c "$work/cookies" -H 'Content-Type: application/json' "$@"; }
login() { call -d "{\"email\":\"smoke@example.com\",\"password\":\"$password\"}" "$base/api/auth/login"; }
contacts() { login >/dev/null; call "$base/api/contacts"; }
expect "kurulumdan sonra giriş yapılamıyor"   "$(login)"                          '"can_manage_users":true'
call -d '{"name":"Ada"}' "$base/api/contacts" >/dev/null

quiet package 1.1.0 upgrade "$site" && bad "bozuk yükseltme başarılı sayıldı"
grep -q 'syntax error at or near "bozuk"' "$site/last-migrate.log" || bad "bozuk migration denemesi beklenen yerde durmadı"
expect "bozuk yükseltme sürümü değiştirdi"    "$(cat "$site/current/VERSION")"    '^1.0.0$'
grep -q APP_SMOKE_NEW "$site/.env" && bad "bozuk yükseltme ayarları değiştirdi"
expect "bozuk yükseltme veri kaybettirdi"     "$(contacts)"                       '"name":"Ada"'

quiet package 1.2.0 upgrade "$site" || bad "yükseltme başarısız"
expect "yükseltme sürümü değiştirmedi"        "$(cat "$site/current/VERSION")"    '^1.2.0$'
expect "yükseltme veri kaybettirdi"           "$(contacts)"                       '"name":"Ada"'
expect "yeni ayar eklenmedi"                  "$(cat "$site/.env")"               '^APP_SMOKE_NEW=1$'
quiet package 1.0.0 upgrade "$site" && bad "eski sürüme inildi"

db() { docker exec "$project-db-1" psql -At -U "$(sed -n 's/^DEPLOY_DB_USER=//p' "$site/.env")" -d postgres -c "$1"; }
name="$(sed -n 's/^DEPLOY_DB_NAME=//p' "$site/.env")"
expect "geride ara veritabanı kaldı"          "$(db "SELECT count(*) FROM pg_database WHERE datname LIKE '$name\\_%'")" '^0$'

# Yarıda kalan yükseltme: veritabanı değişmiş, sürüm değişmemiş. Sıradaki komut eskisini yerine koyar.
db "SELECT 1" >/dev/null; quiet manage stop; docker start "$project-db-1" >/dev/null; sleep 3
db "ALTER DATABASE $name RENAME TO \"${name}_before_9.9.9\"" >/dev/null; db "CREATE DATABASE $name" >/dev/null
quiet manage start || bad "yarıda kalan işlemden sonra açılmıyor"
expect "yarıda kalan işlem veri kaybettirdi"  "$(contacts)"                       '"name":"Ada"'

first="$(ls "$site"/backups/*-1.0.0.dump | tail -1)"  # eski sürümün yedeği
call -d '{"name":"Sonradan"}' "$base/api/contacts" >/dev/null
head -c 2000 "$first" >"$work/broken.dump"
quiet manage restore "$work/broken.dump" && bad "bozuk yedekten dönüldü"
expect "bozuk yedek veri kaybettirdi"         "$(contacts)"                       'Sonradan'
quiet manage restore "$first" || bad "yedekten dönülemedi"
expect "yedekteki veri gelmedi"               "$(contacts)"                       '"name":"Ada"'
contacts | grep Sonradan >/dev/null && bad "geri dönüş eski veriyi bırakmadı"

[ "$fail" -eq 0 ] && echo "smoke-onprem: tamam" || tail -40 "$work/log"
exit "$fail"
