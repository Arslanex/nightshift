#!/usr/bin/env bash
# Arka uç denetimi: tek komut. Yerelde ve CI'da aynı dosya çalışır.
#   check.sh             tam denetim: mimari + migration + bütün testler
#   check.sh --static    yalnız mimari denetim (hızlı; veritabanı gerekmez)
#   check.sh <test...>   mimari denetim + yalnız verilen testler
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH=src

fail=0
none() {  # arama sonuç dönerse kural ihlalidir
  local ad="$1"; shift
  local rc=0
  "$@" || rc=$?
  case "$rc" in
    0) echo "İHLAL: $ad"; fail=1 ;;
    1) ;;
    *) echo "HATA: '$ad' denetimi çalışmadı"; fail=1 ;;
  esac
}
py() { grep -rnE --include='*.py' "$@"; }

uv run --quiet lint-imports --no-cache >/tmp/lint-imports.$$ 2>&1 || { cat /tmp/lint-imports.$$; fail=1; }
rm -f /tmp/lint-imports.$$
uv run --quiet python scripts/check_domain.py || fail=1

none "kurum kapsamı uow.py dışında yazılıyor veya okunuyor" \
  py "set_config|app\.tenant_id'|current_setting" src/app --exclude=uow.py
none "PlatformUnitOfWork izinli feature'lar dışında kullanılıyor" \
  py "PlatformUnitOfWork" src/app/features --exclude-dir=auth --exclude-dir=tenants --exclude-dir=members --exclude-dir=jobs
none "worker işi kurumunu kendisi seçiyor" \
  py "uow_for|platform_uow|Actor\(|Actor\.system" src/app/workers/handlers.py
none "servis kimlik veya kapsam kuruyor (auth hariç)" \
  py "[^a-zA-Z]Actor\(|Actor\.system\(|UnitOfWork\(" src/app/features --exclude-dir=auth
none "tenant_id auth dışındaki bir şemada geçiyor" \
  grep -rnE --include='schema.py' --exclude-dir=auth "tenant_id" src/app/features
none "ContextVar core/log.py dışında kullanılıyor" \
  py "ContextVar|contextvars" src/app --exclude=log.py
none "satır düzeyi güvenliği gevşeten ifade var" \
  grep -rniE --include='*.py' "BYPASSRLS|DISABLE ROW LEVEL|NO FORCE ROW LEVEL|DROP POLICY|CREATE (OR REPLACE )?VIEW" src/app migrations
none "tabloların sahibi olan rol uygulama kodunda geçiyor" \
  py "DB_OWNER" src/app

none "ortam değişkeni config dışında okunuyor" \
  py "os\.environ|getenv" src/app --exclude-dir=config
none "açılmayan ad kullanılmış" \
  bash -c 'find src/app \( -name utils.py -o -name helpers.py -o -name "*_service.py" \
    -o -type d \( -name helpers -o -name common -o -name shared -o -name lib \) \) | grep .'
none "HTTP durumu interface dışında seçiliyor" \
  py "HTTPException|status_code" src/app/features src/app/domain src/app/workers
none "şema ortak tabandan türemiyor" \
  py "BaseModel" src/app/features src/app/interface
none "rol access.py dışında okunuyor" \
  py "actor\.role" src/app --exclude=access.py
none "servis başka servisi import ediyor" \
  py '^[[:space:]]*(from|import)[[:space:]].*[^a-zA-Z_]service([^a-zA-Z_]|$)' src/app/features
none "commit UoW ve servis dışında çağrılıyor" \
  py "\.commit\(" src/app/infra/database/base.py src/app/interface src/app/domain src/app/workers/handlers.py
none "kayıt ikinci bir sınıfa kopyalanıyor (kayıt tek sınıftır: domain/<kayıt>.py)" \
  py "from_domain|to_domain" src/app
none "tablo domain dışında tanımlanmış" \
  py "__tablename__" src/app --exclude-dir=domain
none "veritabanı için sözleşme yazılmış (soyut sınıf yalnız ports.py içinde, yalnız dış servis için)" \
  bash -c 'grep -rnE --include="*.py" "\bABC\b|abstractmethod|\bProtocol\b" src/app | grep -v "^src/app/ports.py:" | grep .'
none "ports.py içinde depo ya da UnitOfWork sözleşmesi var" \
  py "Repository|UnitOfWork" src/app/ports.py
none "domain infra'dan taban dışında bir şey alıyor" \
  bash -c 'grep -rnE --include="*.py" "app\.infra" src/app/domain | grep -v "from app\.infra\.database\.base import " | grep .'
none "domain ilişki ya da oturum eklentisi kullanıyor" \
  py "sqlalchemy\.ext|relationship\(" src/app/domain
none "koşul depo dışında yazılmış (servis adı olan depo metodunu çağırır)" \
  py "\.(list|first|count|exists)\([^)]*(==|!=|\.in_\(|\.is_\()" src/app/features src/app/interface src/app/workers

none "features, interface ya da workers, infra'dan UoW sınıfları dışında bir şey alıyor" \
  bash -c 'grep -rnE --include="*.py" "app\.infra" src/app/features src/app/interface src/app/workers | grep -vE "from app\.infra\.database\.uow import (PlatformUnitOfWork|UnitOfWork)(, UnitOfWork)?$" | grep .'

none "backend altında .env dosyası var" \
  bash -c 'find . -maxdepth 2 -name ".env*" -not -path "./.venv/*" | grep .'

if [ "$(uv run --quiet alembic heads | wc -l | tr -d ' ')" -ne 1 ]; then
  echo "İHLAL: migration geçmişi tek uçlu değil"; fail=1
fi

[ "$fail" -eq 0 ] || exit 1
[ "${1:-}" = "--static" ] && exit 0
uv run --quiet pytest -q "$@"

# Tam denetimde kayıt sınıfları ile migration'lar aynı şemayı anlatmalı.
if [ "$#" -eq 0 ]; then
  uv run --quiet alembic upgrade head
  uv run --quiet alembic check || { echo "İHLAL: kayıt sınıfları ile migration'lar uyuşmuyor"; exit 1; }
fi
