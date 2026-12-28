#!/usr/bin/env bash
# Canlı düzeni yerelde ayağa kaldırır ve dışarıdan bakar. Sunucuya hiçbir şey göndermez.
set -euo pipefail
cd "$(dirname "$0")/../.."

. deploy/scripts/smoke-common.sh

expect "oturumsuz uç açık"                    "$(curl -sS "$base/api/contacts")"      '"code":"session_invalid"'

# İlk yönetici komutla açılır, dışarıdan giriş yapar ve oturumuyla okur.
password=$(head -c 18 /dev/urandom | base64)
echo "$password" | dc run --rm -T api python -m app.main create-user --email smoke@example.com --name Smoke --role admin >/dev/null
headers=$(curl -sS -D - -o /dev/null -H 'Content-Type: application/json' \
  -d "{\"email\":\"smoke@example.com\",\"password\":\"$password\"}" "$base/api/auth/login")
expect "yönetici giriş yapamıyor"             "$headers"                              '^HTTP/1.1 200'
expect "oturum çerezi HttpOnly değil"         "$headers"                              'HttpOnly'
session=$(echo "$headers" | tr -d '\r' | sed -n 's/^[Ss]et-[Cc]ookie: \(__Host-session=[^;]*\).*/\1/p')
expect "oturumla okunamıyor"                  "$(curl -sS -H "Cookie: $session" "$base/api/users")" '"total":1'

# Worker isteğin bıraktığı işi kendiliğinden alır. (Posta sunucusu yoktur; denemiş olması yeterli.)
curl -sS -H 'Content-Type: application/json' -d '{"email":"smoke@example.com"}' "$base/api/auth/forgot-password"
attempts() { sql "SELECT max(attempts) FROM jobs"; }
for _ in $(seq 20); do [ "$(attempts)" = "0" ] || break; sleep 1; done
expect "worker işi almıyor"                   "$(attempts)"                           '^[1-9]'

smoke_end auth/login
