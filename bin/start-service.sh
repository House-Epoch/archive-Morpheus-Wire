#!/usr/bin/env bash
set -euo pipefail

ROLE="${SCREENWIRE_SERVICE_ROLE:-${SERVICE_MODE:-web}}"
INLINE_WORKER="${ENABLE_INLINE_WORKER:-false}"
export PYTHONUNBUFFERED=1
export PYTHONDONTWRITEBYTECODE=1
# Volumeless architecture: /data is ephemeral container disk only.
# All durable state syncs to Supabase DB and Supabase Storage.
# Do NOT assume /data persists across container restarts.
export SCREENWIRE_PROJECTS_ROOT="${SCREENWIRE_PROJECTS_ROOT:-/data/projects}"
export SCREENWIRE_LOG_DIR="${SCREENWIRE_LOG_DIR:-/data/logs}"
mkdir -p "${SCREENWIRE_PROJECTS_ROOT}" "${SCREENWIRE_LOG_DIR}" /data/tmp
export TMPDIR="${TMPDIR:-/data/tmp}"
export TMP="${TMP:-/data/tmp}"
export TEMP="${TEMP:-/data/tmp}"
SCREENWIRE_LOG_RETENTION_DAYS="${SCREENWIRE_LOG_RETENTION_DAYS:-7}"
SCREENWIRE_TMP_RETENTION_DAYS="${SCREENWIRE_TMP_RETENTION_DAYS:-2}"
SCREENWIRE_MAINTENANCE_INTERVAL_SECONDS="${SCREENWIRE_MAINTENANCE_INTERVAL_SECONDS:-3600}"
MAINTENANCE_PID=""

log_jsonl() {
  local level="$1"
  local event="$2"
  local message="$3"
  printf '{"ts":"%s","level":"%s","service":"start-service","event":"%s","message":"%s","role":"%s"}\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$level" "$event" "$message" "$ROLE"
}

cleanup_runtime_files() {
  local deleted_logs=0
  local deleted_tmp=0
  if [[ -d "${SCREENWIRE_PROJECTS_ROOT}" ]]; then
    deleted_logs="$(find "${SCREENWIRE_PROJECTS_ROOT}" -type f \( -path "*/logs/*.jsonl" -o -path "*/logs/*/*.jsonl" -o -path "*/logs/*.log" -o -path "*/logs/*/*.log" \) -mtime +"${SCREENWIRE_LOG_RETENTION_DAYS}" -print -delete 2>/dev/null | wc -l | tr -d ' ')"
  fi
  if [[ -d /data/tmp ]]; then
    deleted_tmp="$(find /data/tmp -type f -mtime +"${SCREENWIRE_TMP_RETENTION_DAYS}" -print -delete 2>/dev/null | wc -l | tr -d ' ')"
    find /data/tmp -mindepth 1 -type d -empty -delete 2>/dev/null || true
  fi
  log_jsonl info runtime_maintenance "log_retention_days=${SCREENWIRE_LOG_RETENTION_DAYS} deleted_logs=${deleted_logs} tmp_retention_days=${SCREENWIRE_TMP_RETENTION_DAYS} deleted_tmp=${deleted_tmp}"
}

start_maintenance_loop() {
  cleanup_runtime_files
  (
    while true; do
      sleep "${SCREENWIRE_MAINTENANCE_INTERVAL_SECONDS}"
      cleanup_runtime_files
    done
  ) &
  MAINTENANCE_PID=$!
}

stop_maintenance_loop() {
  if [[ -n "${MAINTENANCE_PID}" ]]; then
    kill "${MAINTENANCE_PID}" 2>/dev/null || true
    wait "${MAINTENANCE_PID}" 2>/dev/null || true
    MAINTENANCE_PID=""
  fi
}

start_maintenance_loop

if [[ "${ROLE}" == "worker" ]]; then
  # Worker mode must still expose server.py's /internal/generate-* endpoints
  # so the pipeline subprocess chain (run_pipeline.py -> skills/graph_generate_assets
  # -> POST /internal/generate-image) can reach Replicate. Without this the
  # worker claims jobs but every asset generation call fails with connection refused.
  export SW_PORT="${SW_PORT:-8000}"
  export SW_SERVER_URL="${SW_SERVER_URL:-http://127.0.0.1:${SW_PORT}}"

  spawn_server() {
    log_jsonl info worker_sidecar_spawn "Starting server.py sidecar on port ${SW_PORT}"
    python3 server.py &
    SERVER_PID=$!
  }

  spawn_server

  log_jsonl info worker_main_spawn "Starting supabase_pipeline_worker.py"
  python3 workers/supabase_pipeline_worker.py &
  WORKER_PID=$!

  cleanup_worker() {
    log_jsonl info worker_shutdown "Worker container shutting down"
    stop_maintenance_loop
    kill "${SERVER_PID}" "${WORKER_PID}" 2>/dev/null || true
  }

  trap cleanup_worker EXIT INT TERM
  while true; do
    if ! kill -0 "${WORKER_PID}" 2>/dev/null; then
      wait "${WORKER_PID}"
      STATUS=$?
      cleanup_worker
      wait "${SERVER_PID}" 2>/dev/null || true
      exit "${STATUS}"
    fi
    if ! kill -0 "${SERVER_PID}" 2>/dev/null; then
      wait "${SERVER_PID}" 2>/dev/null || true
      log_jsonl warning worker_sidecar_restart "server.py sidecar exited while worker remained alive; restarting sidecar"
      spawn_server
    fi
    sleep 2
  done
fi

export PORT="${PORT:-8000}"
export SW_PORT="${SW_PORT:-${PORT}}"

if [[ "${INLINE_WORKER,,}" == "1" || "${INLINE_WORKER,,}" == "true" || "${INLINE_WORKER,,}" == "yes" || "${INLINE_WORKER,,}" == "on" ]]; then
  spawn_inline_worker() {
    log_jsonl info web_inline_worker "Starting inline worker alongside web gateway"
    SCREENWIRE_WORKER_HEALTH_ENABLED=0 python3 workers/supabase_pipeline_worker.py &
    WORKER_PID=$!
  }

  spawn_web_gateway() {
    python3 web_gateway.py &
    WEB_PID=$!
  }

  spawn_inline_worker
  spawn_web_gateway

  cleanup() {
    stop_maintenance_loop
    kill "${WORKER_PID}" "${WEB_PID}" 2>/dev/null || true
  }

  trap cleanup EXIT INT TERM
  while true; do
    if ! kill -0 "${WEB_PID}" 2>/dev/null; then
      wait "${WEB_PID}"
      STATUS=$?
      cleanup
      wait "${WORKER_PID}" 2>/dev/null || true
      exit "${STATUS}"
    fi
    if ! kill -0 "${WORKER_PID}" 2>/dev/null; then
      wait "${WORKER_PID}" 2>/dev/null || true
      log_jsonl warning web_inline_worker_restart "Inline worker exited while web gateway remained alive; restarting worker"
      spawn_inline_worker
    fi
    sleep 2
  done
fi

exec python3 web_gateway.py
