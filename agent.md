# Engineering Guide & AI Systems Architecture: Agent.md

This document serves as the permanent system architecture reference, engineering guide, and coding standard for the AI-Powered Short-Form Video Generation Platform. All future code contributions, architectural expansions, and AI model integrations must strictly adhere to the patterns, constraints, and principles defined herein.

---

## 1. Project Vision

The platform is designed to automate the end-to-end production of professional, high-fidelity short-form videos (e.g., TikToks, YouTube Shorts, Reels) from a single user input: a **Title** and a **Script**.

The system must automatically handle:
1. **Semantic Analysis & Research**: Expanding the script with visual and auditory context.
2. **Multi-Modal Scene Planning**: Breaking the script into discrete scenes, generating visual prompts, voiceover text, subtitles, sound effects, and background music descriptions.
3. **Multi-Modal Content Generation**: Orchestrating AI models for image generation, video generation, text-to-speech, and music/SFX synthesis.
4. **Rendering & Compositing**: Assembling visual assets, audio tracks, and dynamic subtitles into a cohesive high-performance MP4 file using sub-pixel rendering and precise timing.

To support scaling to hundreds of videos per day with complex, heavy, non-deterministic AI generation jobs, the backend is built on **asynchronous execution queues**, **dependency injection**, and **strict interface-adapter separation**.

---

## 2. Overall Architecture

The platform uses a decoupled monorepo structure separating the API gateway, distributed worker tasks, UI frontend, and local/remote object storage.

```mermaid
graph TD
    Client[Next.js Web App] -->|HTTPS / WSS| Gateway[FastAPI API Gateway]
    Gateway -->|Read/Write| DB[(PostgreSQL DB)]
    Gateway -->|Trigger Job| Queue[Redis Broker / Celery Queue]
    
    subgraph Celery Workers
        PlanningWorker[Planning Worker]
        ResearchWorker[Research Worker]
        VideoWorker[Video/Image Worker]
        AudioWorker[Speech/Music Worker]
        RenderWorker[FFmpeg Render Worker]
        CleanupWorker[Cleanup Worker]
    end
    
    Queue --> PlanningWorker
    Queue --> ResearchWorker
    Queue --> VideoWorker
    Queue --> AudioWorker
    Queue --> RenderWorker
    Queue --> CleanupWorker
    
    CeleryWorkers[Celery Workers] -->|Read/Write| DB
    CeleryWorkers -->|Read/Write| Storage[S3 Compatible Object Storage]
    Gateway -->|Read/Write| Storage
```

### Components
1. **Next.js Web App**: Interactive client dashboard for viewing projects, initiating generation jobs, editing generated timelines, and downloading finished videos.
2. **FastAPI Gateway**: Thin REST API validating inputs, managing user state, authentication, project metadata, and job statuses.
3. **Celery Worker Pool**: Distributed task workers with specialized GPU/CPU assignments executing atomic generation steps.
4. **PostgreSQL**: Relational database storing structured metadata, state tables, audit trails, and relation maps.
5. **Redis**: In-memory broker for Celery queues, rate limiting, and real-time status caching.
6. **S3 Compatible Storage (MinIO / AWS S3)**: Single source of truth for raw assets, intermediate renders, audio files, and final compiled videos.

---

## 3. Core Coding Principles

### SOLID Design
* **Single Responsibility Principle (SRP)**: Each class must execute exactly one part of the business process. A service handles orchestration; an adapter handles raw API communication; a database model handles data structures.
* **Open/Closed Principle (OCP)**: Code must be open for extension but closed for modification. Changing a model vendor (e.g., from FLUX to Wan) must require writing a new adapter implementation, NOT modifying the generation service.
* **Liskov Substitution Principle (LSP)**: Any subclass/adapter must be interchangeable with its base class/interface without breaking system stability.
* **Interface Segregation Principle (ISP)**: Clients should not be forced to depend on methods they do not use. Define small, highly cohesion-focused interfaces.
* **Dependency Inversion Principle (DIP)**: High-level modules must not depend on low-level modules. Both must depend on abstractions.

