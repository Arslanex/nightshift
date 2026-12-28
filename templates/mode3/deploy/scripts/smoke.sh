#!/usr/bin/env bash
# Canlı düzeni yerelde ayağa kaldırır ve dışarıdan bakar. Sunucuya hiçbir şey göndermez.
set -euo pipefail
cd "$(dirname "$0")/../.."

[ -f .env ] || { echo "HATA: .env yok. Önce: cp .env.example .env"; exit 2; }
env_file=.env
export DEPLOY_HTTP_PORT="${SMOKE_HTTP_PORT:-18080}"
# İmajlar projeye özgüdür ve her seferinde derlenir; başka projenin eski imajı denenmez.
project="$(sed -n 's/^DEPLOY_PROJECT=//p' "$env_file")-smoke"
dc() { docker compose --env-file "$env_file" -p "$project" -f deploy/compose.yml "$@"; }
trap 'docker rm -f "$project-mail" >/dev/null 2>&1; dc --profile migrate down -v --remove-orphans >/dev/null 2>&1' EXIT

dc up -d --build --wait db api web >/dev/null
dc --profile migrate run --rm --build migrate >/dev/null

base="http://localhost:$DEPLOY_HTTP_PORT"
fail=0
expect() { echo "$2" | grep -q "$3" || { echo "İHLAL: $1"; fail=1; }; }

expect "ön yüz tek adresten açılmıyor"        "$(curl -fsS "$base/")"                 '<div id="root">'
expect "sayfa yolu ön yüze düşmüyor"          "$(curl -fsS "$base/contacts/x")"       '<div id="root">'
expect "oturumsuz uç açık"                    "$(curl -sS "$base/api/contacts")"      '"code":"session_invalid"'

# Uygulama kapsayıcıları tabloların sahibi olan rolü bilmez; kendi rolleri de süzgeci aşamaz.
sql() { dc exec -T db sh -c 'psql -At -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1"' sh "$1"; }
expect "uygulama rolü ayrıcalıklı"             "$(sql "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = 'app_runtime'")" '^f$'
expect "sahip rolün adresi api'ye verilmiş"    "$(dc exec -T api sh -c 'echo "[$DEPLOY_DB_OWNER_URL$DEPLOY_DB_PASSWORD]"')" '^\[\]$'
expect "api sahip rolüyle bağlanıyor"          "$(dc exec -T api sh -c 'echo "$APP_DATABASE_URL"')" '//app_runtime:'

# Hesap açma bütün parçalardan geçer: istek → iş → worker → e-posta → bağlantı → oturum → kurum → kayıt.
docker run -d --rm --name "$project-mail" --network "${project}_default" --network-alias mail axllent/mailpit:latest >/dev/null
dc run -d --rm -e APP_SMTP_HOST=mail -e APP_SMTP_PORT=1025 -e APP_SMTP_USER= -e APP_SMTP_PASSWORD= worker >/dev/null 2>&1
post() { curl -sS -H 'Content-Type: application/json' ${session:+-H "Cookie: $session"} -d "$2" "$base/api$1"; }
post /auth/register '{"email":"smoke@example.com"}'
mail() { dc exec -T api python -c 'import urllib.request as u; print(u.urlopen("http://mail:8025/api/v1/message/latest").read().decode())' 2>/dev/null || true; }
token=""
for _ in $(seq 30); do token=$(mail | grep -oE '/signup#[A-Za-z0-9_-]+' | head -1 | cut -d'#' -f2 || true); [ -z "$token" ] || break; sleep 1; done
[ -n "$token" ] || { echo "İHLAL: hesap açma e-postası gelmedi"; fail=1; }

password=$(head -c 18 /dev/urandom | base64)
headers=$(curl -sS -D - -o /dev/null -H 'Content-Type: application/json' \
  -d "{\"token\":\"$token\",\"name\":\"Smoke\",\"password\":\"$password\"}" "$base/api/auth/signup")
expect "hesap açılamıyor"                     "$headers"                              '^HTTP/1.1 201'
expect "oturum çerezi HttpOnly değil"         "$headers"                              'HttpOnly'
session=$(echo "$headers" | tr -d '\r' | sed -n 's/^[Ss]et-[Cc]ookie: \(session=[^;]*\).*/\1/p')
expect "kurumsuz oturum kuruma ulaşıyor"      "$(curl -sS -H "Cookie: $session" "$base/api/contacts")" '"code":"tenant_not_selected"'
for name in A B; do
  tenant=$(post /tenants "{\"name\":\"$name\"}" | sed -n 's/.*"id":"\([^"]*\)".*/\1/p')
  post /auth/switch-tenant "{\"tenant_id\":\"$tenant\"}" >/dev/null
  post /contacts "{\"name\":\"Kişi $name\"}" >/dev/null
done
expect "kurum yalnız kendi kaydını görmüyor"  "$(curl -sS -H "Cookie: $session" "$base/api/contacts")" '"name":"Kişi B".*"total":1'
expect "iki kurumun kaydı yazılmamış"         "$(sql 'SELECT count(*) FROM contacts')" '^2$'

published=$(dc ps --format '{{.Service}} {{.Publishers}}' | grep -v '^web ' | grep -E 'PublishedPort:[1-9]' || true)
[ -z "$published" ] || { echo "İHLAL: web dışında dışarıya açık servis var: $published"; fail=1; }

[ "$fail" -eq 0 ] && echo "smoke: tamam ($base)"
exit "$fail"
