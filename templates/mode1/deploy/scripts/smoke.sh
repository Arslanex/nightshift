#!/usr/bin/env bash
# Canlı düzeni yerelde ayağa kaldırır ve dışarıdan bakar. Sunucuya hiçbir şey göndermez.
set -euo pipefail
cd "$(dirname "$0")/../.."
. deploy/scripts/smoke-common.sh

expect "/api arka uca ulaşmıyor"       "$(curl -fsS "$base/api/issues")"      '"items"'
expect "hata cevabı tek biçimde değil" "$(curl -sS "$base/api/issues/yok")"   '"code":"issue_not_found"'
expect "editör ucu belirteçsiz açık"   "$(curl -sS -o /dev/null -w '%{http_code}' -X POST "$base/api/issues")" '401'

smoke_end subscribers
