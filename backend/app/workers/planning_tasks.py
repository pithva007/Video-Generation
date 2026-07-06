import logging
import asyncio
from typing import Any, Dict
from backend.app.workers.celery_app import celery_app
from backend.app.core.database import SessionLocal
from backend.app.models.job import JobStatus
from backend.app.services.job_state_machine import timed_stage

logger = logging.getLogger(__name__)

# Retry configurations loaded from settings
MAX_RETRIES = 2
RETRY_DELAY = 30

@celery_app.task(bind=True, max_retries=MAX_RETRIES, default_retry_delay=RETRY_DELAY)
@timed_stage("planning")
def generate_timeline_plan_task(self, job_id: str, project_id: str) -> Dict[str, Any]:
    """Celery task division of script into scenes using LLM planning.

    Queue:
        planning (LLM-bound)
    """
    db = SessionLocal()
    
    # Resolve imports dynamically to avoid circular import issues
    from backend.app.services.job_state_machine import JobStateMachine
    from backend.app.api.dependencies import get_llm_provider
    from backend.app.services.planner import PlannerService

    state_machine = JobStateMachine(db)

    try:
        # Use the ordered LLM fallback chain (LLM_PROVIDER_ORDER) so planning
        # fails over to Gemini when Groq's free tier 429s, instead of hard-
        # failing the whole job at the planning stage.
        llm = get_llm_provider()
        planner_service = PlannerService(db, llm)
        
        # Execute the async planning pipeline synchronously
        from backend.app.workers.celery_app import run_async_in_thread
        run_async_in_thread(planner_service.plan_and_persist_scenes(job_id))
        
        db.close()
        return {"status": "success", "job_id": job_id}

    except Exception as exc:
        logger.error(f"Error executing planning task for job {job_id}: {exc}")
        db.close()
        try:
            self.retry(exc=exc)
        except Exception as retry_exc:
            db_fail = SessionLocal()
            state_machine_fail = JobStateMachine(db_fail)
            state_machine_fail.transition_to(
                job_id=job_id,
                to_status=JobStatus.FAILED,
                reason=f"Max retries exhausted in Celery: {str(exc)}",
                worker_name=self.request.hostname
            )
            db_fail.close()
            raise retry_exc
