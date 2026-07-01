import uuid
from enum import Enum
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, Boolean, Enum as SQLEnum, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from backend.app.models.base import Base

class JobStatus(str, Enum):
    CREATED = "created"
    QUEUED = "queued"
    RESEARCHING = "researching"
    RESEARCH_COMPLETE = "research_complete"
    PLANNING = "planning"
    PLANNING_COMPLETE = "planning_complete"
    GENERATING_ASSETS = "generating_assets"
    ASSETS_COMPLETE = "assets_complete"
    RENDERING = "rendering"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Job(Base):
    __tablename__ = "jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id = Column(UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    celery_task_id = Column(String(255), nullable=True, index=True)
    status = Column(SQLEnum(JobStatus, name="job_status_enum"), default=JobStatus.CREATED, nullable=False)
    queued_reason = Column(String(100), nullable=True)  # captures admission delay reason (e.g. capacity_limited)
    failure_stage = Column(String(50), nullable=True)  # Name of state where failure occurred
    failure_reason = Column(String(255), nullable=True)  # Structured failure reason

    error_message = Column(Text, nullable=True)  # Raw stack trace on failure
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
    project = relationship("Project", back_populates="jobs")
    workspace = relationship("Workspace")
    job_logs = relationship("JobLog", back_populates="job", cascade="all, delete-orphan")
    render_queue = relationship("RenderQueue", back_populates="job", uselist=False, cascade="all, delete-orphan")
    scenes = relationship("Scene", back_populates="job")
    research_artifacts = relationship("ResearchArtifact", back_populates="job", cascade="all, delete-orphan")
    generated_assets = relationship("GeneratedAsset", back_populates="job", cascade="all, delete-orphan")
    cost_ledgers = relationship("CostLedger", back_populates="job", cascade="all, delete-orphan")
    status_histories = relationship("JobStatusHistory", back_populates="job", cascade="all, delete-orphan")


class JobStatusHistory(Base):
    __tablename__ = "job_status_histories"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    from_status = Column(SQLEnum(JobStatus, name="job_status_history_from_enum"), nullable=False)
    to_status = Column(SQLEnum(JobStatus, name="job_status_history_to_enum"), nullable=False)
    reason = Column(Text, nullable=True)
    worker_name = Column(String(100), nullable=True)
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    stage_metadata = Column(JSON, nullable=True)

    # Relationships
    job = relationship("Job", back_populates="status_histories")


class JobLog(Base):
    __tablename__ = "job_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    message = Column(Text, nullable=False)
    log_level = Column(String(10), default="INFO", nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    job = relationship("Job", back_populates="job_logs")


class WorkerCapacity(Base):
    __tablename__ = "worker_capacities"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    queue_name = Column(String(100), unique=True, nullable=False)
    max_concurrent_jobs = Column(Integer, default=5, nullable=False)
    max_jobs_per_day = Column(Integer, default=250, nullable=False)
    current_in_flight_count = Column(Integer, default=0, nullable=False)
    updated_at = Column(
        DateTime(timezone=True), 
        default=lambda: datetime.now(timezone.utc), 
        onupdate=lambda: datetime.now(timezone.utc), 
        nullable=False
    )


class RenderQueue(Base):
    __tablename__ = "render_queues"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    priority = Column(Integer, default=0, nullable=False)
    status = Column(String(20), default="QUEUED", nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    job = relationship("Job", back_populates="render_queue")


class WorkerStatus(Base):
    __tablename__ = "worker_statuses"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    worker_name = Column(String(100), unique=True, nullable=False)
    active_tasks_count = Column(Integer, default=0, nullable=False)
    status = Column(String(20), default="ONLINE", nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)
