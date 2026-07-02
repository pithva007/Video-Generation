# Contributor & Development Guide: Claude.md

This document serves as the development operational handbook for developers, contributors, and automated agents working on the AI-Powered Short-Form Video Generation monorepo. It details folder structure duties, workflow conventions, Docker commands, code review protocols, and dependency maintenance.

---

## 1. Repository Overview & Folder Responsibilities

The project is structured as a monorepo to maintain tight coherence between the frontend dashboard, backend services, Celery task orchestrators, and system configurations.

```
video-generation-platform/
├── .github/                  # CI/CD Workflows, PR templates
├── assets/                   # Non-code assets (e.g., logo, default sounds)
├── backend/                  # API Gateway, business logic, workers
│   └── app/
│       ├── api/              # FastAPI route endpoints & middleware
│       ├── core/             # Configuration, Database engine, Loggers, Security
│       ├── models/           # SQLAlchemy Declarative Models
│       ├── providers/        # Multi-modal AI Model Abstractions & Adapters
│       ├── schemas/          # Pydantic serialization / deserialization models
│       ├── services/         # State management & process orchestrators
│       ├── workers/          # Celery app config & task definitions
│       └── main.py           # Application Entrypoint
├── configs/                  # Alembic, linting configs, build variables
├── docker/                   # Dockerfiles for all microservices & environments
├── docs/                     # API specs, DB schemas, architecture logs
├── frontend/                 # Next.js frontend application
├── logs/                     # Local application log destination
├── prompts/                  # Strict versioned markdown prompts for LLMs
├── scripts/                  # Seed scripts, database migrations, setup utilities
├── storage/                  # Local S3/MinIO emulator directories
├── temp/                     # Local video compositing workspace (git ignored)
├── tests/                    # Unit, integration, and E2E test suites
├── Makefile                  # Global build automation recipe script
├── pyproject.toml            # Python configuration for linters, formatting, and tests
├── requirements.txt          # Python dependencies manifest
└── docker-compose.yml        # Multi-container local orchestration script
```

---

## 2. Development Workflow

We enforce a strict branching and integration flow to ensure main branch stability.

### Git Branch Strategy
* **`main`**: Production release ready. Direct push is locked. All commits must arrive via verified Pull Requests.
* **`develop`**: Unstable development branch where features are integrated.
* **Feature Branches**: Named following `feat/short-description` or `fix/issue-id`. Branched from `develop`.

### Pull Request (PR) Guidelines
1. Branch out from `develop`.
2. Write code, including corresponding unit/integration tests.
3. Run formatting and linting: `make lint` and `make format`.
4. Submit PR targeting `develop`.
5. CI execution must pass (all tests pass, type-check passes, code-coverage minimum 80% met).
6. Request review from at least one engineer.
7. Merge using **Squash and Merge** strategy.

---

## 3. Dependency Management

### Backend (Python 3.12+)
* We use `pyproject.toml` for tool configurations (Black, Ruff, Pytest, MyPy).
* Dependencies are declared in `requirements.txt`.
* For development packages, use the `requirements-dev.txt` standard.
* Pin all direct dependencies with exact versions (e.g., `fastapi==0.111.0`) to avoid transient dependency breaks.

### Frontend (TypeScript / Node.js)
* Frontend dependencies are managed via `package.json` in the `frontend` directory.
* Use `npm` (or `pnpm`/`yarn` if specified) for package resolution.
* Commit lockfiles (`package-lock.json`) to keep local, CI, and production builds in sync.

---

## 4. Testing Standards

Any new service or route implementation MUST be covered by automated tests.

* **Unit Tests**: Place in `tests/unit/`. Mock all network calls, database sessions, and external provider systems.
* **Integration Tests**: Place in `tests/integration/`. Test database interactions using an in-memory SQLlite database or clean test PostgreSQL instance.
* **API Tests**: Use FastAPI's `TestClient` to verify HTTP endpoints status codes, payloads, and error mappings.
* **Worker Tests**: Mock Celery task execution to run synchronously during test invocation (`CELERY_TASK_ALWAYS_EAGER = True`).

### Run Tests Command:
```bash
make test
```

---

## 5. Docker Workflow

The entire platform runs inside Docker for environment parity across development and production.

### Local Development Start
To spin up the entire cluster (FastAPI, Redis, Postgres, MinIO, workers, Admin UI, Next.js):
```bash
docker-compose up --build
```

### Access Ports
* **FastAPI Gateway**: `http://localhost:8000`
* **Next.js Dashboard**: `http://localhost:3000`
* **PostgreSQL Server**: `localhost:5432`
* **Redis Instance**: `localhost:6379`
* **MinIO Object Console**: `http://localhost:9001` (API on `9000`)
* **pgAdmin (DB Viewer)**: `http://localhost:5050`

---

## 6. Documentation Standards

* **Docstrings**: Every Python class, method, and function must have a docstring conforming to Google Style. Include `Args`, `Returns`, and `Raises`.
* **TypeScript Types**: All components, hooks, and API integrations in the frontend must use explicit TypeScript definitions (avoid `any`).
* **API Spec**: Write clear OpenAPI doc tags inside FastAPI path decorators. Keep inline comments describing *why* a particular piece of logic is implemented, not *what* it is doing.

