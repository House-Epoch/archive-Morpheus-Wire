#!/usr/bin/env bash
# Starts the local Studio: API on 3911 and the Studio page on 5911, logs in .data-loop/.
#   bash handoff/scripts/start-studio.sh        (both)
#   bash handoff/scripts/start-studio.sh api    (restart the API only)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
[ -f .env ] || { echo "No .env in the repo folder. Get it from Nik." >&2; exit 1; }
mkdir -p .data-loop

export STUDIO_PORT=3911 STUDIO_STORE=file FILE_DIR=.data-loop STUDIO_HOMEPAGE_ORIGIN=https://morpheuswire.io
# STAGE2_SA_ROOT set beforehand wins (the umbrella's dev-stack sets it); else the first sibling Story Atom checkout found.
if [ -z "${STAGE2_SA_ROOT:-}" ]; then
  for c in "$(dirname "$ROOT")/story-atom" "$(dirname "$ROOT")/storyatom-cloud-mcp-main" "$(dirname "$ROOT")/storyatom-cloud-mcp"; do
    if [ -d "$c" ]; then export STAGE2_SA_ROOT="$c"; break; fi
  done
fi
if [ -z "${STAGE2_SA_ROOT:-}" ]; then echo "warning: no Story Atom checkout found next to $ROOT; the graph build needs one (set STAGE2_SA_ROOT)." >&2; fi

stop_port() { local pids; pids="$(lsof -ti tcp:"$1" -sTCP:LISTEN 2>/dev/null || true)"; [ -n "$pids" ] && kill $pids 2>/dev/null || true; }

stop_port 3911
nohup node --env-file=.env studio/server.mjs > .data-loop/studio.out.log 2> .data-loop/studio.err.log &
if [ "${1:-}" != "api" ]; then
  stop_port 5911
  nohup node node_modules/vite/bin/vite.js --mode studio --port 5911 --strictPort > .data-loop/vite.out.log 2> .data-loop/vite.err.log &
fi
for _ in $(seq 1 30); do
  sleep 1
  if curl -fsS http://localhost:3911/studio-api/health >/dev/null 2>&1; then echo "API ready: $(curl -fsS http://localhost:3911/studio-api/health | head -c 120)"; break; fi
done
if [ "${1:-}" != "api" ]; then echo "Studio page: http://localhost:5911"; fi
echo "Logs: $ROOT/.data-loop/studio.err.log"
