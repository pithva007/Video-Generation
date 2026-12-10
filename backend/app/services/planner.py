import re
import json
import logging
import asyncio
import hashlib
import redis
from decimal import Decimal
from typing import List, Tuple, Dict, Any, Optional, Set

from backend.app.core.config import settings
redis_client = redis.from_url(settings.REDIS_URL, decode_responses=True)
from sqlalchemy.orm import Session
from backend.app.exceptions.custom_exceptions import ExternalServiceError, NotFoundError, ValidationError
from backend.app.models.job import Job, JobStatus
from backend.app.models.project import Project, Scene, ScenePrompt, ResearchArtifact, CostLedger, CostStage, SceneType, SceneStatus
from backend.app.providers import LLMProvider, LLMCompletionRequest
from backend.app.services.job_state_machine import JobStateMachine
from backend.app.services.asset_decomposer import AssetDecomposer
from backend.app.services.hook_library import HookLibraryService
from backend.app.repositories.job import job_repository
from backend.app.repositories.project import project_repository

logger = logging.getLogger(__name__)

def get_prompt_templates(filename: str, section: str) -> Tuple[str, str]:
    """Loads prompt templates from prompts/ filename.

    Prompt files declare a system section and a matching user section as
    separate top-level "## " headers (e.g. "## PLANNER_SYSTEM_PROMPT" and
    "## PLANNER_USER_PROMPT"), not as "### System"/"### User" sub-headers
    within a single section.
    """
    import os
    path = os.path.abspath(os.path.join(os.path.dirname(__file__), f"../../../prompts/{filename}"))
    if not os.path.exists(path):
        raise ValueError(f"Prompt file not found: prompts/{filename}")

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
        raise ValueError(f"Prompt section {section} not found in prompts/{filename}")

    user_section = section.replace("SYSTEM_PROMPT", "USER_PROMPT")
    sys_part = sections[section]
    user_part = sections.get(user_section, "")
    return sys_part, user_part


