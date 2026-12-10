# ==============================================================================
# GUNICORN PRODUCTION SERVER CONFIGURATION
# ==============================================================================
import os

# Render sets PORT dynamically, default to 8000 for local
port = os.getenv('PORT', '8000')
bind = f"0.0.0.0:{port}"

# Free tier has limited RAM - use minimal workers
workers = int(os.getenv("WEB_CONCURRENCY", "2"))  # Default to 2 workers for free tier
worker_class = "uvicorn.workers.UvicornWorker"
timeout = int(os.getenv("GUNICORN_TIMEOUT", 120))
keepalive = 5

# Logging
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("LOG_LEVEL", "info").lower()
