#!/bin/bash
# =============================================================================
# Morpheus Scripts - Tunnel Starter for Cloud Development
# =============================================================================
# Creates secure tunnels to expose local servers to the internet
# This is essential for testing in Claude Code cloud environment
# =============================================================================

set -e

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PIDS_DIR="$PROJECT_ROOT/.claude/pids"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m'

log() { echo -e "${BLUE}[TUNNEL]${NC} $1"; }
success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
warn() { echo -e "${YELLOW}[WARNING]${NC} $1"; }
error() { echo -e "${RED}[ERROR]${NC} $1"; exit 1; }
url() { echo -e "${CYAN}$1${NC}"; }

# Load environment
if [ -f "$PROJECT_ROOT/.env" ]; then
    set -a
    source "$PROJECT_ROOT/.env"
    set +a
fi

mkdir -p "$PIDS_DIR"

# -----------------------------------------------------------------------------
# Check for tunnel tools
# -----------------------------------------------------------------------------
check_tunnel_tool() {
    if command -v ngrok &> /dev/null; then
        echo "ngrok"
    elif command -v cloudflared &> /dev/null; then
        echo "cloudflared"
    else
        echo "none"
    fi
}

# -----------------------------------------------------------------------------
# Install ngrok if needed
# -----------------------------------------------------------------------------
install_ngrok() {
    log "Installing ngrok..."

    # Download ngrok
    curl -s https://ngrok-agent.s3.amazonaws.com/ngrok.asc | \
        sudo tee /etc/apt/trusted.gpg.d/ngrok.asc >/dev/null
    echo "deb https://ngrok-agent.s3.amazonaws.com buster main" | \
        sudo tee /etc/apt/sources.list.d/ngrok.list
    sudo apt update && sudo apt install -y ngrok

    # Configure auth token if available
    if [ -n "$NGROK_AUTHTOKEN" ]; then
        ngrok config add-authtoken "$NGROK_AUTHTOKEN"
        success "ngrok configured with auth token"
    else
        warn "No NGROK_AUTHTOKEN set. Get one free at https://ngrok.com"
    fi
}

# -----------------------------------------------------------------------------
# Start ngrok tunnel
# -----------------------------------------------------------------------------
start_ngrok() {
    local port=${1:-8000}
    local name=${2:-api}

    log "Starting ngrok tunnel for port $port..."

    # Start ngrok in background
    nohup ngrok http $port \
        --log=stdout \
        > "$PROJECT_ROOT/.claude/tunnel-$name.log" 2>&1 &

    echo $! > "$PIDS_DIR/tunnel-$name.pid"

    # Wait for tunnel to establish
    sleep 3

    # Get the public URL
    local tunnel_url=$(curl -s http://localhost:4040/api/tunnels 2>/dev/null | \
        grep -o '"public_url":"https://[^"]*' | \
        head -1 | \
        sed 's/"public_url":"//')

    if [ -n "$tunnel_url" ]; then
        success "Tunnel established!"
        echo ""
        url "  Public URL: $tunnel_url"
        echo ""

        # Save URL to file for reference
        echo "$tunnel_url" > "$PROJECT_ROOT/.claude/tunnel-$name.url"
    else
        warn "Tunnel started but couldn't get URL. Check .claude/tunnel-$name.log"
    fi
}

# -----------------------------------------------------------------------------
# Start cloudflared tunnel (alternative)
# -----------------------------------------------------------------------------
start_cloudflared() {
    local port=${1:-8000}
    local name=${2:-api}

    log "Starting cloudflared tunnel for port $port..."

    nohup cloudflared tunnel --url http://localhost:$port \
        > "$PROJECT_ROOT/.claude/tunnel-$name.log" 2>&1 &

    echo $! > "$PIDS_DIR/tunnel-$name.pid"

    sleep 3

    # Extract URL from log
    local tunnel_url=$(grep -o 'https://[^[:space:]]*\.trycloudflare\.com' \
        "$PROJECT_ROOT/.claude/tunnel-$name.log" | head -1)

    if [ -n "$tunnel_url" ]; then
        success "Tunnel established!"
        url "  Public URL: $tunnel_url"
        echo "$tunnel_url" > "$PROJECT_ROOT/.claude/tunnel-$name.url"
    fi
}

# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
main() {
    log "=========================================="
    log "Starting Tunnel for Cloud Development"
    log "=========================================="

    local tool=$(check_tunnel_tool)

    case $tool in
        ngrok)
            log "Using ngrok for tunneling"
            start_ngrok 8000 "backend"
            start_ngrok 3000 "frontend"
            ;;
        cloudflared)
            log "Using cloudflared for tunneling"
            start_cloudflared 8000 "backend"
            start_cloudflared 3000 "frontend"
            ;;
        none)
            warn "No tunnel tool found!"
            echo ""
            log "Install one of the following:"
            log "  1. ngrok (recommended): https://ngrok.com/download"
            log "  2. cloudflared: https://developers.cloudflare.com/cloudflare-one/connections/connect-apps/install-and-setup/installation/"
            echo ""
            log "Quick install for ngrok:"
            log "  curl -s https://ngrok-agent.s3.amazonaws.com/ngrok.asc | sudo tee /etc/apt/trusted.gpg.d/ngrok.asc >/dev/null"
            log "  echo 'deb https://ngrok-agent.s3.amazonaws.com buster main' | sudo tee /etc/apt/sources.list.d/ngrok.list"
            log "  sudo apt update && sudo apt install ngrok"
            echo ""
            read -p "Would you like me to install ngrok now? [y/N] " -n 1 -r
            echo
            if [[ $REPLY =~ ^[Yy]$ ]]; then
                install_ngrok
                start_ngrok 8000 "backend"
                start_ngrok 3000 "frontend"
            fi
            ;;
    esac

    log ""
    log "=========================================="
    log "Tunnel URLs saved to:"
    log "  Backend:  .claude/tunnel-backend.url"
    log "  Frontend: .claude/tunnel-frontend.url"
    log ""
    log "To stop tunnels: ./scripts/dev-stop.sh"
    log "=========================================="
}

main "$@"
