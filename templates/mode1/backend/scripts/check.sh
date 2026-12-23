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

none "ortam değişkeni config dışında okunuyor" \
  py "os\.environ|getenv" src/app --exclude-dir=config
none "açılmayan ad kullanılmış" \
  bash -c 'find src/app \( -name utils.py -o -name helpers.py -o -name "*_service.py" \
    -o -type d \( -name helpers -o -name common -o -name shared -o -name lib \) \) | grep .'
none "HTTP durumu interface dışında seçiliyor" \
  py "HTTPException|status_code" src/app/features src/app/domain
none "şema ortak tabandan türemiyor" \
  py "BaseModel" src/app/features src/app/interface
none "commit UoW ve servis dışında çağrılıyor" \
  py "\.commit\(" src/app/infra/database/repos.py src/app/interface
none "backend altında .env dosyası var" \
  bash -c 'find . -maxdepth 2 -name ".env*" -not -path "./.venv/*" | grep .'

if [ "$(uv run --quiet alembic heads | wc -l | tr -d ' ')" -ne 1 ]; then
  echo "İHLAL: migration geçmişi tek uçlu değil"; fail=1
fi

[ "$fail" -eq 0 ] || exit 1
[ "${1:-}" = "--static" ] && exit 0
uv run --quiet pytest -q "$@"
