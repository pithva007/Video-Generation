import logging
from typing import Any, Dict
from backend.app.workers.celery_app import celery_app
from backend.app.core.database import SessionLocal
from backend.app.services.job_state_machine import JobStateMachine, JobStatus

logger = logging.getLogger(__name__)

# Retry configurations loaded from settings
MAX_RETRIES = 3
RETRY_DELAY = 60

@celery_app.task(bind=True, max_retries=MAX_RETRIES, default_retry_delay=RETRY_DELAY)
def research_script_task(self, job_id: str, project_id: str) -> Dict[str, Any]:
    """Celery task executing background subject research.

    Queue:
        research (CPU-bound)
    """
    db = SessionLocal()
    state_machine = JobStateMachine(db)
    
    try:
        # Transition job status to researching
        state_machine.transition_to(
            job_id=job_id,
            to_status=JobStatus.RESEARCHING,
            worker_name=self.request.hostname
        )
        
        # Stub raising NotImplementedError for Phase 4
        raise NotImplementedError("Research agent scraping is implemented in Phase 4.")

    except NotImplementedError as e:
        # Non-retryable design constraint error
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
        # Retry logic for network timeouts
        db.close()
        try:
            self.retry(exc=exc)
        except Exception as retry_exc:
            # Transition to failed if max retries exceeded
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
