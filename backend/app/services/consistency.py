"""Consistency Engine.

The core rule for cheap models: NEVER let a generator re-invent the character.

1. The character exists once, as an IdentityKit (card + style bible + seed +
   master reference image + pinned voice).
2. Every per-scene image is a reference-conditioned generation/edit of that
   master image, with the character card injected verbatim.
3. Video is produced by ANIMATING those consistent stills (Ken Burns or
   image-to-video), so the video model can only move the character — not
   redesign them.
"""
import logging
import re
from typing import Any, Optional, Tuple

from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.models.campaign import IdentityKit
from backend.app.models.project import Project
from backend.app.providers.image import ImageGenerationRequest

logger = logging.getLogger(__name__)


def load_identity_kit(db: Session, project: Project) -> Optional[IdentityKit]:
    """Returns the IdentityKit pinned to a project, if any."""
    kit_id = getattr(project, "identity_kit_id", None)
    if not kit_id:
        return None
    return db.query(IdentityKit).filter_by(id=kit_id).first()


def apply_kit_to_prompt(base_prompt: str, kit: Optional[IdentityKit]) -> str:
    """Injects the character card and style bible VERBATIM into a scene prompt.

    Verbatim repetition (plus a fixed seed and a reference image) is what keeps
    low-cost diffusion models rendering the same person across scenes.
    """
    if not kit:
        return base_prompt
    return (
        f"{base_prompt}\n\n"
        f"CHARACTER (must match this description exactly, same person in every scene): {kit.character_card}\n"
        f"VISUAL STYLE (apply consistently): {kit.style_bible}"
    )


_URL_RE = re.compile(r"\(?\bhttps?://\S+\)?")


def strip_urls_from_prompt(prompt: str) -> str:
    """Removes raw URLs the planning LLM sometimes writes into visual prompts
    (e.g. "using video clip from https://videos.pexels.com/..."). Diffusion
    models can't fetch URLs — they render the literal characters — and the
    URL text wastes prompt budget on every provider in the chain.
    """
    cleaned = _URL_RE.sub("", prompt)
    # collapse the dangling lead-ins those URLs leave behind, e.g.
    # "..., using video clip from \n" or "image sourced from."
    cleaned = re.sub(
        r"[,;]?\s*\b(?:using|sourced|taken|inspired)\s+(?:the\s+)?"
        r"(?:video clips?|videos?|images?|photos?|footage|clips?|stock \w+)?\s*"
        r"from\s*(?=$|[\n,.])",
        "",
        cleaned,
        flags=re.IGNORECASE | re.MULTILINE,
    )
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip(" ,")


def _build_image_chain(storage: Any, has_reference: bool) -> list:
    """Ordered (name, adapter) chain based on configured keys.

    Reference-capable providers first so the master image actually constrains
    the output; plain FLUX last as a seed-only fallback.
    """
    chain: list = []
    provider_pref = (settings.IMAGE_PROVIDER or "auto").lower()

    def want(name: str) -> bool:
        return provider_pref in ("auto", name)

    if want("gemini") and getattr(settings, "GEMINI_API_KEY", None):
        from backend.app.providers.gemini_image import GeminiImageAdapter
        chain.append(("gemini", GeminiImageAdapter(storage)))
    if want("fal") and getattr(settings, "FAL_KEY", None):
        from backend.app.providers.fal_adapter import FalImageAdapter
        chain.append(("fal", FalImageAdapter(storage)))
    if want("flux") and settings.FLUX_API_URL:
        from backend.app.providers.flux_adapter import FLUXAdapter
        chain.append(("flux", FLUXAdapter(storage)))
    if want("pollinations") and settings.POLLINATIONS_ENABLED:
        from backend.app.providers.pollinations_image import PollinationsImageAdapter
        chain.append(("pollinations", PollinationsImageAdapter(storage)))
    return chain


async def generate_consistent_image(
    storage: Any,
    prompt: str,
    negative_prompt: str,
    aspect_ratio: str,
    storage_path: str,
    kit: Optional[IdentityKit],
) -> Tuple[Optional[str], Optional[str]]:
    """Generates one scene image through the consistency chain.

    Returns a (storage_path, provider_name) tuple on success, or (None, None)
    when no image provider is configured/available (callers fall back to
    prompt-only lanes). The provider name is the chain entry that actually
    served the image, so cost ledgers and asset rows can record the real
    generator instead of a flat assumption.
    """
    refs = [kit.reference_image_url] if (kit and kit.reference_image_url) else []
    seed = kit.seed if kit else -1

    request = ImageGenerationRequest(
        prompt=strip_urls_from_prompt(prompt),
        negative_prompt=negative_prompt or "",
        aspect_ratio=aspect_ratio,
        seed=seed,
        storage_path=storage_path,
        reference_image_urls=refs,
    )

    chain = _build_image_chain(storage, has_reference=bool(refs))
    if not chain:
        logger.info("No image provider configured (GEMINI_API_KEY / FAL_KEY / FLUX_API_URL all unset); skipping scene image.")
        return None, None

    last_error: Optional[Exception] = None
    for name, adapter in chain:
        try:
            logger.info(f"Consistent image generation via '{name}' (refs={len(refs)}, seed={seed})")
            res = await adapter.generate_image(request)
            return res.image_url or storage_path, name
        except (AdapterUnavailableError, ExternalServiceError) as exc:
            logger.warning(f"Image provider '{name}' failed: {exc}. Trying next in chain.")
            last_error = exc
            continue

    logger.error(f"All image providers failed for consistent image. Last error: {last_error}")
    return None, None
