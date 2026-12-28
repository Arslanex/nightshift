#!/usr/bin/env bash
# Müşteri sunucusunda kurulum, yükseltme, yedek ve geri dönüş. İnternet gerekmez. Anlatımı: KURULUM.md
#
# Paketin içinden:       ./manage.sh install <dizin>          ./manage.sh upgrade <dizin>
# Kurulum dizininden:    ./manage.sh start | stop | status | backup | restore <yedek> | run <komut...>
#
# Yükseltme ve geri dönüş canlı veritabanına dokunmaz: kopyası hazırlanır, sağlamsa adları değiştirilir.
# Yarıda kalırsa (hata, elektrik) sıradaki komut eski veritabanını yerine koyar.
set -euo pipefail
umask 077

die() { echo "HATA: $*" >&2; exit 1; }
say() { echo "- $*"; }
here="$(cd "$(dirname "$0")" && pwd)"
setting() { sed -n "s/^$1=//p" "$home/.env" | tail -1; }

open_home() {  # $1: kurulum dizini
  [ -f "$1/.env" ] && [ -L "$1/current" ] || die "$1 bir kurulum dizini değil"
  home="$(cd "$1" && pwd)"
  project="$(setting DEPLOY_PROJECT)"; db="$(setting DEPLOY_DB_NAME)"; db_user="$(setting DEPLOY_DB_USER)"
  current="$(cat "$home/current/VERSION")"
  use "$current"
}

use() { version="$1"; }  # sonraki dc çağrıları bu sürümün dosyaları ve imajlarıyla çalışır
dc() {
  DEPLOY_HOME="$home" DEPLOY_VERSION="$version" docker compose --env-file "$home/.env" -p "$project" \
    -f "$home/releases/$version/compose.yml" "$@"
}
sql() { dc exec -T db psql -qAt -v ON_ERROR_STOP=1 -U "$db_user" -d postgres; }
db_exists() { [ "$(echo "SELECT 1 FROM pg_database WHERE datname = '$1'" | sql)" = 1 ]; }
url_for() { echo "postgresql+asyncpg://$db_user:$(setting DEPLOY_DB_PASSWORD)@db:5432/$1"; }

lock() {  # aynı anda iki işlem yürümez; ölmüş işlemin kilidi geçersizdir
  if ! ln -s "$$" "$home/.lock" 2>/dev/null; then
    kill -0 "$(readlink "$home/.lock")" 2>/dev/null && die "başka bir işlem sürüyor"
    ln -sfn "$$" "$home/.lock"
  fi
  trap 'rm -f "$home/.lock"' EXIT
}

# Kenara konan veritabanının adı, ondan sonra gelecek sürümü taşır. O sürüm geçerliyse iş bitmiştir; değilse yarıda kalmıştır.
settle() {
  rm -f "$home/.env.before"  # yarıda kalmış yükseltmeden kalan; o an geçerli olan .env'dir
  dc up -d --wait db >/dev/null 2>&1 || die "veritabanı açılmıyor: ./manage.sh status"
  local old
  old="$(echo "SELECT datname FROM pg_database WHERE datname LIKE '$db\_before\_%'" | sql)"
  if [ -n "$old" ]; then
    dc stop web api worker >/dev/null 2>&1
    if [ "$old" = "${db}_before_$current" ]; then
      echo "DROP DATABASE \"$old\" WITH (FORCE)" | sql
    else
      say "yarıda kalmış işlem bulundu; önceki veritabanı yerine konuyor"
      { db_exists "$db" && echo "DROP DATABASE \"$db\" WITH (FORCE);"; echo "ALTER DATABASE \"$old\" RENAME TO \"$db\";"; } | sql
    fi
  fi
  echo "DROP DATABASE IF EXISTS \"${db}_new\" WITH (FORCE)" | sql 2>/dev/null
}

swap_in() {  # hazırlanan kopya canlı olur; ikisi tek transaction'da ya olur ya olmaz
  printf 'BEGIN;\nALTER DATABASE "%s" RENAME TO "%s";\nALTER DATABASE "%s" RENAME TO "%s";\nCOMMIT;\n' \
    "$db" "${db}_before_$1" "${db}_new" "$db" | sql
}

migrate_copy() { dc --profile migrate run --rm --no-deps -T -e APP_DATABASE_URL="$(url_for "${db}_new")" migrate >"$home/last-migrate.log" 2>&1; }

