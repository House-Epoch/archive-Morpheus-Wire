#!/bin/bash
# =============================================================================
# Morpheus Scripts - Development Server Starter
# =============================================================================
# Starts both backend and frontend servers for local development
# =============================================================================

set -e

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PIDS_DIR="$PROJECT_ROOT/.claude/pids"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

log() { echo -e "${BLUE}[MORPHEUS]${NC} $1"; }
success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
warn() { echo -e "${YELLOW}[WARNING]${NC} $1"; }
error() { echo -e "${RED}[ERROR]${NC} $1"; }

# Create PID directory
mkdir -p "$PIDS_DIR"

# -----------------------------------------------------------------------------
# Load environment
# -----------------------------------------------------------------------------
if [ -f "$PROJECT_ROOT/.env" ]; then
    set -a
    source "$PROJECT_ROOT/.env"
    set +a
    log "Loaded environment from .env"
else
    warn "No .env file found. Using defaults."
    warn "Copy config/env.development.example to .env and configure it."
fi

# -----------------------------------------------------------------------------
# Check if servers are already running
# -----------------------------------------------------------------------------
check_running() {
    if [ -f "$PIDS_DIR/backend.pid" ]; then
        local pid=$(cat "$PIDS_DIR/backend.pid")
        if kill -0 "$pid" 2>/dev/null; then
            warn "Backend already running (PID: $pid)"
            return 1
        fi
    fi
    return 0
}

# -----------------------------------------------------------------------------
# Start Backend Server
# -----------------------------------------------------------------------------
start_backend() {
    log "Starting FastAPI backend server..."

    cd "$PROJECT_ROOT/backend"

    # Activate virtual environment if it exists
    if [ -d "venv" ]; then
        source venv/bin/activate
    fi

    # Start uvicorn in background
    nohup python -m uvicorn main:app \
        --host "${HOST:-0.0.0.0}" \
        --port "${PORT:-8000}" \
        --reload \
        > "$PROJECT_ROOT/.claude/backend.log" 2>&1 &

    echo $! > "$PIDS_DIR/backend.pid"
    success "Backend started on http://localhost:${PORT:-8000} (PID: $!)"
}

# -----------------------------------------------------------------------------
# Start Frontend Server
# -----------------------------------------------------------------------------
start_frontend() {
    log "Starting Next.js frontend server..."

    cd "$PROJECT_ROOT/frontend"

    # Start Next.js dev server in background
    nohup npm run dev \
        > "$PROJECT_ROOT/.claude/frontend.log" 2>&1 &

    echo $! > "$PIDS_DIR/frontend.pid"
    success "Frontend started on http://localhost:3000 (PID: $!)"
}

# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
main() {
    log "=========================================="
    log "Starting Morpheus Development Servers"
    log "=========================================="

    # Start servers
    start_backend
    sleep 2
    start_frontend

    log ""
    log "=========================================="
    success "All servers started!"
    log "=========================================="
    log ""
    log "Backend API:  http://localhost:${PORT:-8000}"
    log "Frontend App: http://localhost:3000"
    log "API Docs:     http://localhost:${PORT:-8000}/docs"
    log ""
    log "Logs:"
    log "  Backend:  .claude/backend.log"
    log "  Frontend: .claude/frontend.log"
    log ""
    log "To stop servers: ./scripts/dev-stop.sh"
    log "To view logs:    tail -f .claude/backend.log"
    log ""

    # For Claude Code cloud access, remind about tunneling
    if [ -n "$NGROK_AUTHTOKEN" ]; then
        log "To expose to internet: ./scripts/tunnel-start.sh"
    else
        warn "Set NGROK_AUTHTOKEN in .env for external access"
    fi
}

main "$@"
