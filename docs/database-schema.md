# Database Schema & Entity Relationships

This document outlines the relational database layout for the AI-Powered Short-Form Video Generation Platform. The database is built on PostgreSQL.

---

## 1. Entity Relationship Diagram (ERD)

```mermaid
erDiagram
    USERS ||--o{ WORKSPACE_MEMBERSHIPS : member_of
    ORGANIZATIONS ||--o{ WORKSPACES : owns
    WORKSPACES ||--o{ WORKSPACE_MEMBERSHIPS : contains
    WORKSPACES ||--o{ PROJECTS : groups
    WORKSPACES ||--o{ JOBS : groups
    WORKSPACES ||--o{ API_KEYS : authorizes
    
    USERS ||--o{ PROJECTS : owns
    USERS ||--o{ UPLOADS : performs
    USERS ||--o{ SETTINGS : configures

    PROJECTS ||--o{ SCENES : contains
    PROJECTS ||--o{ JOBS : schedules
    PROJECTS ||--o{ ASSETS : utilizes
    PROJECTS ||--o{ GENERATED_FILES : creates

    JOBS ||--o{ SCENES : sequences
    JOBS ||--o{ RESEARCH_ARTIFACTS : produces
    JOBS ||--o{ GENERATED_ASSETS : produces
    JOBS ||--o{ COST_LEDGERS : charges
    JOBS ||--o{ JOB_STATUS_HISTORIES : tracks
    JOBS ||--o{ JOB_LOGS : records
    JOBS ||--o{ RENDER_QUEUE : queues

    SCENES ||--o{ RESEARCH_ARTIFACTS : references
    SCENES ||--o{ GENERATED_ASSETS : contains
    SCENES ||--o{ ASSETS : uses
```

---

## 2. Table Specifications

### Users
Stores primary user registration and credential state.
* `id`: `UUID` (PK)
* `email`: `VARCHAR(255)` (Unique, Indexed)
* `hashed_password`: `VARCHAR(255)` (NotNull)
* `is_active`: `BOOLEAN` (default `true`)
* `is_deleted`: `BOOLEAN` (default `false`)
* `deleted_at`: `TIMESTAMP WITH TIME ZONE` (Nullable)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)
* `updated_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Organizations
Groups workspaces under a single business billing client entity.
* `id`: `UUID` (PK)
* `name`: `VARCHAR(100)` (NotNull)
* `is_deleted`: `BOOLEAN` (default `false`)
* `deleted_at`: `TIMESTAMP WITH TIME ZONE` (Nullable)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)
* `updated_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Workspaces
Provides multi-tenant partition boundaries. All projects, jobs, and api keys belong to a workspace.
* `id`: `UUID` (PK)
* `organization_id`: `UUID` (FK -> `organizations.id`, Indexed, CascadeDelete)
* `name`: `VARCHAR(100)` (NotNull)
* `is_deleted`: `BOOLEAN` (default `false`)
* `deleted_at`: `TIMESTAMP WITH TIME ZONE` (Nullable)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)
* `updated_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Workspace Memberships
Maps user roles within workspaces.
* `id`: `UUID` (PK)
* `workspace_id`: `UUID` (FK -> `workspaces.id`, Indexed, CascadeDelete)
* `user_id`: `UUID` (FK -> `users.id`, Indexed, CascadeDelete)
* `role`: `VARCHAR(50)` (NotNull, enum: `owner`, `admin`, `member`)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)
* `updated_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Projects
Tracks metadata settings for individual short-form video generation workspaces.
* `id`: `UUID` (PK)
* `user_id`: `UUID` (FK -> `users.id`, Indexed)
* `workspace_id`: `UUID` (FK -> `workspaces.id`, Indexed, CascadeDelete)
* `title`: `VARCHAR(100)` (NotNull)
* `script`: `TEXT` (NotNull)
* `duration`: `DOUBLE PRECISION` (NotNull)
* `aspect_ratio`: `VARCHAR(10)` (NotNull) # 9:16, 16:9, 1:1
* `style`: `VARCHAR(50)` (NotNull)
* `status`: `VARCHAR(20)` (NotNull) # DRAFT, PLANNING, GENERATING, RENDERED, FAILED
* `is_deleted`: `BOOLEAN` (default `false`)
* `deleted_at`: `TIMESTAMP WITH TIME ZONE` (Nullable)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)
* `updated_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Jobs
Tracks background task progress, correlation tokens, and capacity gates.
* `id`: `UUID` (PK)
* `project_id`: `UUID` (FK -> `projects.id`, Indexed, CascadeDelete)
* `workspace_id`: `UUID` (FK -> `workspaces.id`, Indexed, CascadeDelete)
* `celery_task_id`: `VARCHAR(255)` (Nullable, Indexed)
* `status`: `VARCHAR(50)` (NotNull, enum: `JobStatus` rules)
* `queued_reason`: `VARCHAR(100)` (Nullable, e.g., `capacity_limited`)
* `failure_stage`: `VARCHAR(50)` (Nullable, state name where failure occurred)
* `failure_reason`: `VARCHAR(255)` (Nullable, structured error code)
* `error_message`: `TEXT` (Nullable, raw traceback)
* `is_deleted`: `BOOLEAN` (default `false`)
* `deleted_at`: `TIMESTAMP WITH TIME ZONE` (Nullable)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)
* `updated_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Scenes
Stores segment breakdowns of scripts and timelines.
* `id`: `UUID` (PK)
* `project_id`: `UUID` (FK -> `projects.id`, Indexed, CascadeDelete)
* `job_id`: `UUID` (FK -> `jobs.id`, Nullable, Indexed, SetNull)
* `scene_index`: `INTEGER` (NotNull, sequence position)
* `scene_type`: `VARCHAR(50)` (NotNull, enum: `hook`, `body`, `cta`)
* `script_excerpt`: `TEXT` (Nullable)
* `narration_text`: `TEXT` (Nullable)
* `visual_description`: `TEXT` (Nullable)
* `visual_prompt`: `TEXT` (Nullable)
* `subtitle_overlay`: `VARCHAR(255)` (Nullable)
* `voiceover_url`: `VARCHAR(512)` (Nullable)
* `video_url`: `VARCHAR(512)` (Nullable)
* `image_url`: `VARCHAR(512)` (Nullable)
* `status`: `VARCHAR(50)` (NotNull, enum: `planned`, `asset_pending`, `asset_ready`)
* `duration_seconds`: `DOUBLE PRECISION` (Nullable)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Scene Prompts
Stores detailed, schema-validated visual prompt and style configuration values for each scene.
* `id`: `UUID` (PK)
* `scene_id`: `UUID` (FK -> `scenes.id`, Indexed, Unique, CascadeDelete)
* `visual_prompt`: `TEXT` (NotNull)
* `camera_notes`: `TEXT` (Nullable)
* `style_notes`: `TEXT` (Nullable)
* `duration_seconds`: `DOUBLE PRECISION` (NotNull)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Scene Prompt Artifacts
Association table mapping scene prompts to the underlying research artifacts they are grounded in.
* `scene_prompt_id`: `UUID` (FK -> `scene_prompts.id`, CascadeDelete)
* `research_artifact_id`: `UUID` (FK -> `research_artifacts.id`, CascadeDelete)
* Primary Key constraint over `(scene_prompt_id, research_artifact_id)`

