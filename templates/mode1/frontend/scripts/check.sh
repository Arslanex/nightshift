#!/usr/bin/env bash
# Ön yüz denetimi: tek komut. Yerelde ve CI'da aynı dosya çalışır.
#   check.sh             tam denetim: yapı + üretilen dosyalar + tip + bütün testler + derleme
#   check.sh --static    yalnız yapı denetimi (hızlı)
#   check.sh <test...>   yapı denetimi + yalnız verilen testler
set -euo pipefail
cd "$(dirname "$0")/.."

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

node scripts/boundaries.mjs || fail=1
node scripts/gen-tokens.mjs --check || fail=1

none "ham renk kullanılmış (değerler tokens.css'ten gelir)" \
  grep -rnE '#[0-9a-fA-F]{3,8}\b|\b(rgb|rgba|hsl|hsla)\(' src --include='*.css' --include='*.tsx' --include='*.ts' \
    --exclude=tokens.css --exclude=schema.d.ts
none "fetch api/client.ts dışında çağrılıyor" \
  grep -rnE '\bfetch\(|XMLHttpRequest|axios' src --include='*.ts' --include='*.tsx' --exclude=client.ts --exclude=schema.d.ts
none "ortam değişkeni VITE_ öneki olmadan okunuyor" \
  bash -c "grep -rnoE 'import\.meta\.env\.[A-Z_]+' src --include='*.ts' --include='*.tsx' | grep -vE 'env\.(VITE_[A-Z_]+|DEV|PROD|MODE)$'"
none "frontend altında .env dosyası var" \
  bash -c 'find . -maxdepth 1 -name ".env*" | grep .'

[ "$fail" -eq 0 ] || exit 1
[ "${1:-}" = "--static" ] && exit 0

if [ "$#" -gt 0 ]; then
  ./node_modules/.bin/vitest run "$@"
  exit 0
fi

./scripts/gen-api.sh --check
./node_modules/.bin/tsc --noEmit
./node_modules/.bin/vitest run
./node_modules/.bin/vite build >/dev/null

# Derlenmiş pakette arka uca veya dağıtıma ait hiçbir anahtar adı geçmez.
none "derlenmiş pakette arka uç veya dağıtım anahtarı var" \
  grep -rlE 'APP_[A-Z_]{3,}|DEPLOY_[A-Z_]{3,}' dist
[ "$fail" -eq 0 ] || exit 1
