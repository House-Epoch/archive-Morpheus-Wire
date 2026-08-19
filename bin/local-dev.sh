#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# bin/local-dev.sh — local-dev parity script (Phase-3 loop fix E, 2026-04-24)
# ---------------------------------------------------------------------------
# Mirrors the Railway 2-role split exactly so the queue/worker code paths
# get real coverage when you test locally. Without this, developers who
# launched `python3 -m web.sidecar_app` alone ran with worker_role=web and never
# exercised the worker container's claim RPC / reclaim policy / dead-letter
# path — the exact code surface the Phase-3 loop lived in.
#
# Processes started (one role per terminal pane):
#   1. web.sidecar_app       (port 8000)             — internal pipeline API
#   2. supabase_pipeline_worker.py                   — queue worker
#   3. web.gateway           (port ${WEB_PORT:-3000}) — public surface
#                                                      (/auth, /bridge, SPA)
#   4. apps/morpheus-studio  (port 5173, Vite HMR)   — dev-loop frontend
#                                                      (skip with
#                                                      MORPHEUSWIRE_LOCAL_SKIP_STUDIO=1)
#
# All three Python roles inherit the same /data scaffolding (/data/projects,
# /data/logs, /data/tmp) that start-service.sh sets up on Railway. Override
# with MORPHEUSWIRE_LOCAL_DATA_DIR if you want to keep state outside /data
# (useful on systems where /data is root-owned).
#
# Usage:
#   bin/local-dev.sh            # starts python stack + studio, blocks until Ctrl-C
#   bin/local-dev.sh web        # web.sidecar_app sidecar only
#   bin/local-dev.sh worker     # worker only (requires sidecar running)
#   bin/local-dev.sh gateway    # web.gateway only
#   bin/local-dev.sh studio     # studio Vite dev server only (HMR on :5173)
#
# Environment (loaded from .env, then .env.local with overrides, then shell):
#   SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY / ...
#   MORPHEUSWIRE_LOCAL_DATA_DIR (default: /data)
#   SW_PORT    (default: 8000 — web.sidecar_app sidecar)
#   WEB_PORT   (default: 3000 — web.gateway)
#   STUDIO_PORT (default: 5173 — apps/morpheus-studio Vite dev server)
#   MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS (default: 0) lets the local worker
#     claim jobs from the configured Supabase queue for live deploy parity.
#     Set to 1 only when intentionally testing live deploy-parity claims.
#   MORPHEUSWIRE_LOCAL_SKIP_STUDIO (default: 0) skips the studio Vite dev
#     server in the default `all` mode — useful when you only need the
#     deploy-parity Python harness (no frontend dev loop).
# ---------------------------------------------------------------------------
set -euo pipefail

MODE="${1:-all}"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${REPO_ROOT}"

