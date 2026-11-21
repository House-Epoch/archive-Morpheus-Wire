# Project Greenlight - Development Tools

.PHONY: help install install-dev lint format test test-cov clean docker-build docker-run

PYTHON := python3
PIP := pip3

help:
	@echo "Available commands:"
	@echo "  install      Install production dependencies"
	@echo "  install-dev  Install development dependencies"
	@echo "  lint         Run all linters (ruff, isort)"
	@echo "  lint-fix     Run linters with auto-fix"
	@echo "  format       Format code with black and isort"
	@echo "  format-check Check code formatting without making changes"
	@echo "  test         Run tests"
	@echo "  test-cov     Run tests with coverage"
	@echo "  typecheck    Run type checker (pyright)"
	@echo "  security     Run security scan (bandit)"
	@echo "  clean        Clean up cache files"
	@echo "  docker-build Build Docker images"
	@echo "  docker-run   Run Docker containers"

install:
	$(PIP) install -r requirements.txt

install-dev: install
	$(PIP) install -e ".[dev]"
	$(PIP) install pytest pytest-asyncio pytest-cov black ruff isort pyright bandit truffleHog

lint:
	ruff check greenlight/ tests/
	isort --check-only greenlight/ tests/

lint-fix:
	ruff check --fix greenlight/ tests/
	isort --atomic greenlight/ tests/

format:
	black greenlight/ tests/
	isort greenlight/ tests/

format-check:
	black --check --diff greenlight/ tests/
	isort --check-only --diff greenlight/ tests/

test:
	pytest tests/ -v -x

test-cov:
	pytest tests/ -v --cov=greenlight --cov-report=term-missing --cov-report=html

typecheck:
	pyright greenlight/ --pythonversion 3.11

security:
	bandit -r greenlight/ -f json -o bandit-report.json || true
	@echo "Bandit report saved to bandit-report.json"
	@echo "Run 'truffleHog filesystem .' manually for secret scanning"

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	find . -type f -name "*.pyo" -delete 2>/dev/null || true
	find . -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .mypy_cache -exec rm -rf {} + 2>/dev/null || true
	rm -f bandit-report.json

docker-build:
	docker build -f Dockerfile.backend -t greenlight-backend:latest .
	docker build -f Dockerfile.frontend -t greenlight-frontend:latest .

docker-run:
	docker-compose up -d

pre-commit: format lint test
	@echo "Pre-commit checks passed!"