### Job Status Histories
Stores explicit audit trails for state machine status transitions.
* `id`: `UUID` (PK)
* `job_id`: `UUID` (FK -> `jobs.id`, Indexed, CascadeDelete)
* `from_status`: `VARCHAR(50)` (NotNull)
* `to_status`: `VARCHAR(50)` (NotNull)
* `reason`: `TEXT` (Nullable)
* `worker_name`: `VARCHAR(100)` (Nullable)
* `timestamp`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Research Artifacts
Tracks scraped content, facts, and licenses to ensure copyright compliance.
* `id`: `UUID` (PK)
* `job_id`: `UUID` (FK -> `jobs.id`, Indexed, CascadeDelete)
* `scene_id`: `UUID` (FK -> `scenes.id`, Nullable, Indexed, SetNull)
* `artifact_type`: `VARCHAR(50)` (NotNull, enum: `image`, `video_clip`, `fact`, `statistic`, `reference_url`)
* `source_url`: `VARCHAR(1024)` (Nullable)
* `source_type`: `VARCHAR(50)` (NotNull, enum: `stock_licensed`, `web_scraped`, `generated`, `user_uploaded`)
* `license_status`: `VARCHAR(50)` (NotNull, enum: `unknown`, `licensed`, `public_domain`, `fair_use_claimed`, `restricted`)
* `content_hash`: `VARCHAR(64)` (Nullable, Indexed)
* `cached_until`: `TIMESTAMP WITH TIME ZONE` (Nullable)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Generated Assets
Tracks individual media assets produced by AI inference models.
* `id`: `UUID` (PK)
* `job_id`: `UUID` (FK -> `jobs.id`, Indexed, CascadeDelete)
* `scene_id`: `UUID` (FK -> `scenes.id`, Nullable, Indexed, SetNull)
* `asset_type`: `VARCHAR(50)` (NotNull, enum: `image`, `video_clip`, `voiceover`, `music`, `subtitle_file`)
* `generator_name`: `VARCHAR(100)` (NotNull, model identifier)
* `storage_path`: `VARCHAR(512)` (NotNull, key path in storage provider)
* `generation_cost`: `NUMERIC(10, 4)` (Nullable)
* `status`: `VARCHAR(50)` (NotNull, enum: `pending`, `generated`, `failed`)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Cost Ledgers
Enables detailed capacity cost tracking.
* `id`: `UUID` (PK)
* `job_id`: `UUID` (FK -> `jobs.id`, Indexed, CascadeDelete)
* `stage`: `VARCHAR(50)` (NotNull, enum: `research`, `planning`, `image_gen`, `video_gen`, `voice_gen`, `music_gen`, `render`)
* `estimated_cost`: `NUMERIC(10, 4)` (NotNull)
* `actual_cost`: `NUMERIC(10, 4)` (Nullable)
* `unit`: `VARCHAR(50)` (NotNull, e.g. `gpu_seconds`, `tokens`)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Worker Capacities
Gates job submission to enforce queue throughput capacities.
* `id`: `UUID` (PK)
* `queue_name`: `VARCHAR(100)` (Unique)
* `max_concurrent_jobs`: `INTEGER` (NotNull, default `5`)
* `max_jobs_per_day`: `INTEGER` (NotNull, default `250`)
* `current_in_flight_count`: `INTEGER` (NotNull, default `0`)
* `updated_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### API Keys
Manages developer tokens for accessing programmatic API endpoints.
* `id`: `UUID` (PK)
* `user_id`: `UUID` (FK -> `users.id`, Indexed, CascadeDelete)
* `workspace_id`: `UUID` (FK -> `workspaces.id`, Indexed, CascadeDelete)
* `key_hash`: `VARCHAR(64)` (NotNull, Indexed)
* `name`: `VARCHAR(100)` (NotNull)
* `is_deleted`: `BOOLEAN` (default `false`)
* `deleted_at`: `TIMESTAMP WITH TIME ZONE` (Nullable)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)
* `expires_at`: `TIMESTAMP WITH TIME ZONE` (Nullable)

### Assets
Stores records for user-associated resource files.
* `id`: `UUID` (PK)
* `project_id`: `UUID` (FK -> `projects.id`, Indexed, CascadeDelete)
* `scene_id`: `UUID` (FK -> `scenes.id`, Nullable, Indexed, SetNull)
* `file_path`: `VARCHAR(512)` (NotNull)
* `file_type`: `VARCHAR(50)` (NotNull) # IMAGE, VIDEO, AUDIO, SUBTITLE
* `size_bytes`: `BIGINT` (NotNull)
* `content_type`: `VARCHAR(100)` (NotNull)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Generated Files
Stores final rendered MP4 files.
* `id`: `UUID` (PK)
* `project_id`: `UUID` (FK -> `projects.id`, Indexed, CascadeDelete)
* `file_path`: `VARCHAR(512)` (NotNull)
* `file_type`: `VARCHAR(50)` (NotNull) # FINAL_VIDEO, TRAILER
* `url`: `VARCHAR(512)` (NotNull)
* `is_deleted`: `BOOLEAN` (default `false`)
* `deleted_at`: `TIMESTAMP WITH TIME ZONE` (Nullable)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Uploads
Tracks raw user file uploads.
* `id`: `UUID` (PK)
* `user_id`: `UUID` (FK -> `users.id`, Indexed, CascadeDelete)
* `file_name`: `VARCHAR(255)` (NotNull)
* `file_path`: `VARCHAR(512)` (NotNull)
* `content_type`: `VARCHAR(100)` (NotNull)
* `size_bytes`: `BIGINT` (NotNull)
* `is_deleted`: `BOOLEAN` (default `false`)
* `deleted_at`: `TIMESTAMP WITH TIME ZONE` (Nullable)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Settings
Stores user layout style and aspect ratio defaults.
* `id`: `UUID` (PK)
* `user_id`: `UUID` (FK -> `users.id`, Unique, CascadeDelete)
* `default_aspect_ratio`: `VARCHAR(10)` (default `'9:16'`)
* `default_style`: `VARCHAR(50)` (default `'cinematic'`)
* `updated_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Job Logs
Tracks Celery worker console outputs.
* `id`: `UUID` (PK)
* `job_id`: `UUID` (FK -> `jobs.id`, Indexed, CascadeDelete)
* `message`: `TEXT` (NotNull)
* `log_level`: `VARCHAR(10)` (NotNull)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Worker Status
Monitors dynamic health of compute nodes.
* `id`: `UUID` (PK)
* `worker_name`: `VARCHAR(100)` (Unique)
* `active_tasks_count`: `INTEGER` (default `0`)
* `status`: `VARCHAR(20)` (NotNull)
* `updated_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Render Queue
Coordinates execution order for video compiling jobs.
* `id`: `UUID` (PK)
* `job_id`: `UUID` (FK -> `jobs.id`, Indexed, CascadeDelete)
* `priority`: `INTEGER` (default `0`)
* `status`: `VARCHAR(20)` (NotNull)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)
