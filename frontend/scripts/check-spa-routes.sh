#!/usr/bin/env sh
# Smoke test for the nginx SPA fallback: every client-side route must return
# the app shell (200) when loaded directly, never a redirect. /assets matters
# most because Vite also emits a dist/assets/ directory with the same name.
#
# Usage: scripts/check-spa-routes.sh [image]   (default: soc360-frontend:ci)
set -eu

image="${1:-soc360-frontend:ci}"
port="${SPA_CHECK_PORT:-18080}"
container=$(docker run -d --rm --add-host api:127.0.0.1 -p "127.0.0.1:${port}:80" "$image")
trap 'docker stop "$container" >/dev/null' EXIT

i=0
until curl -s -o /dev/null "http://127.0.0.1:${port}/"; do
  i=$((i + 1))
  [ "$i" -ge 30 ] && { echo "nginx did not start" >&2; exit 1; }
  sleep 0.5
done

status=0
for route in / /assets /scans /vulnerabilities /reports /settings /users /login; do
  code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${port}${route}")
  if [ "$code" = "200" ]; then
    echo "ok   ${route} -> ${code}"
  else
    echo "FAIL ${route} -> ${code}" >&2
    status=1
  fi
done
exit "$status"
