import json
import logging
import re
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from backend.app.exceptions.custom_exceptions import ExternalServiceError
from backend.app.providers.llm import LLMCompletionRequest, LLMProvider

logger = logging.getLogger(__name__)

# Words that betray a prompt aimed at the wrong model. Diffusion models cannot render
# legible type — asked for a hologram, an interface, or a caption, they emit garbled
# pseudo-lettering, which is the single most recognisable "AI slop" tell and the exact
# thing this decomposition exists to prevent. If the LLM leaks one of these into
# image_prompt, we strip the clause rather than ship a still with fake writing on it.
_DIGITAL_LEAKS = (
    "hologram", "holographic", "data stream", "interface", "ui ", "hud",
    "text overlay", "on-screen text", "caption", "subtitle", "logo",
    "glowing graph", "futuristic display", "screen showing", "infographic",
)

# Motion language belongs to the video model. In a still prompt it is either ignored
# or, worse, rendered as a literal motion-blur smear.
_MOTION_LEAKS = (
    "dolly", "pan ", "zoom", "push in", "push forward", "tracking shot",
    "camera moves", "slow motion", "walks", "running towards", "fades in",
)


class SceneAssets(BaseModel):
    """One scene concept, split into artifacts that each go to exactly one consumer."""

    scene_index: int = 0
    image_prompt: str = Field(description="Photoreal STILL only. No motion, no text, no UI.")
    video_prompt: str = Field(description="Motion and camera only.")
    overlay_instructions: List[str] = Field(default_factory=list)


def _strip_leaks(prompt: str, leaks: tuple, kind: str) -> str:
    """Removes clauses that name elements the target model cannot render.

    Splits on sentence/clause boundaries rather than deleting the bare word, because
    excising "hologram" from "a glowing hologram of a rising chart" leaves "a glowing of
    a rising chart" — still nonsense, and still steering the model toward the thing we
    were trying to avoid. Dropping the whole clause is the only clean removal.

    Args:
        prompt: The prompt to clean.
        leaks: Lowercase substrings that indicate a clause aimed at the wrong model.
        kind: Label for the log line ("digital" / "motion").

    Returns:
        The prompt with offending clauses removed.
    """
    clauses = re.split(r"(?<=[.,;])\s+", prompt)
    kept = [c for c in clauses if not any(leak in c.lower() for leak in leaks)]

    if len(kept) != len(clauses):
        dropped = [c for c in clauses if c not in kept]
        logger.warning(
            f"asset_decomposition: stripped {len(dropped)} {kind} clause(s) that leaked into "
            f"the still prompt: {dropped!r}. The image model would have rendered these as "
            f"garbled pseudo-text."
        )

    cleaned = " ".join(kept).strip()
    # Never return an empty prompt — a stripped-to-nothing prompt is worse than a leaky one.
    return cleaned if cleaned else prompt


class AssetDecomposer:
    """Splits a scene concept into an image prompt, a video prompt, and overlay instructions.

    The pipeline previously built ONE prompt and handed the same string to the diffusion
    model and the video model. Neither was served: the image model silently discarded the
    camera verbs, the video model got nothing from "35mm lens, shallow depth of field",
    and any holographic/UI/text language in the concept was baked into the still as
    illegible fake lettering.

    Splitting it means each model receives only what it can actually act on, and the
    digital elements are composited afterwards — where they are crisp by construction
    rather than hallucinated.
    """

    def __init__(self, llm: LLMProvider):
        self.llm = llm

    def _parse_scene(self, raw: Dict[str, Any]) -> Optional[SceneAssets]:
        """Validates and cleans one decomposed scene, or returns None if unusable."""
        image_prompt = str(raw.get("image_prompt") or "").strip()
        video_prompt = str(raw.get("video_prompt") or "").strip()
        if not image_prompt or not video_prompt:
            return None

        overlays = raw.get("overlay_instructions") or []
        if not isinstance(overlays, list):
            overlays = [str(overlays)]
        overlays = [str(o).strip() for o in overlays if str(o).strip()]

        # Belt and braces. The system prompt forbids digital elements and motion in the
        # still prompt, but LLMs leak under pressure, and a single "holographic" in there
        # costs the realism of the whole scene. Enforce the contract in code.
        image_prompt = _strip_leaks(image_prompt, _DIGITAL_LEAKS, "digital")
        image_prompt = _strip_leaks(image_prompt, _MOTION_LEAKS, "motion")

        return SceneAssets(
            scene_index=int(raw.get("scene_index", 0)),
            image_prompt=image_prompt,
            video_prompt=video_prompt,
            overlay_instructions=overlays,
        )

    async def decompose_scenes(
        self,
        scenes: List[Dict[str, Any]],
        style: str,
        aspect_ratio: str,
    ) -> Dict[int, SceneAssets]:
        """Decomposes EVERY scene of a video in a single LLM call.

        Batched deliberately. A per-scene call would make planning cost 1+N calls per
        video, which is exactly the shape PLANNER_REFINE_SCENE_PROMPTS is switched off to
        avoid — a 6-scene video would burn seven calls against a free tier with a daily
        token cap. One call also lets the model see all the scenes at once, which helps it
        hold the subject and wardrobe consistent across shots.

        Args:
            scenes: Per scene, a dict with scene_index, visual_description,
                narration_text and duration_seconds.
            style: Project style (e.g. "cinematic").
            aspect_ratio: e.g. "9:16".

        Returns:
            Mapping of scene_index -> SceneAssets. Scenes the LLM returned unusably are
            omitted, so callers must fall back per-scene rather than assume completeness.

        Raises:
            ExternalServiceError: If the LLM returns nothing usable at all.
        """
        from backend.app.services.planner import get_prompt_templates

        sys_tmpl, user_tmpl = get_prompt_templates(
            "asset_decomposition_prompt.md", "ASSET_DECOMPOSITION_SYSTEM_PROMPT"
        )

        rendered = "\n".join(
            f'- scene_index: {s.get("scene_index", i)} | concept: "{s.get("visual_description", "")}" '
            f'| narration: "{s.get("narration_text", "")}" | duration: {s.get("duration_seconds", 3.0)}s'
            for i, s in enumerate(scenes)
        )

        res = await self.llm.complete(
            LLMCompletionRequest(
                system_prompt=sys_tmpl,
                user_prompt=user_tmpl.format(style=style, aspect_ratio=aspect_ratio, scenes=rendered),
                temperature=0.3,
            )
        )

        try:
            data: Dict[str, Any] = json.loads(res.content)
        except json.JSONDecodeError as exc:
            raise ExternalServiceError(f"Asset decomposition returned non-JSON: {exc}")

        decomposed: Dict[int, SceneAssets] = {}
        for raw in data.get("scenes", []):
            parsed = self._parse_scene(raw)
            if parsed:
                decomposed[parsed.scene_index] = parsed

        if not decomposed:
            raise ExternalServiceError(
                "Asset decomposition produced no usable scenes.",
                details={"response": res.content[:500]},
            )

        missing = {s.get("scene_index", i) for i, s in enumerate(scenes)} - set(decomposed)
        if missing:
            logger.warning(
                f"asset_decomposition: no usable output for scene(s) {sorted(missing)}; "
                f"they fall back to the single shared prompt for both models."
            )

        return decomposed
