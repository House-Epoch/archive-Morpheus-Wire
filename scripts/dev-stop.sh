#!/bin/bash
# =============================================================================
# Morpheus Scripts - Development Server Stopper
# =============================================================================
# Stops all running development servers
# =============================================================================

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PIDS_DIR="$PROJECT_ROOT/.claude/pids"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
BLUE='\033[0;34m'
NC='\033[0m'

log() { echo -e "${BLUE}[MORPHEUS]${NC} $1"; }
success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
error() { echo -e "${RED}[ERROR]${NC} $1"; }

# -----------------------------------------------------------------------------
# Stop a server by PID file
# -----------------------------------------------------------------------------
stop_server() {
    local name=$1
    local pid_file="$PIDS_DIR/${name}.pid"

    if [ -f "$pid_file" ]; then
        local pid=$(cat "$pid_file")
        if kill -0 "$pid" 2>/dev/null; then
            log "Stopping $name (PID: $pid)..."
            kill "$pid" 2>/dev/null || true

            # Wait for process to stop
            for i in {1..10}; do
                if ! kill -0 "$pid" 2>/dev/null; then
                    success "$name stopped"
                    rm -f "$pid_file"
                    return 0
                fi
                sleep 0.5
            done

            # Force kill if still running
            kill -9 "$pid" 2>/dev/null || true
            success "$name force stopped"
        else
            log "$name not running (stale PID file)"
        fi
        rm -f "$pid_file"
    else
        log "$name not running (no PID file)"
    fi
}

# -----------------------------------------------------------------------------
# Kill any remaining processes on ports
# -----------------------------------------------------------------------------
cleanup_ports() {
    log "Cleaning up any remaining processes..."

    # Kill processes on port 8000 (backend)
    local backend_pid=$(lsof -ti:8000 2>/dev/null || true)
    if [ -n "$backend_pid" ]; then
        log "Killing process on port 8000..."
        kill $backend_pid 2>/dev/null || true
    fi

    # Kill processes on port 3000 (frontend)
    local frontend_pid=$(lsof -ti:3000 2>/dev/null || true)
    if [ -n "$frontend_pid" ]; then
        log "Killing process on port 3000..."
        kill $frontend_pid 2>/dev/null || true
    fi
}

# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
main() {
    log "=========================================="
    log "Stopping Morpheus Development Servers"
    log "=========================================="

    stop_server "backend"
    stop_server "frontend"
    stop_server "tunnel"

    cleanup_ports

    log ""
    success "All servers stopped"
    log "=========================================="
}

main "$@"
