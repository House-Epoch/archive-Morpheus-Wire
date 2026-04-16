#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if command -v python3 >/dev/null 2>&1; then
  exec python3 "$SCRIPT_DIR/launch.py" "$@"
fi

if command -v py >/dev/null 2>&1; then
  exec py -3 "$SCRIPT_DIR/launch.py" "$@"
fi

if command -v python >/dev/null 2>&1; then
  exec python "$SCRIPT_DIR/launch.py" "$@"
fi

echo "Python 3 was not found. Install Python and try again." >&2
exit 1
