# ==============================================================================
# DEVELOPER WORKFLOW MAKEFILE - PHASE 2
# ==============================================================================

.PHONY: help setup dev test lint format audit migrate worker clean docker seed

# Help command showing list of targets
help:
	@echo "Available commands:"
	@echo "  setup         - Install python and frontend node packages"
	@echo "  dev           - Start local FastAPI gateway in hot-reload mode"
	@echo "  test          - Execute backend and worker unit/integration test suites"
	@echo "  lint          - Run static type checks and code style compliance reports"
	@echo "  format        - Automatically correct lint warnings and run Black styling"
	@echo "  audit         - Run pip-audit (Python CVEs) and npm audit (frontend)"
	@echo "  migrate       - Apply pending Alembic database schema migrations"
	@echo "  worker        - Start local Celery worker process"
	@echo "  clean         - Clean all temporary files, logs, and python run caches"
	@echo "  docker        - Build and start all Docker services"
	@echo "  seed          - Seed the database with default admin credentials"

setup:
	@echo "Copying environment template..."
	cp -n .env.example .env || true
	@echo "Installing python packages..."
	pip install -r requirements.txt
	@echo "Installing frontend node packages..."
	cd frontend && npm install

dev:
	uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --reload

test:
	PYTHONPATH=. pytest

lint:
	ruff check backend/
	mypy backend/

audit:
	@echo "Running Python dependency security audit..."
	pip-audit --requirement requirements.txt
	@echo "Running frontend npm audit..."
	cd frontend && npm audit --audit-level=high

format:
	black backend/
	ruff check backend/ --fix

migrate:
	alembic -c configs/alembic.ini upgrade head

worker:
	celery -A backend.app.workers.celery_app worker --loglevel=info -Q planning,research,video,audio,rendering,cleanup

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type f -name "*.py[co]" -delete
	find . -type d -name ".pytest_cache" -exec rm -rf {} +
	find . -type d -name ".mypy_cache" -exec rm -rf {} +
	rm -rf temp/*
	rm -rf logs/*
	@echo "Local temp files and build caches cleaned."

docker:
	docker-compose up --build -d

seed:
	PYTHONPATH=. python scripts/seed.py
