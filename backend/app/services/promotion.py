import logging
from decimal import Decimal
from typing import Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from backend.app.exceptions.custom_exceptions import NotFoundError, ValidationError
from backend.app.models.campaign import CampaignLane
from backend.app.models.job import Job, JobStatus, JobStatusHistory
from backend.app.models.project import Project
from backend.app.repositories.job import job_repository
from backend.app.services.capacity import CapacityService
from backend.app.services.job_state_machine import JobStateMachine
from backend.app.services.spend_guard import SpendGuard

logger = logging.getLogger(__name__)

# Lanes a video can be promoted TO. Promotion means "spend real money to make this
# specific video look better", so the free lanes are not valid targets.
_PREMIUM_LANES = {CampaignLane.I2V.value}


class PromotionService:
    """Re-renders one proven video on an expensive lane.

    This is the payoff of the two-lane strategy and the reason the free lane is the
    default. Generating 500 variations on Kling costs ~$750 and takes hours, because
    hosted image-to-video runs minutes per clip. Generating them on Ken Burns costs
    $0 and is bounded only by local FFmpeg. So: fan out wide and cheap, find the two
    or three hooks that actually hold attention, and spend the money re-rendering
    ONLY those.

    Promotion reuses the project's existing script, scenes and IdentityKit — the
    creative is already proven, and re-planning it would change the very thing that
    worked. Only the visual assets are regenerated, on the premium lane.
    """

    def __init__(self, db: Session):
        self.db = db

    def promote(self, project_id: str, lane: str = CampaignLane.I2V.value) -> Tuple[Job, Decimal]:
        """Queues a fresh render of an existing project on a premium lane.

        Args:
            project_id: The project to promote. Must already have been rendered.
            lane: The premium lane to re-render on.

        Returns:
            (the new Job, the projected USD cost).

        Raises:
            NotFoundError: If the project does not exist.
            ValidationError: If `lane` is not a premium lane.
            BudgetExceededError: If the promotion would breach the daily spend cap.
        """
        if lane not in _PREMIUM_LANES:
            raise ValidationError(
                f"'{lane}' is not a premium lane. Promotion exists to spend money on a proven "
                f"video; promoting to a free lane would be a no-op. Valid: {sorted(_PREMIUM_LANES)}."
            )

        project = self.db.query(Project).filter_by(id=UUID(str(project_id))).first()
        if not project:
            raise NotFoundError(f"Project {project_id} not found.")

        # Cost the promotion BEFORE queueing it. One video is cheap; fifty promoted
        # one-by-one is a campaign nobody costed, which is exactly what the daily cap
        # is for.
        projected = SpendGuard(self.db).check_single_video(project.duration, lane)

        project.lane_override = lane
        self.db.add(project)
        self.db.commit()

        job = self._dispatch(project)
        logger.info(
            f"promotion: project {project.id} promoted to '{lane}' as job {job.id} "
            f"(projected ${projected:.2f})."
        )
        return job, projected

    def _dispatch(self, project: Project) -> Job:
        """Creates and queues the re-render job, respecting worker capacity."""
        from backend.app.workers.orchestrator import build_pipeline_chain

        job = job_repository.create(self.db, obj_in={
            "project_id": project.id,
            "workspace_id": project.workspace_id,
            "status": JobStatus.CREATED,
        })
        self.db.add(JobStatusHistory(
            job_id=job.id,
            from_status=JobStatus.CREATED,
            to_status=JobStatus.CREATED,
            reason=f"Promotion re-render on '{project.lane_override}' lane.",
        ))
        self.db.commit()

        state_machine = JobStateMachine(self.db)
        capacity = CapacityService(self.db)

        if not capacity.can_accept_job("queue.video_gen"):
            job.queued_reason = "capacity_limited"
            self.db.add(job)
            self.db.commit()
            state_machine.transition_to(
                job_id=str(job.id),
                to_status=JobStatus.QUEUED,
                reason="Capacity limit reached. Promotion queued for later execution.",
            )
            return job

        state_machine.transition_to(
            job_id=str(job.id),
            to_status=JobStatus.QUEUED,
            reason="Promotion: submitting premium re-render to broker.",
        )
        result = build_pipeline_chain(str(job.id), str(project.id)).apply_async()
        job = job_repository.update(self.db, db_obj=job, obj_in={"celery_task_id": result.id})
        capacity.increment_in_flight("queue.video_gen")
        return job