check_api() {  # veritabanına ulaşan ve oturum isteyen bir uç: doğru cevap 401'dir
  dc up -d --wait db >/dev/null 2>&1 && dc up -d api >/dev/null 2>&1 || return 1
  local i
  for i in $(seq 30); do
    dc exec -T api python -c '
import sys, urllib.request, urllib.error
request = urllib.request.Request("http://localhost:8000/auth/session", headers={"Cookie": "session=kontrol; __Host-session=kontrol"})
try: urllib.request.urlopen(request, timeout=3)
except urllib.error.HTTPError as exc: sys.exit(exc.code != 401)
sys.exit(1)' >/dev/null 2>&1 && return 0
    sleep 1
  done
  return 1
}

dump() {  # yarım yedek hiçbir zaman .dump adını almaz
  mkdir -p "$home/backups"
  local file="$home/backups/$(date +%Y%m%d-%H%M%S)-$current.dump"
  dc exec -T db pg_dump -Fc -U "$db_user" -d "$db" >"$file.part"
  dc exec -T db pg_restore --list <"$file.part" >/dev/null
  mv "$file.part" "$file"
  say "yedek: $file"
}

verify_package() {
  [ -f "$here/images.tar.gz" ] || die "bu komut açılmış paketin içinden çalıştırılır"
  local tool="shasum -a 256"; command -v shasum >/dev/null || tool=sha256sum
  (cd "$here" && $tool -c SHA256SUMS >/dev/null 2>&1) || die "paket bozuk veya değiştirilmiş (SHA256SUMS tutmuyor)"
}

load_release() {  # $1: sürüm. İmajları yükler, dosyaları releases/ altına koyar.
  gunzip -c "$here/images.tar.gz" | docker load >/dev/null
  rm -rf "$home/releases/$1"
  mkdir -p "$home/releases/$1" "$home/certs"
  cp "$here"/{compose.yml,nginx.conf,manage.sh,VERSION,DB_MAJOR,KURULUM.md,env.example} "$home/releases/$1/"
  chmod 755 "$home" "$home/certs" "$home/releases" "$home/releases/$1"  # nginx kapsayıcısı ayar dosyasını okur
  chmod 644 "$home/releases/$1/nginx.conf"
}

