#!/usr/bin/env bash
# Checks the deployed app from outside the cluster, including the database.
set -euo pipefail
url="${1:-http://localhost:8080}"

curl --fail --silent --show-error --retry 10 --retry-delay 2 --retry-all-errors "$url/readyz"

# The list of releases must be closed to visitors.
status=$(curl --silent --output /dev/null --write-out '%{http_code}' "$url/api/releases")
test "$status" = 401

cookie=$("$(dirname "$0")/sign-in.sh" "$url")
created=$(curl --fail --silent --show-error -H "Cookie: $cookie" -H "Content-Type: application/json" \
  -d '{"title":"Smoke test release","type":"documentation"}' "$url/api/releases")
echo "$created"
curl --fail --silent -H "Cookie: $cookie" "$url/api/changes" | grep -q "Smoke test release"

# A report without the key must be refused.
status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -H "Content-Type: application/json" \
  -d '{"version":"x","environment":"x","status":"failed","committed_at":"2026-01-01T00:00:00Z"}' \
  "$url/api/deployments")
test "$status" = 401
echo "Smoke test passed"
