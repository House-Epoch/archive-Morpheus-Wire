#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# bin/local-dev.sh — local-dev parity script (Phase-3 loop fix E, 2026-04-24)
# ---------------------------------------------------------------------------
# Mirrors the Railway 2-role split exactly so the queue/worker code paths
# get real coverage when you test locally. Without this, developers who
# launched `python3 server.py` alone ran with worker_role=web and never
# exercised the worker container's claim RPC / reclaim policy / dead-letter
# path — the exact code surface the Phase-3 loop lived in.
#
# Processes started (one role per terminal pane):
#   1. server.py sidecar  (port 8000)
#   2. supabase_pipeline_worker.py
#   3. web_gateway.py     (port ${WEB_PORT:-3000})
#
# All three inherit the same /data scaffolding (/data/projects, /data/logs,
# /data/tmp) that start-service.sh sets up on Railway. Override with
# SCREENWIRE_LOCAL_DATA_DIR if you want to keep state outside /data (useful
# on systems where /data is root-owned).
#
# Usage:
#   bin/local-dev.sh            # starts all three, blocks until Ctrl-C
#   bin/local-dev.sh web        # server.py sidecar only
#   bin/local-dev.sh worker     # worker only (requires sidecar running)
#   bin/local-dev.sh gateway    # web_gateway.py only
#
# Environment (loaded from .env.local if present, then the shell env):
#   SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY / ...
#   SCREENWIRE_LOCAL_DATA_DIR (default: /data)
#   SW_PORT    (default: 8000 — server.py sidecar)
#   WEB_PORT   (default: 3000 — web_gateway.py)
#   SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS (default: 0) lets the local worker
#     claim jobs from the configured Supabase queue for live deploy parity.
#     Set to 1 only when intentionally testing live deploy-parity claims.
# ---------------------------------------------------------------------------
set -euo pipefail

MODE="${1:-all}"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${REPO_ROOT}"

# Load .env.local if present so developers can stash Supabase creds out-of-git.
if [[ -f .env.local ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env.local
  set +a
fi

# Pick a Python interpreter at runtime. On Windows the App-Store stub at
# `python3` returns "Python was not found; run without arguments to install
# from the Microsoft Store" without ever launching the interpreter, so this
# script's `python3 server.py &` would silently fail and only `[local-dev]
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
# converts `/c/Users/<u>/.morpheuse-local-data` -> `C:\Users\<u>\.morpheuse-local-data`
# so Python's `Path(...).resolve()` on the worker subprocess doesn't
# concatenate `/data/...` (the Railway prod path baked into `.env`) onto
# the wrong drive. If `cygpath` isn't on PATH (rare outside Git Bash) fall
# back to a sed translation; if neither path applies (Linux / macOS dev),
# keep the existing `/data` default for parity with Railway.
if [[ -z "${SCREENWIRE_LOCAL_DATA_DIR:-}" ]]; then
  case "$(uname -s 2>/dev/null)" in
    MINGW*|MSYS*|CYGWIN*)
      _local_data_posix="${HOME}/.morpheuse-local-data"
      mkdir -p "${_local_data_posix}/projects" "${_local_data_posix}/logs" "${_local_data_posix}/tmp"
      if command -v cygpath >/dev/null 2>&1; then
        SCREENWIRE_LOCAL_DATA_DIR="$(cygpath -w "${_local_data_posix}")"
      else
        SCREENWIRE_LOCAL_DATA_DIR="$(echo "${_local_data_posix}" | sed 's|^/c/|C:/|; s|^/d/|D:/|; s|^/e/|E:/|')"
      fi
      ;;
    *)
      SCREENWIRE_LOCAL_DATA_DIR="/data"
      ;;
  esac
fi

DATA_DIR="${SCREENWIRE_LOCAL_DATA_DIR}"

export PYTHONUNBUFFERED=1
export PYTHONDONTWRITEBYTECODE=1
export SCREENWIRE_PROJECTS_ROOT="${SCREENWIRE_PROJECTS_ROOT:-${DATA_DIR}/projects}"
export SCREENWIRE_LOG_DIR="${SCREENWIRE_LOG_DIR:-${DATA_DIR}/logs}"
export TMPDIR="${TMPDIR:-${DATA_DIR}/tmp}"
export TMP="${TMP:-${DATA_DIR}/tmp}"
export TEMP="${TEMP:-${DATA_DIR}/tmp}"
export SW_PORT="${SW_PORT:-8000}"
export WEB_PORT="${WEB_PORT:-3000}"
export SW_SERVER_URL="${SW_SERVER_URL:-http://127.0.0.1:${SW_PORT}}"
export SCREENWIRE_EXECUTION_MODE="${SCREENWIRE_EXECUTION_MODE:-queue}"
export SCREENWIRE_LOCAL_DEV=1
# Default OFF so a developer's laptop does not race the production worker
# pool for live customer jobs. Earlier sessions saw a local worker pull a
# prod project's `frame_generation` job and then 502/exit-1 it 9× in a row
# — the production worker was idle the whole time because the local one
# had won the claim. Opt in explicitly when you actually want queue parity:
#   SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=1 bin/local-dev.sh
export SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS="${SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS:-0}"
export SCREENWIRE_WORKER_ORIGIN="${SCREENWIRE_WORKER_ORIGIN:-local-dev}"
export SCREENWIRE_WORKER_NAME="${SCREENWIRE_WORKER_NAME:-local-${USER:-user}-${HOSTNAME:-host}-$$}"
export SCREENWIRE_WORKER_HEALTH_PORT="${SCREENWIRE_WORKER_HEALTH_PORT:-8001}"

