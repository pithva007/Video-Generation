# AI-Powered Short-Form Video Generation Platform

A distributed, multi-tenant short-form video generation platform that turns a **topic, brief, or script** into finished videos (15/30/60/90s in `9:16`, `16:9`, or `1:1`) with automated research, scene planning, AI visuals, voiceover, background music, animated word-level captions, and FFmpeg compositing.

It also includes a **campaigns layer** that fans out one topic into multiple identity-consistent video variations with distinct hooks, spend guards, and cost tracking.

---

## Key Features

- **End-to-End Async Pipeline**: Non-blocking Celery orchestration (`research → planning → per-scene visual/voice chord → music → finalize → FFmpeg render`).
- **Provider-Agnostic Adapter Layer**: Clean interfaces in `backend/app/providers/` supporting paid APIs, self-hosted GPU endpoints, and free/local fallbacks (including Kokoro-82M CPU TTS, Pollinations images, Hugging Face Spaces video, Ken Burns motion, and local CC0 music).
- **Campaigns & Visual Consistency**: `IdentityKit` pins character card, style bible, seed, negative prompt, and voice across parallel campaign variations.
- **Asset Decomposition & Hook Intelligence**: Splits scenes into still, motion, and overlay instructions to prevent garbled text in generated stills, and conditions opening hooks on a curated pattern corpus (with optional Meta Ad Library longevity mining).
- **FFmpeg Render Polish & Animated Captions**: Burns ASS word-level captions (`pop`, `karaoke`, `minimal`) using bundled OFL typography (`Anton`), crossfade transitions, optional film grain, and audio ducking/normalization.
- **Cost & Throughput Controls**: Pre-dispatch spend guards (`MAX_CAMPAIGN_SPEND_USD`, `DAILY_SPEND_CAP_USD`), `CostLedger` accounting, worker capacity gating, Redis-backed rate limiting, circuit breakers, and SHA-256 research caching.
- **Multi-Tenant API & Demo Mode**: JWT authentication with workspaces and role-based access, plus streamlined `/api/v1/simple` no-auth endpoints for quick local/demo usage.
- **Observability Stack**: Structured JSON logs, Prometheus metrics, Grafana dashboards, and Loki/Promtail log aggregation wired into Docker Compose.

---

## System Architecture

For coding guidelines and service boundaries, see [agent.md](./agent.md).
For developer workflows and CI/CD checklists, see [claude.md](./claude.md).
For module input/output contracts, see [skill.md](./skill.md).
For a deep dive into the pipeline, see [docs/AGENT_HANDOFF.md](./docs/AGENT_HANDOFF.md).

```mermaid
graph TD
    Client["Next.js Frontend (App Router)"] -->|"REST API + Polling"| API["FastAPI Gateway"]
    API -->|"Read / Write Metadata"| DB[(PostgreSQL)]
    API -->|"Enqueue Tasks & Rate Limits"| Redis["Redis (Broker / Cache / Locks)"]

    subgraph Workers["Celery Workers"]
        ResearchTask["Research Task (queue.research)"]
        PlanningTask["Planning Task (queue.planning)"]
        VisualTask["Image / Video Gen Tasks (queue.image_gen / queue.video_gen)"]
        AudioTask["Speech / Subtitle Tasks (queue.voice_gen)"]
        RenderTask["FFmpeg Render Task (queue.render)"]
        CleanupTask["Cleanup Beat Task (queue.cleanup)"]
    end

    Redis --> ResearchTask
    Redis --> PlanningTask
    Redis --> VisualTask
    Redis --> AudioTask
    Redis --> RenderTask
    Redis --> CleanupTask

    Workers -->|"Read / Write State & Cost Ledger"| DB
    Workers -->|"Store Media Assets"| ObjectStorage["Object Storage (MinIO / S3 / Local)"]
    API -->|"Signed URLs / Uploads"| ObjectStorage

    API -->|"/metrics"| Prometheus["Prometheus"]
    Prometheus --> Grafana["Grafana Dashboards"]
    Workers -.->|"Container Logs"| Loki["Promtail / Loki"]
    API -.->|"Container Logs"| Loki
    Loki --> Grafana
```

### Pipeline & Celery Queues

