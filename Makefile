# ==============================================================================
# DEVELOPER WORKFLOW MAKEFILE
# ==============================================================================

.PHONY: help setup run-backend run-worker run-frontend docker-up docker-down docker-build test lint format clean

# Help command showing list of targets
help:
	@echo "Available commands:"
	@echo "  setup         - Copy environment template and install backend/frontend dependencies"
	@echo "  run-backend   - Start FastAPI local gateway"
	@echo "  run-worker    - Start local Celery worker process"
	@echo "  run-frontend  - Start Next.js development client"
	@echo "  docker-up     - Start all Docker services in development mode"
	@echo "  docker-down   - Stop and tear down all Docker container services"
	@echo "  docker-build  - Build or rebuild all Docker container services"
	@echo "  test          - Execute backend and worker unit/integration test suites"
	@echo "  lint          - Run static type checks and code style compliance reports"
	@echo "  format        - Automatically correct lint warnings and run Black styling"
	@echo "  clean         - Clean all temporary files, logs, and python run caches"

setup:
	@echo "Copying environment template..."
	cp -n .env.example .env || true
	@echo "Installing python packages..."
	pip install -r requirements.txt
	@echo "Installing frontend package packages..."
	cd frontend && npm install

run-backend:
	uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --reload

run-worker:
	celery -A backend.app.workers.celery_app worker --loglevel=debug -Q planning,research,video,audio,rendering,cleanup

run-frontend:
	cd frontend && npm run dev

docker-up:
	docker-compose up -d

docker-down:
	docker-compose down

docker-build:
	docker-compose build

test:
	pytest

lint:
	ruff check backend/
	mypy backend/

format:
	black backend/
	ruff check backend/ --fix

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type f -name "*.py[co]" -delete
	find . -type d -name ".pytest_cache" -exec rm -rf {} +
	find . -type d -name ".mypy_cache" -exec rm -rf {} +
	rm -rf temp/*
	rm -rf logs/*
	@echo "Local temp files and build caches cleaned."
