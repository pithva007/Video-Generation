import logging
from typing import Any, Dict
from backend.app.workers.celery_app import celery_app
from backend.app.core.database import SessionLocal
from backend.app.services.job_state_machine import JobStateMachine, JobStatus

logger = logging.getLogger(__name__)

# Retry configurations loaded from settings
MAX_RETRIES = 2
RETRY_DELAY = 30

@celery_app.task(bind=True, max_retries=MAX_RETRIES, default_retry_delay=RETRY_DELAY)
def generate_timeline_plan_task(self, job_id: str, project_id: str) -> Dict[str, Any]:
    """Celery task division of script into scenes using LLM planning.

    Queue:
        planning (LLM-bound)
    """
    db = SessionLocal()
    state_machine = JobStateMachine(db)
    
    try:
        # Transition job status to planning
        state_machine.transition_to(
            job_id=job_id,
            to_status=JobStatus.PLANNING,
            worker_name=self.request.hostname
        )
        
        # Stub raising NotImplementedError
        raise NotImplementedError("Scene Planner LLM logic is implemented in Phase 4.")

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
