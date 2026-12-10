# ==============================================================================
# MULTI-STAGE DOCKERFILE - PYTHON BACKEND & CELERY WORKERS
# ==============================================================================

# Base image with system dependencies
FROM python:3.12-slim AS base

# Install system dependencies, including FFmpeg and graphics libraries
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    ffmpeg \
    libsm6 \
    libxext6 \
    libgl1 \
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /workspace

# Install python requirements
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# --- Development Target ---
FROM base AS development
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

# --- Production Target ---
FROM base AS production
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Copy project files
COPY backend/ /workspace/backend/
COPY prompts/ /workspace/prompts/
COPY assets/ /workspace/assets/
COPY configs/ /workspace/configs/
COPY scripts/ /workspace/scripts/
COPY pyproject.toml /workspace/pyproject.toml

# Copy entrypoint script
COPY docker-entrypoint.sh /workspace/docker-entrypoint.sh
RUN chmod +x /workspace/docker-entrypoint.sh

# Set python path
ENV PYTHONPATH=/workspace

# Set entrypoint
ENTRYPOINT ["/workspace/docker-entrypoint.sh"]

# Default command runs the production FastAPI application
CMD ["backend"]
