# Database Schema & Entity Relationships

This document outlines the relational database layout for the AI-Powered Short-Form Video Generation Platform. The database is built on PostgreSQL.

---

## 1. Entity Relationship Diagram (ERD)

```mermaid
erDiagram
    USERS ||--o{ PROJECTS : owns
    USERS ||--o{ API_KEYS : possesses
    USERS ||--o{ SETTINGS : configures
    USERS ||--o{ UPLOADS : performs

    PROJECTS ||--o{ SCENES : contains
    PROJECTS ||--o{ JOBS : schedules
    PROJECTS ||--o{ ASSETS : utilizes
    PROJECTS ||--o{ GENERATED_FILES : creates

    SCENES ||--o{ ASSETS : uses

    JOBS ||--o{ JOB_LOGS : records
    JOBS ||--o{ RENDER_QUEUE : queues
```

---

## 2. Table Specifications

### Users
Stores primary user registration and credential state.
* `id`: `UUID` (PK, default `uuid_generate_v4()`)
* `email`: `VARCHAR(255)` (Unique, Indexed)
* `hashed_password`: `VARCHAR(255)` (NotNull)
* `is_active`: `BOOLEAN` (default `true`)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Projects
Tracks metadata settings for individual short-form video generation workspaces.
* `id`: `UUID` (PK)
* `user_id`: `UUID` (FK -> `users.id`, Indexed)
* `title`: `VARCHAR(100)` (NotNull)
* `script`: `TEXT` (NotNull)
* `duration`: `DOUBLE PRECISION` (NotNull)
* `aspect_ratio`: `VARCHAR(10)` (NotNull) # 9:16, 16:9, 1:1
* `style`: `VARCHAR(50)` (NotNull)
* `status`: `VARCHAR(20)` (NotNull) # DRAFT, PLANNING, GENERATING, RENDERED, FAILED
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)
* `updated_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Scenes
Stores detailed prompts, narration parts, and individual rendering outputs for each segment of the script.
* `id`: `UUID` (PK)
* `project_id`: `UUID` (FK -> `projects.id`, Indexed, CascadeDelete)
* `scene_index`: `INTEGER` (NotNull)
* `narration_text`: `TEXT` (NotNull)
* `visual_description`: `TEXT` (NotNull)
* `visual_prompt`: `TEXT` (Nullable)
* `subtitle_overlay`: `VARCHAR(255)` (Nullable)
* `voiceover_url`: `VARCHAR(512)` (Nullable)
* `video_url`: `VARCHAR(512)` (Nullable)
* `image_url`: `VARCHAR(512)` (Nullable)
* `status`: `VARCHAR(20)` (NotNull) # PENDING, GENERATING, COMPLETED, FAILED
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Jobs
Tracks background task progress, correlation tokens, and error reports.
* `id`: `UUID` (PK)
* `project_id`: `UUID` (FK -> `projects.id`, Indexed)
* `celery_task_id`: `VARCHAR(255)` (Nullable, Indexed)
* `status`: `VARCHAR(20)` (NotNull) # PENDING, RUNNING, COMPLETED, FAILED
* `error_message`: `TEXT` (Nullable)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)
* `updated_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Assets
Stores records for files referenced in individual scenes (e.g. keyframes, overlays, SFX clips).
* `id`: `UUID` (PK)
* `project_id`: `UUID` (FK -> `projects.id`, Indexed)
* `scene_id`: `UUID` (FK -> `scenes.id`, Nullable, Indexed)
* `file_path`: `VARCHAR(512)` (NotNull)
* `file_type`: `VARCHAR(50)` (NotNull) # IMAGE, VIDEO, AUDIO, SUBTITLE
* `size_bytes`: `BIGINT` (NotNull)
* `content_type`: `VARCHAR(100)` (NotNull)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Generated Files
Stores final rendered outputs or full compilation segments.
* `id`: `UUID` (PK)
* `project_id`: `UUID` (FK -> `projects.id`, Indexed)
* `file_path`: `VARCHAR(512)` (NotNull)
* `file_type`: `VARCHAR(50)` (NotNull) # FINAL_VIDEO, TRAILER
* `url`: `VARCHAR(512)` (NotNull)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Uploads
Tracks user-uploaded overlays, background audios, and custom fonts.
* `id`: `UUID` (PK)
* `user_id`: `UUID` (FK -> `users.id`, Indexed)
* `file_name`: `VARCHAR(255)` (NotNull)
* `file_path`: `VARCHAR(512)` (NotNull)
* `content_type`: `VARCHAR(100)` (NotNull)
* `size_bytes`: `BIGINT` (NotNull)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### API Keys
Manages developer tokens for accessing API routes.
* `id`: `UUID` (PK)
* `user_id`: `UUID` (FK -> `users.id`, Indexed)
* `key_hash`: `VARCHAR(64)` (NotNull, Indexed)
* `name`: `VARCHAR(100)` (NotNull)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)
* `expires_at`: `TIMESTAMP WITH TIME ZONE` (Nullable)

### Settings
Stores user-scoped preference defaults.
* `id`: `UUID` (PK)
* `user_id`: `UUID` (FK -> `users.id`, Unique)
* `default_aspect_ratio`: `VARCHAR(10)` (default `'9:16'`)
* `default_style`: `VARCHAR(50)` (default `'cinematic'`)
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Job Logs
Stores detailed, line-by-line runtime messages during Celery executions.
* `id`: `UUID` (PK)
* `job_id`: `UUID` (FK -> `jobs.id`, Indexed, CascadeDelete)
* `message`: `TEXT` (NotNull)
* `log_level`: `VARCHAR(10)` (NotNull) # DEBUG, INFO, WARNING, ERROR
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Worker Status
Tracks health reports and active task densities across worker nodes.
* `id`: `UUID` (PK)
* `worker_name`: `VARCHAR(100)` (Unique)
* `active_tasks_count`: `INTEGER` (default `0`)
* `status`: `VARCHAR(20)` (NotNull) # ONLINE, OFFLINE, BUSY
* `updated_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Render Queue
Coordinates execution order for video compiling jobs.
* `id`: `UUID` (PK)
* `job_id`: `UUID` (FK -> `jobs.id`, Indexed)
* `priority`: `INTEGER` (default `0`)
* `status`: `VARCHAR(20)` (NotNull) # QUEUED, PROCESSING, FINISHED
* `created_at`: `TIMESTAMP WITH TIME ZONE` (default `NOW()`)

### Cache
Stores transient values (mocked or Redis integrated).
* `key`: `VARCHAR(255)` (PK)
* `value`: `TEXT` (NotNull)
* `expires_at`: `TIMESTAMP WITH TIME ZONE` (NotNull, Indexed)
