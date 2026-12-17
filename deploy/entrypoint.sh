#!/bin/sh
# Seed the persistent data root from the image, then start the web server.
# Files already on the disk are never overwritten (prediction versions are write-once, and
# refreshed data/predictions must survive redeploys); files new in the image are added.
set -e
ROOT="${NFL_PICKEM_ROOT:-/app}"
if [ "$ROOT" != "/app" ]; then
  mkdir -p "$ROOT"
  for d in data artifacts configs; do
    mkdir -p "$ROOT/$d"
    cp -a -n /app/$d/. "$ROOT/$d/" 2>/dev/null || true
  done
fi
export GRIDIRON_HOME="${GRIDIRON_HOME:-$ROOT/artifacts/app/state}"
exec uvicorn nfl_pickem.app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips='*'
