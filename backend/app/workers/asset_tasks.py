import logging
import asyncio
from typing import Any, Dict
from uuid import UUID
from celery import group, chain
from backend.app.workers.celery_app import celery_app
from backend.app.core.database import SessionLocal
from backend.app.models.job import JobStatus
from backend.app.models.project import Scene
from backend.app.services.job_state_machine import timed_stage

logger = logging.getLogger(__name__)

# Retry configurations
MAX_RETRIES = 2
RETRY_DELAY = 30

@celery_app.task(bind=True, max_retries=MAX_RETRIES, default_retry_delay=RETRY_DELAY)
@timed_stage("generating_assets")
def generate_assets_task(self, job_id: str, scene_id: str) -> Dict[str, Any]:
    """Celery task coordinator for parallel scene asset and voice generations.

    Queue:
        video (GPU-bound)
    """
    db = SessionLocal()
    from backend.app.services.job_state_machine import JobStateMachine
    state_machine = JobStateMachine(db)
    
    try:
        clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id
        
        # Transition job status to generating_assets
        state_machine.transition_to(
            job_id=clean_job_id,
            to_status=JobStatus.GENERATING_ASSETS,
            reason="Asset generation pipeline started."
        )

        # Retrieve all scenes for the current job
        scenes = db.query(Scene).filter_by(job_id=clean_job_id).order_by(Scene.scene_index).all()
        if not scenes:
            db.close()
            return {"status": "success", "message": "No scenes found to generate assets."}

        # 1. Build Visual Tasks Group
        visual_task_signatures = [
            generate_scene_visual_task.si(str(clean_job_id), str(s.id))
            for s in scenes
        ]
        visual_group = group(visual_task_signatures)

        # 2. Build Voice Tasks Group
        voice_task_signatures = [
            generate_scene_voice_task.si(str(clean_job_id), str(s.id))
            for s in scenes
        ]
        voice_group = group(voice_task_signatures)

        # 3. Chain Visual Group -> Voice Group -> Music Task -> Finalizer Task
        workflow = chain(
            visual_group,
            voice_group,
            generate_job_music_task.si(str(clean_job_id)),
            finalize_assets_task.si(str(clean_job_id))
        )

        # Execute the workflow and wait for it
        logger.info(f"Dispatching dynamic asset generation sub-workflow for job {clean_job_id}...")
        result = workflow.apply_async()
        
        # Wait for the workflow chain to complete if not running in eager mode
        if not celery_app.conf.task_always_eager:
            result.get(timeout=1200.0, disable_sync_subtasks=False)  # visual+voice groups now run serialized (worker concurrency=2) against a rate-limited free HF Space; 300s was sized for parallel execution

        db.close()
        return {"status": "success", "job_id": str(clean_job_id)}

    except Exception as exc:
        logger.error(f"Asset generation pipeline orchestration failed: {exc}")
        db.close()
        try:
            self.retry(exc=exc)
        except Exception as retry_exc:
            clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id
            db_fail = SessionLocal()
            state_machine_fail = JobStateMachine(db_fail)
            state_machine_fail.transition_to(
                job_id=clean_job_id,
                to_status=JobStatus.FAILED,
                reason=f"Max retries exhausted in asset generation: {str(exc)}",
                worker_name=self.request.hostname
            )
            db_fail.close()
            raise retry_exc


