# Agent Handoff Report — AI Short-Form Video Generation Platform

> **Purpose**: Complete orientation for any AI agent or engineer joining this codebase.
> Covers architecture, the full generation pipeline, data model, provider system,
> configuration, environment constraints specific to this machine, current state,
> known issues, and the quality roadmap.
> **Last updated**: 2026-07-06 (post Phase A+B upgrade + free open-source model integration).

---

## 1. What this platform does

One API call turns a **topic** into one or many finished short-form vertical videos
(15/30/60/90s, 9:16 / 16:9 / 1:1): script → scene plan → AI visuals → voiceover →
subtitles → music → FFmpeg composite → final MP4. The Phase B "campaigns" layer turns
**1 topic → N identity-consistent video variations** with distinct hooks, fanned out as
parallel pipelines.

**Current proof of life**: job `e807298f-359c-4c96-a89f-c8b1ab447c24` produced a complete
1080×1920, 11.2s MP4 (3 scenes, Kokoro voiceover, Whisper subtitles, music bed) at
**$0 API cost** using only free/open-source models.

---

## 2. Stack & topology

Monorepo, everything runs in Docker (`docker-compose up --build`):

| Service | Container | Port | Role |
|---|---|---|---|
| FastAPI gateway | `vg_backend` | 8000 | REST API, auth, orchestration entry |
| Celery worker | `vg_worker` | — | ALL pipeline stages (concurrency=2, 7 queues) |
| Next.js dashboard | `vg_frontend` | 3000 | UI (Next 14, dev mode) |
| PostgreSQL 16 | `vg_postgres` | 5432 | System of record |
| Redis | `vg_redis` | 6379 | Celery broker + result backend + caches |
| MinIO | `vg_minio` | 9000/9001 | S3-compatible object storage (local emulation) |
| Grafana / Prometheus / Loki / Promtail | `vg_*` | 3001/9090 | Observability |
| pgAdmin | `vg_pgadmin` | 5050 | DB viewer |

Code is **volume-mounted** into backend/worker (`./backend`, `./prompts`, `./configs`,
`./scripts`, `./storage`, `./temp` → `/workspace/...`), so **code changes need only
`docker restart vg_backend vg_worker`** — but see the env gotcha in §9.

Storage in development is `LocalStorageProvider` writing under `./storage/`
(`STORAGE_PROVIDER` switches to S3/MinIO).

---

## 3. Repository map (what matters, where)

```
backend/app/
├── api/            # FastAPI routers: auth, users, workspaces, projects, jobs,
│                   #   campaigns (Phase B), storage, health, metrics
│                   # dependencies.py = DI: get_db, get_current_user, get_storage_provider
├── core/           # config.py (pydantic Settings — single source of env truth),
│                   #   database.py (engine/SessionLocal), security, logging
├── models/         # SQLAlchemy: user, workspace (orgs/memberships/roles), project
│                   #   (Project+Scene), job (Job/JobLog/StatusHistory/CostLedger/
│                   #   ResearchArtifact/GeneratedAsset...), campaign (Campaign+IdentityKit),
│                   #   audit_log
├── schemas/        # Pydantic request/response models per router
├── providers/      # ADAPTER LAYER — every external system behind an interface (§6)
├── services/       # Business logic: orchestrators, state machine, consistency engine,
│                   #   planner, render, capacity, circuit_breaker
├── workers/        # Celery: celery_app.py (queues/routing), orchestrator.py (outer chain),
│                   #   {research,planning,asset,rendering,subtitle,cleanup...}_tasks.py,
│                   #   campaign_tasks.py (Phase B fanout)
└── main.py         # App factory; all routers registered here
configs/            # alembic.ini (migrations config — NOTE: migrations live in scripts/migrations)
scripts/migrations/versions/   # Alembic migrations 001 → 005_campaigns_identity
prompts/            # Versioned LLM prompts (planner, identity_prompt.md, variation_prompt.md)
tests/              # tests/unit/ (18+ files) + tests/api/  (NO tests/integration/ despite docs)
docs/               # runbook.md, research-caching.md, API/schema docs
```

Reference docs in repo: `README.md` (architecture), `agent.md` (SOLID/adapter standards),
`skill.md` (per-module I/O contracts), `claude.md` (dev handbook), `docs/runbook.md`.

---

## 4. The pipeline (how a video actually gets made)