Task routing is defined in [`backend/app/workers/celery_app.py`](./backend/app/workers/celery_app.py) and orchestrated by [`backend/app/workers/orchestrator.py`](./backend/app/workers/orchestrator.py):

| Queue | Tasks | Purpose |
|---|---|---|
| `queue.research` | `research_tasks`, `notification_tasks` | Web facts, stock lookup, research caching, notifications |
| `queue.planning` | `planning_tasks`, `campaign_tasks` | Script/scene planning, hook conditioning, campaign fan-out |
| `queue.image_gen` | `image_tasks`, `batch_tasks` | Consistent still generation & batched image jobs |
| `queue.video_gen` | `video_tasks`, `asset_tasks` | Non-blocking scene chord coordinator & video/I2V/Ken Burns gen |
| `queue.voice_gen` | `speech_tasks`, `subtitle_tasks` | TTS synthesis, word alignment, subtitle generation |
| `queue.render` | `rendering_tasks` | FFmpeg composition, transitions, music mixing, ASS caption burn |
| `queue.cleanup` | `cleanup_tasks` | Daily Celery Beat storage cleanup (00:00 UTC) |

---

## Provider Ecosystem

Every external dependency sits behind an abstract interface in [`backend/app/providers/`](./backend/app/providers):

| Domain | Interface | Implemented Adapters |
|---|---|---|
| **LLM** | `llm.py` | Groq (`groq_llm.py`), Gemini (`gemini_llm.py`), Anthropic (`anthropic_llm.py`), ordered failover (`fallback_llm.py`) |
| **Research & Hooks** | `research.py`, `asset_source.py`, `hook_source.py` | Tavily (`tavily_research.py`), Pexels stock (`asset_source.py`), curated hooks (`curated_hooks.py`), Meta Ad Library (`meta_ad_library.py`) |
| **Image** | `image.py` | Gemini (`gemini_image.py`), fal FLUX (`fal_adapter.py`), self-hosted FLUX (`flux_adapter.py`), Pollinations (`pollinations_image.py`) |
| **Video / Motion** | `video.py` | fal / Replicate I2V (`fal_adapter.py`, `replicate_i2v.py`), Replicate Wan (`replicate_wan.py`), Hugging Face Spaces (`hf_space_video.py`), self-hosted Wan / LTX / CogVideoX, Ken Burns fallback (`kenburns_adapter.py`) |
| **Speech (TTS)** | `speech.py` | Kokoro-82M local CPU (`kokoro_local.py`), Piper (`piper_tts.py`), ElevenLabs (`elevenlabs_tts.py`), Replicate XTTS (`replicate_xtts.py`), self-hosted XTTS (`xtts_adapter.py`) |
| **Subtitles / Alignment** | `subtitle.py` | Whisper (`whisper_adapter.py`), ElevenLabs alignment (optional) |
| **Music** | `music.py` | Local CC0 library (`local_music.py`), AudioCraft (`audiocraft_adapter.py`), silent-track fallback |
| **Storage** | `storage.py` | MinIO / S3 (`s3_storage.py`), local filesystem (`local_storage.py`) |

---

## Repository Structure