### Dependency Injection
Global states and direct module instantiations are prohibited.
* Use FastAPI's `Depends` for route-level dependency resolution.
* Use Python's constructor injection (`__init__`) for services, workers, and providers.
* Database sessions (`SessionLocal`) must be injected per request or task, managed via context managers (`with get_db() as db:`).

```python
# Injection Example
class ProjectService:
    def __init__(self, db: Session, storage: StorageProvider, llm: LLMProvider):
        self.db = db
        self.storage = storage
        self.llm = llm
```

---

## 4. Service Boundaries & Modular Architecture

To prevent the backend from degenerating into a distributed monolith, services must interact only through **Interfaces** and **Message Queues**. 

1. **High-Level Services** (e.g., `VideoService`) must never directly call third-party APIs (e.g., OpenAI, Replicate).
2. All multi-modal AI interactions must use the **Adapter Pattern**. They are routed through `providers/` implementing a standardized interface.
3. Data transferred between services must be typed using **Pydantic Schemas** rather than raw dictionaries or SQLAlchemy entities.

---

## 5. Adapter Pattern Requirements

All external integrations (AI generation models, storage services, research providers) must implement a strict abstract base class (ABC) interface.

```python
from abc import ABC, abstractmethod
from pydantic import BaseModel

class VideoGenerationRequest(BaseModel):
    prompt: str
    aspect_ratio: str
    duration_seconds: float
    style: str

class VideoGenerationResponse(BaseModel):
    asset_url: str
    generation_id: str
    latency_seconds: float

class VideoGenerator(ABC):
    @abstractmethod
    async def generate_video(self, request: VideoGenerationRequest) -> VideoGenerationResponse:
        pass
```

### Direct Rule:
No model-specific parameters (e.g., `num_inference_steps` for FLUX, `temperature` for Qwen) may leak into high-level service business logic. Such configurations must remain encapsulated inside the specific provider implementation or resolved via standard configuration schemas.

---

## 6. GPU & Model Management Philosophy

AI models are expensive and resource-constrained. The system must support scaling to multiple GPUs while preventing Out-Of-Memory (OOM) failures.

* **Lazy Model Loading**: Local model instances (if run on-premise) must be loaded into GPU memory only when a task starts and unloaded immediately after execution or managed via a shared model server (e.g., vLLM, Triton Inference Server).
* **Model Server Separation**: Prefer deploying heavy models (Wan, CogVideoX, FLUX) behind dedicated API endpoints (vLLM, Ollama, Replicate, custom HTTP servers) rather than loading weights directly inside the Celery worker process.
* **Worker Affinity**: Celery queues must separate GPU-bound tasks (video generation) from CPU-bound tasks (FFmpeg rendering, text parsing) to prevent resource starvation.

---

## 7. Queue & Retry Philosophy

### Distributed State
Tasks must never pass large binary blobs (e.g., video files) via Redis/RabbitMQ. Instead, save assets to S3 and pass the S3 URI/Object Key.

### Retries & Failures
* **Retryable Failures**: Network timeouts, API rate limits (HTTP 429), temporary model server errors (HTTP 503). Use **exponential backoff with jitter** (`base_delay * 2^attempt + random_jitter`).
* **Non-Retryable Failures**: Content moderation flags, invalid prompt syntax, missing authentication keys, database constraint violations. These must immediately fail the job and transition the job status to `FAILED`.
* **Dead Letter Queue (DLQ)**: Tasks that exhaust retry limits must be placed on a DLQ for administrator review, trigger alerting (e.g., Sentry, Prometheus), and mark the project job state as `FAILED`.

---

## 8. Error Handling Philosophy

* Every endpoint and worker task must execute within a global exception handling wrapper.
* Database operations must use atomic transactions; if a failure occurs, the transaction must be explicitly rolled back (`db.rollback()`).
* **Standard Exception Hierarchy**:
  ```
  AIPlatformException (Base)
  ├── AuthenticationException
  ├── EntityNotFoundException
  ├── ValidationException
  ├── ProviderException (External API failure)
  └── RenderException (FFmpeg assembly failure)
  ```
