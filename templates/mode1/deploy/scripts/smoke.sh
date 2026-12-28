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
expect "sayfa yolu ön yüze düşmüyor"          "$(curl -fsS "$base/issues/x")"         '<div id="root">'
expect "/api arka uca ulaşmıyor"              "$(curl -fsS "$base/api/issues")"       '"items"'
expect "hata cevabı tek biçimde değil"        "$(curl -sS "$base/api/issues/yok")"    '"code":"issue_not_found"'
expect "editör ucu belirteçsiz açık"          "$(curl -sS -o /dev/null -w '%{http_code}' -X POST "$base/api/issues")" '401'

published=$(dc ps --format '{{.Service}} {{.Publishers}}' | grep -v '^web ' | grep -E 'PublishedPort:[1-9]' || true)
[ -z "$published" ] || { echo "İHLAL: web dışında dışarıya açık servis var: $published"; fail=1; }

[ "$fail" -eq 0 ] && echo "smoke: tamam ($base)"
exit "$fail"