@celery_app.task(bind=True, max_retries=MAX_RETRIES, default_retry_delay=RETRY_DELAY)
def generate_scene_visual_task(self, job_id: str, scene_id: str) -> None:
    """Generates visual elements (image + video fallback chain) for a specific scene."""
    db = SessionLocal()
    from backend.app.services.asset_generation_orchestrator import AssetGenerationOrchestrator
    orchestrator = AssetGenerationOrchestrator(db)
    
    clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id
    clean_scene_id = UUID(str(scene_id)) if not isinstance(scene_id, UUID) else scene_id
    
    try:
        from backend.app.workers.celery_app import run_async_in_thread
        run_async_in_thread(orchestrator.generate_scene_visual(clean_job_id, clean_scene_id))
    except Exception as exc:
        logger.error(f"Failed generate_scene_visual_task for scene {scene_id}: {exc}")
        
        from backend.app.services.job_state_machine import JobStateMachine
        from backend.app.repositories.job import job_repository
        state_machine = JobStateMachine(db)
        job = job_repository.get(db, clean_job_id)
        if job and job.status != JobStatus.FAILED:
            state_machine.transition_to(
                job_id=clean_job_id,
                to_status=JobStatus.FAILED,
                reason=f"Visual asset generation failed for scene {scene_id}."
            )
            job.failure_stage = "generating_assets"
            job.failure_reason = f"scene_{scene_id}_visual_failed"
            db.add(job)
            db.commit()
        db.close()
        raise exc
    db.close()


@celery_app.task(bind=True, max_retries=MAX_RETRIES, default_retry_delay=RETRY_DELAY)
def generate_scene_voice_task(self, job_id: str, scene_id: str) -> None:
    """Generates speech elements (TTS XTTS voiceover clip) for a specific scene."""
    db = SessionLocal()
    from backend.app.services.asset_generation_orchestrator import AssetGenerationOrchestrator
    orchestrator = AssetGenerationOrchestrator(db)
    
    clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id
    clean_scene_id = UUID(str(scene_id)) if not isinstance(scene_id, UUID) else scene_id
    
    try:
        from backend.app.workers.celery_app import run_async_in_thread
        run_async_in_thread(orchestrator.generate_scene_voice(clean_job_id, clean_scene_id))
    except Exception as exc:
        logger.error(f"Failed generate_scene_voice_task for scene {scene_id}: {exc}")
        
        from backend.app.services.job_state_machine import JobStateMachine
        from backend.app.repositories.job import job_repository
        state_machine = JobStateMachine(db)
        job = job_repository.get(db, clean_job_id)
        if job and job.status != JobStatus.FAILED:
            state_machine.transition_to(
                job_id=clean_job_id,
                to_status=JobStatus.FAILED,
                reason=f"Voice asset generation failed for scene {scene_id}."
            )
            job.failure_stage = "generating_assets"
            job.failure_reason = f"scene_{scene_id}_voice_failed"
            db.add(job)
            db.commit()
        db.close()
        raise exc
    db.close()


@celery_app.task(bind=True, max_retries=MAX_RETRIES, default_retry_delay=RETRY_DELAY)
def generate_job_music_task(self, job_id: str) -> None:
    """Generates audio background music track for the job."""
    db = SessionLocal()
    from backend.app.services.asset_generation_orchestrator import AssetGenerationOrchestrator
    orchestrator = AssetGenerationOrchestrator(db)
    
    clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id
    
    try:
        from backend.app.workers.celery_app import run_async_in_thread
        run_async_in_thread(orchestrator.generate_job_music(clean_job_id))
    except Exception as exc:
        logger.error(f"Failed generate_job_music_task for job {job_id}: {exc}")
        
        from backend.app.services.job_state_machine import JobStateMachine
        from backend.app.repositories.job import job_repository
        state_machine = JobStateMachine(db)
        job = job_repository.get(db, clean_job_id)
        if job and job.status != JobStatus.FAILED:
            state_machine.transition_to(
                job_id=clean_job_id,
                to_status=JobStatus.FAILED,
                reason="Background music generation failed."
            )
            job.failure_stage = "generating_assets"
            job.failure_reason = f"job_music_failed"
            db.add(job)
            db.commit()
        db.close()
        raise exc
    db.close()


@celery_app.task(bind=True)
def finalize_assets_task(self, job_id: str) -> None:
    """Invokes orchestrator finalizer to transition job status to assets_complete."""
    db = SessionLocal()
    from backend.app.services.asset_generation_orchestrator import AssetGenerationOrchestrator
    orchestrator = AssetGenerationOrchestrator(db)
    clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id
    try:
        orchestrator.finalize_generation(clean_job_id)
    finally:
        db.close()