### Outer chain (`workers/orchestrator.py`)
```
research_script_task → generate_timeline_plan_task → generate_assets_task
```
(render is NOT in the outer chain — see chord below.)

1. **Research** (`queue.research`): keyword extraction + web facts (LLM provider chain;
   Tavily optional), licensed stock search (Pexels). Results cached in Redis by
   SHA-256 topic hash (`docs/research-caching.md`); cache hits write `CostLedger`
   rows with `actual_cost=0`. Also `prewarm_stock_assets_task` downloads stock images.
2. **Planning** (`queue.planning`): LLM writes script + scene timeline →
   `Scene` rows (visual_prompt, narration, duration).
3. **Assets** (`queue.video_gen` etc.) — **non-blocking chord** (Phase A fix in
   `workers/asset_tasks.py`): coordinator dispatches
   `group(chain(visual, voice) per scene)` as a chord header, callback =
   `music → finalize → render`, and **returns immediately**
   (`{"status": "dispatched", "scene_count": N}`). No worker slot is held; leaf tasks
   each carry their own time limit. If a leaf exhausts retries it marks the job FAILED
   and the callback never fires.
4. **Scene visual** (`asset_generation_orchestrator.generate_scene_visual`):
   - Loads the project's `IdentityKit` (if campaign), injects character card + style
     bible **verbatim** into the prompt, pins seed + negative prompt (§5).
   - **Step A — consistent still**: image chain gemini → fal → flux → **pollinations**
     (first configured/working wins). Saved to `scene.image_url`. Failure = None, not fatal.
   - **Step B — video lane** (campaign lane overrides `VIDEO_PROVIDER`; `t2v` resolves
     back to `VIDEO_PROVIDER`):
     - `motion` → KenBurnsAdapter only (FFmpeg pan/zoom on the still, $0, CPU)
     - `i2v` → fal image-to-video → Ken Burns fallback
     - legacy/t2v → [replicate|hf_space] → wan → ltx → cogvideox → **Ken Burns as
       universal last resort** (pipeline never dies while holding a still)
   - Stock short-circuit: if research found licensed stock video AND
     `FORCE_AI_VIDEO_GENERATION=false`, stock is used and ALL AI generation is skipped
     (this is ON=true right now — see §9).
5. **Scene voice**: TTS chain — `TTS_PROVIDER` = elevenlabs | replicate | kokoro_local
   (current) | self_hosted(XTTS). `voice_profile_id` comes from `IdentityKit.voice_id`.
6. **Music**: AudioCraft if configured, else **silent track fallback** (current behavior).
7. **Finalize** → status `assets_complete`; **Render** (`queue.render`):
   `render_orchestrator` downloads every asset (`file://`, storage path, or `https://`),
   Whisper transcribes for subtitles, `ffmpeg_composer` scales/pads to target resolution,
   concatenates scenes, overlays audio + subtitles → `output/final.mp4` → job `completed`,
   project `RENDERED`. Download: `GET /api/v1/projects/{id}/download`.

### Job state machine (`services/job_state_machine.py`)
`created → queued → researching → planning_complete → generating_assets →
assets_complete → rendering → completed | failed` — transitions are validated;
every stage writes `JobStatusHistory` + structured `JobLog` rows. Costs → `CostLedger`.

### Campaigns (Phase B, `workers/campaign_tasks.py` + `services/campaign_service.py`)
`POST /api/v1/campaigns {topic, variation_count 1-100, duration, aspect_ratio, style,
lane: motion|i2v|t2v}` → `fanout_campaign_task`:
1. Builds an **IdentityKit** (LLM writes character_card/style_bible/negative_prompt via
   `prompts/identity_prompt.md`; pins seed + voice; generates ONE master reference image
   through the image chain). Skipped for `t2v` lane.
2. LLM writes N distinct hook-led scripts (`prompts/variation_prompt.md`, 8 hook
   archetypes). On LLM failure → falls back to 1 variation with `hook_label="fallback"`.
3. Creates N Projects+Jobs and dispatches N full pipelines with
   `CAMPAIGN_DISPATCH_SPACING_SECONDS` stagger.
`GET /api/v1/campaigns/{id}` returns per-variation job status.

---

## 5. Consistency engine (`services/consistency.py`) — the core idea

Cheap models re-invent the character every call. The rule: **never let a generator design
the character more than once.**
- `IdentityKit` = character card + style bible + negative prompt + pinned seed + pinned
  voice_id + ONE master reference image.