# Source .env first (Railway-shape values, including SUPABASE_URL /
# SUPABASE_SERVICE_ROLE_KEY) so the require_supabase_env_for_mode check
# below passes on a fresh checkout. Then .env.local overrides per-machine
# dev values (writable project root, allowed origins, VITE_API_URL pointing
# at the gateway, etc.). This mirrors the Python loader, which does the
# same two-step with override=True. Without sourcing .env here, the script
# would bail with "SUPABASE_URL is not set" unless the developer manually
# `set -a; source .env` before invoking the script.
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi
if [[ -f .env.local ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env.local
  set +a
fi

# Pick a Python interpreter at runtime. On Windows the App-Store stub at
# `python3` returns "Python was not found; run without arguments to install
# from the Microsoft Store" without ever launching the interpreter, so this
# script's sidecar launch would silently fail and only `[local-dev]
# Shutting down child processes` would be visible. Detect it once here.
if [[ -n "${PYTHON:-}" ]]; then
  PY="${PYTHON}"
elif command -v python3 >/dev/null 2>&1 && python3 -V >/dev/null 2>&1; then
  PY=python3
else
  PY=python
fi
echo "[local-dev] Python interpreter: ${PY} ($(${PY} -V 2>&1))"

# Force utf-8 on Windows. Without this, Python's stdin/stdout/stderr default
# to cp1252 and the very first `print()` of a log header that contains a →
# (or any non-ASCII glyph) crashes the subprocess with `UnicodeEncodeError`,
# so e.g. `phase_2_morpheus()` exits 1 the moment it logs its banner. Linux
# / Railway already default to utf-8 so this is a no-op on those platforms.
export PYTHONUTF8="${PYTHONUTF8:-1}"
export PYTHONIOENCODING="${PYTHONIOENCODING:-utf-8}"

# Default the data dir to a Windows-friendly path on Windows. `cygpath -w`
# converts `/c/Users/<u>/.morpheuswire-local-data` -> `C:\Users\<u>\.morpheuswire-local-data`
# so Python's `Path(...).resolve()` on the worker subprocess doesn't
# concatenate `/data/...` (the Railway prod path baked into `.env`) onto
# the wrong drive. If `cygpath` isn't on PATH (rare outside Git Bash) fall
# back to a sed translation; if neither path applies (Linux / macOS dev),
# keep the existing `/data` default for parity with Railway.
if [[ -z "${MORPHEUSWIRE_LOCAL_DATA_DIR:-}" ]]; then
  if [[ -n "${SCREENWIRE_LOCAL_DATA_DIR:-}" ]]; then
    MORPHEUSWIRE_LOCAL_DATA_DIR="${SCREENWIRE_LOCAL_DATA_DIR}"
  else
    case "$(uname -s 2>/dev/null)" in
      MINGW*|MSYS*|CYGWIN*)
        _local_data_posix="${HOME}/.morpheuswire-local-data"
        mkdir -p "${_local_data_posix}/projects" "${_local_data_posix}/logs" "${_local_data_posix}/tmp"
        if command -v cygpath >/dev/null 2>&1; then
          MORPHEUSWIRE_LOCAL_DATA_DIR="$(cygpath -w "${_local_data_posix}")"
        else
          MORPHEUSWIRE_LOCAL_DATA_DIR="$(echo "${_local_data_posix}" | sed 's|^/c/|C:/|; s|^/d/|D:/|; s|^/e/|E:/|')"
        fi
        ;;
      *)
        MORPHEUSWIRE_LOCAL_DATA_DIR="/data"
        ;;
    esac
  fi
fi

DATA_DIR="${MORPHEUSWIRE_LOCAL_DATA_DIR}"

export PYTHONUNBUFFERED=1
export PYTHONDONTWRITEBYTECODE=1
export MORPHEUSWIRE_LOCAL_DATA_DIR="${DATA_DIR}"
export SCREENWIRE_LOCAL_DATA_DIR="${SCREENWIRE_LOCAL_DATA_DIR:-${DATA_DIR}}"
export MORPHEUSWIRE_PROJECTS_ROOT="${MORPHEUSWIRE_PROJECTS_ROOT:-${SCREENWIRE_PROJECTS_ROOT:-${DATA_DIR}/projects}}"
export SCREENWIRE_PROJECTS_ROOT="${SCREENWIRE_PROJECTS_ROOT:-${MORPHEUSWIRE_PROJECTS_ROOT}}"
export MORPHEUSWIRE_LOG_DIR="${MORPHEUSWIRE_LOG_DIR:-${SCREENWIRE_LOG_DIR:-${DATA_DIR}/logs}}"
export SCREENWIRE_LOG_DIR="${SCREENWIRE_LOG_DIR:-${MORPHEUSWIRE_LOG_DIR}}"
export TMPDIR="${TMPDIR:-${DATA_DIR}/tmp}"
export TMP="${TMP:-${DATA_DIR}/tmp}"
export TEMP="${TEMP:-${DATA_DIR}/tmp}"
export SW_PORT="${SW_PORT:-8000}"
export WEB_PORT="${WEB_PORT:-3000}"
export STUDIO_PORT="${STUDIO_PORT:-5173}"
export SW_SERVER_URL="${SW_SERVER_URL:-http://127.0.0.1:${SW_PORT}}"
# Default the studio's Vite proxy target at the gateway, not the sidecar.
# /auth/*, /bridge/*, and the SPA shell only live on web.gateway
# (:${WEB_PORT}); the web.sidecar_app sidecar (:${SW_PORT}) carries the internal
# pipeline API only and 404s on /bridge/projects. .env.local already sets
# this in committed dev environments, but exporting here means a fresh
# checkout (with only .env present) still gets a working frontend proxy.
export VITE_API_URL="${VITE_API_URL:-http://localhost:${WEB_PORT}}"
export MORPHEUSWIRE_LOCAL_DEV=1
export MORPHEUSWIRE_ENABLE_PACKAGE_SMOKE="${MORPHEUSWIRE_ENABLE_PACKAGE_SMOKE:-1}"
export SCREENWIRE_LOCAL_DEV="${SCREENWIRE_LOCAL_DEV:-1}"
# Default OFF: local workers may point at the shared Supabase project for
# deploy-parity reads, but they must not consume queue rows unless the
# operator explicitly opts in. This prevents stale local checkouts from
# pulling live jobs away from the Railway worker lane. Opt in only when
# intentionally testing worker claims from localhost:
#   MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=1 bin/local-dev.sh
export MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS="${MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS:-${SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS:-0}}"
export SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS="${SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS:-${MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS}}"
export MORPHEUSWIRE_WORKER_ORIGIN="${MORPHEUSWIRE_WORKER_ORIGIN:-${SCREENWIRE_WORKER_ORIGIN:-local-dev}}"
export SCREENWIRE_WORKER_ORIGIN="${SCREENWIRE_WORKER_ORIGIN:-${MORPHEUSWIRE_WORKER_ORIGIN}}"
export MORPHEUSWIRE_WORKER_NAME="${MORPHEUSWIRE_WORKER_NAME:-${SCREENWIRE_WORKER_NAME:-local-${USER:-user}-${HOSTNAME:-host}-$$}}"
export SCREENWIRE_WORKER_NAME="${SCREENWIRE_WORKER_NAME:-${MORPHEUSWIRE_WORKER_NAME}}"
export MORPHEUSWIRE_WORKER_HEALTH_PORT="${MORPHEUSWIRE_WORKER_HEALTH_PORT:-${SCREENWIRE_WORKER_HEALTH_PORT:-8001}}"
export SCREENWIRE_WORKER_HEALTH_PORT="${SCREENWIRE_WORKER_HEALTH_PORT:-${MORPHEUSWIRE_WORKER_HEALTH_PORT}}"

