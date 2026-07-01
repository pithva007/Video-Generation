import logging
import asyncio
from typing import Any, Dict
from backend.app.workers.celery_app import celery_app
from backend.app.core.database import SessionLocal
from backend.app.models.job import JobStatus

logger = logging.getLogger(__name__)

# Retry configurations loaded from settings
MAX_RETRIES = 3
RETRY_DELAY = 60

@celery_app.task(bind=True, max_retries=MAX_RETRIES, default_retry_delay=RETRY_DELAY)
def research_script_task(self, job_id: str, project_id: str) -> Dict[str, Any]:
    """Celery task executing background subject research and licensed stock asset discovery.

    Queue:
        research (CPU-bound)
    """
    db = SessionLocal()
    
    # Resolve imports dynamically to avoid circular import issues
    from backend.app.services.job_state_machine import JobStateMachine
    from backend.app.providers.anthropic_llm import AnthropicLLMProvider
    from backend.app.providers.tavily_research import TavilyResearchProvider
    from backend.app.providers.asset_source import PexelsAssetSourceProvider
    from backend.app.services.research_orchestrator import ResearchOrchestrator
    
    state_machine = JobStateMachine(db)
    
    try:
        # Resolve providers
        llm = AnthropicLLMProvider()
        research = TavilyResearchProvider()
        asset_source = PexelsAssetSourceProvider()
        
        # Instantiate Orchestrator
        orchestrator = ResearchOrchestrator(db, llm, research, asset_source)
        
        # Bridge the async orchestrator execution synchronously
        from backend.app.workers.celery_app import run_async_in_thread
        run_async_in_thread(orchestrator.run_research(job_id))
        
        db.close()
        return {"status": "success", "job_id": job_id}

    except Exception as exc:
        logger.error(f"Error executing research task for job {job_id}: {exc}")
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
                reason=f"Max retries exhausted in Celery: {str(exc)}",
                worker_name=self.request.hostname
            )
            db_fail.close()
            raise retry_exc