* Standard HTTP responses for API errors must contain:
  ```json
  {
    "error_code": "RESOURCE_NOT_FOUND",
    "message": "Project with ID proj_01J1XYZ does not exist.",
    "request_id": "req_823d91aa",
    "details": {}
  }
  ```

---

## 9. Logging Philosophy

We mandate **Structured JSON Logging**. Raw print statements or generic non-structured logging are banned.

Each log line must output as a JSON object containing:
```json
{
  "timestamp": "2026-06-30T16:32:01.123Z",
  "log_level": "ERROR",
  "request_id": "req_823d91aa",
  "job_id": "job_01J1ABC",
  "project_id": "proj_01J1XYZ",
  "worker": "video_generator_worker_1",
  "execution_time_ms": 14202,
  "gpu_memory_allocated_bytes": 12884901888,
  "message": "External video API timeout occurred",
  "retry_count": 2,
  "exception": "TimeoutError"
}
```

---

## 10. Performance & Scalability Philosophy

To support generating hundreds of videos daily:
* **Caching**: Cache repetitive prompt summaries, research queries, and sub-assets in Redis.
* **Concurrent Generation**: Execute video scene generations in parallel (using Celery `group` or `chord` constructs) rather than sequentially.
* **Dynamic Resolution Mapping**: Generate assets at target aspect ratios directly instead of scaling in post-production, saving bandwidth and rendering CPU time.
* **Stream Uploads**: Upload generated outputs from providers directly to S3 via streaming multi-part transfers, minimizing memory footprint on workers.

---

## 11. Security Philosophy

* **API Gateway Authentication**: All endpoints except health checks and public assets require standard JWT authentication or valid developer API keys.
* **Secrets Management**: No API keys, passwords, or credentials may exist in code. Use environment variables loaded by Pydantic settings.
* **Content Safety**: Enforce sanitization on prompt inputs. Validate that video styles do not bypass safety configurations.
* **File Upload Validation**: Enforce strict MIME-type and size limits on all incoming files (images, audio overlays) before saving to S3.

---

## 12. Directory & Naming Conventions

### Case & Style
* **Python Code**: PEP 8 compliant. Class names in `PascalCase`, functions/variables in `snake_case`, constants in `UPPER_SNAKE_CASE`.
* **TypeScript/React**: Component files in `PascalCase`, utilities/hooks in `camelCase`.
* **Database Tables**: Pluralized `snake_case` (e.g., `projects`, `job_logs`).
* **Database Columns**: Singular `snake_case` (e.g., `created_at`, `status`).

### Directory Layout (Monorepo)
* `backend/app/`: Primary Python API gateway and worker base.
* `frontend/`: Next.js web application.
* `docs/`: System documentation, flowcharts, schemas.
* `configs/`: General project configs, environment files.
* `scripts/`: Devops, build, database seed files.
* `storage/`: Mock S3 local bucket files (development only).
* `temp/`: Temporary video assembly chunks (local folder ignored by git).
* `prompts/`: Master prompt templates.

---

## 13. Concurrency & Throughput Math (250 Videos/Day)

To support a business-level target SLA of **250 videos/day**, we establish the following computing throughput constraints:

### Production Assumptions
* **Daily Target Volume**: $V = 250$ videos/day.
* **Processing Latency**: $T = 6$ minutes per video (GPU-bound generation pipeline).
* **Daily Total Compute Minutes**: $250 \times 6 = 1500$ GPU minutes/day.
* **Single Worker Max Capacity**: $24 \text{ hours} \times 60 \text{ minutes} = 1440$ compute minutes/day.
* **Minimum Concurrent Workers**: $\text{ceil}(1500 / 1440) = 1.04$ workers at $100\%$ theoretical load.
* **Safety Margin**: Applying a **70% utilization safety buffer** to handle load spikes and scheduling overheads:
  $$\text{Target Workers} = \text{ceil}\left(\frac{1.04}{0.70}\right) = 2 \text{ concurrent worker slots}$$
* **Queue Configuration**: We configure a baseline capacity constraint of **3 concurrent worker execution slots** in the `WorkerCapacity` table for the GPU-bound `queue.video_gen` queue.

