#!/usr/bin/env bash
# Dağıtım denetimi: tek komut.
#   check.sh             tam denetim: yapı + canlı düzenin yerelde ayağa kalkması
#   check.sh --static    yalnız yapı denetimi (hızlı)
set -euo pipefail
cd "$(dirname "$0")/../.."

[ -f .env ] || { echo "HATA: .env yok. Önce: cp .env.example .env"; exit 2; }

fail=0
bad() { echo "İHLAL: $1"; fail=1; }
keys() { grep -oE '^[A-Z][A-Z0-9_]*=' "$1" | tr -d '=' | sort -u; }

# compose dosyaları yalnız deploy/ altındadır
extra=$(find . \( -name node_modules -o -name .venv -o -name .git \) -prune -o \
  -type f \( -name 'compose*.yml' -o -name 'compose*.yaml' -o -name 'docker-compose*' \) -print | grep -v '^./deploy/' || true)
[ -z "$extra" ] || bad "deploy/ dışında compose dosyası var: $extra"

# tek ortam dosyası köktedir
extra=$(find backend frontend deploy \( -name node_modules -o -name .venv \) -prune -o -type f -name '.env*' -print || true)
[ -z "$extra" ] || bad "kök dışında .env dosyası var: $extra"

# .env.example her anahtarı taşır
example=$(keys .env.example)
has() { grep -qx "$1" <<<"$example"; }  # `| grep -q` yazılmaz: pipefail altında ara sıra yanlış cevap verir
if [ -f .env ]; then
  for key in $(keys .env); do has "$key" || bad ".env içindeki $key, .env.example içinde yok"; done
fi
for key in $(grep -ohE '\$\{[A-Z][A-Z0-9_]*' deploy/*.yml | tr -d '${' | sort -u); do
  has "$key" || bad "compose içindeki $key, .env.example içinde yok"
done
for field in $(grep -oE '^    [a-z_]+: ' backend/src/app/config/settings.py | tr -d ' :'); do
  has "APP_$(echo "$field" | tr '[:lower:]' '[:upper:]')" || bad "Settings.$field, .env.example içinde APP_ anahtarı olarak yok"
done
for key in $(grep -rhoE 'import\.meta\.env\.VITE_[A-Z0-9_]+' frontend/src | sed 's/.*env\.//' | sort -u); do
  has "$key" || bad "ön yüzün okuduğu $key, .env.example içinde yok"
done

# önek anahtarın sahibini söyler; secret VITE_ öneki almaz
for key in $example; do
  case "$key" in
    APP_*|DEPLOY_*) ;;
    VITE_*) grep -qiE 'TOKEN|SECRET|PASSWORD|PRIVATE|_KEY$' <<<"$key" && bad "$key: secret VITE_ öneki alamaz; tarayıcıda herkese açık olur" ;;
    *) bad "$key: önek yok (APP_, VITE_ veya DEPLOY_)" ;;
  esac
done

# migration uygulama açılırken çalışmaz
grep -qE '^(CMD|ENTRYPOINT).*(alembic|upgrade)' backend/Dockerfile \
  && bad "backend/Dockerfile açılışta migration çalıştırıyor"

for file in deploy/compose.dev.yml deploy/compose.yml; do
  docker compose --env-file .env.example -f "$file" config -q 2>/tmp/compose-check.$$ || { bad "$file geçersiz: $(cat /tmp/compose-check.$$)"; }
  rm -f /tmp/compose-check.$$
done
open=$(docker compose --env-file .env.example -f deploy/compose.yml config --format json 2>/dev/null \
  | python3 -c 'import json,sys; s=json.load(sys.stdin)["services"]; print(" ".join(n for n,v in s.items() if v.get("ports") and n!="web"))' || true)
[ -z "$open" ] || bad "canlı düzende web dışında dışarıya açık servis var: $open"


# canlıdaki her uygulama kapsayıcısı sınırlıdır; her servisin logu sınırlıdır
docker compose --env-file .env.example -f deploy/compose.yml --profile migrate config --format json 2>/dev/null | python3 -c '
import json, sys
for name, s in json.load(sys.stdin)["services"].items():
    missing = [] if (s.get("logging") or {}).get("options", {}).get("max-size") else ["logging max-size"]
    if "no-new-privileges:true" not in s.get("security_opt", []): missing.append("no-new-privileges")
    if name != "db":
        missing += [k for k, ok in (("read_only", s.get("read_only")), ("cap_drop ALL", "ALL" in s.get("cap_drop", [])), ("mem_limit", s.get("mem_limit"))) if not ok]
    if ":" not in s.get("image", ":") or s.get("image", "").endswith(":latest"): missing.append("sabit imaj sürümü")
    if missing: print(f"{name}: " + ", ".join(missing))
' | sed 's/^/İHLAL: canlı servisin sınırı eksik: /' | tee /tmp/compose-limits.$$
[ ! -s /tmp/compose-limits.$$ ] || fail=1
rm -f /tmp/compose-limits.$$

[ "$fail" -eq 0 ] || exit 1
[ "${1:-}" = "--static" ] && exit 0
for smoke in deploy/scripts/smoke.sh deploy/scripts/smoke-*.sh; do
  [ "$smoke" = deploy/scripts/smoke-common.sh ] || [ ! -f "$smoke" ] || "./$smoke"
done