```text
.
├── .github/workflows/       # CI (lint/test/audit) and staging deploy workflows
├── assets/                  # Bundled OFL fonts (Anton) and optional CC0 music library
├── backend/app/
│   ├── api/                 # FastAPI routers (auth, workspaces, projects, jobs, campaigns, storage, health, metrics, simple)
│   ├── core/                # Config (Pydantic Settings), DB, Redis, security, logging, metrics, Gunicorn
│   ├── exceptions/          # Custom application exception hierarchy
│   ├── models/              # SQLAlchemy models (users, workspaces, projects, scenes, jobs, campaigns, hooks, audit logs)
│   ├── providers/           # Abstract AI/storage/queue interfaces and concrete adapters
│   ├── repositories/        # Data-access layer
│   ├── schemas/             # Pydantic request/response schemas
│   ├── services/            # Orchestrators, planner, consistency, captions, FFmpeg, spend guard, circuit breaker, throughput
│   └── workers/             # Celery app, pipeline orchestrator, and stage task modules
├── configs/                 # Alembic configuration (alembic.ini)
├── docker/                  # Dockerfiles + Prometheus, Grafana, Loki, Promtail configs
├── docs/                    # Handoff, API, DB schema, engagement, research caching, and SRE runbook
├── frontend/                # Next.js 14 (App Router), React 18, TypeScript, Tailwind CSS, React Query
├── k8s/                     # Kubernetes manifests (namespace, configmap, backend/HPA, workers, beat, postgres, redis, ingress)
├── prompts/                 # Versioned LLM prompt templates (planner, identity, variation, asset decomposition, hooks)
├── scripts/                 # Seed scripts (seed.py, seed_hooks.py) and Alembic migrations (001–009)
├── storage/                 # Local storage root (outputs, uploads, model cache)
├── temp/                    # Scratch directory for FFmpeg rendering chunks
├── tests/                   # 41 pytest files (35 unit, 5 API, 1 integration)
├── Dockerfile               # Unified backend/worker image (uses docker-entrypoint.sh)
├── docker-compose.yml       # Full local stack + observability
├── docker-entrypoint.sh     # Entrypoint for backend (migrations + Gunicorn) and worker (Celery)
├── Makefile                 # Developer task shortcuts
├── pyproject.toml           # Black, Ruff, and Mypy settings
├── QUICK_DEPLOY.md          # Railway / Render quick deployment guide
├── render.yaml              # Render Blueprint configuration
├── requirements.txt         # Python dependencies
├── video_generate.sh        # Helper CLI script for triggering video generation
├── TERMS.md                 # Terms of service
└── README.md
```

---

## Quick Start (Docker — Recommended)

### Prerequisites
- **Docker & Docker Compose**
- At least one configured LLM key (e.g. `GROQ_API_KEY` or `GEMINI_API_KEY`) for planning; free/local defaults are available for TTS (`kokoro_local`), images (`pollinations`), and motion (`kenburns`).

### 1. Configure Environment & Launch

```bash
git clone https://github.com/pithva007/Video-Generation.git
cd Video-Generation
cp .env.example .env
# Edit .env with your API keys and provider settings

docker compose up --build
```

### 2. Run Migrations & Seed Data

```bash
docker compose exec backend alembic -c configs/alembic.ini upgrade head
docker compose exec backend python scripts/seed.py
docker compose exec backend python -m scripts.seed_hooks
```

### Service Ports & Dashboards