ensure_data_dir() {
  # Create the scaffold if we can; fall back to a writable alternative if /data
  # is root-owned on this machine. Matches Railway's mkdir -p call in
  # start-service.sh so local tests hit the same filesystem layout.
  local subdir
  for subdir in projects logs tmp; do
    if ! mkdir -p "${DATA_DIR}/${subdir}" 2>/dev/null; then
      echo "[local-dev] Cannot mkdir ${DATA_DIR}/${subdir} — falling back to ${HOME}/.morpheuse-local-data"
      DATA_DIR="${HOME}/.morpheuse-local-data"
      export SCREENWIRE_LOCAL_DATA_DIR="${DATA_DIR}"
      export SCREENWIRE_PROJECTS_ROOT="${DATA_DIR}/projects"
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
  case "${MODE}" in
    all|worker|gateway|"")
      if ! check_supabase_env; then
        echo "[local-dev] ERROR: ${MODE:-all} mode mirrors Railway queue execution and requires Supabase credentials." >&2
        echo "[local-dev] Use 'bin/local-dev.sh web' for sidecar-only debugging without Supabase." >&2
        exit 64
      fi
      ;;
    web|sidecar)
      check_supabase_env || true
      ;;
  esac
}

spawn_sidecar() {
  echo "[local-dev] Starting server.py sidecar on :${SW_PORT} (SCREENWIRE_SERVICE_ROLE=web)"
  SCREENWIRE_SERVICE_ROLE=web "${PY}" server.py &
  SIDECAR_PID=$!
}

spawn_worker() {
  echo "[local-dev] Starting supabase_pipeline_worker.py (SCREENWIRE_SERVICE_ROLE=worker)"
  # The worker also runs server.py under Railway; mirror that here only if
  # the sidecar has already been started by this script. When running
  # `bin/local-dev.sh worker` standalone we assume the dev is pointing
  # SW_SERVER_URL at another running sidecar.
  SCREENWIRE_SERVICE_ROLE=worker "${PY}" workers/supabase_pipeline_worker.py &
  WORKER_PID=$!
}

spawn_gateway() {
  echo "[local-dev] Starting web_gateway.py on :${WEB_PORT}"
  PORT="${WEB_PORT}" "${PY}" web_gateway.py &
  GATEWAY_PID=$!
}

cleanup() {
  if [[ -z "${GATEWAY_PID:-}" && -z "${WORKER_PID:-}" && -z "${SIDECAR_PID:-}" ]]; then
    return
  fi
  echo "[local-dev] Shutting down child processes"
  [[ -n "${GATEWAY_PID:-}" ]] && kill "${GATEWAY_PID}" 2>/dev/null || true
  [[ -n "${WORKER_PID:-}" ]]  && kill "${WORKER_PID}"  2>/dev/null || true
  [[ -n "${SIDECAR_PID:-}" ]] && kill "${SIDECAR_PID}" 2>/dev/null || true
}

trap cleanup EXIT INT TERM

ensure_data_dir
activate_venv
require_supabase_env_for_mode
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
  all|"")
    spawn_sidecar
    # Give the sidecar a beat to bind :${SW_PORT} before the worker tries
    # to hit /internal/generate-image during its first claim.
    sleep 1
    spawn_worker
    spawn_gateway
    echo "[local-dev] All three roles up: sidecar=${SW_PORT} worker=(worker) gateway=${WEB_PORT}"
    echo "[local-dev] Worker identity: ${SCREENWIRE_WORKER_NAME} (${SCREENWIRE_WORKER_ORIGIN}); queue_claims=${SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS}"
    echo "[local-dev] Tail Supabase pipeline_events for queue activity, or open http://127.0.0.1:${WEB_PORT}"
    wait
    ;;
  *)
    echo "Usage: $0 [all|web|worker|gateway]" >&2
    exit 64
    ;;
esac
