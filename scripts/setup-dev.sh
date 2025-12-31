#!/bin/bash
# Morpheus Script v2 - Development Environment Setup
# ===================================================

set -e

echo "🚀 Morpheus Script v2 - Development Setup"
echo "=========================================="
echo ""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Check for required tools
check_command() {
    if ! command -v $1 &> /dev/null; then
        echo -e "${RED}❌ $1 is not installed${NC}"
        return 1
    else
        echo -e "${GREEN}✓ $1 found${NC}"
        return 0
    fi
}

echo "📋 Checking prerequisites..."
echo ""

MISSING=0
check_command python3 || MISSING=1
check_command pip || MISSING=1
check_command node || MISSING=1
check_command npm || MISSING=1

if [ $MISSING -eq 1 ]; then
    echo ""
    echo -e "${RED}Please install missing dependencies and try again.${NC}"
    exit 1
fi

echo ""
echo "📦 Python version: $(python3 --version)"
echo "📦 Node version: $(node --version)"
echo "📦 npm version: $(npm --version)"
echo ""

# Check for .env file
if [ ! -f ".env" ]; then
    echo -e "${YELLOW}⚠️  No .env file found. Creating from .env.example...${NC}"
    if [ -f ".env.example" ]; then
        cp .env.example .env
        echo -e "${GREEN}✓ Created .env file. Please update with your credentials.${NC}"
    else
        echo -e "${RED}❌ No .env.example found. Please create .env manually.${NC}"
        exit 1
    fi
else
    echo -e "${GREEN}✓ .env file exists${NC}"
fi

echo ""

# Create Python virtual environment
echo -e "${BLUE}🐍 Setting up Python virtual environment...${NC}"
if [ ! -d ".venv" ]; then
    python3 -m venv .venv
    echo -e "${GREEN}✓ Created virtual environment${NC}"
else
    echo -e "${GREEN}✓ Virtual environment already exists${NC}"
fi

# Activate virtual environment
source .venv/bin/activate

# Install backend dependencies
echo ""
echo -e "${BLUE}📦 Installing backend dependencies...${NC}"
cd backend
pip install --upgrade pip
pip install -e ".[dev]" 2>/dev/null || pip install -r requirements.txt
pip install pytest pytest-asyncio pytest-cov httpx black ruff mypy
cd ..
echo -e "${GREEN}✓ Backend dependencies installed${NC}"

# Install frontend dependencies
echo ""
echo -e "${BLUE}📦 Installing frontend dependencies...${NC}"
cd frontend
npm install
cd ..
echo -e "${GREEN}✓ Frontend dependencies installed${NC}"

# Install root dependencies
echo ""
echo -e "${BLUE}📦 Installing root dependencies...${NC}"
npm install
echo -e "${GREEN}✓ Root dependencies installed${NC}"

# Create necessary directories
echo ""
echo -e "${BLUE}📁 Creating necessary directories...${NC}"
mkdir -p backend/logs
mkdir -p backend/tests/unit
mkdir -p backend/tests/integration
echo -e "${GREEN}✓ Directories created${NC}"

# Summary
echo ""
echo "=========================================="
echo -e "${GREEN}✅ Development environment setup complete!${NC}"
echo "=========================================="
echo ""
echo "Quick start commands:"
echo ""
echo -e "  ${BLUE}source .venv/bin/activate${NC}  - Activate Python environment"
echo -e "  ${BLUE}make dev${NC}                   - Start both servers"
echo -e "  ${BLUE}make dev-backend${NC}           - Start backend only"
echo -e "  ${BLUE}make dev-frontend${NC}          - Start frontend only"
echo -e "  ${BLUE}make test${NC}                  - Run all tests"
echo -e "  ${BLUE}make help${NC}                  - See all available commands"
echo ""
echo -e "${YELLOW}⚠️  Don't forget to update your .env file with API keys!${NC}"
echo ""
