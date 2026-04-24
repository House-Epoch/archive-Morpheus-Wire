#!/usr/bin/env bash
set -euo pipefail

ROLE="${SCREENWIRE_SERVICE_ROLE:-${SERVICE_MODE:-web}}"
INLINE_WORKER="${ENABLE_INLINE_WORKER:-false}"
export PYTHONUNBUFFERED=1
export PYTHONDONTWRITEBYTECODE=1
# Production is a two-role deployment: the web service enqueues work and the
# worker service claims it. Keep an explicit env override for one-process
# debugging, but default every Railway-style boot to the queue path so the web
# container does not accidentally run long pipeline subprocesses locally.
export SCREENWIRE_EXECUTION_MODE="${SCREENWIRE_EXECUTION_MODE:-queue}"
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

# ---------------------------------------------------------------------------
# Pillar 2.3B: Boot-sequence watchdog ("flare gun")
# ---------------------------------------------------------------------------
# Fires a one-shot HTTP webhook if the worker_main_spawn marker is not emitted
# within 30 seconds of starting this script. This catches silent initialization
# failures BEFORE structured logging is online — the exact gap where the system
# is normally blindest.
#
# Fail-open contract (strict): every failure mode — missing env var, broken
# webhook URL, DNS failure, curl not installed, slow endpoint, write-protected
# /tmp — MUST result in normal boot proceeding. Nothing here is allowed to
# break the boot sequence.
#
# Cancellation: start_boot_watchdog spawns a background subshell that sleeps 30s,
# then checks for $BOOT_WATCHDOG_CANCEL_FILE. If the file exists, the watchdog
# stands down. cancel_boot_watchdog creates that file AND sends SIGTERM to the
# subshell (belt-and-suspenders — either mechanism alone is sufficient).
BOOT_WATCHDOG_CANCEL_FILE="/tmp/mw_boot_watchdog_$$.cancel"
BOOT_WATCHDOG_PID=""

start_boot_watchdog() {
  # Skip silently if no webhook URL is configured. This is intentional: ops
  # without webhook infrastructure still boot normally.
  if [[ -z "${MORPHEUSWIRE_BOOT_WATCHDOG_WEBHOOK_URL:-}" ]]; then
    return 0
  fi
  # Ensure stale cancel marker from a previous run is cleared.
  rm -f "${BOOT_WATCHDOG_CANCEL_FILE}" 2>/dev/null || true
  (
    # Subshell inherits set -euo pipefail; every external call is guarded with
    # `|| true` so no failure here ever propagates.
    sleep 30 || true
    if [[ -f "${BOOT_WATCHDOG_CANCEL_FILE}" ]]; then
      exit 0
    fi
    # Fire-and-forget. --max-time 5 bounds total wait; || true handles curl
    # missing, DNS failure, TLS errors, non-2xx responses, etc.
    curl -sS -X POST \
      --max-time 5 \
      -H "Content-Type: application/json" \
      -d "{\"level\":\"CRITICAL\",\"service\":\"worker\",\"event\":\"boot_failure\",\"marker\":\"worker_main_spawn\",\"timeout_sec\":30,\"host\":\"${HOSTNAME:-unknown}\"}" \
      "${MORPHEUSWIRE_BOOT_WATCHDOG_WEBHOOK_URL}" >/dev/null 2>&1 || true
  ) &
  BOOT_WATCHDOG_PID=$!
}

cancel_boot_watchdog() {
  # Idempotent. Called from the happy path (right after worker_main_spawn) and
  # may also be called defensively from cleanup traps.
  touch "${BOOT_WATCHDOG_CANCEL_FILE}" 2>/dev/null || true
  if [[ -n "${BOOT_WATCHDOG_PID}" ]]; then
    kill "${BOOT_WATCHDOG_PID}" 2>/dev/null || true
    wait "${BOOT_WATCHDOG_PID}" 2>/dev/null || true
    BOOT_WATCHDOG_PID=""
  fi
  rm -f "${BOOT_WATCHDOG_CANCEL_FILE}" 2>/dev/null || true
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
  # Pillar 2.3B: arm the boot-sequence watchdog before any heavy init work.
  # If worker_main_spawn is not emitted within 30s, an external webhook fires.
  start_boot_watchdog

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
  # Pillar 2.3B: worker_main_spawn marker emitted — stand down the watchdog.
  cancel_boot_watchdog
  python3 workers/supabase_pipeline_worker.py &
  WORKER_PID=$!

  cleanup_worker() {
    log_jsonl info worker_shutdown "Worker container shutting down"
    # Defensive: ensure the watchdog is not lingering if we exit before the
    # marker was emitted (e.g. spawn_server died under set -e).
    cancel_boot_watchdog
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
