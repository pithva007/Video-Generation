# ==============================================================================
# DOCKERFILE - PYTHON BACKEND & CELERY WORKERS
# ==============================================================================

FROM python:3.12-slim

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

# Copy project files
COPY backend/ /workspace/backend/
COPY prompts/ /workspace/prompts/
COPY assets/ /workspace/assets/
COPY configs/ /workspace/configs/
COPY scripts/ /workspace/scripts/
COPY pyproject.toml /workspace/pyproject.toml

# Copy entrypoint script and make it executable
COPY docker-entrypoint.sh /workspace/docker-entrypoint.sh
RUN chmod +x /workspace/docker-entrypoint.sh

# Set environment variables
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONPATH=/workspace

# Set entrypoint
ENTRYPOINT ["/workspace/docker-entrypoint.sh"]

# Default command runs the backend
CMD ["backend"]
