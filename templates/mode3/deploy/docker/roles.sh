#!/usr/bin/env bash
# Boş veritabanı ilk açılırken bir kez çalışır: uygulamanın rolü. Tabloların sahibi değildir, satır güvenliğini aşamaz.
set -euo pipefail
psql -v ON_ERROR_STOP=1 -v password="$RUNTIME_PASSWORD" -U "$POSTGRES_USER" -d "$POSTGRES_DB" <<'SQL'
CREATE ROLE app_runtime LOGIN PASSWORD :'password' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
SQL