---

## 7. Code Review Checklist

Before approving any Pull Request, ensure it meets the following criteria:

* [ ] Does the code adhere to the SOLID design principles outlined in `agent.md`?
* [ ] Are all database queries optimized? (Check for N+1 query issues).
* [ ] Do all external API interactions use the Adapter pattern?
* [ ] Is error handling thorough, catching specific exceptions instead of a raw `except Exception:`?
* [ ] Are logs structured as JSON containing correlation IDs (`request_id`, `job_id`)?
* [ ] Are there unit or integration tests verifying the success AND failure paths of this change?
* [ ] Does the code pass type checks (`mypy`) and linter checks (`ruff`)?
* [ ] Are all new environment variables documented in `.env.example`?
* [ ] No secret keys or credentials are committed to the codebase.

---

## 8. Phase 4 - Research Stage Implementation Notes

In Phase 4, we replaced the research stage Celery stub with concrete business logic:

### Chosen Providers
1. **LLM Provider**: `AnthropicLLMProvider` (connecting to Anthropic's Claude Messages API). Utilized for keyword extraction, query generation, and fact/statistic summarization.
2. **Search Provider**: `TavilyResearchProvider` (connecting to Tavily's Search API). Chosen for its optimized scraping-free web search retrieval.
3. **Asset Source Provider**: `PexelsAssetSourceProvider` (connecting to Pexels' stock media API).
   - *Why Pexels?* Pexels exposes a clean, named, and fully licensed stock photo and video endpoint. All results retrieved from the Pexels search API carry a explicit, confirmed license status, satisfying the core copyright compliance requirement. We strictly reject arbitrary web scraping/unlicensed search engines.

### Key Logic & Caching
* **Topic Hashing**: Standardized under `docs/research-caching.md` using entity keywords, alphabetical sorting, punctuation stripping, and SHA-256 digests.
* **Redis Caching**: Cache hits reconstruct `ResearchArtifact` rows per-job, mapping a `CostLedger` entry with `actual_cost = 0` to denote cache reuse.
* **Gap Tracking**: Logs warning markers (`research_gap`) when keywords do not yield any valid licensed assets from Pexels, leaving placeholders for future generative models in Phase 5 and 6 to resolve.

---

## 9. Codebase Analysis Notes (Agent-Generated)

The following is a grounded review of the current repository state against its own documentation. See also: [README.md](README.md) (architecture overview), [agent.md](agent.md) (SOLID/adapter/queue standards), [skill.md](skill.md) (per-module I/O contracts), [docs/runbook.md](docs/runbook.md) (on-call procedures), and [docs/research-caching.md](docs/research-caching.md) (cache key spec). These findings are observations for maintainers to act on — nothing below was changed as part of this pass.

### `.env.example` is out of sync with `backend/app/core/config.py`
`config.py` declares settings that `.env.example` never mentions: `ANTHROPIC_API_KEY`, `PEXELS_API_KEY`, and the entire Phase 9 optimization block (`BATCH_WINDOW_SECONDS`, `FUZZY_CACHE_THRESHOLD`, `CIRCUIT_BREAKER_FAILURE_THRESHOLD`, `CIRCUIT_BREAKER_RESET_TIMEOUT_SECONDS`, `CACHE_TTL_LLM_PLAN`, `WHISPER_MODEL_SIZE`, TTL_* keys). Since Anthropic and Pexels are the two providers actually wired into the research pipeline (Section 8 above), a fresh clone following only `.env.example` cannot configure the real research stage — only the vestigial `OPENAI_API_KEY`/`QWEN_API_KEY` flags are present, and those two are read solely as boolean capability flags in `services/configuration.py` (no adapter actually calls out to OpenAI or Qwen). This also means the Code Review Checklist item "Are all new environment variables documented in `.env.example`?" (Section 7) has not itself been followed for the Phase 9 additions.

### `tests/integration/` does not exist
Section 4 mandates integration tests live in `tests/integration/` against SQLite/Postgres. The actual `tests/` tree only has `tests/unit/` (18 test files) and `tests/api/`. Either the integration suite was never created, or its tests were folded into `tests/api/` without updating the standard — worth reconciling so the documented convention matches practice.

### Provider fan-out is wide but adapter usage is uneven
`backend/app/providers/` implements ten distinct generation/search adapters (Flux, Wan, LTX, CogVideoX, XTTS, AudioCraft, Whisper, Anthropic, Tavily, Pexels), consistent with the Adapter Pattern mandate in `agent.md` §5. Worth confirming during review that each of `WAN_API_URL`, `LTX_API_URL`, `COGVIDEOX_API_URL`, `AUDIOCRAFT_API_URL`, `XTTS_API_URL` (all `Optional[str] = None` in config) has a real endpoint in at least one deployed environment — several of these adapters may currently only be exercised via mocked tests, which is fine for now but is a gap between "adapter exists" and "adapter is production-reachable" that the Phase 10 environment-isolation table doesn't cover.

### Uncommitted working-tree changes
At analysis time, `Dockerfile` and `video_generate.sh` have unstaged modifications (`Dockerfile` now also copies `configs/` and `scripts/` into the image). Not evaluated here since they're in-progress work, not part of this analysis pass — flagging only so they aren't lost.

