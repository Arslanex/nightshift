#!/usr/bin/env bash
# Müşteriye verilecek tek dosyayı üretir: dist/<proje>-<sürüm>.tar
#   deploy/scripts/onprem-package.sh 1.2.0
# İnternet yalnız burada gerekir. Hedef sunucunun işlemcisi farklıysa: PACKAGE_PLATFORM=linux/arm64
set -euo pipefail
cd "$(dirname "$0")/../.."

version="${1:-}"
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "kullanım: onprem-package.sh <sürüm>   örnek: 1.2.0"; exit 2; }
[ -f .env ] || { echo "HATA: .env yok"; exit 2; }
platform="${PACKAGE_PLATFORM:-linux/amd64}"
value() { sed -n "s/^$1=//p" .env; }
project="$(value DEPLOY_PROJECT)"
name="$project-$version"
out="${PACKAGE_OUT:-dist}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir -p "$out" "$work/$name"

build() { docker build --quiet --platform "$platform" -t "$project-$1:$version" "${@:2}" >/dev/null; }
build api backend &
api=$!
build web --build-arg VITE_API_BASE=/api --build-arg VITE_SITE_NAME="$(value VITE_SITE_NAME)" frontend &
web=$!
db_image="$(sed -n 's/^    image: \(postgres:.*\)/\1/p' deploy/compose.yml)"
echo "FROM $db_image" | build db -
wait $api && wait $web || { echo "HATA: imaj derlenemedi"; exit 1; }

cp deploy/onprem/compose.yml deploy/onprem/KURULUM.md "$work/$name/"
cp deploy/nginx/default.conf "$work/$name/nginx.conf"
cp deploy/scripts/onprem-manage.sh "$work/$name/manage.sh"
echo "$version" >"$work/$name/VERSION"
echo "${db_image#postgres:}" | grep -oE '^[0-9]+' >"$work/$name/DB_MAJOR"
# Müşterinin göreceği ayarlar: derlemede gömülenler ve yalnız geliştirmede kullanılanlar çıkarılır.
awk -v project="$project" '
  /^#/ || /^$/ { held = held $0 "\n"; next }
  /^(VITE_|APP_DATABASE_URL=|APP_WORKER_POLL|DEPLOY_MAIL_|DEPLOY_DB_PORT=)/ { held = ""; next }
  { sub(/^DEPLOY_PROJECT=.*/, "DEPLOY_PROJECT=" project)
    sub(/^DEPLOY_HTTP_BIND=.*/, "DEPLOY_HTTP_BIND=0.0.0.0"); sub(/^DEPLOY_TRUSTED_PROXY=.*/, "DEPLOY_TRUSTED_PROXY=127.0.0.1")
    printf "%s%s\n", held, $0; held = "" }
' .env.example >"$work/$name/env.example"
docker save "$project-api:$version" "$project-web:$version" "$project-db:$version" | gzip -1 >"$work/$name/images.tar.gz"
(cd "$work/$name" && shasum -a 256 $(ls | grep -v SHA256SUMS) >SHA256SUMS)
tar -C "$work" -cf "$out/$name.tar" "$name"
echo "paket: $out/$name.tar ($platform)"
