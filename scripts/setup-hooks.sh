#!/bin/bash
# =============================================================================
# Morpheus Scripts - Git Hooks Setup
# =============================================================================
# Installs git hooks for branch protection and other safety measures
# =============================================================================

set -e

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
NC='\033[0m'

log() { echo -e "${BLUE}[HOOKS]${NC} $1"; }
success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }

log "Installing git hooks..."

# Configure git to use our hooks directory
git config core.hooksPath .githooks

# Make hooks executable
chmod +x "$PROJECT_ROOT/.githooks/"*

success "Git hooks installed!"
echo ""
log "Active protections:"
echo "  - Cannot push directly to 'main' branch"
echo "  - Must use pull requests for protected branches"
echo ""
log "To bypass (NOT recommended): git push --no-verify"
