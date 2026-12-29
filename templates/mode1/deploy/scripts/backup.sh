#!/usr/bin/env bash
# Çalışan veritabanının yedeği: backups/<zaman>.dump. Uygulama durmaz.
# Günlük yedek (crontab -e):  0 3 * * * <proje>/deploy/scripts/backup.sh
# Yedek aynı sunucudadır; başka bir yere de kopyalayın. Eskiler kendiliğinden silinmez.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
db() { docker compose --env-file .env -f deploy/compose.yml exec -T db sh -c "$1"; }

mkdir -p backups
file="backups/$(date +%Y%m%d-%H%M%S).dump"
db 'pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB"' >"$file.part"  # yarım yedek .dump adını almaz
db 'pg_restore --list' <"$file.part" >/dev/null
mv "$file.part" "$file"
echo "- yedek: $file"
