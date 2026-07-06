import logging
import asyncio
from typing import Any, Dict
from backend.app.workers.celery_app import celery_app
from backend.app.core.database import SessionLocal
from backend.app.core.config import settings
from backend.app.models.job import JobStatus
from backend.app.services.job_state_machine import timed_stage

logger = logging.getLogger(__name__)

# Retry configurations loaded from settings
MAX_RETRIES = 3
RETRY_DELAY = 60

@celery_app.task(bind=True, max_retries=MAX_RETRIES, default_retry_delay=RETRY_DELAY)
@timed_stage("research")
def research_script_task(self, job_id: str, project_id: str) -> Dict[str, Any]:
    """Celery task executing background subject research and licensed stock asset discovery.

    Queue:
        research (CPU-bound)
    """
    db = SessionLocal()
    
    # Resolve imports dynamically to avoid circular import issues
    from backend.app.services.job_state_machine import JobStateMachine
    from backend.app.api.dependencies import get_llm_provider
    from backend.app.providers.tavily_research import TavilyResearchProvider
    from backend.app.providers.asset_source import PexelsAssetSourceProvider
    from backend.app.services.research_orchestrator import ResearchOrchestrator

    state_machine = JobStateMachine(db)

    try:
        # Ordered LLM fallback chain (LLM_PROVIDER_ORDER) so research fails
        # over to Gemini when Groq 429s rather than dropping to stub facts.
        llm = get_llm_provider()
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


import httpx
from io import BytesIO
from backend.app.providers.local_storage import LocalStorageProvider
from backend.app.providers.s3_storage import S3StorageProvider

def get_storage_provider():
    if settings.STORAGE_PROVIDER == "s3":
        return S3StorageProvider(
            endpoint_url=settings.STORAGE_ENDPOINT,
            access_key=settings.STORAGE_ACCESS_KEY,
            secret_key=settings.STORAGE_SECRET_KEY,
            bucket_name=settings.STORAGE_BUCKET_NAME
        )
    return LocalStorageProvider(base_directory="./storage")

async def _prewarm_assets(job_id: str):
    db = SessionLocal()
    storage = get_storage_provider()
    try:
        from backend.app.models.project import ResearchArtifact, ArtifactType
        from uuid import UUID
        
        # Fetch up to 3 image artifacts for the job
        artifacts = db.query(ResearchArtifact).filter(
            ResearchArtifact.job_id == UUID(job_id),
            ResearchArtifact.artifact_type == ArtifactType.IMAGE
        ).limit(3).all()
        
        async with httpx.AsyncClient(timeout=10.0) as client:
            for art in artifacts:
                # Skip if already prewarmed or not a web URL
                if not art.source_url or not art.source_url.startswith("http"):
                    continue
                try:
                    response = await client.get(art.source_url)
                    if response.status_code == 200:
                        # Save to storage
                        storage_path = f"prewarmed/stock_{art.id}.png"
                        await storage.upload(
                            file_path=storage_path,
                            data=BytesIO(response.content),
                            content_type="image/png"
                        )
                        # Generate access URL
                        storage_url = await storage.generate_url(storage_path)
                        # Update artifact source_url to storage URL/path
                        art.source_url = storage_url
                        db.add(art)
                except Exception as dl_err:
                    logger.error(f"Failed to prewarm stock asset {art.id}: {dl_err}")
            db.commit()
    except Exception as e:
        logger.error(f"Error during asset pre-warming: {e}")
    finally:
        db.close()

@celery_app.task(name="backend.app.workers.research_tasks.prewarm_stock_assets_task")
def prewarm_stock_assets_task(job_id: str) -> None:
    """Celery task prewarming stock visual assets into project storage immediately following research completion."""
    from backend.app.workers.celery_app import run_async_in_thread
    run_async_in_thread(_prewarm_assets(job_id))

