# AI-Powered Short-Form Video Generation Platform

A production-grade, distributed AI-powered short-form video generation platform (similar to Higgsfield) that automatically converts a **Title** and a **Script** into a fully realized, professional video (with custom scene breakdowns, AI voiceovers, synthesized background music, dynamic animated subtitles, and high-fidelity video composites).

---


## 🚀 Project Overview

This platform is structured as an enterprise-grade monorepo containing:
1. **API Gateway (`backend/app/api`)**: High-performance FastAPI server managing project metadata, authentication, API keys, and task dispatching.
2. **Distributed Queue (`backend/app/workers`)**: Celery-powered worker queues separating CPU-bound (FFmpeg rendering, text parsing) and GPU-bound (Wan, FLUX, XTTS) workloads.
3. **Frontend Client (`frontend`)**: Next.js dashboard engineered with TypeScript, TailwindCSS, and shadcn/ui.
4. **Model Adapters (`backend/app/providers`)**: Strict interface contracts decoupling business services from downstream AI model endpoints.

---

## 📐 System Architecture

For a detailed breakdown of coding guidelines, service boundaries, and coding standards, review [agent.md](file:///Users/khushpithva/Documents/Projects/Video-Generation/agent.md).
For developer instructions, workflows, and CI/CD checklists, see [claude.md](file:///Users/khushpithva/Documents/Projects/Video-Generation/claude.md).
For individual module input/output contracts, see [skill.md](file:///Users/khushpithva/Documents/Projects/Video-Generation/skill.md).

```mermaid
graph TD
    Client[Next.js Frontend] -->|REST / WebSockets| API[FastAPI Gateway]
    API -->|Write Metadata| DB[(PostgreSQL)]
    API -->|Enqueue Work| Redis[Redis Broker]
    
    subgraph Celery Workers
        PlanningTask[Planning Task]
        ResearchTask[Research Task]
        VideoTask[Video/Image Gen Task]
        AudioTask[Speech/Music Gen Task]
        RenderTask[FFmpeg Assembler Task]
    end
    
    Redis --> PlanningTask
    Redis --> ResearchTask
    Redis --> VideoTask
    Redis --> AudioTask
    Redis --> RenderTask
    
    CeleryWorkers[Celery Workers] -->|Read/Write| DB
    CeleryWorkers -->|Store Files| ObjectStorage[(MinIO / S3 Storage)]
```

---

## 📂 Repository Structure

```
.
├── .github/                # GitHub Actions Workflows
├── assets/                 # Default media, fonts, audio files
├── backend/                # FastAPI Gateway, models, workers, adapters
│   └── app/
│       ├── api/            # API endpoints (V1) and routers
│       ├── core/           # Database, configs, logs, security
│       ├── models/         # SQLAlchemy DB Declarative Models
│       ├── providers/      # AI Provider abstract base classes
│       ├── schemas/        # Pydantic validation schemas
│       ├── services/       # Business logic orchestrators
│       └── workers/        # Celery application & worker entrypoints
├── configs/                # Alembic, lint configurations
├── docker/                 # Production & Development Dockerfiles
├── docs/                   # DB Diagrams, API contracts, specifications
├── frontend/               # Next.js, React, Tailwind, TypeScript Webapp
├── logs/                   # Host mount destination for runtime logs
├── prompts/                # Strict versioned prompt files
├── scripts/                # Utility scripts, migration runners, seeds
├── storage/                # Mock local S3 bucket data folder
├── temp/                   # FFmpeg rendering chunks workspace
├── tests/                  # Unit, Integration, API, & Worker tests
├── Makefile                # Task runner for development commands
├── docker-compose.yml      # Root Docker orchestration file
├── pyproject.toml          # Tooling rules (ruff, black, pytest)
├── requirements.txt        # Backend dependencies
└── README.md               # (This file)
```

---

## 🛠️ Installation & Development Setup

### Prerequisites
* **Python 3.12+**
* **Node.js 20+**
* **Docker & Docker Compose**
* **FFmpeg** (installed locally for non-dockerized rendering runs)

### Local Manual Installation (No Docker)
1. **Clone the repository and go to the root folder:**
   ```bash
   git clone <repository_url>
   cd Video-Generation
   ```

2. **Initialize Environment Configuration:**
   ```bash
   cp .env.example .env
   # Update variables in .env as needed
   ```

3. **Install Python Backend Dependencies:**
   ```bash
   python -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

4. **Install Frontend Dependencies:**
   ```bash
   cd frontend
   npm install
   cd ..
   ```

---

## 🐳 Running with Docker (Recommended)

To launch the complete infrastructure including PostgreSQL, Redis, MinIO, FastAPI, Next.js, and a Celery worker:

```bash
docker-compose up --build
```

### Admin Dashboards
* **FastAPI Docs**: [http://localhost:8000/docs](http://localhost:8000/docs)
* **Frontend Dashboard**: [http://localhost:3000](http://localhost:3000)
* **MinIO Object Console**: [http://localhost:9001](http://localhost:9001) (User: `minioadmin`, Pass: `minioadmin`)
* **pgAdmin (PostgreSQL UI)**: [http://localhost:5050](http://localhost:5050) (User: `admin@domain.com`, Pass: `admin`)

---

## 📈 Future Roadmap

- [ ] **Phase 1: Project Architecture** (Completed) - Structure repository and declare abstract models.
- [ ] **Phase 2: Database & API Foundation** - Setup Postgres migrations, schemas, and routes.
- [ ] **Phase 3: Scene Planner Engine** - Connect Qwen/GPT API pipelines for script division.
- [ ] **Phase 4: Multi-Modal Synthesizers** - Implement adapters for FLUX, Wan, XTTS, and AudioCraft.
- [ ] **Phase 5: Rendering Orchestrator** - Construct FFmpeg timeline compilers and subtitle burners.
- [ ] **Phase 6: Admin panel & Timeline Editor** - Interactive Next.js player.

---

## 🤝 Contribution Guide

Please refer to [claude.md](file:///Users/khushpithva/Documents/Projects/Video-Generation/claude.md) before submitting any branches or Pull Requests.

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](file:///Users/khushpithva/Documents/Projects/Video-Generation/LICENSE) file for details.
# video-gen
