from typing import Any, Dict
from backend.app.workers.celery_app import celery_app

@celery_app.task(bind=True, max_retries=3, default_retry_delay=120)
def generate_image_asset_task(self, scene_id: str, prompt: str, aspect_ratio: str) -> Dict[str, Any]:
    """Celery task managing Image Diffusion synthesis.

    Queue:
        image (GPU-bound or external API)

    Args:
        self: Celery Task reference.
        scene_id: reference ID of target scene.
        prompt: Compiled visual prompt.
        aspect_ratio: Display layout format.

    Returns:
        Dict detailing file key and download URL.
    """
    try:
        return {
            "status": "COMPLETED",
            "scene_id": scene_id,
            "image_url": f"storage/uploads/images/{scene_id}.png"
        }
    except Exception as exc:
        raise self.retry(exc=exc)
