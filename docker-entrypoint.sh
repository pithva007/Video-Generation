#!/bin/bash
set -e

# Docker entrypoint script for Render deployment
# Handles backend API and worker processes

case "$1" in
  backend)
    echo "Starting backend API server..."
    echo "Port: ${PORT:-8000}"
    echo "Bind: 0.0.0.0:${PORT:-8000}"
    
    # Run migrations on startup (since pre-deploy not available on free tier)
    echo "Running database migrations..."
    alembic -c configs/alembic.ini upgrade head || echo "Migration failed or already up to date"
    
    echo "Starting gunicorn..."
    exec gunicorn -k uvicorn.workers.UvicornWorker -c backend/app/core/gunicorn_config.py backend.app.main:app
    ;;
  worker)
    echo "Starting Celery worker..."
    exec celery -A backend.app.workers.celery_app worker --loglevel=info --concurrency=1 --pool=solo
    ;;
  *)
    echo "Usage: $0 {backend|worker}"
    exit 1
    ;;
esac
