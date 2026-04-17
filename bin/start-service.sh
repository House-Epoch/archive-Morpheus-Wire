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

log_jsonl() {
  local level="$1"
  local event="$2"
  local message="$3"
  printf '{"ts":"%s","level":"%s","service":"start-service","event":"%s","message":"%s","role":"%s"}\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$level" "$event" "$message" "$ROLE"
}

if [[ "${ROLE}" == "worker" ]]; then
  # Worker mode must still expose server.py's /internal/generate-* endpoints
  # so the pipeline subprocess chain (run_pipeline.py -> skills/graph_generate_assets
  # -> POST /internal/generate-image) can reach Replicate. Without this the
  # worker claims jobs but every asset generation call fails with connection refused.
  export SW_PORT="${SW_PORT:-8000}"
  export SW_SERVER_URL="${SW_SERVER_URL:-http://127.0.0.1:${SW_PORT}}"

  log_jsonl info worker_sidecar_spawn "Starting server.py sidecar on port ${SW_PORT}"
  python3 server.py &
  SERVER_PID=$!

  log_jsonl info worker_main_spawn "Starting supabase_pipeline_worker.py"
  python3 workers/supabase_pipeline_worker.py &
  WORKER_PID=$!

  cleanup_worker() {
    log_jsonl info worker_shutdown "Worker container shutting down"
    kill "${SERVER_PID}" "${WORKER_PID}" 2>/dev/null || true
  }

  trap cleanup_worker EXIT INT TERM
  # Exit as soon as either child dies so Railway restarts the whole container
  # rather than silently running with only one half healthy.
  wait -n "${SERVER_PID}" "${WORKER_PID}"
  STATUS=$?
  cleanup_worker
  wait "${SERVER_PID}" "${WORKER_PID}" 2>/dev/null || true
  exit "${STATUS}"
fi

export PORT="${PORT:-8000}"
export SW_PORT="${SW_PORT:-${PORT}}"

if [[ "${INLINE_WORKER,,}" == "1" || "${INLINE_WORKER,,}" == "true" || "${INLINE_WORKER,,}" == "yes" || "${INLINE_WORKER,,}" == "on" ]]; then
  log_jsonl info web_inline_worker "Starting inline worker alongside web gateway"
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
