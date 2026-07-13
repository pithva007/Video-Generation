import json
import logging
import os
import random
import re
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import ExternalServiceError, NotFoundError, ValidationError
from backend.app.models.campaign import Campaign, CampaignStatus, IdentityKit
from backend.app.models.job import Job, JobStatus, JobStatusHistory
from backend.app.models.project import Project
from backend.app.providers import LLMCompletionRequest, LLMProvider
from backend.app.repositories.job import job_repository
from backend.app.schemas.campaign import CampaignCreate
from backend.app.services.capacity import CapacityService
from backend.app.services.job_state_machine import JobStateMachine

logger = logging.getLogger(__name__)


def _load_prompt(filename: str, section: str) -> Tuple[str, str]:
    """Loads '## SECTION' pairs from prompts/<filename>. No machine-specific fallbacks."""
    path = os.path.abspath(os.path.join(os.path.dirname(__file__), f"../../../prompts/{filename}"))
    if not os.path.exists(path):
        raise ValidationError(f"Prompt file not found: prompts/{filename}")
    with open(path, "r") as f:
        content = f.read()
    sections: Dict[str, str] = {}
    for part in content.split("## "):
        part = part.strip()
        if not part:
            continue
        name, _, body = part.partition("\n")
        sections[name.strip()] = body.strip()
    if section not in sections:
        raise ValidationError(f"Prompt section {section} missing in prompts/{filename}")
    return sections[section], sections.get(section.replace("SYSTEM_PROMPT", "USER_PROMPT"), "")


def _extract_json(raw: str) -> Any:
    """Parses JSON from an LLM reply, tolerating markdown fences and preamble."""
    cleaned = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"(\[.*\]|\{.*\})", cleaned, flags=re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(1))