up_all() { dc up -d >"$home/last-start.log" 2>&1 || die "uygulama açılmadı ($current): $(tail -1 "$home/last-start.log")"; }
check_env() {
  ! grep -qE "^[A-Z0-9_]+=[^'].*\\$" "$home/.env" || die ".env içinde \$ geçen değeri tek tırnak içine alın; yoksa değişir: $(grep -E "^[A-Z0-9_]+=[^'].*\\$" "$home/.env" | cut -d= -f1 | xargs)"
}

make_current() { ln -sfn "releases/$1" "$home/current"; current="$1"; }

install() {
  verify_package
  local target="${1:?kullanım: ./manage.sh install <dizin>}" password
  docker compose version >/dev/null 2>&1 || die "docker ve docker compose gerekli"
  [ ! -e "$target" ] || [ -z "$(ls -A "$target")" ] || die "$target boş değil"
  mkdir -p "$target"; home="$(cd "$target" && pwd)"
  version="$(cat "$here/VERSION")"
  password="$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  sed "s/^DEPLOY_DB_PASSWORD=.*/DEPLOY_DB_PASSWORD=$password/" "$here/env.example" >"$home/.env"
  if docker volume inspect "$(setting DEPLOY_PROJECT)_db-data" >/dev/null 2>&1; then
    rm -f "$home/.env"
    die "bu sunucuda aynı adlı bir veritabanı var ($(sed -n 's/^DEPLOY_PROJECT=//p' "$here/env.example")_db-data); üstüne kurulmaz"
  fi
  load_release "$version"
  make_current "$version"
  ln -s current/manage.sh "$home/manage.sh"
  echo "kuruldu: $home ($version). Henüz çalışmıyor."
  echo "sıradaki: $home/.env dosyasındaki adres ve e-posta ayarlarını doldurun, sonra $home/manage.sh start"
}

start() {
  check_env
  settle
  if [ "$(echo "SELECT count(*) FROM pg_stat_user_tables" | sql_app)" = 0 ]; then  # ilk açılış
    dc --profile migrate run --rm --no-deps -T migrate >"$home/last-migrate.log" 2>&1 || die "tablolar kurulamadı: $home/last-migrate.log"
  fi
  check_api || die "uygulama açılmadı: ./manage.sh status"
  up_all
  echo "çalışıyor: $current, port $(setting DEPLOY_HTTP_PORT)"
}
sql_app() { dc exec -T db psql -qAt -v ON_ERROR_STOP=1 -U "$db_user" -d "$db"; }

undo() {
  set +e
  trap - EXIT
  echo "HATA: $1 tamamlanamadı; önceki hale dönülüyor (ayrıntı: $home/last-migrate.log)" >&2
  use "$current"
  [ ! -f "$home/.env.before" ] || mv "$home/.env.before" "$home/.env"
  dc stop web api worker >/dev/null 2>&1
  settle
  if check_api && dc up -d >/dev/null 2>&1; then echo "önceki hal çalışıyor: $current" >&2; else echo "önceki hal açılamadı: ./manage.sh start" >&2; fi
  rm -f "$home/.lock"
  exit 1
}

upgrade() {
  verify_package
  local target; target="$(cat "$here/VERSION")"
  [ "$target" != "$current" ] || die "zaten $current kurulu"
  [ "$(printf '%s\n' "$current" "$target" | sort -V | tail -1)" = "$target" ] || die "eski sürüme inilmez ($current → $target); geri dönmek için restore"
  [ "$(cat "$here/DB_MAJOR")" = "$(cat "$home/current/DB_MAJOR")" ] || die "PostgreSQL ana sürümü değişiyor; bu paket yerinde yükseltilemez"
  settle
  load_release "$target"
  cp -p "$home/.env" "$home/.env.before"
  trap 'undo yükseltme' EXIT
  dc stop web api worker >/dev/null 2>&1
  dump
  say "veritabanının kopyası $target sürümüne taşınıyor"
  echo "CREATE DATABASE \"${db}_new\" TEMPLATE \"$db\"" | sql
  use "$target"
  add_settings
  migrate_copy
  swap_in "$target"
  check_api
  make_current "$target"
  rm -f "$home/.env.before"
  trap 'rm -f "$home/.lock"' EXIT
  up_all
  settle_done
  echo "yükseltildi: $target"
}
settle_done() { echo "DROP DATABASE IF EXISTS \"${db}_before_$current\" WITH (FORCE)" | sql 2>/dev/null; }

add_settings() {  # yeni sürümün getirdiği ayarlar varsayılanıyla eklenir; var olana dokunulmaz
  local line key
  while IFS= read -r line; do
    key="${line%%=*}"
    grep -q "^$key=" "$home/.env" || { echo "$line" >>"$home/.env"; say "yeni ayar eklendi: $key"; }
  done < <(grep -E '^[A-Z]' "$here/env.example")
}

restore() {
  local file="${1:?kullanım: ./manage.sh restore <yedek dosyası>}"
  [ -f "$file" ] || die "$file yok"
  settle
  trap 'undo "geri dönüş"' EXIT
  dc stop web api worker >/dev/null 2>&1
  dump  # şu anki hal de kaybolmaz
  echo "CREATE DATABASE \"${db}_new\"" | sql
  dc exec -T db pg_restore --exit-on-error --no-owner -U "$db_user" -d "${db}_new" <"$file" 2>"$home/last-migrate.log"
  migrate_copy  # yedek eski sürümdense bugünküne taşınır
  swap_in restore
  check_api
  trap 'rm -f "$home/.lock"' EXIT
  echo "DROP DATABASE \"${db}_before_restore\" WITH (FORCE)" | sql
  up_all
  echo "geri dönüldü: $file"
}

command="${1:-}"; shift || true
case "$command" in
  install) install "$@" ;;
  upgrade) open_home "${1:?kullanım: ./manage.sh upgrade <dizin>}"; lock; upgrade ;;
  start) open_home "$here"; lock; start ;;
  stop) open_home "$here"; lock; dc stop ;;
  backup) open_home "$here"; lock; settle; dump; [ -z "$(dc ps -q web)" ] || dc up -d >/dev/null 2>&1 ;;
  restore) open_home "$here"; lock; restore "$@" ;;
  status)
    open_home "$here"; echo "sürüm: $current"; dc ps --format 'table {{.Service}}\t{{.Status}}'
    echo "son yedek: $(ls -t "$home"/backups/*.dump 2>/dev/null | head -1 || true)"
    dc logs --tail 20 api worker ;;
  run) open_home "$here"; [ $# -gt 0 ] || die "kullanım: ./manage.sh run <komut...>"
    if [ -t 0 ]; then dc run --rm --no-deps api python -m app.main "$@"; else dc run --rm --no-deps -T api python -m app.main "$@"; fi ;;
  *) sed -n '2,8p' "$0"; exit 2 ;;
esac