### Dedicated Queues Routing Matrix
To achieve hardware isolation and prevent CPU/GPU bottlenecks, tasks are routed to the following dedicated queues:
1. `queue.research`: Web search, scraping, and stock asset pre-warming (CPU/Network-bound).
2. `queue.planning`: LLM scene breakdown and visually-grounded prompt planning (API-bound).
3. `queue.image_gen`: FLUX image generation and the centralized batching queue (GPU/API-bound).
4. `queue.video_gen`: Wan/LTX/CogVideoX video clip generation (Heavy GPU-bound).
5. `queue.voice_gen`: ElevenLabs voiceover generation and subtitle extraction (API/CPU-bound).
6. `queue.render`: FFmpeg timeline compositing, audio mixing, and video rendering (Heavy CPU/IO-bound).

### Phase 9 Optimization Targets & Caching SLA
* **Fuzzy Research Cache**: Uses Redis keyword matching (Jaccard similarity threshold $\ge 0.75$). Anticipates a $\ge 40\%$ reduction in duplicate external Tavily search requests.
* **Planning Cache**: Uses MD5/SHA256 script hashing to re-hydrate scene structure instantly with $0.00$ token cost.
* **Cross-Job Asset Batching**: Gathers FLUX visual requests within a configurable `BATCH_WINDOW_SECONDS` window to deduplicate identical visual generation prompts, reducing FLUX API call volume by $\ge 30\%$.
* **Circuit Breakers**: Activates failure throttling (3 error limit, 30s cool-down, exponential backoff + jitter) on Tavily, Pexels, and Anthropic APIs to shield downstream workers from system cascades.
* **Storage Reclaim**: Runs daily at midnight via Celery Beat, purging files for expired artifacts and cleaning orphaned temp render directories older than 24 hours.

---

## Phase 10 — Production Environment Isolation

The following environment variables are **enforced** per environment. Never share values across environments.

### Production Requirements

| Variable | Required Value | Reason |
|----------|---------------|--------|
| `DEBUG` | `false` | Disables FastAPI debug mode and suppresses stack traces in error responses |
| `ENVIRONMENT` | `production` | Gates HSTS headers, debug detail exposure, and cost logging |
| `STORAGE_SECURE` | `true` | Enforces HTTPS for all MinIO/S3 presigned URL generation |
| `LOG_FORMAT` | `json` | Enables structured JSON logs required by Promtail → Loki pipeline |
| `DATABASE_URL` | Unique per env | dev / staging / prod **never** share a database |

### Environment Separation Policy
- **Development**: `sqlite:///:memory:` (tests), local PostgreSQL, MinIO with `STORAGE_SECURE=false`
- **Staging**: Dedicated staging PostgreSQL instance, real S3 bucket (staging prefix), `DEBUG=false`
- **Production**: Managed PostgreSQL (RDS/CloudSQL), S3 with bucket policies, all secrets from Kubernetes Secret objects

### Security Headers (enforced by middleware in `main.py`)
Every HTTP response includes:
- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `X-XSS-Protection: 1; mode=block`
- `Referrer-Policy: strict-origin-when-cross-origin`
- `Strict-Transport-Security: max-age=31536000; includeSubDomains` *(production only)*
- `Content-Security-Policy: default-src 'self'`

### Rate Limiting
- `POST /api/v1/jobs`: 10 requests/minute per workspace (workspace-ID scoped)
- `POST /api/v1/auth/login`: 5 requests/minute per IP address
- Returns HTTP 429 with `Retry-After: 60` header when exceeded

### Prometheus Metrics (`/metrics`)
Exposes 8 custom metrics (unauthenticated — internal Prometheus scrape only):
- `video_jobs_total{status}` — job lifecycle counter
- `video_jobs_duration_seconds{stage}` — stage duration histogram
- `video_generation_cost_total{stage}` — cost counter in USD
- `cache_hits_total{cache_type}` — research / fuzzy / plan cache hits
- `circuit_breaker_state{provider}` — 0=closed, 1=open, 2=half-open
- `worker_queue_depth{queue_name}` — pending Celery task depth per queue
- `active_jobs_gauge` — current in-flight job count
- `http_requests_total{method,path,status_code}` — HTTP request counter
