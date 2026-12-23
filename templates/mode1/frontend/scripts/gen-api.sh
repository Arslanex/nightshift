#!/usr/bin/env bash
# schema.d.ts dosyasını arka ucun OpenAPI çıktısından üretir. Sunucu ve veritabanı gerekmez.
#   gen-api.sh           üret
#   gen-api.sh --check   üretilmiş dosya arka uçla aynı mı
set -euo pipefail
cd "$(dirname "$0")/.."

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

( cd ../backend && APP_DATABASE_URL="postgresql+asyncpg://x:x@localhost/x" APP_EDITOR_TOKEN=x PYTHONPATH=src \
  uv run --quiet python -c "import json, sys; from app.main import create_app; json.dump(create_app().openapi(), sys.stdout)" ) > "$tmp/openapi.json"
./node_modules/.bin/openapi-typescript "$tmp/openapi.json" -o "$tmp/schema.d.ts" >/dev/null

if [ "${1:-}" = "--check" ]; then
  cmp -s "$tmp/schema.d.ts" src/api/schema.d.ts || { echo "İHLAL: schema.d.ts arka uçla aynı değil (npm run gen:api)"; exit 1; }
else
  cp "$tmp/schema.d.ts" src/api/schema.d.ts
fi