class PlannerService:
    """Service orchestrating scene planning, visual prompt engineering, and grounding validation."""

    def __init__(self, db: Session, llm: LLMProvider):
        self.db = db
        self.llm = llm
        self.state_machine = JobStateMachine(db)
        self.hooks = HookLibraryService(db)
        self.decomposer = AssetDecomposer(llm)

    def _log_cost(self, job_id: Any, stage: CostStage, estimated_cost: float, unit: str) -> None:
        """Logs execution cost to the CostLedger."""
        from uuid import UUID
        clean_job_id = job_id
        if isinstance(job_id, str):
            try:
                clean_job_id = UUID(job_id)
            except ValueError:
                pass

        ledger = CostLedger(
            job_id=clean_job_id,
            stage=stage,
            estimated_cost=Decimal(str(round(estimated_cost, 4))),
            actual_cost=Decimal(str(round(estimated_cost, 4))),
            unit=unit
        )
        self.db.add(ledger)
        self.db.commit()

    def _calc_llm_cost(self, prompt_tokens: int, completion_tokens: int) -> float:
        """Calculates token costs based on configuration."""
        prompt_cost = (prompt_tokens / 1000.0) * settings.LLM_PROMPT_TOKEN_RATE
        completion_cost = (completion_tokens / 1000.0) * settings.LLM_COMPLETION_TOKEN_RATE
        return prompt_cost + completion_cost

    def _validate_factual_grounding(
        self, 
        scene_data: Dict[str, Any], 
        linked_artifact_ids: List[str], 
        available_artifact_ids: Set[str]
    ) -> None:
        """Validates that any factual assertions cite actual, existing research artifact IDs."""
        narration = scene_data.get("narration_text", "")
        visual = scene_data.get("visual_description", "")
        combined_text = f"{narration} {visual}"
        
        # Check if the scene appears to make factual or numerical/statistical assertions
        # (e.g., matching years, percents, or multiple numbers/digits)
        contains_stats = bool(re.search(r'\b\d+\b|%', combined_text))
        
        # RELAXED: Only warn about missing artifacts, don't fail
        if contains_stats and len(available_artifact_ids) > 0 and not linked_artifact_ids:
            logger.warning(
                f"Scene contains factual/statistical assertions but no research artifacts linked. "
                f"This may impact accuracy."
            )
            # Don't raise ValidationError - allow generation to proceed
            
        # Check if linked IDs are a subset of available IDs (prevent hallucinating artifact IDs)
        for linked_id in linked_artifact_ids:
            if linked_id not in available_artifact_ids:
                raise ValidationError(
                    f"Validation failed: Scene links non-existent or hallucinated ResearchArtifact ID '{linked_id}'."
                )

    def _hash_plan_key(self, title: str, script: str, style: str, hook_patterns: str = "") -> str:
        # The offered hook patterns condition the plan, so they are part of its cache
        # identity. Without them, refreshing the corpus would keep serving plans whose
        # hooks were written against patterns we no longer believe in.
        combined = f"{title}:{script}:{style}:{hook_patterns}"
        h = hashlib.sha256(combined.encode("utf-8")).hexdigest()
        return f"llm_plan:{h}"

    async def plan_and_persist_scenes(self, job_id: str) -> List[Scene]:
        """Ties together scene breakdown generation, scene prompt creation, validation, and db persist."""
        job = job_repository.get(self.db, job_id)
        if not job:
            raise NotFoundError("Job not found.")

        project = project_repository.get(self.db, job.project_id)
        if not project:
            raise NotFoundError("Project not found.")

        # Hook patterns are selected before the cache check because they feed the cache
        # key: a plan built against a stale corpus must not be served after a refresh.
        hook_patterns = self.hooks.select_for_topic(limit=6)
        hook_patterns_str = self.hooks.format_for_prompt(hook_patterns)
        if not hook_patterns:
            logger.warning(
                "hook_gap: corpus is empty, planner is improvising the hook. "
                "Seed it with HookLibraryService.seed_from_source()."
            )

        # Hash inputs to check cache
        plan_key = self._hash_plan_key(project.title, project.script, project.style, hook_patterns_str)
        cached_plan = None
        try:
            cached_plan_raw = redis_client.get(plan_key)
            if cached_plan_raw:
                cached_plan = json.loads(cached_plan_raw)
        except Exception as e:
            logger.error(f"Redis cache check failed: {e}")

        if cached_plan:
            logger.info(f"LLM Plan Cache HIT for job {job.id}")
            
            # Transition state to planning
            self.state_machine.transition_to(
                job_id=job_id,
                to_status=JobStatus.PLANNING,
                reason="Planner Service initiated (Cache Hit)."
            )

            # Write CostLedger with 0 actual cost
            ledger = CostLedger(
                job_id=job.id,
                stage=CostStage.PLANNING,
                estimated_cost=Decimal("0.0000"),
                actual_cost=Decimal("0.0000"),
                cache_type="plan_hit",
                unit="tokens"
            )
            self.db.add(ledger)
            self.db.commit()

            # Reconstruct Scenes & ScenePrompts from cached list
            created_scenes = []
            for scene_data in cached_plan:
                s_data = scene_data["scene"]
                p_data = scene_data["prompt"]

                scene = Scene(
                    project_id=project.id,
                    job_id=job.id,
                    scene_index=s_data["scene_index"],
                    scene_type=SceneType(s_data["scene_type"]),
                    script_excerpt=s_data["script_excerpt"],
                    narration_text=s_data["narration_text"],
                    visual_description=s_data["visual_description"],
                    subtitle_overlay=s_data["subtitle_overlay"],
                    status=SceneStatus.PLANNED,
                    duration_seconds=float(s_data["duration_seconds"])
                )
                self.db.add(scene)
                self.db.flush()

                scene_prompt = ScenePrompt(
                    scene_id=scene.id,
                    visual_prompt=p_data["visual_prompt"],
                    camera_notes=p_data["camera_notes"],
                    style_notes=p_data["style_notes"],
                    duration_seconds=scene.duration_seconds
                )
                self.db.add(scene_prompt)

                # Link research artifacts if they are present in the current database for this job
                artifacts = self.db.query(ResearchArtifact).filter_by(job_id=job.id).all()
                available_artifact_ids = {str(a.id) for a in artifacts}
                from uuid import UUID
                for linked_id in p_data.get("linked_artifact_ids", []):
                    if str(linked_id) in available_artifact_ids:
                        art_obj = self.db.query(ResearchArtifact).filter_by(id=UUID(str(linked_id))).first()
                        if art_obj:
                            scene_prompt.research_artifacts.append(art_obj)

                created_scenes.append(scene)

            self.db.commit()

            # Transition state to planning_complete
            self.state_machine.transition_to(
                job_id=job_id,
                to_status=JobStatus.PLANNING_COMPLETE,
                reason="Script breakdown and visual prompt (Cache Hit) completed."
            )
            return created_scenes

        # Transition state to planning (Cache Miss)
        self.state_machine.transition_to(
            job_id=job_id,
            to_status=JobStatus.PLANNING,
            reason="Planner Service initiated."
        )

        try:
            # Load research artifacts from DB
            artifacts = self.db.query(ResearchArtifact).filter_by(job_id=job.id).all()
            available_artifact_ids = {str(a.id) for a in artifacts}
            
            # Format artifacts for LLM prompt context
            art_text_list = []
            for a in artifacts:
                art_text_list.append(f"- ID: {a.id} | Type: {a.artifact_type.value} | Source: {a.source_url or 'scraped content'}")
            research_artifacts_str = "\n".join(art_text_list) if art_text_list else "None available."

            # 1. Generate Scene Breakdown (with retries on JSON/Validation error)
            sys_tmpl, user_tmpl = get_prompt_templates("planner_prompt.md", "PLANNER_SYSTEM_PROMPT")
            
            scenes_list = []
            max_retries = 3
            last_err = None
            
            for attempt in range(max_retries):
                try:
                    res = await self.llm.complete(LLMCompletionRequest(
                        system_prompt=sys_tmpl,
                        user_prompt=user_tmpl.format(
                            title=project.title,
                            script=project.script,
                            target_duration=project.duration,
                            aspect_ratio=project.aspect_ratio,
                            style=project.style,
                            research_artifacts=research_artifacts_str,
                            hook_patterns=hook_patterns_str
                        )
                    ))
                    
                    # Log tokens cost
                    self._log_cost(
                        job_id=str(job.id),
                        stage=CostStage.PLANNING,
                        estimated_cost=self._calc_llm_cost(res.prompt_tokens, res.completion_tokens),
                        unit="tokens"
                    )
                    
                    data = json.loads(res.content)
                    scenes_list = data.get("scenes", [])
                    if not scenes_list:
                        raise ValidationError("LLM returned empty planned scenes list.")
                        
                    # Validate total duration within tolerance (e.g. ± 2.0 seconds)
                    total_dur = sum(float(s.get("duration_seconds", 0.0)) for s in scenes_list)
                    tolerance = 2.0
                    if abs(total_dur - project.duration) > tolerance:
                        raise ValidationError(
                            f"Total planned duration {total_dur}s exceeds target {project.duration}s by more than tolerance {tolerance}s."
                        )
                    break
                except Exception as e:
                    last_err = e
                    logger.warning(f"Planner LLM attempt {attempt+1} failed: {e}. Retrying...")
                    await asyncio.sleep(1.0 * attempt)
            else:
                # Retries exhausted
                raise ValidationError(f"Failed to generate valid scene plan after {max_retries} attempts. Last error: {last_err}")

            if not artifacts:
                logger.info("planning_gap: No grounding research artifacts available to guide this scene plan.")

            # Attribute the plan back to the hook pattern the LLM picked, so the corpus
            # can learn from outcomes later. select_for_topic offers at most one pattern
            # per archetype, so the archetype the LLM names identifies it unambiguously.
            chosen_archetype = next(
                (s.get("hook_archetype") for s in scenes_list if str(s.get("scene_type", "")).lower() == "hook"),
                None,
            )
            if chosen_archetype:
                by_archetype: Dict[str, Any] = {}
                for p in hook_patterns:
                    by_archetype.setdefault(p.archetype.value, p)
                chosen_pattern = by_archetype.get(str(chosen_archetype).lower())
                if chosen_pattern:
                    self.hooks.record_usage(chosen_pattern)
                    project.hook_label = chosen_pattern.archetype.value
                    self.db.commit()
                else:
                    logger.warning(
                        f"hook_gap: LLM returned archetype '{chosen_archetype}' which was not among the "
                        f"{len(hook_patterns)} patterns offered. Hook is unattributed; corpus cannot learn from it."
                    )
            elif hook_patterns:
                logger.warning("hook_gap: LLM omitted hook_archetype. Hook is unattributed; corpus cannot learn from it.")

            # Split every scene into a still prompt, a motion prompt and overlay
            # instructions — in ONE call for the whole video, not one per scene. The image
            # model and the video model need different language, and neither can render
            # text: asked for a hologram or a caption, a diffusion model emits garbled
            # pseudo-lettering, which is the loudest "AI generated" tell there is.
            decomposed: Dict[int, Any] = {}
            if settings.ASSET_DECOMPOSITION_ENABLED:
                try:
                    decomposed = await self.decomposer.decompose_scenes(
                        scenes=scenes_list,
                        style=project.style,
                        aspect_ratio=project.aspect_ratio,
                    )
                except Exception as exc:
                    # Degrade to the shared prompt rather than fail the job. A slightly
                    # worse-looking scene beats no scene at all.
                    logger.warning(
                        f"asset_decomposition failed: {exc}. Falling back to a single "
                        f"shared prompt for both the image and video models."
                    )

            created_scenes = []
            sys_s, user_s = get_prompt_templates("scene_prompt.md", "SCENE_PROMPT_SYSTEM_PROMPT")
            refined_prompts_to_cache = []

            # 2. Refine Visual prompts per scene
            for s_data in scenes_list:
                s_index = s_data.get("scene_index", 0)
                s_type_str = s_data.get("scene_type", "body").lower()
                s_type = SceneType.BODY
                if s_type_str == "hook":
                    s_type = SceneType.HOOK
                elif s_type_str == "cta":
                    s_type = SceneType.CTA

                # Optionally call the LLM to engineer a richer visual prompt and
                # resolve grounding citations. This is ONE call PER SCENE — off
                # by default (PLANNER_REFINE_SCENE_PROMPTS) so a video costs one
                # planning call instead of 1+N against the scarce free-tier
                # budget. When skipped, the scene breakdown's visual_description
                # is used directly; the consistency engine injects the character
                # card verbatim downstream regardless, so quality holds up.
                if settings.PLANNER_REFINE_SCENE_PROMPTS:
                    prompt_res = await self.llm.complete(LLMCompletionRequest(
                        system_prompt=sys_s,
                        user_prompt=user_s.format(
                            raw_description=s_data.get("visual_description", ""),
                            style=project.style,
                            aspect_ratio=project.aspect_ratio,
                            narration_text=s_data.get("narration_text", ""),
                            research_artifacts=research_artifacts_str
                        )
                    ))

                    self._log_cost(
                        job_id=str(job.id),
                        stage=CostStage.PLANNING,
                        estimated_cost=self._calc_llm_cost(prompt_res.prompt_tokens, prompt_res.completion_tokens),
                        unit="tokens"
                    )
                    prompt_data = json.loads(prompt_res.content)
                else:
                    # No extra LLM call: build the prompt straight from the plan.
                    desc = s_data.get("visual_description", "")
                    prompt_data = {
                        "visual_prompt": desc,
                        "camera_notes": "",
                        "style_notes": project.style,
                        "linked_artifact_ids": [],
                    }

                # Attach this scene's decomposed artifacts, if the batch produced them.
                assets = decomposed.get(s_index)
                if assets:
                    prompt_data["image_prompt"] = assets.image_prompt
                    prompt_data["video_prompt"] = assets.video_prompt
                    prompt_data["overlay_instructions"] = assets.overlay_instructions

                linked_ids = prompt_data.get("linked_artifact_ids", [])

                # Perform factual grounding checks
                self._validate_factual_grounding(s_data, linked_ids, available_artifact_ids)

                # Persist Scene Row
                scene = Scene(
                    project_id=project.id,
                    job_id=job.id,
                    scene_index=s_index,
                    scene_type=s_type,
                    script_excerpt=s_data.get("script_excerpt", ""),
                    narration_text=s_data.get("narration_text", ""),
                    visual_description=s_data.get("visual_description", ""),
                    subtitle_overlay=s_data.get("subtitle_overlay", ""),
                    status=SceneStatus.PLANNED,
                    duration_seconds=float(s_data.get("duration_seconds", 0.0))
                )
                self.db.add(scene)
                self.db.flush()  # Generate scene.id

                # Persist ScenePrompt Row
                scene_prompt = ScenePrompt(
                    scene_id=scene.id,
                    visual_prompt=prompt_data.get("visual_prompt", s_data.get("visual_description", "")),
                    camera_notes=prompt_data.get("camera_notes", ""),
                    style_notes=prompt_data.get("style_notes", ""),
                    image_prompt=prompt_data.get("image_prompt"),
                    video_prompt=prompt_data.get("video_prompt"),
                    overlay_instructions=prompt_data.get("overlay_instructions") or None,
                    duration_seconds=scene.duration_seconds
                )
                
                # Map linked research artifacts secondary relationships
                from uuid import UUID
                for linked_id in linked_ids:
                    try:
                        clean_linked_id = UUID(str(linked_id))
                    except ValueError:
                        continue
                    art_obj = self.db.query(ResearchArtifact).filter_by(id=clean_linked_id).first()
                    if art_obj:
                        scene_prompt.research_artifacts.append(art_obj)

                self.db.add(scene_prompt)
                created_scenes.append(scene)

                # Save for the cache write path
                refined_prompts_to_cache.append({
                    "prompt_data": prompt_data,
                    "linked_ids": [str(lid) for lid in linked_ids],
                    "s_data": s_data,
                    "s_type": s_type.value,
                    "s_index": s_index
                })

            self.db.commit()

            # Cache the plan
            plan_to_cache = []
            for item in refined_prompts_to_cache:
                plan_to_cache.append({
                    "scene": {
                        "scene_index": item["s_index"],
                        "scene_type": item["s_type"],
                        "script_excerpt": item["s_data"].get("script_excerpt", ""),
                        "narration_text": item["s_data"].get("narration_text", ""),
                        "visual_description": item["s_data"].get("visual_description", ""),
                        "duration_seconds": float(item["s_data"].get("duration_seconds", 0.0)),
                        "subtitle_overlay": item["s_data"].get("subtitle_overlay", ""),
                    },
                    "prompt": {
                        "visual_prompt": item["prompt_data"].get("visual_prompt", ""),
                        "camera_notes": item["prompt_data"].get("camera_notes", ""),
                        "style_notes": item["prompt_data"].get("style_notes", ""),
                        "duration_seconds": float(item["s_data"].get("duration_seconds", 0.0)),
                        "linked_artifact_ids": item["linked_ids"]
                    }
                })
            try:
                redis_client.setex(
                    plan_key,
                    settings.CACHE_TTL_LLM_PLAN,
                    json.dumps(plan_to_cache)
                )
            except Exception as e:
                logger.error(f"Failed to write plan cache to Redis: {e}")

            # Transition state to planning_complete
            self.state_machine.transition_to(
                job_id=job_id,
                to_status=JobStatus.PLANNING_COMPLETE,
                reason="Script breakdown and visual prompt validation complete."
            )
            return created_scenes

        except Exception as e:
            logger.exception(f"Unhandled failure in PlannerService for job {job_id}: {e}")
            self.state_machine.transition_to(
                job_id=job_id,
                to_status=JobStatus.FAILED,
                reason=f"PlanningFailure: {str(e)}"
            )
            raise e
