import re
import hashlib
import json
import logging
from decimal import Decimal
from datetime import datetime, timezone, timedelta
from typing import List, Tuple, Dict, Any, Optional
from sqlalchemy.orm import Session
from backend.app.core.config import settings
from backend.app.core.redis import redis_manager
from backend.app.exceptions.custom_exceptions import ExternalServiceError, NotFoundError
from backend.app.models.job import Job, JobStatus, WorkerCapacity
from backend.app.models.project import Project, ResearchArtifact, CostLedger, ArtifactType, SourceType, LicenseStatus, CostStage
from backend.app.providers import LLMProvider, LLMCompletionRequest, ResearchProvider, ResearchRequest, AssetSourceProvider, AssetSourceRequest
from backend.app.services.job_state_machine import JobStateMachine
from backend.app.repositories.job import job_repository
from backend.app.repositories.project import project_repository

logger = logging.getLogger(__name__)

def get_prompt_templates(section: str) -> Tuple[str, str]:
    """Loads prompt templates from prompts/research_prompt.md."""
    import os
    # Try local workspace path first
    path = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../prompts/research_prompt.md"))
    if not os.path.exists(path):
        # Fallback to standard path
        path = "/Users/khushpithva/Documents/Projects/Video-Generation/prompts/research_prompt.md"
        
    with open(path, "r") as f:
        content = f.read()
    
    parts = content.split("## ")
    for part in parts:
        if part.strip().startswith(section):
            sys_part = part.split("### System")[-1].split("### User")[0].strip()
            user_part = part.split("### User")[-1].split("---")[0].strip()
            return sys_part, user_part
            
    raise ValueError(f"Prompt section {section} not found in prompts/research_prompt.md")