- Every scene image is generated with the card injected verbatim (+ reference image when
  the provider supports conditioning: Gemini multi-image, fal Kontext edit).
- Video is made by **animating the consistent stills** (Ken Burns / i2v) so the video
  model can move the character but never redesign them.
- Providers that can't take references (pollinations, plain FLUX) rely on card+seed only —
  weaker, but keeps the lane alive.

---

## 6. Provider/adapter matrix (`backend/app/providers/`)

Every external system sits behind an abstract interface (`agent.md` §5 mandate):
`ImageGenerator`, `VideoGenerator`, `SpeechGenerator`, `MusicGenerator`, `LLMProvider`,
`ResearchProvider`, `AssetSourceProvider`, `StorageProvider`.

| Adapter | Kind | Needs | Status on this machine |
|---|---|---|---|
| `pollinations_image` | image (FLUX-schnell, open-weight) | nothing (keyless) | ✅ **ACTIVE** — free, ~3-30s/img |
| `gemini_image` | image, reference-conditioning | `GEMINI_API_KEY` **with billing** | ❌ key present but image quota = 0 (free tier) |
| `fal_adapter` (FalImage/FalI2V) | image + Kontext edit + i2v | `FAL_KEY` | ❌ no key |
| `flux_adapter` | image (self-hosted) | `FLUX_API_URL` | ❌ unset |
| `hf_space_video` | **t2v — LTX-Video on free HF Space** | `HF_TOKEN` (set), `HF_VIDEO_SPACES=Lightricks/ltx-video-distilled` | ✅ works; **free ZeroGPU quota ≈ 2-3 scenes/day** (120s GPU per scene; resets daily; HF PRO $9/mo = 40 min/day) |
| `kenburns_adapter` | still→video, FFmpeg pan/zoom | ffmpeg (in image) | ✅ **ACTIVE** — $0, unlimited, guaranteed |
| `wan/ltx/cogvideox_adapter` | t2v self-hosted | `*_API_URL` | ❌ unset (mock-tested only) |
| `replicate_wan`, `replicate_xtts` | t2v / TTS paid | `REPLICATE_API_TOKEN` | ❌ unused |
| `kokoro_local` | TTS (Kokoro-82M ONNX, in-worker CPU) | nothing | ✅ **ACTIVE** — $0 |
| `elevenlabs_tts` | TTS | `ELEVENLABS_API_KEY` | ❌ no key (adapter ready) |
| `xtts_adapter` | TTS self-hosted | `XTTS_API_URL` | ❌ unset |
| `whisper_adapter` | STT/subtitles (local) | nothing | ✅ ACTIVE |
| `audiocraft_adapter` | music | `AUDIOCRAFT_API_URL` | ❌ unset → silent-track fallback |
| `groq_llm` | LLM (Llama-3.3-70B) | `GROQ_API_KEY` (set) | ✅ ACTIVE — free tier, **12k TPM limit, hits 429 often** |
| `anthropic_llm` | LLM | `ANTHROPIC_API_KEY` | ❌ unset → stub responses in research |
| `tavily_research` / `asset_source` (Pexels) | web research / stock | keys | Pexels works for images; **see network block §9** |
| `local_storage` / `s3_storage` | storage | — | local active |

**Storage interface gotcha (fixed 2026-07-06)**: raw `StorageProvider` has
`upload/download` (BytesIO); `services/storage.StorageService` wrapper has
`upload_asset/download_asset`. Adapters must use the compat helpers
**`store_bytes(storage, path, bytes, mime)` / `fetch_bytes(storage, path)`** from
`providers/storage.py` — they accept either object. Never call `upload_asset` on a raw
provider (that bug crashed 5 adapters).

---

## 7. Data model (Postgres, 25 tables — key ones)

- `organizations / workspaces / workspace_memberships / users / api_keys` — multi-tenant
  auth. **Every business request needs `Authorization: Bearer <JWT>` + `X-Workspace-Id`.**
- `projects` — title, script, duration, aspect_ratio, style, status; Phase B added
  `campaign_id`, `identity_kit_id`, `hook_label`.
- `scenes` — per-project ordered scenes: visual_prompt, narration, duration_seconds,
  image_url (consistent still).
- `jobs` + `job_logs` + `job_status_histories` — pipeline execution, correlation IDs.
- `generated_assets` — every produced artifact (VIDEO_CLIP/VOICEOVER/MUSIC/SUBTITLE_FILE)
  with `generator_name` + `storage_path`.
