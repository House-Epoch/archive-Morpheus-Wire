#!/usr/bin/env bash
set -euo pipefail

ROLE="${SCREENWIRE_SERVICE_ROLE:-${SERVICE_MODE:-web}}"
INLINE_WORKER="${ENABLE_INLINE_WORKER:-false}"
export PYTHONUNBUFFERED=1
export PYTHONDONTWRITEBYTECODE=1
export SCREENWIRE_PROJECTS_ROOT="${SCREENWIRE_PROJECTS_ROOT:-/data/projects}"
export SCREENWIRE_LOG_DIR="${SCREENWIRE_LOG_DIR:-/data/logs}"
mkdir -p "${SCREENWIRE_PROJECTS_ROOT}" "${SCREENWIRE_LOG_DIR}" /data/tmp
export TMPDIR="${TMPDIR:-/data/tmp}"
export TMP="${TMP:-/data/tmp}"
export TEMP="${TEMP:-/data/tmp}"

if [[ "${ROLE}" == "worker" ]]; then
  exec python3 workers/supabase_pipeline_worker.py
fi

export PORT="${PORT:-8000}"
export SW_PORT="${SW_PORT:-${PORT}}"

if [[ "${INLINE_WORKER,,}" == "1" || "${INLINE_WORKER,,}" == "true" || "${INLINE_WORKER,,}" == "yes" || "${INLINE_WORKER,,}" == "on" ]]; then
  SCREENWIRE_WORKER_HEALTH_ENABLED=0 python3 workers/supabase_pipeline_worker.py &
  WORKER_PID=$!
  python3 web_gateway.py &
  WEB_PID=$!

  cleanup() {
    kill "${WORKER_PID}" "${WEB_PID}" 2>/dev/null || true
  }

  trap cleanup EXIT INT TERM
  wait -n "${WORKER_PID}" "${WEB_PID}"
  STATUS=$?
  cleanup
  wait "${WORKER_PID}" "${WEB_PID}" 2>/dev/null || true
  exit "${STATUS}"
fi

exec python3 web_gateway.py
