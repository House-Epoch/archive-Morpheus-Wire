#!/usr/bin/env bash
set -euo pipefail

ROLE="${MORPHEUSWIRE_SERVICE_ROLE:-${SCREENWIRE_SERVICE_ROLE:-web}}"
case "${ROLE}" in
  web|worker) ;;
  *)
    printf 'Invalid MORPHEUSWIRE_SERVICE_ROLE/SCREENWIRE_SERVICE_ROLE: %s (expected "web" or "worker")\n' "${ROLE}" >&2
    exit 64
    ;;
esac
export MORPHEUSWIRE_SERVICE_ROLE="${ROLE}"
export SCREENWIRE_SERVICE_ROLE="${SCREENWIRE_SERVICE_ROLE:-${ROLE}}"

export PYTHONUNBUFFERED=1
export PYTHONDONTWRITEBYTECODE=1
# Production is a two-role deployment: the web service enqueues work and the
# worker service claims it. One-process inline worker boot was removed with the
# legacy local execution path.
# Volumeless architecture: /tmp/morpheuswire is ephemeral container scratch only.
# All durable state syncs to Supabase DB and Supabase Storage.
# Do NOT assume the scratch tree persists across container restarts.
MORPHEUSWIRE_SCRATCH_ROOT="${MORPHEUSWIRE_SCRATCH_ROOT:-/tmp/morpheuswire}"
export MORPHEUSWIRE_PROJECTS_ROOT="${MORPHEUSWIRE_PROJECTS_ROOT:-${SCREENWIRE_PROJECTS_ROOT:-${MORPHEUSWIRE_SCRATCH_ROOT}/projects}}"
export SCREENWIRE_PROJECTS_ROOT="${SCREENWIRE_PROJECTS_ROOT:-${MORPHEUSWIRE_PROJECTS_ROOT}}"
export MORPHEUSWIRE_LOG_DIR="${MORPHEUSWIRE_LOG_DIR:-${SCREENWIRE_LOG_DIR:-${MORPHEUSWIRE_SCRATCH_ROOT}/logs}}"
export SCREENWIRE_LOG_DIR="${SCREENWIRE_LOG_DIR:-${MORPHEUSWIRE_LOG_DIR}}"
# Prefer git SHAs shared by web + worker. Never fall back to
# RAILWAY_DEPLOYMENT_ID here: that id differs per Railway service, so web
# would pin payload.dispatch_revision to a value the worker never claims
# (claim RPC returns empty forever). Without a git SHA, use "dev" so the
# revision filter is open (see persistence.pipeline_jobs and worker claim).
export MORPHEUSWIRE_BUILD_REVISION="${MORPHEUSWIRE_BUILD_REVISION:-${RAILWAY_GIT_COMMIT_SHA:-${GIT_COMMIT_SHA:-${SOURCE_COMMIT:-dev}}}}"
export SUPABASE_SCAFFOLD_HYDRATE_CONCURRENCY="${SUPABASE_SCAFFOLD_HYDRATE_CONCURRENCY:-4}"
export SUPABASE_HYDRATE_CONCURRENCY="${SUPABASE_HYDRATE_CONCURRENCY:-8}"
mkdir -p "${MORPHEUSWIRE_PROJECTS_ROOT}" "${MORPHEUSWIRE_LOG_DIR}" "${MORPHEUSWIRE_SCRATCH_ROOT}/tmp"
export TMPDIR="${TMPDIR:-${MORPHEUSWIRE_SCRATCH_ROOT}/tmp}"
export TMP="${TMP:-${MORPHEUSWIRE_SCRATCH_ROOT}/tmp}"
export TEMP="${TEMP:-${MORPHEUSWIRE_SCRATCH_ROOT}/tmp}"
MORPHEUSWIRE_LOG_RETENTION_DAYS="${MORPHEUSWIRE_LOG_RETENTION_DAYS:-7}"
MORPHEUSWIRE_TMP_RETENTION_DAYS="${MORPHEUSWIRE_TMP_RETENTION_DAYS:-2}"
MORPHEUSWIRE_MAINTENANCE_INTERVAL_SECONDS="${MORPHEUSWIRE_MAINTENANCE_INTERVAL_SECONDS:-3600}"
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
  if [[ -d "${MORPHEUSWIRE_PROJECTS_ROOT}" ]]; then
    deleted_logs="$(find "${MORPHEUSWIRE_PROJECTS_ROOT}" -type f \( -path "*/logs/*.jsonl" -o -path "*/logs/*/*.jsonl" -o -path "*/logs/*.log" -o -path "*/logs/*/*.log" \) -mtime +"${MORPHEUSWIRE_LOG_RETENTION_DAYS}" -print -delete 2>/dev/null | wc -l | tr -d ' ')"
  fi
  if [[ -d "${MORPHEUSWIRE_SCRATCH_ROOT}/tmp" ]]; then
    deleted_tmp="$(find "${MORPHEUSWIRE_SCRATCH_ROOT}/tmp" -type f -mtime +"${MORPHEUSWIRE_TMP_RETENTION_DAYS}" -print -delete 2>/dev/null | wc -l | tr -d ' ')"
    find "${MORPHEUSWIRE_SCRATCH_ROOT}/tmp" -mindepth 1 -type d -empty -delete 2>/dev/null || true
  fi
  log_jsonl info runtime_maintenance "log_retention_days=${MORPHEUSWIRE_LOG_RETENTION_DAYS} deleted_logs=${deleted_logs} tmp_retention_days=${MORPHEUSWIRE_TMP_RETENTION_DAYS} deleted_tmp=${deleted_tmp}"
}

start_maintenance_loop() {
  cleanup_runtime_files
  (
    while true; do
      sleep "${MORPHEUSWIRE_MAINTENANCE_INTERVAL_SECONDS}"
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

# Ticket 3: worker/web boot preflight. A cached/stale image can pass the
# Docker restore-or-fail stage and still boot without the pinned vendor.
# Fail closed here so a drifted or empty vendor dies at boot, not mid-job.
preflight_story_atom_vendor() {
  local app_root
  app_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
  local vendor_init="${app_root}/vendors/story_atom/storyatom/__init__.py"
  local pin_file="${app_root}/vendors/STORY_ATOM_REF"
  local ref_stamp="${app_root}/vendors/story_atom/.story_atom_ref"
  local pin=""
  local installed=""
  if [[ -f "${pin_file}" ]]; then
    pin="$(tr -d '[:space:]' < "${pin_file}")"
  fi
  if [[ -f "${ref_stamp}" ]]; then
    installed="$(tr -d '[:space:]' < "${ref_stamp}")"
  fi
  if [[ ! -f "${vendor_init}" || -z "${pin}" || "${installed}" != "${pin}" ]]; then
    log_jsonl error story_atom_vendor_missing \
      "story_atom_vendor_missing: vendor package missing or .story_atom_ref does not equal vendors/STORY_ATOM_REF"
    printf 'story_atom_vendor_missing\n' >&2
    exit 1
  fi
}

preflight_story_atom_vendor
start_maintenance_loop

if [[ "${ROLE}" == "worker" ]]; then
  # Pillar 2.3B: arm the boot-sequence watchdog before any heavy init work.
  # If worker_main_spawn is not emitted within 30s, an external webhook fires.
  start_boot_watchdog

  # Worker mode must still expose the sidecar's /internal/generate-* endpoints
  # so the pipeline subprocess chain can reach Replicate through
  # POST /internal/generate-image. Without this the
  # worker claims jobs but every asset generation call fails with connection refused.
  export SW_PORT="${SW_PORT:-8000}"
  # Always force loopback 127.0.0.1 for the co-located sidecar. A mis-set
  # SW_SERVER_URL (or redacted-looking 127.0.0.0) would make preflight fail
  # even when uvicorn is healthy on :SW_PORT.
  case "${SW_SERVER_URL:-}" in
    ""|*"127.0.0.0"*|*"0.0.0.0"*)
      export SW_SERVER_URL="http://127.0.0.1:${SW_PORT}"
      ;;
    *)
      export SW_SERVER_URL="${SW_SERVER_URL}"
      ;;
  esac
  # Worker public health must not steal the sidecar port. Railway injects PORT
  # for the public domain; default worker health to that when provided, else 8080.
  if [[ -z "${MORPHEUSWIRE_WORKER_HEALTH_PORT:-}" ]]; then
    if [[ -n "${PORT:-}" && "${PORT}" != "${SW_PORT}" ]]; then
      export MORPHEUSWIRE_WORKER_HEALTH_PORT="${PORT}"
    else
      export MORPHEUSWIRE_WORKER_HEALTH_PORT="8080"
      # Railway routes the healthcheck to $PORT. When PORT == SW_PORT (the
      # image default 8000), the platform probes the loopback sidecar — which
      # 503s whenever Supabase or the internal secret is degraded — instead of
      # the worker health server on 8080, producing a silent restart loop.
      # Set PORT=8080 on the worker service.
      log_jsonl warning worker_health_port_collision \
        "PORT (${PORT:-unset}) equals SW_PORT (${SW_PORT}); worker health falls back to 8080 but the platform healthcheck will probe the sidecar on ${SW_PORT}. Set PORT=8080 on the worker service."
    fi
  fi

  spawn_server() {
    log_jsonl info worker_sidecar_spawn "Starting web.sidecar_app sidecar on port ${SW_PORT}"
    python3 -m web.sidecar_app &
    SERVER_PID=$!
  }

  spawn_server

  log_jsonl info worker_main_spawn "Starting supabase_pipeline_worker.py"
  # Pillar 2.3B: worker_main_spawn marker emitted — stand down the watchdog.
  cancel_boot_watchdog
  python3 workers/supabase_pipeline_worker.py &
  WORKER_PID=$!

  cleanup_worker() {
    if [[ "${WORKER_CLEANUP_STARTED:-0}" == "1" ]]; then return; fi
    WORKER_CLEANUP_STARTED=1
    trap '' INT TERM
    log_jsonl info worker_shutdown "Worker container shutting down"
    # Defensive: ensure the watchdog is not lingering if we exit before the
    # marker was emitted (e.g. spawn_server died under set -e).
    cancel_boot_watchdog
    stop_maintenance_loop
    # The sidecar must remain available while paid work and cloud checkpoints
    # drain. The worker bounds completion/requeue; Railway bounds the container.
    kill "${WORKER_PID}" 2>/dev/null || true
    wait "${WORKER_PID}" 2>/dev/null || true
    kill "${SERVER_PID}" 2>/dev/null || true
    wait "${SERVER_PID}" 2>/dev/null || true
  }

  trap cleanup_worker EXIT
  trap 'cleanup_worker; exit 0' INT TERM
  while true; do
    if ! kill -0 "${WORKER_PID}" 2>/dev/null; then
      if wait "${WORKER_PID}"; then STATUS=0; else STATUS=$?; fi
      cleanup_worker
      wait "${SERVER_PID}" 2>/dev/null || true
      exit "${STATUS}"
    fi
    if ! kill -0 "${SERVER_PID}" 2>/dev/null; then
      wait "${SERVER_PID}" 2>/dev/null || true
      log_jsonl warning worker_sidecar_restart "web.sidecar_app sidecar exited while worker remained alive; restarting sidecar"
      spawn_server
    fi
    sleep 2
  done
fi

export PORT="${PORT:-8000}"
export SW_PORT="${SW_PORT:-${PORT}}"

exec python3 -m web.gateway