ensure_data_dir() {
  # Create the scaffold if we can; fall back to a writable alternative if /data
  # is root-owned on this machine. Matches Railway's mkdir -p call in
  # start-service.sh so local tests hit the same filesystem layout.
  local subdir
  for subdir in projects logs tmp; do
    if ! mkdir -p "${DATA_DIR}/${subdir}" 2>/dev/null; then
      echo "[local-dev] Cannot mkdir ${DATA_DIR}/${subdir} — falling back to ${HOME}/.morpheuswire-local-data"
      DATA_DIR="${HOME}/.morpheuswire-local-data"
      export MORPHEUSWIRE_LOCAL_DATA_DIR="${DATA_DIR}"
      export SCREENWIRE_LOCAL_DATA_DIR="${DATA_DIR}"
      export MORPHEUSWIRE_PROJECTS_ROOT="${DATA_DIR}/projects"
      export SCREENWIRE_PROJECTS_ROOT="${DATA_DIR}/projects"
      export MORPHEUSWIRE_LOG_DIR="${DATA_DIR}/logs"
      export SCREENWIRE_LOG_DIR="${DATA_DIR}/logs"
      export TMPDIR="${DATA_DIR}/tmp"
      # Unconditional assignment on the fallback branch. Earlier exports at
      # file top set TMP/TEMP to /data/tmp via `${TMP:-…}`, which means
      # they're now non-empty — so a second `${TMP:-…}` here would be a
      # no-op and leave TMP pointing at the unwritable /data/tmp path.
      # Explicit reassignment guarantees child processes (Python tempfile,
      # etc.) see the writable fallback.
      export TMP="${DATA_DIR}/tmp"
      export TEMP="${DATA_DIR}/tmp"
      mkdir -p "${DATA_DIR}/projects" "${DATA_DIR}/logs" "${DATA_DIR}/tmp"
      break
    fi
  done
}

activate_venv() {
  if [[ -d venv ]]; then
    # shellcheck disable=SC1091
    source venv/bin/activate
  fi
}

check_supabase_env() {
  local missing=0
  local var
  for var in SUPABASE_URL SUPABASE_SERVICE_ROLE_KEY; do
    if [[ -z "${!var:-}" ]]; then
      echo "[local-dev] WARNING: ${var} is not set — Supabase calls will fail"
      missing=1
    fi
  done
  if [[ "${missing}" -eq 1 ]]; then
    echo "[local-dev] Tip: drop Supabase creds into .env.local and re-run."
  fi
  return "${missing}"
}

