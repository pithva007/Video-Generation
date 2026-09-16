import uuid
from enum import Enum
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text, BigInteger, Boolean, Numeric, JSON, Enum as SQLEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from backend.app.models.base import Base

# --- Enums ---

class SceneType(str, Enum):
    HOOK = "hook"
    BODY = "body"
    CTA = "cta"


class SceneStatus(str, Enum):
    PLANNED = "planned"
    ASSET_PENDING = "asset_pending"
    ASSET_READY = "asset_ready"


class ArtifactType(str, Enum):
    IMAGE = "image"
    VIDEO_CLIP = "video_clip"
    FACT = "fact"
    STATISTIC = "statistic"
    REFERENCE_URL = "reference_url"


class SourceType(str, Enum):
    STOCK_LICENSED = "stock_licensed"
    WEB_SCRAPED = "web_scraped"
    GENERATED = "generated"
    USER_UPLOADED = "user_uploaded"


class LicenseStatus(str, Enum):
    UNKNOWN = "unknown"
    LICENSED = "licensed"
    PUBLIC_DOMAIN = "public_domain"
    FAIR_USE_CLAIMED = "fair_use_claimed"
    RESTRICTED = "restricted"


class AssetType(str, Enum):
    IMAGE = "image"
    VIDEO_CLIP = "video_clip"
    VOICEOVER = "voiceover"
    MUSIC = "music"
    SUBTITLE_FILE = "subtitle_file"


class AssetStatus(str, Enum):
    PENDING = "pending"
    GENERATED = "generated"
    FAILED = "failed"


class CostStage(str, Enum):
    RESEARCH = "research"
    PLANNING = "planning"
    IMAGE_GEN = "image_gen"
    VIDEO_GEN = "video_gen"
    # Backwards-compatible alias for rows and integrations written before the
    # enum member followed the project's uppercase convention.
    video_gen = VIDEO_GEN
    VOICE_GEN = "voice_gen"
    MUSIC_GEN = "music_gen"
    RENDER = "render"

# --- Models ---

class Project(Base):
    __tablename__ = "projects"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id = Column(UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(100), nullable=False)
    script = Column(Text, nullable=False)
    duration = Column(Float, nullable=False)
    aspect_ratio = Column(String(10), nullable=False)
    style = Column(String(50), nullable=False)
    campaign_id = Column(UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True, index=True)
    identity_kit_id = Column(UUID(as_uuid=True), ForeignKey("identity_kits.id", ondelete="SET NULL"), nullable=True, index=True)
    hook_label = Column(String(100), nullable=True)
    # Lets ONE proven video be re-rendered on an expensive lane without dragging its
    # whole campaign along. This is the "draft cheap, promote winners" pivot: fan out
    # 500 variations on the free Ken Burns lane, find the 3 whose hooks actually hold
    # attention, and spend Kling money only on those. Overrides Campaign.lane.
    lane_override = Column(String(20), nullable=True)
    status = Column(String(20), default="DRAFT", nullable=False)
    is_deleted = Column(Boolean, default=False, nullable=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True), 
        default=lambda: datetime.now(timezone.utc), 
        onupdate=lambda: datetime.now(timezone.utc), 
        nullable=False
    )

    # Relationships
    user = relationship("User", back_populates="projects")
    workspace = relationship("Workspace", back_populates="projects")
    scenes = relationship("Scene", back_populates="project", cascade="all, delete-orphan")
    jobs = relationship("Job", back_populates="project", cascade="all, delete-orphan")
    assets = relationship("Asset", back_populates="project", cascade="all, delete-orphan")
    generated_files = relationship("GeneratedFile", back_populates="project", cascade="all, delete-orphan")


class Scene(Base):
    __tablename__ = "scenes"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True, index=True)
    scene_index = Column(Integer, nullable=False)  # sequence_index
    scene_type = Column(SQLEnum(SceneType, name="scene_type_enum"), default=SceneType.BODY, nullable=False)
    script_excerpt = Column(Text, nullable=True)
    narration_text = Column(Text, nullable=True)
    visual_description = Column(Text, nullable=True)
    visual_prompt = Column(Text, nullable=True)
    subtitle_overlay = Column(String(255), nullable=True)
    voiceover_url = Column(String(512), nullable=True)
    video_url = Column(String(512), nullable=True)
    image_url = Column(String(512), nullable=True)
    status = Column(SQLEnum(SceneStatus, name="scene_status_enum"), default=SceneStatus.PLANNED, nullable=False)
    duration_seconds = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    project = relationship("Project", back_populates="scenes")
    assets = relationship("Asset", back_populates="scene")
    job = relationship("Job", back_populates="scenes")
    research_artifacts = relationship("ResearchArtifact", back_populates="scene", cascade="all, delete-orphan")
    generated_assets = relationship("GeneratedAsset", back_populates="scene", cascade="all, delete-orphan")
    scene_prompt = relationship("ScenePrompt", uselist=False, back_populates="scene", cascade="all, delete-orphan")


from sqlalchemy import Table

