#!/usr/bin/env bash
# Signs in as the team lead and prints the cookie that proves it.
set -euo pipefail
url="${1:-http://localhost:8080}"
password="${2:-throwaway}"

curl --fail --silent --show-error --retry 10 --retry-delay 2 --retry-all-errors \
  --output /dev/null --dump-header - -H "Content-Type: application/json" \
  -d "{\"username\":\"teamlead\",\"password\":\"$password\"}" "$url/api/login" |
  sed -n 's/^set-cookie: \(session=[^;]*\).*/\1/ip'