class CampaignService:
    """Orchestrates: identity kit creation → campaign row → async fan-out of N video jobs."""

    def __init__(self, db: Session, llm: LLMProvider):
        self.db = db
        self.llm = llm

    # ------------------------------------------------------------------ create

    async def create_campaign(self, payload: CampaignCreate, user_id: str, workspace_id: str) -> Campaign:
        if payload.variation_count > settings.CAMPAIGN_MAX_VARIATIONS:
            raise ValidationError(f"variation_count exceeds CAMPAIGN_MAX_VARIATIONS ({settings.CAMPAIGN_MAX_VARIATIONS}).")

        kit: Optional[IdentityKit] = None
        if payload.identity_kit_id:
            kit = self.db.query(IdentityKit).filter_by(id=payload.identity_kit_id).first()
            if not kit or str(kit.workspace_id) != str(workspace_id):
                raise NotFoundError("Identity kit not found in this workspace.")
        elif payload.lane != "t2v":
            kit = await self._build_identity_kit(payload, workspace_id)

        campaign = Campaign(
            workspace_id=UUID(str(workspace_id)),
            user_id=UUID(str(user_id)),
            identity_kit_id=kit.id if kit else None,
            topic=payload.topic,
            variation_count=payload.variation_count,
            duration=payload.duration,
            aspect_ratio=payload.aspect_ratio,
            style=payload.style,
            lane=payload.lane,
            status=CampaignStatus.CREATED.value,
        )
        self.db.add(campaign)
        self.db.commit()
        self.db.refresh(campaign)

        from backend.app.workers.campaign_tasks import fanout_campaign_task
        fanout_campaign_task.delay(str(campaign.id))
        logger.info(f"Campaign {campaign.id} created; fan-out of {campaign.variation_count} videos dispatched.")
        return campaign

    async def _build_identity_kit(self, payload: CampaignCreate, workspace_id: str) -> IdentityKit:
        """LLM writes the canonical character card + style bible once; we pin seed and voice."""
        identity = payload.identity
        hint = (identity.character_description if identity and identity.character_description else "invent a fitting original presenter")
        sys_p, user_p = _load_prompt("identity_prompt.md", "IDENTITY_SYSTEM_PROMPT")
        user_p = user_p.format(topic=payload.topic, style=payload.style, character_hint=hint)

        res = await self.llm.complete(LLMCompletionRequest(
            system_prompt=sys_p, user_prompt=user_p, temperature=0.6, max_tokens=1024, response_format="json"
        ))
        try:
            data = _extract_json(res.content)
        except Exception as exc:
            raise ExternalServiceError(f"Identity kit LLM returned non-parseable JSON: {exc}")

        kit = IdentityKit(
            workspace_id=UUID(str(workspace_id)),
            name=(identity.name if identity else "Default Identity"),
            character_card=str(data.get("character_card", "")).strip() or hint,
            style_bible=str(data.get("style_bible", "")).strip() or f"{payload.style} short-form video look",
            negative_prompt=str(data.get("negative_prompt", "")).strip(),
            reference_image_url=(identity.reference_image_url if identity else None),
            voice_id=(identity.voice_id if identity and identity.voice_id else settings.DEFAULT_VOICE_ID),
            seed=random.randint(1, 2**31 - 1),
        )
        self.db.add(kit)
        self.db.commit()
        self.db.refresh(kit)
        return kit

    # ----------------------------------------------------------------- fan-out

    async def generate_variations(self, campaign: Campaign) -> List[Dict[str, str]]:
        """One topic → N distinct scripts, each led by a different hook archetype."""
        sys_p, user_p = _load_prompt("variation_prompt.md", "VARIATION_SYSTEM_PROMPT")
        user_p = user_p.format(topic=campaign.topic, count=campaign.variation_count, duration=int(campaign.duration))

        last_exc: Optional[Exception] = None
        for attempt in range(2):
            res = await self.llm.complete(LLMCompletionRequest(
                system_prompt=sys_p,
                user_prompt=user_p if attempt == 0 else user_p + "\n\nReturn ONLY the raw JSON array. No prose, no markdown.",
                temperature=0.9,
                max_tokens=8192,
                response_format="json",
            ))
            try:
                data = _extract_json(res.content)
                items = [
                    {
                        "title": str(v.get("title", campaign.topic))[:100],
                        "hook_label": str(v.get("hook_label", "hook"))[:100],
                        "script": str(v.get("script", "")).strip(),
                    }
                    for v in data if isinstance(v, dict) and str(v.get("script", "")).strip()
                ]
                if items:
                    return items[: campaign.variation_count]
            except Exception as exc:
                last_exc = exc
                logger.warning(f"Variation JSON parse failed (attempt {attempt + 1}): {exc}")

        logger.error(f"Variation generation failed after retries: {last_exc}. Falling back to single variation.")
        return [{"title": campaign.topic[:100], "hook_label": "fallback", "script": campaign.topic}]

    async def fanout_campaign(self, campaign_id: str) -> int:
        """Ensures the master reference image, then creates and staggers N project+job pipelines."""
        campaign = self.db.query(Campaign).filter_by(id=UUID(str(campaign_id))).first()
        if not campaign:
            raise NotFoundError(f"Campaign {campaign_id} not found.")

        # Cost the campaign BEFORE anything paid is queued. _ensure_reference_image
        # already spends money on the premium image lanes, so the cap has to clear
        # ahead of it, not merely ahead of the fan-out loop.
        from backend.app.services.spend_guard import SpendGuard
        projected_cost = SpendGuard(self.db).check_campaign(campaign)

        campaign.status = CampaignStatus.FANNING_OUT.value
        self.db.add(campaign)
        self.db.commit()

        try:
            await self._ensure_reference_image(campaign)
            variations = await self.generate_variations(campaign)

            spacing = max(0, int(settings.CAMPAIGN_DISPATCH_SPACING_SECONDS))
            dispatched = 0
            for i, var in enumerate(variations):
                project = Project(
                    user_id=campaign.user_id,
                    workspace_id=campaign.workspace_id,
                    title=var["title"],
                    script=var["script"],
                    duration=campaign.duration,
                    aspect_ratio=campaign.aspect_ratio,
                    style=campaign.style,
                    status="DRAFT",
                    campaign_id=campaign.id,
                    identity_kit_id=campaign.identity_kit_id,
                    hook_label=var["hook_label"],
                )
                self.db.add(project)
                self.db.commit()
                self.db.refresh(project)

                self._create_and_dispatch_job(project, countdown=i * spacing)
                dispatched += 1

            campaign.status = CampaignStatus.DISPATCHED.value
            self.db.add(campaign)
            self.db.commit()
            logger.info(
                f"Campaign {campaign.id}: dispatched {dispatched} video pipelines "
                f"({spacing}s stagger, projected cost ${projected_cost:.2f})."
            )
            return dispatched
        except Exception as exc:
            campaign.status = CampaignStatus.FAILED.value
            campaign.failure_reason = str(exc)[:255]
            self.db.add(campaign)
            self.db.commit()
            raise

    async def _ensure_reference_image(self, campaign: Campaign) -> None:
        """Generates the ONE master character image all scenes will be conditioned on."""
        if campaign.lane == "t2v" or not campaign.identity_kit_id:
            return
        kit = self.db.query(IdentityKit).filter_by(id=campaign.identity_kit_id).first()
        if not kit or kit.reference_image_url:
            return

        from backend.app.api.dependencies import get_storage_provider
        from backend.app.services.consistency import generate_consistent_image

        storage = get_storage_provider()
        ref_path = f"{settings.ENVIRONMENT}/identity/{kit.id}/reference.png"
        prompt = (
            f"Full upper-body portrait of the following character, facing camera, neutral background. "
            f"{kit.character_card}\nStyle: {kit.style_bible}"
        )
        result, provider_name = await generate_consistent_image(storage, prompt, kit.negative_prompt, campaign.aspect_ratio, ref_path, kit=None)
        if result:
            kit.reference_image_url = result
            self.db.add(kit)
            self.db.commit()
            logger.info(f"Identity kit {kit.id}: master reference image stored at {result} (via {provider_name}).")
        else:
            logger.warning(f"Identity kit {kit.id}: no image provider available; consistency will rely on card+seed only.")

    def _create_and_dispatch_job(self, project: Project, countdown: int = 0) -> Job:
        """Mirrors JobService.create_and_start_job but with dispatch stagger for burst safety."""
        from backend.app.workers.orchestrator import build_pipeline_chain

        job = job_repository.create(self.db, obj_in={
            "project_id": project.id,
            "workspace_id": project.workspace_id,
            "status": JobStatus.CREATED,
        })
        self.db.add(JobStatusHistory(job_id=job.id, from_status=JobStatus.CREATED, to_status=JobStatus.CREATED, reason="Campaign variation job created."))
        self.db.commit()

        state_machine = JobStateMachine(self.db)
        capacity = CapacityService(self.db)

        if not capacity.can_accept_job("queue.video_gen"):
            job.queued_reason = "capacity_limited"
            self.db.add(job)
            self.db.commit()
            state_machine.transition_to(job_id=str(job.id), to_status=JobStatus.QUEUED, reason="Capacity limit reached. Queued for later execution.")
            return job

        state_machine.transition_to(job_id=str(job.id), to_status=JobStatus.QUEUED, reason="Campaign fan-out: submitting pipeline to broker.")
        result = build_pipeline_chain(str(job.id), str(project.id)).apply_async(countdown=countdown)
        job = job_repository.update(self.db, db_obj=job, obj_in={"celery_task_id": result.id})
        capacity.increment_in_flight("queue.video_gen")
        return job