- `cost_ledgers` — per-stage estimated/actual cost rows.
- `research_artifacts` — facts + licensed stock references (`source_type=stock_licensed`).
- `campaigns` + `identity_kits` — Phase B (migration `005_campaigns_identity`).
- `worker_capacities` — `max_jobs_per_day` (default 250) gating volume.

Migrations: `alembic -c configs/alembic.ini upgrade head` — **on this machine run it
inside the container** (§9): `docker exec -w /workspace vg_backend alembic -c configs/alembic.ini upgrade head`.

---

## 8. API surface (all under `/api/v1`)

```
POST /auth/register|login|refresh|logout        # register returns tokens directly
GET/PATCH /me, PATCH /me/settings
GET/POST /workspaces
GET/POST /projects, GET/PATCH/DELETE /projects/{id}, GET /projects/{id}/download
GET/POST /jobs, GET/DELETE /jobs/{id}           # POST /jobs {project_id} starts pipeline
POST/GET /campaigns, GET /campaigns/{id}        # Phase B fan-out
POST /storage/upload, GET /storage/download/{upload_id}
GET /health, /health/capacity, /ready, /metrics, /metrics/pipeline
```

Smoke recipe (works today):
```bash
TOKEN=$(curl -s -X POST localhost:8000/api/v1/auth/register -H 'Content-Type: application/json' \
  -d '{"email":"x@example.com","password":"Passw0rd!"}' | jq -r .access_token)
WS=$(curl -s -X POST localhost:8000/api/v1/workspaces -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"name":"ws"}' | jq -r .id)
curl -s -X POST localhost:8000/api/v1/campaigns -H "Authorization: Bearer $TOKEN" \
  -H "X-Workspace-Id: $WS" -H 'Content-Type: application/json' \
  -d '{"topic":"3 amazing facts about honey bees","variation_count":1,"duration":15,
       "aspect_ratio":"9:16","style":"cinematic","lane":"motion"}'
# poll GET /campaigns/{campaign_id}; final file: storage/development/{job_id}/output/final.mp4
```

---

## 9. THIS MACHINE's environment constraints (critical — do not rediscover)

1. **ISP blocks `videos.pexels.com`** (SNI-level TLS reset; `images.pexels.com` is fine,
   same Cloudflare IPs). Stock *video* URLs are stored fine but **render cannot download
   them** → that's why `FORCE_AI_VIDEO_GENERATION=true` is set. Do not turn it off on
   this network.
