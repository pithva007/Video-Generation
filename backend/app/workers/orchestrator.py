import logging

from celery import chain

logger = logging.getLogger(__name__)


def build_pipeline_chain(job_id: str, project_id: str):
    """Assembles the Celery signature chain mapping the video production sequence.

    Sequence:
        1. research_script_task
        2. generate_timeline_plan_task
        3. generate_assets_task  →  internally chords per-scene (visual → voice)
           groups into music → finalize → render_video_composite_task.

    Rendering is intentionally NOT part of this outer chain anymore: the assets
    coordinator dispatches a non-blocking chord whose callback performs
    music/finalize/render once every scene completes. (The previous design
    blocked a worker with `result.get()` and passed a placeholder
    "scene_dummy_id" — both removed.)

    Note: task imports are deferred inside this function to break the circular
    import chain: research_tasks → services → job.py → orchestrator → research_tasks
    """
    # Deferred imports — only resolved when this function is called,
    # not at module load time, which breaks the circular dependency.
    from backend.app.workers.research_tasks import research_script_task
    from backend.app.workers.planning_tasks import generate_timeline_plan_task
    from backend.app.workers.asset_tasks import generate_assets_task

    logger.info(f"Building Celery pipeline signature for job {job_id}")

    pipeline = chain(
        research_script_task.si(job_id, project_id),
        generate_timeline_plan_task.si(job_id, project_id),
        generate_assets_task.si(job_id),
    )
    return pipeline
