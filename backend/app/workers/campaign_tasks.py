import logging

from backend.app.core.database import SessionLocal
from backend.app.workers.celery_app import celery_app, run_async_in_thread

logger = logging.getLogger(__name__)


@celery_app.task(bind=True, max_retries=1, default_retry_delay=60)
def fanout_campaign_task(self, campaign_id: str) -> dict:
    """Expands one campaign into N staggered video-generation pipelines.

    Queue:
        queue.planning (LLM-bound)
    """
    db = SessionLocal()
    try:
        from backend.app.api.dependencies import get_llm_provider
        from backend.app.services.campaign_service import CampaignService

        service = CampaignService(db, get_llm_provider())
        dispatched = run_async_in_thread(service.fanout_campaign(campaign_id))
        return {"status": "success", "campaign_id": campaign_id, "dispatched": dispatched}
    except Exception as exc:
        logger.error(f"Campaign fan-out failed for {campaign_id}: {exc}")
        try:
            self.retry(exc=exc)
        except Exception:
            raise exc
    finally:
        db.close()
