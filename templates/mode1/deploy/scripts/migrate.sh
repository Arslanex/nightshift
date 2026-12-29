#!/usr/bin/env bash
# Canlı veritabanında migration çalıştırır. Ayrı adımdır; uygulama bunu kendisi yapmaz.
set -euo pipefail
cd "$(dirname "$0")/../.."
docker compose --env-file .env -f deploy/compose.yml --profile migrate run --rm --build migrate
