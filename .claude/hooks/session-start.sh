#!/bin/bash
# =============================================================================
# Morpheus Scripts - Claude Code Session Start Hook
# =============================================================================
# This script runs automatically when a Claude Code session starts.
# It sets up the development environment for cloud-based development.
# =============================================================================

set -e

PROJECT_ROOT="/home/user/morpheus-scripts"
LOG_FILE="$PROJECT_ROOT/.claude/session.log"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG_FILE"
}

log "=========================================="
log "Starting Morpheus Scripts Environment Setup"
log "=========================================="

# -----------------------------------------------------------------------------
# 1. Check for required environment variables
# -----------------------------------------------------------------------------
check_env() {
    log "Checking environment configuration..."

    if [ ! -f "$PROJECT_ROOT/.env" ]; then
        log "WARNING: No .env file found at project root"
        log "Copy .env.example to .env and configure your API keys"
        return 1
    fi

    # Source the .env file
    set -a
    source "$PROJECT_ROOT/.env"
    set +a

    # Check critical variables
    local missing=()

    [ -z "$SUPABASE_URL" ] && missing+=("SUPABASE_URL")
    [ -z "$SUPABASE_ANON_KEY" ] && missing+=("SUPABASE_ANON_KEY")
    [ -z "$XAI_API_KEY" ] && [ -z "$ANTHROPIC_API_KEY" ] && missing+=("XAI_API_KEY or ANTHROPIC_API_KEY")

    if [ ${#missing[@]} -gt 0 ]; then
        log "WARNING: Missing required environment variables: ${missing[*]}"
        return 1
    fi

    log "Environment configuration OK"
    return 0
}

# -----------------------------------------------------------------------------
# 2. Setup Python virtual environment
# -----------------------------------------------------------------------------
setup_python() {
    log "Setting up Python environment..."

    cd "$PROJECT_ROOT/backend"

    if [ ! -d "venv" ]; then
        log "Creating Python virtual environment..."
        python3 -m venv venv
    fi

    source venv/bin/activate

    log "Installing Python dependencies..."
    pip install -q -r requirements.txt

    log "Python environment ready"
}

# -----------------------------------------------------------------------------
# 3. Setup Node.js dependencies
# -----------------------------------------------------------------------------
setup_node() {
    log "Setting up Node.js environment..."

    cd "$PROJECT_ROOT/frontend"

    if [ ! -d "node_modules" ]; then
        log "Installing Node.js dependencies..."
        npm install
    else
        log "Node modules already installed"
    fi

    log "Node.js environment ready"
}

# -----------------------------------------------------------------------------
# 4. Display status
# -----------------------------------------------------------------------------
show_status() {
    log "=========================================="
    log "Environment Setup Complete!"
    log "=========================================="
    log ""
    log "To start development servers, run:"
    log "  ./scripts/dev-start.sh"
    log ""
    log "Available scripts:"
    log "  ./scripts/dev-start.sh    - Start development servers"
    log "  ./scripts/dev-stop.sh     - Stop all servers"
    log "  ./scripts/tunnel-start.sh - Start ngrok tunnel for external access"
    log ""
    log "Environment: ${MORPHEUS_ENV:-development}"
    log "=========================================="
}

# -----------------------------------------------------------------------------
# Main execution
# -----------------------------------------------------------------------------
main() {
    cd "$PROJECT_ROOT"

    # Create log directory
    mkdir -p "$(dirname "$LOG_FILE")"

    # Run setup steps
    check_env || log "Continuing with partial configuration..."
    setup_python
    setup_node
    show_status
}

main "$@"
