# Morpheus Script v2 - Development Makefile
# ==========================================

.PHONY: help install install-backend install-frontend dev dev-backend dev-frontend \
        test test-backend test-frontend test-coverage lint lint-backend lint-frontend \
        format build clean docker-up docker-down docker-build logs

# Default target
help:
	@echo "Morpheus Script v2 - Development Commands"
	@echo "=========================================="
	@echo ""
	@echo "Setup:"
	@echo "  make install          - Install all dependencies"
	@echo "  make install-backend  - Install backend dependencies"
	@echo "  make install-frontend - Install frontend dependencies"
	@echo ""
	@echo "Development:"
	@echo "  make dev              - Start both backend and frontend"
	@echo "  make dev-backend      - Start backend only"
	@echo "  make dev-frontend     - Start frontend only"
	@echo ""
	@echo "Testing:"
	@echo "  make test             - Run all tests"
	@echo "  make test-backend     - Run backend tests"
	@echo "  make test-frontend    - Run frontend tests"
	@echo "  make test-coverage    - Run tests with coverage"
	@echo ""
	@echo "Quality:"
	@echo "  make lint             - Lint all code"
	@echo "  make lint-backend     - Lint backend code"
	@echo "  make lint-frontend    - Lint frontend code"
	@echo "  make format           - Format all code"
	@echo "  make type-check       - Run type checking"
	@echo ""
	@echo "Build:"
	@echo "  make build            - Build for production"
	@echo "  make clean            - Clean build artifacts"
	@echo ""
	@echo "Docker:"
	@echo "  make docker-up        - Start Docker containers"
	@echo "  make docker-down      - Stop Docker containers"
	@echo "  make docker-build     - Build Docker images"
	@echo "  make logs             - View Docker logs"

# ===================
# Installation
# ===================

install: install-backend install-frontend
	@echo "✅ All dependencies installed"

install-backend:
	@echo "📦 Installing backend dependencies..."
	cd backend && python -m pip install -e ".[dev]"

install-frontend:
	@echo "📦 Installing frontend dependencies..."
	cd frontend && npm install

# ===================
# Development
# ===================

dev:
	@echo "🚀 Starting full stack development servers..."
	@make -j2 dev-backend dev-frontend

dev-backend:
	@echo "🐍 Starting backend server..."
	cd backend && MORPHEUS_DEBUG=1 uvicorn main:app --reload --host 0.0.0.0 --port 8000

dev-frontend:
	@echo "⚛️  Starting frontend server..."
	cd frontend && npm run dev

# ===================
# Testing
# ===================

test: test-backend test-frontend
	@echo "✅ All tests completed"

test-backend:
	@echo "🧪 Running backend tests..."
	cd backend && MORPHEUS_DEBUG=1 pytest -v --tb=short

test-frontend:
	@echo "🧪 Running frontend tests..."
	cd frontend && npm run test

test-coverage:
	@echo "📊 Running tests with coverage..."
	cd backend && pytest --cov=core --cov=api --cov-report=html --cov-report=term
	cd frontend && npm run test:coverage
	@echo "📈 Coverage reports generated"

test-e2e:
	@echo "🔄 Running E2E tests..."
	cd backend && python test_api_e2e.py

test-pipeline:
	@echo "🔄 Running pipeline tests..."
	cd backend && MORPHEUS_DEBUG=1 python test_pipeline.py

# ===================
# Quality
# ===================

lint: lint-backend lint-frontend
	@echo "✅ Linting completed"

lint-backend:
	@echo "🔍 Linting backend..."
	cd backend && ruff check . && mypy core api

lint-frontend:
	@echo "🔍 Linting frontend..."
	cd frontend && npm run lint

format:
	@echo "✨ Formatting code..."
	cd backend && black . && ruff check --fix .
	cd frontend && npm run format

type-check:
	@echo "🔎 Running type checks..."
	cd backend && mypy core api --ignore-missing-imports
	cd frontend && npm run type-check

# ===================
# Build
# ===================

build: build-frontend
	@echo "✅ Build completed"

build-frontend:
	@echo "🏗️  Building frontend..."
	cd frontend && npm run build

clean:
	@echo "🧹 Cleaning build artifacts..."
	rm -rf frontend/.next frontend/out frontend/node_modules/.cache
	rm -rf backend/__pycache__ backend/**/__pycache__
	rm -rf backend/.pytest_cache backend/htmlcov backend/.coverage
	rm -rf backend/logs/*.log
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	@echo "✅ Clean completed"

# ===================
# Docker
# ===================

docker-up:
	@echo "🐳 Starting Docker containers..."
	docker compose up -d

docker-down:
	@echo "🐳 Stopping Docker containers..."
	docker compose down

docker-build:
	@echo "🐳 Building Docker images..."
	docker compose build

docker-rebuild:
	@echo "🐳 Rebuilding Docker images..."
	docker compose build --no-cache

logs:
	@echo "📜 Viewing Docker logs..."
	docker compose logs -f

logs-backend:
	docker compose logs -f backend

logs-frontend:
	docker compose logs -f frontend

# ===================
# Database
# ===================

db-migrate:
	@echo "🗄️  Running database migrations..."
	@echo "Note: Supabase migrations should be managed via Supabase CLI"

db-reset:
	@echo "⚠️  This will reset the database. Use Supabase dashboard or CLI."

# ===================
# Utilities
# ===================

check-env:
	@echo "🔍 Checking environment..."
	@test -f .env || (echo "❌ .env file not found. Copy from .env.example" && exit 1)
	@echo "✅ Environment file exists"

setup: check-env install
	@echo "✅ Setup complete! Run 'make dev' to start development servers."
