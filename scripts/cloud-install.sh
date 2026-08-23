#!/usr/bin/env bash
# Idempotent install script for Cursor Cloud Agent Builds.
# Prepares Python + Node dependencies, writable data dirs, and required vendors.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${REPO_ROOT}"

DATA_ROOT="${MORPHEUSWIRE_LOCAL_DATA_DIR:-${HOME}/.morpheuswire-local-data}"
export MORPHEUSWIRE_LOG_DIR="${MORPHEUSWIRE_LOG_DIR:-${DATA_ROOT}/logs}"
export MORPHEUSWIRE_PROJECTS_ROOT="${MORPHEUSWIRE_PROJECTS_ROOT:-${DATA_ROOT}/projects}"
export TMPDIR="${TMPDIR:-${DATA_ROOT}/tmp}"
VENV_DIR="${REPO_ROOT}/.venv"
mkdir -p "${MORPHEUSWIRE_LOG_DIR}" "${MORPHEUSWIRE_PROJECTS_ROOT}" "${TMPDIR}"

# Ubuntu 24.04 blocks system-wide pip (PEP 668). Use a persistent venv on the
# build disk so repeated builds only refresh changed packages.
if [[ ! -x "${VENV_DIR}/bin/python" ]]; then
  python3 -m venv "${VENV_DIR}"
fi
# shellcheck disable=SC1091
source "${VENV_DIR}/bin/activate"
export PATH="${VENV_DIR}/bin:${PATH}"

echo "[cloud-install] Python dependencies"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt -r requirements-dev.txt

echo "[cloud-install] Studio frontend dependencies"
(
  cd apps/morpheus-studio
  npm ci
)

echo "[cloud-install] Vendor: story_atom (required for default story engine)"
if [[ ! -f vendors/story_atom/storyatom/__init__.py ]]; then
  git submodule update --init vendors/story_atom
fi

# spatial_lang is optional when MORPHEUSWIRE_PREFERRED_SPATIAL=0 (product default).
if [[ "${MORPHEUSWIRE_PREFERRED_SPATIAL:-0}" == "1" ]]; then
  echo "[cloud-install] Vendor: spatial_lang (spatial opt-in enabled)"
  if [[ ! -d vendors/spatial_lang/.git ]] && [[ ! -f vendors/spatial_lang/README.md ]]; then
    git submodule update --init vendors/spatial_lang || true
  fi
fi

echo "[cloud-install] Verification"
python -m pipeline.testbed --doctor >/tmp/cloud-install-doctor.json
python - <<'PY'
import json, sys
payload = json.load(open("/tmp/cloud-install-doctor.json"))
checks = payload.get("checks") or []
failed = [c for c in checks if c.get("status") == "failed"]
if failed:
    print("doctor failed:", failed, file=sys.stderr)
    sys.exit(1)
print("doctor:", len(checks), "checks, 0 failed")
PY

echo "[cloud-install] done"