scene_prompt_artifacts = Table(
    "scene_prompt_artifacts",
    Base.metadata,
    Column("scene_prompt_id", UUID(as_uuid=True), ForeignKey("scene_prompts.id", ondelete="CASCADE"), primary_key=True),
    Column("research_artifact_id", UUID(as_uuid=True), ForeignKey("research_artifacts.id", ondelete="CASCADE"), primary_key=True),
)


class ScenePrompt(Base):
    __tablename__ = "scene_prompts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scene_id = Column(UUID(as_uuid=True), ForeignKey("scenes.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    visual_prompt = Column(Text, nullable=False)
    camera_notes = Column(Text, nullable=True)
    style_notes = Column(Text, nullable=True)

    # One prompt cannot serve both a diffusion model and a video model. The image model
    # ignores motion verbs; the video model gains nothing from lens jargon; and asking
    # either for text or UI produces garbled pseudo-lettering that reads as "AI slop"
    # instantly. So the scene concept is decomposed into three artifacts that each go to
    # exactly one consumer, and the digital elements are composited afterwards where they
    # can be crisp. Nullable: scenes planned before this existed still render off
    # visual_prompt, and the decomposition stage is opt-in.
    image_prompt = Column(Text, nullable=True)  # photoreal STILL only — no motion, no text
    video_prompt = Column(Text, nullable=True)  # motion/camera only
    overlay_instructions = Column(JSON, nullable=True)  # list[str] composited post-render
    duration_seconds = Column(Float, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    scene = relationship("Scene", back_populates="scene_prompt")
    research_artifacts = relationship(
        "ResearchArtifact",
        secondary=scene_prompt_artifacts,
        backref="scene_prompts"
    )


class ResearchArtifact(Base):
    __tablename__ = "research_artifacts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    scene_id = Column(UUID(as_uuid=True), ForeignKey("scenes.id", ondelete="SET NULL"), nullable=True, index=True)
    artifact_type = Column(SQLEnum(ArtifactType, name="artifact_type_enum"), nullable=False)
    source_url = Column(String(1024), nullable=True)
    source_type = Column(SQLEnum(SourceType, name="source_type_enum"), default=SourceType.WEB_SCRAPED, nullable=False)
    license_status = Column(SQLEnum(LicenseStatus, name="license_status_enum"), default=LicenseStatus.UNKNOWN, nullable=False)
    content_hash = Column(String(64), nullable=True, index=True)
    cached_until = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    job = relationship("Job", back_populates="research_artifacts")
    scene = relationship("Scene", back_populates="research_artifacts")


class GeneratedAsset(Base):
    __tablename__ = "generated_assets"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    scene_id = Column(UUID(as_uuid=True), ForeignKey("scenes.id", ondelete="SET NULL"), nullable=True, index=True)
    asset_type = Column(SQLEnum(AssetType, name="asset_type_enum"), nullable=False)
    generator_name = Column(String(100), nullable=False)
    storage_path = Column(String(512), nullable=False)
    generation_cost = Column(Numeric(10, 4), nullable=True)
    status = Column(SQLEnum(AssetStatus, name="asset_status_enum"), default=AssetStatus.PENDING, nullable=False)
    # Real per-word timings from the TTS engine, on VOICEOVER assets. The synthesizer
    # knows exactly where it placed each word; without persisting that, the renderer
    # can only space words uniformly across the clip, which visibly desyncs captions
    # from the speech (a long word gets the same screen time as "a").
    # Shape: [{"word": str, "start_time": float, "end_time": float}, ...]
    word_timestamps = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    job = relationship("Job", back_populates="generated_assets")
    scene = relationship("Scene", back_populates="generated_assets")


class CostLedger(Base):
    __tablename__ = "cost_ledgers"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    stage = Column(SQLEnum(CostStage, name="cost_stage_enum"), nullable=False)
    estimated_cost = Column(Numeric(10, 4), nullable=False)
    actual_cost = Column(Numeric(10, 4), nullable=True)
    cache_type = Column(String(50), nullable=True)
    unit = Column(String(50), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    job = relationship("Job", back_populates="cost_ledgers")


class Asset(Base):
    __tablename__ = "assets"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    scene_id = Column(UUID(as_uuid=True), ForeignKey("scenes.id", ondelete="SET NULL"), nullable=True, index=True)
    file_path = Column(String(512), nullable=False)
    file_type = Column(String(50), nullable=False)  # IMAGE, VIDEO, AUDIO, SUBTITLE
    size_bytes = Column(BigInteger, nullable=False)
    content_type = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    project = relationship("Project", back_populates="assets")
    scene = relationship("Scene", back_populates="assets")


class GeneratedFile(Base):
    __tablename__ = "generated_files"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    file_path = Column(String(512), nullable=False)
    file_type = Column(String(50), nullable=False)  # FINAL_VIDEO, TRAILER
    url = Column(String(512), nullable=False)
    is_deleted = Column(Boolean, default=False, nullable=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    project = relationship("Project", back_populates="generated_files")


class Upload(Base):
    __tablename__ = "uploads"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    file_name = Column(String(255), nullable=False)
    file_path = Column(String(512), nullable=False)
    content_type = Column(String(100), nullable=False)
    size_bytes = Column(BigInteger, nullable=False)
    is_deleted = Column(Boolean, default=False, nullable=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    user = relationship("User", back_populates="uploads")