2. **A native macOS Postgres squats on localhost:5432**, shadowing the Docker Postgres on
   loopback. Host-side `alembic`/`psql` hit the wrong server ("role postgres does not
   exist"). **Always run DB commands inside containers** (`docker exec vg_postgres psql
   -U postgres -d video_generation ...`).
3. **`docker restart` does NOT re-read `env_file`.** Env changes require
   `docker-compose up -d --force-recreate backend worker`. Code-only changes: plain
   restart is enough (volume mounts).
4. **Frontend node_modules lives in an anonymous Docker volume** and has corrupted once
   (`@swc/helpers` missing → every page 500). Fix: `docker exec vg_frontend npm install`
   then restart.
5. **Free-tier quotas actually hit**: Groq 12k tokens/min (variation prompt alone is
   ~8.7k → frequent 429 + retry/fallback); Gemini image quota is ZERO without billing;
   HF ZeroGPU ≈ 2-3 LTX scenes/day.
6. `.env` has **duplicate keys** (`TTS_PROVIDER`, `VIDEO_PROVIDER` appear twice — last
   wins: `kokoro_local`, `hf_space`). Deduplicate carefully.

---

## 10. Current working configuration (all free / open-source)

| Stage | Provider | Model |
|---|---|---|
| LLM (script/plan/variations) | Groq free tier | Llama-3.3-70B |
| Scene images | Pollinations (keyless) | FLUX-schnell (open-weight) |
| Video (t2v lane, quota-limited) | HF Space free | **LTX-Video distilled** (480×832) |
| Video (motion lane, unlimited) | local FFmpeg | Ken Burns pan/zoom on FLUX stills |
| Voice | in-worker CPU | Kokoro-82M ONNX |
| Subtitles | in-worker | Whisper |
| Music | none configured | silent-track fallback |
| Render | in-worker | FFmpeg 1080×1920 composite |

`.env` deltas that make this work: `FORCE_AI_VIDEO_GENERATION=true`,
`IMAGE_PROVIDER=pollinations`, `POLLINATIONS_ENABLED=true`, `VIDEO_PROVIDER=hf_space`,
`TTS_PROVIDER=kokoro_local`, `HF_VIDEO_SPACES=Lightricks/ltx-video-distilled`.

---

## 11. Known issues & technical debt

**Pre-existing test failures (10)** — all predate the Phase A+B upgrade; suite is
245 passed / 10 failed; coverage 70.7% vs the 80% CI gate (`pytest.ini`):
- `tests/api/test_api_coverage.py` TestJobsGet/TestJobsCancel happy paths (MagicMock
  leaks into `JobResponse.failure_stage/failure_reason` — mocks need those attrs set).
- `tests/unit/test_asset_generation.py::test_orchestrator_video_generation_fallback`
  (asserts pre-consistency-engine behavior).
- `tests/unit/test_extra_coverage.py::test_prewarm_assets`,
  `test_ffmpeg_composer_direct.py::test_concatenate_scenes`, and 5
  `test_ffmpeg_composition.py` render tests (assert pre-Phase-9 ffmpeg command shapes).

**Other debt**:
- `tests/integration/` doesn't exist though `claude.md` §4 mandates it.
- `gemini_image` cost is logged flat at $0.03/image even for free pollinations images.
- `batch_image_queue` (Redis prompt-dedup) is bypassed by the consistency chain by
  design; `batch_tasks.py` still uses the OLD `upload_asset` calls on a raw provider —
  latent bug if ever re-enabled.
- Campaign `t2v` lane creates no IdentityKit → zero character consistency on that lane
  (by design, documented in model docstring).
- Whole working tree is **uncommitted** (Phase A+B upgrade + this session's fixes —
  see `git status`; commit in logical chunks).
- fal model slugs in config are best-effort; verify at https://fal.ai/models before use.

---

## 12. Quality gap analysis & roadmap (why output is "better but not there yet")

Current output limitations, in impact order, with the intended fix:

1. **Static-feeling visuals** — 2 of 3 scenes were Ken Burns pans, LTX free-tier scenes
   are 480×832 distilled quality. *Fixes*: (a) `FAL_KEY` (~$0.05-0.15/scene i2v lane =
   real motion on consistent stills — the designed sweet spot), (b) HF PRO $9/mo for
   40min GPU/day of LTX, (c) self-host LTX/Wan on a rented GPU and set `LTX_API_URL`.
2. **No animated captions** — retention driver #1 for short-form. **Phase C is designed
   and next**: ASS karaoke (`\k` tags) word-level captions built from the existing
   Whisper word timestamps, burned in at render. Biggest win per engineering hour.
3. **Robotic-ish voice** — Kokoro is fine but flat. `ELEVENLABS_API_KEY` (adapter ready,
   ~$0.02/scene) or XTTS self-hosted; kit-pinned `voice_id` already plumbs through.
4. **Silent music bed** — configure AudioCraft (`AUDIOCRAFT_API_URL`) or add a licensed
   music library adapter; `music.py` interface exists.
5. **Weak hooks** — Groq free-tier 429s force the "fallback" single-variation path.
   Fund Groq dev tier or set `ANTHROPIC_API_KEY`. **Phase D**: Meta Ad Library hook
   miner feeding the variation prompt's archetype bank.
6. **Phase E**: avatar lane (HeyGen-style), Veo adapter (rides `GEMINI_API_KEY` once
   billed), retention-feedback loop scoring hook archetypes against real analytics.

**Platform compliance (production requirement)**: AI-content disclosure labels on
TikTok/YouTube/Meta uploads, C2PA metadata at render, voice cloning only with consent,
no real identifiable people in identity prompts.

---

## 13. How to verify any change (fast loop)

```bash
make test                      # or: python3 -m pytest tests/ -q   (expect the 10 known failures)
docker restart vg_backend vg_worker         # code-only change
docker-compose up -d --force-recreate backend worker   # after .env change
# then run the §8 smoke recipe end-to-end and ffprobe the final.mp4:
docker exec vg_worker ffprobe -v error -show_entries format=duration \
  /workspace/storage/development/<job_id>/output/final.mp4
docker logs vg_worker --tail 100    # structured pipeline logs w/ job ids
```

Grafana (localhost:3001) + `GET /api/v1/metrics/pipeline` for stage timings;
`GET /api/v1/health/capacity` for worker headroom.
