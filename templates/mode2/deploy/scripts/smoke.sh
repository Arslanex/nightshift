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
trap 'dc --profile migrate down -v --remove-orphans >/dev/null 2>&1' EXIT

dc up -d --build --wait db api web >/dev/null
dc --profile migrate run --rm --build migrate >/dev/null

base="http://localhost:$DEPLOY_HTTP_PORT"
fail=0
expect() { echo "$2" | grep -q "$3" || { echo "İHLAL: $1"; fail=1; }; }

expect "ön yüz tek adresten açılmıyor"        "$(curl -fsS "$base/")"                 '<div id="root">'
expect "sayfa yolu ön yüze düşmüyor"          "$(curl -fsS "$base/contacts/x")"       '<div id="root">'
expect "oturumsuz uç açık"                    "$(curl -sS "$base/api/contacts")"      '"code":"session_invalid"'

# İlk yönetici komutla açılır, dışarıdan giriş yapar ve oturumuyla okur.
password=$(head -c 18 /dev/urandom | base64)
echo "$password" | dc run --rm -T api python -m app.main create-user --email smoke@example.com --name Smoke --role admin >/dev/null
headers=$(curl -sS -D - -o /dev/null -H 'Content-Type: application/json' \
  -d "{\"email\":\"smoke@example.com\",\"password\":\"$password\"}" "$base/api/auth/login")
expect "yönetici giriş yapamıyor"             "$headers"                              '^HTTP/1.1 200'
expect "oturum çerezi HttpOnly değil"         "$headers"                              'HttpOnly'
session=$(echo "$headers" | tr -d '\r' | sed -n 's/^[Ss]et-[Cc]ookie: \(session=[^;]*\).*/\1/p')
expect "oturumla okunamıyor"                  "$(curl -sS -H "Cookie: $session" "$base/api/users")" '"total":1'

# Worker isteğin bıraktığı işi kendiliğinden alır. (Posta sunucusu yoktur; denemiş olması yeterli.)
dc up -d worker >/dev/null 2>&1
curl -sS -H 'Content-Type: application/json' -d '{"email":"smoke@example.com"}' "$base/api/auth/forgot-password"
attempts() { dc exec -T db sh -c 'psql -At -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT max(attempts) FROM jobs"'; }
for _ in $(seq 20); do [ "$(attempts)" = "0" ] || break; sleep 1; done
expect "worker işi almıyor"                   "$(attempts)"                           '^[1-9]'

published=$(dc ps --format '{{.Service}} {{.Publishers}}' | grep -v '^web ' | grep -E 'PublishedPort:[1-9]' || true)
[ -z "$published" ] || { echo "İHLAL: web dışında dışarıya açık servis var: $published"; fail=1; }

[ "$fail" -eq 0 ] && echo "smoke: tamam ($base)"
exit "$fail"