require_supabase_env_for_mode() {
  if ! check_supabase_env; then
    echo "[local-dev] ERROR: ${MODE:-all} mode requires Supabase credentials." >&2
    exit 64
  fi
}

spawn_grouped() {
  if command -v setsid >/dev/null 2>&1; then
    setsid "$@" &
    SPAWNED_GROUPED=1
  else
    "$@" &
    SPAWNED_GROUPED=0
  fi
  SPAWNED_PID=$!
}

spawn_sidecar() {
  echo "[local-dev] Starting web.sidecar_app sidecar on :${SW_PORT} (MORPHEUSWIRE_SERVICE_ROLE=web)"
  spawn_grouped env MORPHEUSWIRE_SERVICE_ROLE=web SCREENWIRE_SERVICE_ROLE=web "${PY}" -m web.sidecar_app
  SIDECAR_PID="${SPAWNED_PID}"
  SIDECAR_GROUPED="${SPAWNED_GROUPED}"
}

spawn_worker() {
  echo "[local-dev] Starting supabase_pipeline_worker.py (MORPHEUSWIRE_SERVICE_ROLE=worker)"
  # The worker also runs the sidecar under Railway; mirror that here only if
  # the sidecar has already been started by this script. When running
  # `bin/local-dev.sh worker` standalone we assume the dev is pointing
  # SW_SERVER_URL at another running sidecar.
  spawn_grouped env MORPHEUSWIRE_SERVICE_ROLE=worker SCREENWIRE_SERVICE_ROLE=worker "${PY}" workers/supabase_pipeline_worker.py
  WORKER_PID="${SPAWNED_PID}"
  WORKER_GROUPED="${SPAWNED_GROUPED}"
}

spawn_gateway() {
  echo "[local-dev] Starting web.gateway on :${WEB_PORT}"
  spawn_grouped env PORT="${WEB_PORT}" "${PY}" -m web.gateway
  GATEWAY_PID="${SPAWNED_PID}"
  GATEWAY_GROUPED="${SPAWNED_GROUPED}"
}

spawn_studio() {
  local studio_dir="apps/morpheus-studio"
  if [[ ! -d "${studio_dir}" ]]; then
    echo "[local-dev] WARNING: ${studio_dir} not found — skipping studio Vite dev server"
    return 0
  fi
  if ! command -v npm >/dev/null 2>&1; then
    echo "[local-dev] WARNING: npm not on PATH — skipping studio Vite dev server"
    return 0
  fi
  if [[ ! -d "${studio_dir}/node_modules" ]]; then
    echo "[local-dev] WARNING: ${studio_dir}/node_modules missing — run 'npm install' there first; skipping studio"
    return 0
  fi
  echo "[local-dev] Starting studio Vite dev server on :${STUDIO_PORT} (HMR, VITE_API_URL=${VITE_API_URL})"
  if command -v setsid >/dev/null 2>&1; then
    ( cd "${studio_dir}" && exec setsid npm run dev:web ) &
    STUDIO_GROUPED=1
  else
    ( cd "${studio_dir}" && exec npm run dev:web ) &
    STUDIO_GROUPED=0
  fi
  STUDIO_PID=$!
}

stop_child_tree() {
  local pid="${1:-}"
  local grouped="${2:-0}"
  [[ -z "${pid}" ]] && return 0
  if [[ "${grouped}" == "1" ]]; then
    kill -TERM -- "-${pid}" 2>/dev/null || true
  else
    signal_child_tree "${pid}" TERM
  fi
}

signal_child_tree() {
  local pid="${1:-}"
  local signal_name="${2:-TERM}"
  local child
  [[ -z "${pid}" ]] && return 0
  if command -v pgrep >/dev/null 2>&1; then
    while IFS= read -r child; do
      [[ -n "${child}" ]] && signal_child_tree "${child}" "${signal_name}"
    done < <(pgrep -P "${pid}" 2>/dev/null || true)
  fi
  kill "-${signal_name}" "${pid}" 2>/dev/null || true
}

reap_child_tree() {
  local pid="${1:-}"
  local grouped="${2:-0}"
  [[ -z "${pid}" ]] && return 0
  local attempt
  for attempt in 1 2 3 4 5; do
    kill -0 "${pid}" 2>/dev/null || break
    sleep 1
  done
  if kill -0 "${pid}" 2>/dev/null; then
    if [[ "${grouped}" == "1" ]]; then
      kill -KILL -- "-${pid}" 2>/dev/null || true
    else
      signal_child_tree "${pid}" KILL
    fi
  fi
  wait "${pid}" 2>/dev/null || true
}