class ResearchOrchestrator:
    """Service orchestrating script/title content research, asset sourcing, caching, and cost logging."""

    def __init__(
        self, 
        db: Session, 
        llm: LLMProvider, 
        research: ResearchProvider, 
        asset_source: AssetSourceProvider
    ):
        self.db = db
        self.llm = llm
        self.research = research
        self.asset_source = asset_source
        self.state_machine = JobStateMachine(db)

    async def compute_topic_hash(self, title: str, script: str, job_id: Optional[Any] = None) -> Tuple[str, List[str]]:
        """Extracts keywords via LLM, normalizes them, and returns (topic_hash, keywords_list)."""
        sys_tmpl, user_tmpl = get_prompt_templates("KEYWORD_EXTRACTION_PROMPT")
        
        try:
            res = await self.llm.complete(LLMCompletionRequest(
                system_prompt=sys_tmpl,
                user_prompt=user_tmpl.format(title=title, script=script)
            ))
            
            # Log cost in ledger
            self._log_cost(
                job_id=job_id,  # Will link to job inside run_research
                stage=CostStage.RESEARCH,
                estimated_cost=self._calc_llm_cost(res.prompt_tokens, res.completion_tokens),
                unit="tokens"
            )
            
            data = json.loads(res.content)
            keywords = data.get("keywords", [])
        except Exception as e:
            logger.warning(f"Failed to extract keywords via LLM: {e}. Falling back to basic regex.")
            # Basic fallback keyword parser
            keywords = re.findall(r'\b\w{4,15}\b', f"{title} {script}")

        # Normalize keywords: lowercase, strip punctuation, unique, alphabetical sort
        normalized = []
        for kw in keywords:
            kw_clean = re.sub(r'[^\w\s]', '', kw.lower().strip())
            if kw_clean:
                normalized.extend(kw_clean.split())
                
        normalized = sorted(list(set(normalized)))
        topic_string = ":".join(normalized)
        topic_hash = hashlib.sha256(topic_string.encode()).hexdigest()
        
        return topic_hash, normalized

    def _log_cost(self, job_id: Optional[Any], stage: CostStage, estimated_cost: float, unit: str, note: Optional[str] = None) -> None:
        """Helper to create a CostLedger entry."""
        if not job_id:
            return  # skip if job is not active/available (e.g. pre-check calls)
            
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
        
        if note:
            logger.info(f"Cost Ledger [{job_id}]: {stage.value} costed {estimated_cost} {unit}. Note: {note}")

    def _calc_llm_cost(self, prompt_tokens: int, completion_tokens: int) -> float:
        """Calculates costs based on configurable token rates."""
        prompt_cost = (prompt_tokens / 1000.0) * settings.LLM_PROMPT_TOKEN_RATE
        completion_cost = (completion_tokens / 1000.0) * settings.LLM_COMPLETION_TOKEN_RATE
        return prompt_cost + completion_cost

    async def run_research(self, job_id: str) -> List[ResearchArtifact]:
        """Orchestrates fact research and asset sourcing for a background job, managing caching."""
        job = job_repository.get(self.db, job_id)
        if not job:
            raise NotFoundError("Job not found.")

        project = project_repository.get(self.db, job.project_id)
        if not project:
            raise NotFoundError("Project not found.")

        # Transition state to researching
        self.state_machine.transition_to(
            job_id=job_id,
            to_status=JobStatus.RESEARCHING,
            reason="Research Orchestrator initiated."
        )

        try:
            # 1. Compute Hash
            topic_hash, keywords = await self.compute_topic_hash(project.title, project.script, job_id=job.id)
            logger.info(f"Job {job_id} generated topic hash: {topic_hash}")

            # 2. Check Cache
            cached_data = {}
            cache_hit = True
            artifact_types = ["fact", "statistic", "image", "video_clip", "reference_url"]
            
            for at in artifact_types:
                key = f"research:{topic_hash}:{at}"
                val = redis_manager.get(key)
                if val is not None:
                    cached_data[at] = val
                else:
                    cache_hit = False

            if cache_hit:
                logger.info(f"Cache HIT for topic hash '{topic_hash}'. Reusing cached artifacts.")
                created_artifacts = []
                
                # Copy artifacts from cache to current job
                for at, items in cached_data.items():
                    for item in items:
                        db_art = ResearchArtifact(
                            job_id=job.id,
                            artifact_type=ArtifactType(at),
                            source_url=item.get("source_url"),
                            source_type=SourceType(item.get("source_type")),
                            license_status=LicenseStatus(item.get("license_status")),
                            content_hash=item.get("content_hash"),
                            cached_until=datetime.fromisoformat(item.get("cached_until")) if item.get("cached_until") else None
                        )
                        self.db.add(db_art)
                        created_artifacts.append(db_art)
                
                self.db.commit()

                # Record zero cost ledger with note
                ledger = CostLedger(
                    job_id=job.id,
                    stage=CostStage.RESEARCH,
                    estimated_cost=Decimal("0.0000"),
                    actual_cost=Decimal("0.0000"),
                    cache_type="direct_hit",
                    unit="api_calls"
                )
                self.db.add(ledger)
                self.db.commit()

                # Transition to research_complete
                self.state_machine.transition_to(
                    job_id=job_id,
                    to_status=JobStatus.RESEARCH_COMPLETE,
                    reason="Research completed via cache hit."
                )

                # Dispatch prewarm task
                from backend.app.workers.celery_app import celery_app
                celery_app.send_task(
                    "backend.app.workers.research_tasks.prewarm_stock_assets_task",
                    args=[str(job_id)],
                    queue="queue.research"
                )
                return created_artifacts

            # Check for fuzzy match on cache miss
            logger.info(f"Direct cache miss for topic hash '{topic_hash}'. Searching for fuzzy matches...")
            fuzzy_hit_hash = None
            from backend.app.services.circuit_breaker import redis_client
            if redis_client:
                try:
                    cursor = 0
                    while True:
                        cursor, keys = redis_client.scan(cursor=cursor, match="research:keywords:*", count=100)
                        for key in keys:
                            cached_kw_raw = redis_client.get(key)
                            if cached_kw_raw:
                                cached_kw = json.loads(cached_kw_raw)
                                set_a = set(keywords)
                                set_b = set(cached_kw)
                                if set_a or set_b:
                                    intersection = len(set_a & set_b)
                                    union = len(set_a | set_b)
                                    similarity = intersection / union
                                    if similarity >= settings.FUZZY_CACHE_THRESHOLD:
                                        fuzzy_hit_hash = key.split("research:keywords:")[-1]
                                        logger.info(f"Fuzzy cache hit! Match found: '{fuzzy_hit_hash}' with similarity {similarity:.2f}")
                                        break
                        if cursor == 0 or fuzzy_hit_hash:
                            break
                except Exception as e:
                    logger.error(f"Fuzzy cache matching failed: {e}")

            if fuzzy_hit_hash:
                # Load artifacts of the fuzzy match
                cached_data = {}
                fuzzy_cache_hit = True
                for at in artifact_types:
                    key = f"research:{fuzzy_hit_hash}:{at}"
                    val = redis_manager.get(key)
                    if val is not None:
                        cached_data[at] = val
                    else:
                        fuzzy_cache_hit = False

                if fuzzy_cache_hit:
                    created_artifacts = []
                    for at, items in cached_data.items():
                        for item in items:
                            db_art = ResearchArtifact(
                                job_id=job.id,
                                artifact_type=ArtifactType(at),
                                source_url=item.get("source_url"),
                                source_type=SourceType(item.get("source_type")),
                                license_status=LicenseStatus(item.get("license_status")),
                                content_hash=item.get("content_hash"),
                                cached_until=datetime.fromisoformat(item.get("cached_until")) if item.get("cached_until") else None
                            )
                            self.db.add(db_art)
                            created_artifacts.append(db_art)
                    
                    self.db.commit()

                    # Record zero cost ledger with note and cache_type="fuzzy_hit"
                    ledger = CostLedger(
                        job_id=job.id,
                        stage=CostStage.RESEARCH,
                        estimated_cost=Decimal("0.0000"),
                        actual_cost=Decimal("0.0000"),
                        cache_type="fuzzy_hit",
                        unit="api_calls"
                    )
                    self.db.add(ledger)
                    self.db.commit()

                    # Transition to research_complete
                    self.state_machine.transition_to(
                        job_id=job_id,
                        to_status=JobStatus.RESEARCH_COMPLETE,
                        reason=f"Research completed via fuzzy cache hit on '{fuzzy_hit_hash}'."
                    )

                    # Dispatch prewarm task
                    from backend.app.workers.celery_app import celery_app
                    celery_app.send_task(
                        "backend.app.workers.research_tasks.prewarm_stock_assets_task",
                        args=[str(job_id)],
                        queue="queue.research"
                    )
                    return created_artifacts

            # 3. Cache Miss - Execute Web Search Fact Extraction
            logger.info(f"Cache MISS for topic hash '{topic_hash}'. Performing live research API calls.")
            
            # Step A: Query generation
            sys_q, user_q = get_prompt_templates("QUERY_GENERATION_PROMPT")
            q_res = await self.llm.complete(LLMCompletionRequest(
                system_prompt=sys_q,
                user_prompt=user_q.format(title=project.title, script=project.script)
            ))
            
            self._log_cost(
                job_id=str(job.id),
                stage=CostStage.RESEARCH,
                estimated_cost=self._calc_llm_cost(q_res.prompt_tokens, q_res.completion_tokens),
                unit="tokens"
            )
            
            queries_data = json.loads(q_res.content)
            queries = queries_data.get("queries", [])[:6]  # Limit to 6 queries max
            
            # Step B: Perform Web Search
            search_response = await self.research.perform_research(ResearchRequest(queries=queries))
            # Cost search call (1 API call per perform)
            self._log_cost(
                job_id=str(job.id),
                stage=CostStage.RESEARCH,
                estimated_cost=1.0,  # Config or static search cost
                unit="api_calls"
            )

            # Step C: Summarize Facts
            raw_search_txt = "\n".join([
                f"Title: {item.title}\nURL: {item.url}\nContent: {item.content}\n"
                for item in search_response.results
            ])
            
            sys_f, user_f = get_prompt_templates("FACT_SUMMARIZATION_PROMPT")
            f_res = await self.llm.complete(LLMCompletionRequest(
                system_prompt=sys_f,
                user_prompt=user_f.format(search_results=raw_search_txt)
            ))
            
            self._log_cost(
                job_id=str(job.id),
                stage=CostStage.RESEARCH,
                estimated_cost=self._calc_llm_cost(f_res.prompt_tokens, f_res.completion_tokens),
                unit="tokens"
            )
            
            facts_data = json.loads(f_res.content)
            extracted_facts = facts_data.get("facts", [])

            # 4. Cache Miss - Licensed stock asset lookup, matching the
            # project's aspect so portrait shorts don't get landscape footage
            orientation_map = {"9:16": "portrait", "16:9": "landscape", "1:1": "square"}
            asset_response = await self.asset_source.find_assets(AssetSourceRequest(
                keywords=keywords,
                orientation=orientation_map.get(project.aspect_ratio or "", "")
            ))
            self._log_cost(
                job_id=str(job.id),
                stage=CostStage.RESEARCH,
                estimated_cost=1.0,  # 1 stock API call
                unit="api_calls"
            )

            # Check for gaps: keyword search gaps
            found_keywords = set()
            for asset in asset_response.assets:
                # Map matching keyword relation
                for kw in keywords:
                    if kw in asset.title.lower() or kw in asset.url.lower():
                        found_keywords.add(kw)

            missing_keywords = set(keywords) - found_keywords
            for gap_kw in missing_keywords:
                # Log research_gap for subsequent generations
                logger.info(f"research_gap: No licensed stock assets found for keyword '{gap_kw}'")

            # 5. Persist artifacts
            artifacts_to_cache = {at: [] for at in artifact_types}
            created_artifacts = []
            cached_expiry = datetime.now(timezone.utc) + timedelta(days=7)

            # A. Save Facts / Statistics
            for fact in extracted_facts:
                url = fact.get("source_url")
                if not url:
                    continue  # Attributability rule

                at = fact.get("artifact_type", "fact")
                content = fact.get("content", "")
                c_hash = hashlib.sha256(content.encode()).hexdigest()

                db_art = ResearchArtifact(
                    job_id=job.id,
                    artifact_type=ArtifactType(at),
                    source_url=url,
                    source_type=SourceType.WEB_SCRAPED,
                    license_status=LicenseStatus.UNKNOWN,
                    content_hash=c_hash,
                    cached_until=cached_expiry
                )
                self.db.add(db_art)
                created_artifacts.append(db_art)
                
                # Serialized JSON model for caching
                artifacts_to_cache[at].append({
                    "source_url": url,
                    "source_type": SourceType.WEB_SCRAPED.value,
                    "license_status": LicenseStatus.UNKNOWN.value,
                    "content_hash": c_hash,
                    "cached_until": cached_expiry.isoformat()
                })

            # B. Save Visual stock assets
            for asset in asset_response.assets:
                # Conform to license statuses
                l_status = LicenseStatus.LICENSED if asset.license_status == "licensed" else LicenseStatus.UNKNOWN
                c_hash = hashlib.sha256(asset.url.encode()).hexdigest()

                db_art = ResearchArtifact(
                    job_id=job.id,
                    artifact_type=ArtifactType(asset.asset_type),
                    source_url=asset.url,
                    source_type=SourceType.STOCK_LICENSED,
                    license_status=l_status,
                    content_hash=c_hash,
                    cached_until=cached_expiry
                )
                self.db.add(db_art)
                created_artifacts.append(db_art)

                artifacts_to_cache[asset.asset_type].append({
                    "source_url": asset.url,
                    "source_type": SourceType.STOCK_LICENSED.value,
                    "license_status": l_status.value,
                    "content_hash": c_hash,
                    "cached_until": cached_expiry.isoformat()
                })

            self.db.commit()

            # 6. Save in Redis Caching
            for at, items in artifacts_to_cache.items():
                key = f"research:{topic_hash}:{at}"
                # Resolve TTL
                ttl = settings.TTL_FACT
                if at == "image" or at == "video_clip":
                    ttl = settings.TTL_IMAGE
                elif at == "reference_url":
                    ttl = settings.TTL_REFERENCE_URL
                    
                redis_manager.set(key, items, ttl_seconds=ttl)

            # Save keywords for Jaccard similarity scans
            try:
                from backend.app.services.circuit_breaker import redis_client
                if redis_client:
                    redis_client.setex(
                        f"research:keywords:{topic_hash}",
                        settings.TTL_FACT,
                        json.dumps(keywords)
                    )
            except Exception as e:
                logger.error(f"Failed to cache research keywords in Redis: {e}")

            # 7. Transition to research_complete
            self.state_machine.transition_to(
                job_id=job_id,
                to_status=JobStatus.RESEARCH_COMPLETE,
                reason="Research fact extraction and asset mapping complete."
            )

            # Dispatch prewarm task
            from backend.app.workers.celery_app import celery_app
            celery_app.send_task(
                "backend.app.workers.research_tasks.prewarm_stock_assets_task",
                args=[str(job_id)],
                queue="queue.research"
            )
            return created_artifacts

        except Exception as e:
            logger.exception(f"Unhandled failure in ResearchOrchestrator for job {job_id}: {e}")
            self.state_machine.transition_to(
                job_id=job_id,
                to_status=JobStatus.FAILED,
                reason=f"OrchestrationFailure: {str(e)}"
            )
            raise e