| Service | URL | Notes |
|---|---|---|
| **Frontend Dashboard** | [http://localhost:3000](http://localhost:3000) | Next.js UI (`/studio`, `/generate`, `/projects`, `/jobs/[id]`, `/settings`) |
| **FastAPI Docs (Swagger)** | [http://localhost:8000/docs](http://localhost:8000/docs) | REST API explorer & `/api/v1/health/full` |
| **Grafana** | [http://localhost:3001](http://localhost:3001) | Default: `admin` / `admin` (`GRAFANA_ADMIN_*`) |
| **MinIO Console / API** | [http://localhost:9001](http://localhost:9001) / `:9000` | Default: `minioadmin` / `minioadmin` (uses `pgsty/silo:latest`) |
| **pgAdmin** | [http://localhost:5050](http://localhost:5050) | Default: `admin@domain.com` / `admin` |
| **Prometheus** | [http://localhost:9090](http://localhost:9090) | Scrapes backend `/metrics` |
| **Loki** | [http://localhost:3100](http://localhost:3100) | Log aggregation backend |
| **PostgreSQL** | `localhost:5432` | DB `video_generation` (`postgres` / `postgres`) |
| **Redis** | `localhost:6379` | Mapped to `6380` when `docker-compose.override.yml` is active |

---

## Local Development (No Docker)

### Prerequisites
- **Python 3.12+**
- **Node.js 20+**
- **FFmpeg & FFprobe**
- Running **PostgreSQL 16** and **Redis 7** instances

### Setup & Run

```bash
# 1. Clone and configure env
git clone https://github.com/pithva007/Video-Generation.git
cd Video-Generation
cp .env.example .env

# 2. Backend dependencies
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 3. Database migrations & seed data
alembic -c configs/alembic.ini upgrade head
PYTHONPATH=. python scripts/seed.py
PYTHONPATH=. python -m scripts.seed_hooks

# 4. Frontend dependencies
cd frontend && npm install && cd ..
```

Run each process in a separate terminal:

```bash
# Terminal 1 — FastAPI API server
uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 2 — Celery worker (matches celery_app.py & docker-compose.yml queues)
celery -A backend.app.workers.celery_app worker --loglevel=info --concurrency=2 \
  -Q queue.planning,queue.research,queue.image_gen,queue.video_gen,queue.voice_gen,queue.render,queue.cleanup

# Terminal 3 — Next.js frontend
cd frontend && npm run dev
```

> **Note:** `make worker` in [`Makefile`](./Makefile) uses legacy queue names without the `queue.` prefix; prefer the command above when running workers locally.

---

## Configuration Highlights

All runtime settings are declared in [`backend/app/core/config.py`](./backend/app/core/config.py) and documented in [`.env.example`](./.env.example).

| Variable | Default | Options / Notes |
|---|---|---|
| `LLM_PROVIDER_ORDER` | `groq,gemini` | Ordered failover chain |
| `IMAGE_PROVIDER` | `auto` | `auto`, `gemini`, `fal`, `flux`, `pollinations` |
| `VIDEO_PROVIDER` | `self_hosted` | `self_hosted`, `replicate`, `hf_space`, `motion`, `i2v` |
| `I2V_PROVIDER` | `fal` | `fal`, `replicate` (paid image-to-video lane) |
| `TTS_PROVIDER` | `self_hosted` | `self_hosted`, `replicate`, `kokoro_local`, `elevenlabs`, `piper` |
| `MUSIC_PROVIDER` | `silent` | `silent`, `local_library` (`assets/music/{style}/*.mp3`) |
| `CAPTIONS_ENABLED` / `CAPTION_STYLE` | `true` / `pop` | `pop`, `karaoke`, `minimal` |
| `STORAGE_PROVIDER` | `minio` | `minio`, `s3`, `local` |
| `STOCK_ASSETS_ENABLED` | `false` | Opt-in licensed stock short-circuit |
| `ASSET_DECOMPOSITION_ENABLED` | `true` | Separates still/motion/overlay prompts (+1 LLM call/scene) |
| `SPEND_GUARD_ENABLED` | `true` | Enforces `MAX_CAMPAIGN_SPEND_USD` (`25.0`) & `DAILY_SPEND_CAP_USD` (`100.0`) |

> **Production Startup Validation:** When `ENVIRONMENT=production`, `validate_startup_configuration()` rejects startup if default `JWT_SECRET`, wildcard CORS/trusted hosts, non-S3/MinIO storage, or unconfigured required providers are detected. Note that `TrustedHostMiddleware` is currently commented out in [`backend/app/main.py`](./backend/app/main.py) for Render health-check compatibility — re-enable it with explicit hosts before strict production deployments, and restrict or disable `/api/v1/simple`.

---

## API Overview

Routers registered in [`backend/app/main.py`](./backend/app/main.py) (full reference in [docs/api.md](./docs/api.md)):

| Prefix | Purpose |
|---|---|
| `/api/v1/auth` | Register, login, refresh, logout |
| `/api/v1/users` | Current user profile & settings |
| `/api/v1/workspaces` | Multi-tenant workspace management |
| `/api/v1/projects` | Project CRUD, downloads, and lane promotion |
| `/api/v1/jobs` | Create, list, inspect, cancel jobs, and fetch outputs |
| `/api/v1/campaigns` | Create and inspect identity-consistent multi-variation campaigns |
| `/api/v1/storage` | File upload and download URLs |
| `/api/v1/metrics` | Owner-scoped pipeline & throughput metrics |
| `/api/v1/simple` | Streamlined no-auth demo endpoints (projects, jobs, video streaming) |
| `/health`, `/health/full`, `/ready`, `/health/capacity` | Health/readiness probes (also mounted under `/api/v1`) |
| `/metrics` | Prometheus metrics scrape endpoint |

---

## Testing & Code Quality

Matches the CI pipeline in [`.github/workflows/ci.yml`](./.github/workflows/ci.yml) (`tests/` contains 35 unit, 5 API, and 1 integration test file):

```bash
# Backend formatting, lint, type-check, and tests (>=80% coverage enforced in CI)
black --check backend/
ruff check backend/
mypy backend/
PYTHONPATH=. pytest --cov=backend --cov-report=term-missing --cov-fail-under=80

# Frontend type-check and lint
cd frontend
npx tsc --noEmit
npm run lint

# Security audits
pip-audit --requirement requirements.txt
cd frontend && npm audit --audit-level=high
```

---

## Deployment

- **Render Blueprint**: [`render.yaml`](./render.yaml) builds [`Dockerfile`](./Dockerfile) and launches backend/worker roles via [`docker-entrypoint.sh`](./docker-entrypoint.sh) (runs Alembic migrations on startup, then Gunicorn with Uvicorn workers).
- **Railway / Render Guide**: See [QUICK_DEPLOY.md](./QUICK_DEPLOY.md).
- **Kubernetes**: Manifests under [`k8s/`](./k8s) (namespace, configmap, secret example, migrations job, backend + HPA, Celery workers, Celery Beat, frontend, PostgreSQL, Redis, ingress) paired with [`.github/workflows/deploy-staging.yml`](./.github/workflows/deploy-staging.yml).
- **Operations**: See [docs/runbook.md](./docs/runbook.md) for rollouts, rollbacks, queue draining, scaling, and incident recovery.

---

## Roadmap & Status

- [x] **Architecture & Core Models** — Monorepo layout, SQLAlchemy models, Alembic migrations (`001`–`009`), repository & adapter layers
- [x] **Database & API Gateway** — FastAPI routes, JWT auth, workspaces, rate limiting, health/capacity endpoints, no-auth `/simple` demo API
- [x] **Research & Scene Planner** — LLM failover chain, Tavily research + Redis caching, hook intelligence, asset decomposition
- [x] **Multi-Modal Synthesizers** — Adapters for Gemini, fal FLUX, Pollinations, Replicate/HF Spaces video, Ken Burns, Kokoro, Piper, ElevenLabs, Whisper, AudioCraft, and local music
- [x] **Campaigns & Rendering Orchestrator** — IdentityKit consistency, non-blocking Celery chords, spend guards, FFmpeg compositing, animated ASS captions, observability stack
- [ ] **Production Studio UI** — Full interactive timeline/scene editor, variant comparison matrix, and single-scene regeneration workflow (see [docs/gpt-product-build-report.md](./docs/gpt-product-build-report.md))
- [ ] **Performance Analytics Loop** — First-party platform metrics ingestion and creative feedback loop
- [ ] **Production Hardening** — Re-enable `TrustedHostMiddleware`, lock down `/api/v1/simple`, verify live provider slugs/quotas, and scale image/render throughput

---

## Documentation

| Document | Description |
|---|---|
| [agent.md](./agent.md) | Architecture rules, SOLID boundaries, and adapter standards |
| [claude.md](./claude.md) | Developer handbook, workflows, and PR checklist |
| [skill.md](./skill.md) | Per-module input/output contracts |
| [docs/AGENT_HANDOFF.md](./docs/AGENT_HANDOFF.md) | Pipeline walkthrough and engineering handoff notes |
| [docs/api.md](./docs/api.md) | API contract reference |
| [docs/database-schema.md](./docs/database-schema.md) | Database schema & ERD diagram |
| [docs/engagement-upgrade.md](./docs/engagement-upgrade.md) | Animated captions, transitions, and music upgrade notes |
| [docs/research-caching.md](./docs/research-caching.md) | SHA-256 research caching strategy |
| [docs/runbook.md](./docs/runbook.md) | Deployment, scaling, and SRE runbook |
| [docs/gpt-product-build-report.md](./docs/gpt-product-build-report.md) | Product roadmap, gap analysis, and build plan |
| [QUICK_DEPLOY.md](./QUICK_DEPLOY.md) | Railway and Render deployment walkthrough |
| [TERMS.md](./TERMS.md) | Terms of service |

---

## Contributing

Please review [claude.md](./claude.md) before opening branches or pull requests.

## License

This project is licensed under the MIT License — see [LICENSE](./LICENSE) for details.
