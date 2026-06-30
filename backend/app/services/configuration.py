from typing import Dict, Any
from backend.app.core.config import settings

class ConfigurationService:
    """Service governing validation of current system settings and API configurations."""

    def get_public_configuration(self) -> Dict[str, Any]:
        """Exposes public client configurations, excluding private keys."""
        return {
            "environment": settings.ENVIRONMENT,
            "project_name": settings.PROJECT_NAME,
            "storage_provider": settings.STORAGE_PROVIDER,
            "max_video_duration_seconds": 180.0,
            "allowed_aspect_ratios": ["9:16", "16:9", "1:1"]
        }

    def check_secrets_loaded(self) -> Dict[str, bool]:
        """Verifies if external provider integration tokens have been loaded."""
        return {
            "openai": bool(settings.OPENAI_API_KEY),
            "qwen": bool(settings.QWEN_API_KEY),
            "tavily": bool(settings.TAVILY_API_KEY),
            "replicate": bool(settings.REPLICATE_API_TOKEN),
            "elevenlabs": bool(settings.ELEVENLABS_API_KEY)
        }
