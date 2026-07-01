import logging
from typing import Any, Dict
from backend.app.workers.celery_app import celery_app
from backend.app.core.database import SessionLocal
from backend.app.models.job import JobStatus

logger = logging.getLogger(__name__)

# Retry configurations loaded from settings
MAX_RETRIES = 3
RETRY_DELAY = 120

@celery_app.task(bind=True, max_retries=MAX_RETRIES, default_retry_delay=RETRY_DELAY)
def generate_assets_task(self, job_id: str, scene_id: str) -> Dict[str, Any]:
    """Celery task generating media assets (images, voice, clips) for a specific scene.

    Queue:
        video (GPU-bound)
    """
    db = SessionLocal()
    
    # Resolve imports dynamically to avoid circular import issues
    from backend.app.services.job_state_machine import JobStateMachine
    
    state_machine = JobStateMachine(db)
    
    try:
        # Transition job status to generating_assets
        state_machine.transition_to(
            job_id=job_id,
            to_status=JobStatus.GENERATING_ASSETS,
            worker_name=self.request.hostname
        )
        
        # Stub raising NotImplementedError
        raise NotImplementedError("Asset generation models are implemented in Phase 5.")

    except NotImplementedError as e:
        logger.error(f"Stub task executed: {e}")
        state_machine.transition_to(
            job_id=job_id,
            to_status=JobStatus.FAILED,
            reason=f"NotImplementedError: {str(e)}",
            worker_name=self.request.hostname
        )
        db.close()
        raise e
        
    except Exception as exc:
        db.close()
        try:
            self.retry(exc=exc)
        except Exception as retry_exc:
            db_fail = SessionLocal()
            state_machine_fail = JobStateMachine(db_fail)
            state_machine_fail.transition_to(
                job_id=job_id,
                to_status=JobStatus.FAILED,
                reason=f"Max retries exhausted: {str(exc)}",
                worker_name=self.request.hostname
            )
            db_fail.close()
            raise retry_exc
