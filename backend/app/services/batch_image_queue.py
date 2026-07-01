import json
import logging
import hashlib
import redis
import asyncio
from typing import Optional
from backend.app.core.config import settings
from backend.app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

try:
    redis_client = redis.from_url(settings.REDIS_URL, decode_responses=True)
except Exception as e:
    logger.error(f"Failed to connect to Redis for BatchImageQueue: {e}")
    redis_client = None

class BatchImageQueue:
    """Redis-backed batch queue to accumulate similar image prompts and generate them in batch."""

    def _hash_prompt(self, prompt: str, aspect_ratio: str) -> str:
        combined = f"{prompt.strip()}:{aspect_ratio.strip()}"
        return hashlib.sha256(combined.encode("utf-8")).hexdigest()

    async def add_request(
        self, 
        job_id: str, 
        scene_id: str, 
        prompt: str, 
        aspect_ratio: str, 
        target_image_path: str
    ) -> str:
        """Pushes request details to prompt queue and schedules the BatchImageWorker Celery task if not already scheduled."""
        if not redis_client:
            return ""

        prompt_hash = self._hash_prompt(prompt, aspect_ratio)
        queue_key = f"batch:image:queue:{prompt_hash}"
        trigger_key = f"batch:image:trigger:{prompt_hash}"

        req_payload = {
            "job_id": str(job_id),
            "scene_id": str(scene_id),
            "target_image_path": target_image_path
        }

        # Add request payload to the queue
        raw_queue = redis_client.get(queue_key)
        queue_list = json.loads(raw_queue) if raw_queue else []
        queue_list.append(req_payload)
        redis_client.set(queue_key, json.dumps(queue_list))

        # Check/set trigger lock
        # Set lock with SETNX to ensure atomic trigger check
        is_first = redis_client.set(trigger_key, "1", ex=settings.BATCH_WINDOW_SECONDS + 10, nx=True)

        if is_first:
            logger.info(f"Triggering BatchImageWorker for prompt hash {prompt_hash} in {settings.BATCH_WINDOW_SECONDS}s")
            # Trigger celery task asynchronously
            celery_app.send_task(
                "backend.app.workers.batch_tasks.batch_image_generation_task",
                args=[prompt_hash, prompt, aspect_ratio],
                queue="queue.image_gen",
                countdown=settings.BATCH_WINDOW_SECONDS
            )

        return prompt_hash

    async def wait_for_result(self, prompt_hash: str, timeout: int = 120) -> Optional[str]:
        """Polls Redis result key until value is written or timeout occurs."""
        if not redis_client:
            return None

        result_key = f"batch:image:result:{prompt_hash}"
        start = asyncio.get_event_loop().time()
        
        while (asyncio.get_event_loop().time() - start) < timeout:
            res = redis_client.get(result_key)
            if res:
                return res
            await asyncio.sleep(1.0)
            
        logger.error(f"Timeout waiting for batch image result for hash {prompt_hash}")
        return None
