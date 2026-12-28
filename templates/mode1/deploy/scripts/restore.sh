#!/usr/bin/env bash
# Yedeğe döner:  deploy/scripts/restore.sh backups/<dosya>.dump
# O andaki hal de önce yedeklenir. Yedek ayrı bir veritabanına açılır ve bugünkü sürüme taşınır; ikisi de
# başarılıysa adlar tek adımda değiştirilir. Bozuk yedek canlı veriye dokunmaz.
set -euo pipefail
[ -f "${1:-}" ] || { echo "kullanım: restore.sh <yedek dosyası>"; exit 2; }
file="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
cd "$(dirname "$0")/../.."
dc() { docker compose --env-file .env -f deploy/compose.yml "$@"; }
sql() { dc exec -T db sh -c 'psql -qAt -v ON_ERROR_STOP=1 -v db="$POSTGRES_DB" -v new="${POSTGRES_DB}_new" -v old="${POSTGRES_DB}_old" -U "$POSTGRES_USER" -d postgres'; }
name="${DEPLOY_DB_NAME:-$(sed -n 's/^DEPLOY_DB_NAME=//p' .env)}"
apps="$(dc config --services | grep -v '^db$')"

dc up -d --wait db
finish() {  # hata olsa da uygulama yeniden açılır
  rc=$?
  trap - EXIT
  set +e
  printf 'DROP DATABASE IF EXISTS :"new" WITH (FORCE);\nALTER DATABASE :"db" ALLOW_CONNECTIONS true;\n' | sql 2>/dev/null
  dc up -d --wait || echo "HATA: uygulama açılmadı: docker compose --env-file .env -f deploy/compose.yml ps"
  if [ "$rc" -eq 0 ]; then echo "geri dönüldü: $file"; else echo "HATA: geri dönülemedi; veriler önceki halinde"; fi
  exit "$rc"
}
trap finish EXIT
echo 'ALTER DATABASE :"db" ALLOW_CONNECTIONS true;' | sql  # önceki deneme yarıda kesilmiş olabilir
dc stop $apps
./deploy/scripts/backup.sh
printf 'DROP DATABASE IF EXISTS :"new" WITH (FORCE);\nDROP DATABASE IF EXISTS :"old" WITH (FORCE);\nCREATE DATABASE :"new";\n' | sql 2>/dev/null
dc exec -T db sh -c 'pg_restore --exit-on-error --no-owner -U "$POSTGRES_USER" -d "${POSTGRES_DB}_new"' <"$file"
DEPLOY_DB_NAME="${name}_new" dc --profile migrate run --rm --no-deps -T migrate  # yedek eski sürümdense
# Açık kalmış bir oturum (psql, tek seferlik komut) ad değişimini engeller; bağlantılar kesilir.
sql <<'SQL'
ALTER DATABASE :"db" ALLOW_CONNECTIONS false;
SELECT count(pg_terminate_backend(pid, 5000)) FROM pg_stat_activity WHERE datname IN (:'db', :'new');
BEGIN;
ALTER DATABASE :"db" RENAME TO :"old";
ALTER DATABASE :"new" RENAME TO :"db";
COMMIT;
DROP DATABASE :"old" WITH (FORCE);
SQL