CLEANUP_STARTED=0
cleanup() {
  if [[ "${CLEANUP_STARTED}" == "1" ]]; then
    return
  fi
  CLEANUP_STARTED=1
  if [[ -z "${GATEWAY_PID:-}" && -z "${WORKER_PID:-}" && -z "${SIDECAR_PID:-}" && -z "${STUDIO_PID:-}" ]]; then
    return
  fi
  echo "[local-dev] Shutting down child processes"
  stop_child_tree "${STUDIO_PID:-}" "${STUDIO_GROUPED:-0}"
  stop_child_tree "${GATEWAY_PID:-}" "${GATEWAY_GROUPED:-0}"
  stop_child_tree "${WORKER_PID:-}" "${WORKER_GROUPED:-0}"
  stop_child_tree "${SIDECAR_PID:-}" "${SIDECAR_GROUPED:-0}"
  reap_child_tree "${STUDIO_PID:-}" "${STUDIO_GROUPED:-0}"
  reap_child_tree "${GATEWAY_PID:-}" "${GATEWAY_GROUPED:-0}"
  reap_child_tree "${WORKER_PID:-}" "${WORKER_GROUPED:-0}"
  reap_child_tree "${SIDECAR_PID:-}" "${SIDECAR_GROUPED:-0}"
}

trap cleanup EXIT INT TERM

ensure_data_dir
activate_venv
# `studio` mode runs only the Vite dev server, which talks to a gateway
# the dev points at via VITE_API_URL (defaulted above). It does not call
# Supabase directly, so skip the require_supabase_env_for_mode gate that
# the Python roles need.
if [[ "${MODE}" != "studio" ]]; then
  require_supabase_env_for_mode
fi
# The Python services normally load .env.local with override=True. local-dev
# has already sourced it and may have replaced unsafe production paths
# (/data/...) with writable local paths, so prevent child imports from
# re-clobbering those launcher-level overrides.
export MORPHEUSWIRE_DOTENV_LOADED=1

case "${MODE}" in
  web|sidecar)
    spawn_sidecar
    wait "${SIDECAR_PID}"
    ;;
  worker)
    spawn_worker
    wait "${WORKER_PID}"
    ;;
  gateway)
    spawn_gateway
    wait "${GATEWAY_PID}"
    ;;
  studio)
    spawn_studio
    if [[ -n "${STUDIO_PID:-}" ]]; then
      wait "${STUDIO_PID}"
    else
      echo "[local-dev] ERROR: studio mode requested but Vite dev server could not start." >&2
      exit 64
    fi
    ;;
  all|"")
    spawn_sidecar
    # Give the sidecar a beat to bind :${SW_PORT} before the worker tries
    # to hit /internal/generate-image during its first claim.
    sleep 1
    spawn_worker
    spawn_gateway
    if [[ "${MORPHEUSWIRE_LOCAL_SKIP_STUDIO:-${SCREENWIRE_LOCAL_SKIP_STUDIO:-0}}" != "1" ]]; then
      # Give the gateway a beat so the studio's first /auth/config fetch
      # lands on a fully-warm gateway rather than mid-startup.
      sleep 1
      spawn_studio
    fi
    if [[ -n "${STUDIO_PID:-}" ]]; then
      echo "[local-dev] Stack up: sidecar=:${SW_PORT}  worker=(worker)  gateway=:${WEB_PORT}  studio=:${STUDIO_PORT}"
      echo "[local-dev] Open http://127.0.0.1:${STUDIO_PORT} for the HMR dev frontend (Supabase auth via /auth/config proxied to :${WEB_PORT})"
    else
      echo "[local-dev] Stack up: sidecar=:${SW_PORT}  worker=(worker)  gateway=:${WEB_PORT}  studio=skipped"
      echo "[local-dev] Open http://127.0.0.1:${WEB_PORT} for the gateway-served prebuilt frontend"
    fi
    echo "[local-dev] Worker identity: ${MORPHEUSWIRE_WORKER_NAME} (${MORPHEUSWIRE_WORKER_ORIGIN}); queue_claims=${MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS}"
    wait
    ;;
  *)
    echo "Usage: $0 [all|web|worker|gateway|studio]" >&2
    exit 64
    ;;
esac
