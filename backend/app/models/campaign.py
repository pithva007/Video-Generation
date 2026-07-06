import uuid
from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID

from backend.app.models.base import Base


class CampaignStatus(str, Enum):
    CREATED = "CREATED"
    FANNING_OUT = "FANNING_OUT"
    DISPATCHED = "DISPATCHED"
    FAILED = "FAILED"


class CampaignLane(str, Enum):
    """Cost/quality lane deciding how scene visuals become video.

    motion : consistent still image + FFmpeg Ken Burns pan/zoom  (~$0 video cost)
    i2v    : consistent still image + image-to-video model       (cheap, real motion)
    t2v    : legacy text-to-video fallback chain                 (expensive, weakest consistency)
    """
    MOTION = "motion"
    I2V = "i2v"
    T2V = "t2v"


class IdentityKit(Base):
    """The single source of truth for who/what appears in every scene of a video.

    Everything that must stay identical across scenes lives here and is injected
    verbatim into every downstream generation call:
      - character_card : canonical character description (repeated word-for-word)
      - style_bible    : lighting / lens / color-grade / texture language
      - reference_image_url : master character image; all scene images are
        reference-conditioned EDITS of this, never fresh generations
      - seed           : pinned diffusion seed
      - voice_id       : pinned TTS voice
    """
    __tablename__ = "identity_kits"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id = Column(UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False, default="Default Identity")
    character_card = Column(Text, nullable=False)
    style_bible = Column(Text, nullable=False)
    negative_prompt = Column(Text, nullable=False, default="")
    reference_image_url = Column(String(512), nullable=True)
    voice_id = Column(String(100), nullable=True)
    seed = Column(Integer, nullable=False, default=42)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class Campaign(Base):
    """One topic fanned out into N distinct video variations sharing an IdentityKit."""
    __tablename__ = "campaigns"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id = Column(UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    identity_kit_id = Column(UUID(as_uuid=True), ForeignKey("identity_kits.id", ondelete="SET NULL"), nullable=True, index=True)
    topic = Column(Text, nullable=False)
    variation_count = Column(Integer, nullable=False, default=5)
    duration = Column(Float, nullable=False, default=30.0)
    aspect_ratio = Column(String(10), nullable=False, default="9:16")
    style = Column(String(50), nullable=False, default="cinematic")
    lane = Column(String(20), nullable=False, default=CampaignLane.MOTION.value)
    status = Column(String(20), nullable=False, default=CampaignStatus.CREATED.value)
    failure_reason = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
