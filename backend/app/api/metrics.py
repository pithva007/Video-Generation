import json
import logging
from typing import Dict, Any
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from backend.app.core.database import get_db
from backend.app.api.dependencies import require_workspace_owner
from backend.app.models.job import JobStatusHistory
from backend.app.models.project import CostLedger, CostStage
from backend.app.services.circuit_breaker import redis_client
from backend.app.core.config import settings

router = APIRouter(prefix="/metrics", tags=["metrics"])
logger = logging.getLogger(__name__)

@router.get("/pipeline", dependencies=[Depends(require_workspace_owner)])
def get_pipeline_metrics(
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Retrieves analytics regarding pipeline stage latencies, caching performance, circuit breaker status, and queue depth."""
    
    # 1. Calculate Average Stage Durations (last 100 jobs with timed metadata)
    stage_durations = {}
    stage_counts = {}
    
    histories = db.query(JobStatusHistory).filter(
        JobStatusHistory.stage_metadata.isnot(None)
    ).order_by(JobStatusHistory.timestamp.desc()).limit(1000).all()
    
    for hist in histories:
        meta = hist.stage_metadata or {}
        stage_name = meta.get("stage_name")
        elapsed_ms = meta.get("elapsed_ms")
        
        if stage_name and isinstance(elapsed_ms, (int, float)):
            stage_durations[stage_name] = stage_durations.get(stage_name, 0.0) + elapsed_ms
            stage_counts[stage_name] = stage_counts.get(stage_name, 0) + 1
            
    averages = {}
    for stage, total in stage_durations.items():
        count = stage_counts[stage]
        averages[stage] = round(total / count, 2) if count > 0 else 0.0

    # 2. Compute Cache Hit Rates
    total_research = db.query(CostLedger).filter(CostLedger.stage == CostStage.RESEARCH).count()
    direct_hits = db.query(CostLedger).filter(
        CostLedger.stage == CostStage.RESEARCH, 
        CostLedger.cache_type == "direct_hit"
    ).count()
    fuzzy_hits = db.query(CostLedger).filter(
        CostLedger.stage == CostStage.RESEARCH, 
        CostLedger.cache_type == "fuzzy_hit"
    ).count()
    
    total_planning = db.query(CostLedger).filter(CostLedger.stage == CostStage.PLANNING).count()
    plan_hits = db.query(CostLedger).filter(
        CostLedger.stage == CostStage.PLANNING, 
        CostLedger.cache_type == "plan_hit"
    ).count()
    
    research_hit_rate = 0.0
    if total_research > 0:
        research_hit_rate = round((direct_hits + fuzzy_hits) / total_research, 4)
        
    planning_hit_rate = 0.0
    if total_planning > 0:
        planning_hit_rate = round(plan_hits / total_planning, 4)

    # 3. Read Circuit Breaker States
    providers = ["tavily", "pexels", "anthropic"]
    circuit_states = {}
    
    if redis_client:
        for p in providers:
            state = redis_client.get(f"circuit:{p}:state") or "closed"
            failures = redis_client.get(f"circuit:{p}:failure_count") or "0"
            circuit_states[p] = {
                "state": state,
                "failure_count": int(failures)
            }
    else:
        for p in providers:
            circuit_states[p] = {"state": "closed", "failure_count": 0}

    # 4. Fetch Queue Depths
    queues = [
        "queue.research",
        "queue.planning",
        "queue.image_gen",
        "queue.video_gen",
        "queue.voice_gen",
        "queue.music_gen",
        "queue.render"
    ]
    queue_depths = {}
    
    if redis_client:
        for q in queues:
            try:
                #llen gets length of list in Redis
                depth = redis_client.llen(q)
                queue_depths[q] = depth
            except Exception:
                queue_depths[q] = 0
    else:
        for q in queues:
            queue_depths[q] = 0

    return {
        "average_stage_durations_ms": averages,
        "cache_performance": {
            "research": {
                "total_requests": total_research,
                "direct_hits": direct_hits,
                "fuzzy_hits": fuzzy_hits,
                "hit_rate": research_hit_rate
            },
            "planning": {
                "total_requests": total_planning,
                "plan_hits": plan_hits,
                "hit_rate": planning_hit_rate
            }
        },
        "circuit_breakers": circuit_states,
        "queue_depths": queue_depths
    }


@router.get("/throughput", dependencies=[Depends(require_workspace_owner)])
def get_throughput_ceiling(
    duration_seconds: float = 30.0,
    target_videos_per_minute: float = 50.0,
) -> Dict[str, Any]:
    """Reports how many videos/minute this configuration can actually sustain, and why.

    Worth checking before planning a large batch. The ceiling is set almost entirely by
    the image stage: on the keyless Pollinations tier every generation serialises behind
    one fleet-wide Redis lock, so throughput is capped by the rate limit and adding
    workers only lengthens the queue.
    """
    from backend.app.services.throughput import estimate_ceiling, explain_target

    ceiling = estimate_ceiling(duration_seconds)
    return {
        "image_provider": settings.IMAGE_PROVIDER,
        "scenes_per_video": ceiling.scenes_per_video,
        "images_per_minute": round(ceiling.images_per_minute, 2),
        "videos_per_minute": round(ceiling.videos_per_minute, 2),
        "videos_per_hour": round(ceiling.videos_per_hour, 1),
        "bottleneck": ceiling.bottleneck,
        "detail": ceiling.detail,
        "verdict": explain_target(target_videos_per_minute, duration_seconds),
    }
