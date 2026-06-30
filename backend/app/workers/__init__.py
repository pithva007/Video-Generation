from backend.app.workers.celery_app import celery_app
from backend.app.workers.research_tasks import research_script_task
from backend.app.workers.planning_tasks import generate_timeline_plan_task
from backend.app.workers.image_tasks import generate_image_asset_task
from backend.app.workers.video_tasks import generate_video_asset_task
from backend.app.workers.speech_tasks import generate_speech_voiceover_task
from backend.app.workers.subtitle_tasks import compile_subtitles_task
from backend.app.workers.rendering_tasks import render_video_composite_task
from backend.app.workers.cleanup_tasks import cleanup_temp_assets_task
from backend.app.workers.notification_tasks import dispatch_status_notification_task

__all__ = [
    "celery_app",
    "research_script_task",
    "generate_timeline_plan_task",
    "generate_image_asset_task",
    "generate_video_asset_task",
    "generate_speech_voiceover_task",
    "compile_subtitles_task",
    "render_video_composite_task",
    "cleanup_temp_assets_task",
    "dispatch_status_notification_task",
]
