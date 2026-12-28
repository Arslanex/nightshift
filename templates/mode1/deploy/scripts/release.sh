#!/usr/bin/env bash
# Sunucuda ilk kurulum ve her güncelleme: ayar denetimi, derleme, yedek, migration, yeni sürüm.
#   deploy/scripts/release.sh
# Bir adım hata verirse orada durur; o ana kadar çalışan sürüm çalışmayı sürdürür.
# Güncelleme sırasında eski sürüm yeni tablolarla kısa süre çalışır: sütun silen değişiklik iki sürümde yapılır.
set -euo pipefail
cd "$(dirname "$0")/../.."
[ "${1:-}" = "--smoke" ] || ./deploy/scripts/preflight.sh  # --smoke: yalnız yerel deneme (smoke.sh)
dc() { docker compose --env-file .env -f deploy/compose.yml --profile migrate "$@"; }

chmod a+r deploy/nginx/* deploy/docker/*  # kısıtlı umask ile kopyalanan depoda kapsayıcı bu dosyaları okuyamaz
echo "- derleniyor"
dc build --quiet
dc up -d --wait db
tables="$(dc exec -T db sh -c 'psql -At -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT count(*) FROM pg_stat_user_tables"')"
[ "$tables" = 0 ] || ./deploy/scripts/backup.sh
echo "- veritabanı güncelleniyor"
dc run --rm migrate
echo "- yeni sürüm açılıyor"
live() { docker compose --env-file .env -f deploy/compose.yml "$@"; }
live up -d --wait
live up -d --wait --no-deps --force-recreate web  # yalnız nginx ayarı değiştiyse de yenisi geçerli olur
echo "yayında: port $(live port web 8080)"
