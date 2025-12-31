#!/bin/bash
# =============================================================================
# Morpheus Scripts - Environment Setup Script
# =============================================================================
# Interactive script to set up environment configuration
# =============================================================================

set -e

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m'

log() { echo -e "${BLUE}[SETUP]${NC} $1"; }
success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
warn() { echo -e "${YELLOW}[WARNING]${NC} $1"; }
prompt() { echo -e "${CYAN}$1${NC}"; }

# -----------------------------------------------------------------------------
# Select environment
# -----------------------------------------------------------------------------
select_environment() {
    echo ""
    log "=========================================="
    log "Morpheus Scripts - Environment Setup"
    log "=========================================="
    echo ""
    prompt "Select environment to configure:"
    echo "  1) Development (local development)"
    echo "  2) Staging (testing/QA)"
    echo "  3) Production (live deployment)"
    echo ""
    read -p "Enter choice [1-3]: " choice

    case $choice in
        1) ENV_TYPE="development" ;;
        2) ENV_TYPE="staging" ;;
        3) ENV_TYPE="production" ;;
        *) warn "Invalid choice. Defaulting to development."; ENV_TYPE="development" ;;
    esac

    log "Setting up $ENV_TYPE environment..."
}

# -----------------------------------------------------------------------------
# Copy template
# -----------------------------------------------------------------------------
copy_template() {
    local template="$PROJECT_ROOT/config/env.${ENV_TYPE}.example"
    local target="$PROJECT_ROOT/.env"

    if [ -f "$target" ]; then
        warn "Existing .env file found!"
        read -p "Overwrite? [y/N] " -n 1 -r
        echo
        if [[ ! $REPLY =~ ^[Yy]$ ]]; then
            log "Keeping existing .env file"
            return
        fi
        # Backup existing
        cp "$target" "$target.backup.$(date +%Y%m%d_%H%M%S)"
        success "Backed up existing .env"
    fi

    if [ -f "$template" ]; then
        cp "$template" "$target"
        success "Created .env from $ENV_TYPE template"
    else
        warn "Template not found: $template"
        cp "$PROJECT_ROOT/.env.example" "$target"
        success "Created .env from default template"
    fi
}

# -----------------------------------------------------------------------------
# Configure secrets
# -----------------------------------------------------------------------------
configure_secrets() {
    echo ""
    log "Now let's configure your secrets..."
    warn "These values will be stored in .env (gitignored)"
    echo ""

    local env_file="$PROJECT_ROOT/.env"

    # Supabase
    prompt "Enter your Supabase URL (or press Enter to skip):"
    read -r supabase_url
    if [ -n "$supabase_url" ]; then
        sed -i "s|SUPABASE_URL=.*|SUPABASE_URL=$supabase_url|g" "$env_file"
        sed -i "s|NEXT_PUBLIC_SUPABASE_URL=.*|NEXT_PUBLIC_SUPABASE_URL=$supabase_url|g" "$env_file"
    fi

    prompt "Enter your Supabase Anon Key (or press Enter to skip):"
    read -r supabase_anon
    if [ -n "$supabase_anon" ]; then
        sed -i "s|SUPABASE_ANON_KEY=.*|SUPABASE_ANON_KEY=$supabase_anon|g" "$env_file"
        sed -i "s|NEXT_PUBLIC_SUPABASE_ANON_KEY=.*|NEXT_PUBLIC_SUPABASE_ANON_KEY=$supabase_anon|g" "$env_file"
    fi

    prompt "Enter your Supabase Service Key (or press Enter to skip):"
    read -rs supabase_service
    echo
    if [ -n "$supabase_service" ]; then
        sed -i "s|SUPABASE_SERVICE_KEY=.*|SUPABASE_SERVICE_KEY=$supabase_service|g" "$env_file"
    fi

    # LLM Keys
    echo ""
    log "LLM API Keys (at least one required):"

    prompt "Enter your XAI/Grok API Key (or press Enter to skip):"
    read -rs xai_key
    echo
    if [ -n "$xai_key" ]; then
        sed -i "s|XAI_API_KEY=.*|XAI_API_KEY=$xai_key|g" "$env_file"
    fi

    prompt "Enter your Anthropic API Key (or press Enter to skip):"
    read -rs anthropic_key
    echo
    if [ -n "$anthropic_key" ]; then
        sed -i "s|ANTHROPIC_API_KEY=.*|ANTHROPIC_API_KEY=$anthropic_key|g" "$env_file"
    fi

    prompt "Enter your Google API Key (or press Enter to skip):"
    read -rs google_key
    echo
    if [ -n "$google_key" ]; then
        sed -i "s|GOOGLE_API_KEY=.*|GOOGLE_API_KEY=$google_key|g" "$env_file"
    fi

    # Tunnel (for cloud development)
    if [ "$ENV_TYPE" = "development" ]; then
        echo ""
        log "Cloud Development Configuration:"
        prompt "Enter your ngrok authtoken (get free at ngrok.com, or press Enter to skip):"
        read -r ngrok_token
        if [ -n "$ngrok_token" ]; then
            sed -i "s|NGROK_AUTHTOKEN=.*|NGROK_AUTHTOKEN=$ngrok_token|g" "$env_file"
        fi
    fi

    success "Secrets configured!"
}

# -----------------------------------------------------------------------------
# Setup frontend env
# -----------------------------------------------------------------------------
setup_frontend_env() {
    local frontend_env="$PROJECT_ROOT/frontend/.env.local"
    local main_env="$PROJECT_ROOT/.env"

    log "Setting up frontend environment..."

    # Extract frontend-specific vars from main .env
    grep "^NEXT_PUBLIC_" "$main_env" > "$frontend_env" 2>/dev/null || true

    success "Frontend .env.local created"
}

# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
main() {
    select_environment
    copy_template
    configure_secrets
    setup_frontend_env

    echo ""
    log "=========================================="
    success "Environment setup complete!"
    log "=========================================="
    echo ""
    log "Next steps:"
    log "  1. Review and edit .env if needed"
    log "  2. Run: ./scripts/dev-start.sh"
    log "  3. For cloud access: ./scripts/tunnel-start.sh"
    echo ""
}

main "$@"
