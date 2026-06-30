import logging
from celery import chain
from backend.app.workers.research_tasks import research_script_task
from backend.app.workers.planning_tasks import generate_timeline_plan_task
from backend.app.workers.asset_tasks import generate_assets_task
from backend.app.workers.rendering_tasks import render_video_composite_task

logger = logging.getLogger(__name__)

def build_pipeline_chain(job_id: str, project_id: str):
    """Assembles the Celery signature chain mapping the video production sequence.

    Sequence:
        1. research_script_task
        2. generate_timeline_plan_task
        3. generate_assets_task (stub scene)
        4. render_video_composite_task
    """
    logger.info(f"Building Celery pipeline signature for job {job_id}")
    
    # We sequence tasks using Celery's .si() (immutable signatures)
    pipeline = chain(
        research_script_task.si(job_id, project_id),
        generate_timeline_plan_task.si(job_id, project_id),
        generate_assets_task.si(job_id, "scene_dummy_id"),
        render_video_composite_task.si(job_id, project_id)
    )
    return pipeline
