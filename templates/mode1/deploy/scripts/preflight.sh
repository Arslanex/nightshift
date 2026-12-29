#!/usr/bin/env bash
# Canlıya çıkmadan önce .env dosyasına bakar: örnek parola, kısa secret, HTTPS olmayan adres.
#   deploy/scripts/preflight.sh [ortam dosyası]
set -euo pipefail
cd "$(dirname "$0")/../.."

env_file="${1:-.env}"
[ -f "$env_file" ] || { echo "HATA: $env_file yok. Önce: cp .env.example .env"; exit 2; }
value() { sed -n "s/^$2=//p" "$1" | tail -1; }
fail=0
bad() { echo "EKSİK: $1"; fail=1; }

for key in $(grep -oE '^[A-Z0-9_]+' .env.example); do
  grep -q "^$key=" "$env_file" || bad "$key yok"
done

# Örnekte dolu gelen her secret değişmiş olmalı. Harf ve rakam: veritabanı adresinin içine de yazılır.
for key in $(grep -oE '^[A-Z0-9_]*(PASSWORD|TOKEN|SECRET|_KEY)=.+' .env.example | cut -d= -f1); do
  now="$(value "$env_file" "$key")"
  [ "$now" != "$(value .env.example "$key")" ] || bad "$key örnekteki değerinde. Yeni değer: openssl rand -hex 24"
  [[ "$now" =~ ^[A-Za-z0-9_-]{16,}$ ]] || bad "$key en az 16 karakter olmalı; yalnız harf, rakam, - ve _"
done

grep -qE '^[A-Z0-9_]+=[^'"'"'].*\$' "$env_file" && bad "\$ içeren değer tek tırnak içine alınır; yoksa compose onu değiştirir: $(grep -E '^[A-Z0-9_]+=[^'"'"'].*\$' "$env_file" | cut -d= -f1 | xargs)"
[[ "$(value "$env_file" APP_SITE_URL)" == https://* ]] || bad "APP_SITE_URL sitenin https:// ile başlayan gerçek adresi olmalı"
[ "$(value "$env_file" APP_COOKIE_SECURE)" != "false" ] || bad "APP_COOKIE_SECURE canlıda true olmalı"
[ "$(value "$env_file" APP_SMTP_HOST)" != "localhost" ] || bad "APP_SMTP_HOST gerçek e-posta sunucusu olmalı; kapsayıcının içinde localhost kendisidir"
[ "$(value "$env_file" APP_FROM_EMAIL)" != "$(value .env.example APP_FROM_EMAIL)" ] || bad "APP_FROM_EMAIL örnekteki değerinde"
[ -z "$(find "$env_file" -perm -004)" ] || bad "$env_file dosyasını herkes okuyabiliyor: chmod 600 $env_file"

[ "$fail" -eq 0 ] && echo "ortam hazır"
exit "$fail"
