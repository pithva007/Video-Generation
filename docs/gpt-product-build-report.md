# AI Video Studio: Product, Build Plan, and Cost Estimate

## Executive Summary

Build a multi-tenant AI video studio that turns one topic, brief, or script into a campaign of realistic short-form videos in 15, 30, 60, or 90 second formats. The product should generate a consistent identity, script variations, voiceover, visual scenes, captions, music, and final vertical exports; then let a user review, edit, render, download, and publish the variants.

The repository is a strong backend foundation, not a finished studio. It already contains FastAPI, PostgreSQL models, Redis/Celery workers, object storage, provider adapters, campaign fan-out, scene generation, FFmpeg rendering, animated captions, audio ducking, transitions, caching, cost ledgers, spend guards, metrics, and integration tests. The major product gap is the user-facing studio workflow and the analytics/feedback loop that learns which creative patterns perform well.

The first production release should optimize for **realistic, watchable, testable creative**, not promise virality. A system can improve the probability of retention and clicks through research, creative analysis, and controlled experiments, but it cannot guarantee that a video will go viral.

## Product Definition

### Target user

Creators, agencies, ecommerce teams, media companies, and performance marketers who need many high-quality short videos from one idea without manually editing every version.

### Core workflow

1. Create a workspace and brand identity kit: visual references, character/host, voice, tone, colors, fonts, logo, CTA, and content rules.
2. Enter a topic, offer, URL, product brief, or existing script.
3. Choose platform and output: TikTok, Instagram Reels, YouTube Shorts, or generic 9:16; duration 15/30/60/90 seconds.
4. Generate a creative plan: audience, angle, hook, claims, scene outline, CTA, and compliance warnings.
5. Generate multiple controlled variations with distinct hooks and the same identity kit.
6. Generate or import assets: licensed stock, user uploads, generated stills, image-to-video motion, voiceover, music, sound effects, and captions.
7. Review in a studio: preview, compare variants, edit script/scene/prompt/caption/timing, regenerate one scene, and rerender.
8. Score and rank variants using transparent creative heuristics and later real performance data.
9. Export platform-ready files and optionally publish through approved integrations.
10. Record outcomes such as impressions, 3-second views, watch time, completion rate, clicks, conversions, and spend to improve future recommendations.

## What Exists in This Repository

### Implemented foundation

- FastAPI API gateway with authentication, workspaces, projects, jobs, campaigns, storage, health, and metrics routes.
- PostgreSQL-backed project, scene, job, asset, generated-file, upload, cost-ledger, and campaign concepts.
- Redis and Celery orchestration with separate planning, research, video, audio, rendering, and cleanup queues.
- Provider adapter pattern for LLM, research, stock assets, image generation, video generation, TTS, music, and Whisper alignment.
- Campaign fan-out for multiple distinct variations and identity consistency.
- FFmpeg composition with 9:16 support, transitions, Ken Burns motion, loudness normalization, audio ducking, and fallback behavior.
- Word-level animated captions using ASS, with pop, karaoke, and minimal styles.
- Research caching, provider fallback, retry/circuit-breaker concepts, cost ledgers, spend guards, Prometheus metrics, and integration coverage.
- Docker Compose, Kubernetes manifests, deployment Dockerfiles, seed scripts, prompts, and operational documentation.

### Important current limitations

- The frontend studio is not yet a complete professional timeline/editor/review experience.
- Meta Ad Library does not expose commercial-ad clicks, CTR, watch time, conversions, or spend. It can provide public creative examples and longevity signals, not a true viral score.
- Platform performance data must come from the user's own connected accounts, approved platform APIs, uploaded reports, or manual imports.
- Current provider endpoints and model slugs need production verification; hosted generation costs and availability change frequently.
- A target of 50 finished videos per minute is not a default application setting. It requires parallel workers, provider quotas, render capacity, queue controls, pre-generated assets, and a cost budget.
- Production security still needs hardening, including replacing permissive CORS/trusted-host settings, rotating default secrets, and moving rate limits to shared Redis or an API gateway.

## Recommended Product Architecture

### Services

- **Web studio:** Next.js/TypeScript application with campaign wizard, asset library, timeline/scene editor, variant matrix, review queue, analytics dashboard, and export center.
- **API control plane:** FastAPI for auth, tenancy, projects, campaigns, creative plans, asset metadata, jobs, billing, analytics ingestion, and signed media URLs.
- **Workflow plane:** Celery initially; use idempotent task records, queue priorities, retries, provider timeouts, and per-workspace concurrency limits.
- **Generation plane:** Adapter-based providers for LLM, TTS, image, image-to-video, stock research, music, and transcription. Every external call records provider, model, duration, token/media units, estimated cost, and status.
- **Render plane:** FFmpeg workers on CPU autoscaling pools. GPU workers are isolated by model/provider and have explicit concurrency limits.
- **Data plane:** PostgreSQL for durable metadata and analytics aggregates, Redis for queues/locks/cache, S3-compatible object storage for media, and a warehouse later for large event volumes.
- **Observability:** Prometheus/Grafana/Loki plus structured request, job, provider, and cost events.

### Creative intelligence loop

The analytics feature should be built as an evidence loop:

1. Collect public inspiration from Meta Ad Library and other permitted sources.
2. Extract observable creative attributes: opening visual, first-line hook, pacing, caption density, shot changes, CTA, offer, duration, and format.
3. Generate several hypotheses, never label them as guaranteed winners.
4. Test variants on the user's own channels with a controlled experiment.
5. Ingest first-party results and calculate normalized metrics by platform, audience, and campaign.
6. Feed statistically meaningful results back into recommendations.

Do not scrape private metrics, bypass platform controls, copy protected creative, impersonate people, or clone voices/faces without documented rights and consent. Every generated or imported asset should carry provenance and license metadata.

## MVP Scope

### Must have

- Workspace, authentication, project and campaign management.
- Identity kit and reusable brand presets.
- Topic/script-to-plan generation with editable scenes.
- 4 supported durations and 9:16 export; add 1:1 and 16:9 where already supported.
- 3-10 variations per campaign, with a configurable hard spend cap.
- Licensed stock and user-uploaded assets, plus one reliable image and one reliable video provider.
- One reliable TTS provider, caption styles, music bed, audio normalization, and FFmpeg rendering.
- Studio preview, scene regeneration, variant comparison, progress/error states, and signed downloads.
- Cost estimate before generation and actual cost after generation.
- Basic creative scorecard based on transparent heuristics: hook clarity, novelty, claim risk, pacing, caption readability, audio quality, and CTA presence.
- Audit logs, moderation/claim checks, provider failure handling, and usage limits.

### Post-MVP

- First-party analytics connectors and CSV import.
- Experiment assignment and winner recommendation.
- Scheduled publishing and approval workflows.
- Team roles, comments, version history, templates, API access, and webhooks.
- Large campaign batches, prewarming, provider routing optimization, and warehouse-based analytics.
- Avatar/voice cloning only after consent, rights, disclosure, and abuse controls are implemented.

## Throughput Plan

Define throughput as **finished exports per minute**, not prompts submitted per minute. A 30-second video with 6 scenes may require 6 still/image generations, 6 motion clips, one voice track, one music mix, caption alignment, and final rendering.

For 50 finished videos per minute, an illustrative design could require:

- 50 final renders/minute, or about 0.83 finished videos/second.
- 300 scene clips/minute for 6 scenes per video.
- At least 50 concurrent render slots if one render averages 60 seconds, before headroom.
- Separate provider quotas and concurrency for image, video, TTS, and LLM stages.
- Queue backpressure, per-tenant quotas, idempotency, retries, dead-letter queues, and cancellation.
- A load test with representative 15/30/60/90-second jobs before making any SLA claim.

The practical rollout should be 1-5 videos/minute for MVP, 10-20/minute after worker and provider tuning, and 50/minute only on a dedicated high-throughput plan with reserved capacity or providers that explicitly support the required concurrency.

## Estimated One-Time Build Cost

These are planning estimates in USD for a small experienced team. They exclude taxes, legal review, paid provider usage, and ongoing operations.

| Scope | Duration | Estimated build cost |
|---|---:|---:|
| MVP productization of this repository | 10-16 weeks | $80,000-$180,000 |
| Production studio with analytics, billing, moderation, and integrations | 5-8 months | $220,000-$500,000 |
| High-throughput platform targeting 50 finished videos/minute | 9-15 months | $500,000-$1,200,000+ |

### MVP budget allocation

| Workstream | Estimate |
|---|---:|
| Frontend studio, review, and export UX | $25,000-$60,000 |
| Backend product APIs, tenancy, job UX, and billing hooks | $20,000-$45,000 |
| Provider integration, rendering, reliability, and cost controls | $20,000-$45,000 |
| Analytics foundation, moderation, provenance, and security hardening | $10,000-$25,000 |
| QA, load testing, deployment, and documentation | $5,000-$15,000 |

## Estimated Monthly Operating Cost

Actual cost depends primarily on video model choice, clip duration, resolution, retries, storage retention, and volume. The ranges below are infrastructure planning numbers, not vendor quotes.

| Usage profile | Approximate monthly platform spend |
|---|---:|
| Development/demo: 100 finished videos/month | $100-$500 |
| Early production: 5,000 videos/month | $2,000-$12,000 |
| Growth: 50,000 videos/month | $15,000-$80,000 |
| High throughput: 50/minute sustained for 8 hours/day | $60,000-$300,000+ |

Typical cost categories:

- Video/image generation: usually the dominant variable cost; model and clip pricing must be confirmed before launch.
- TTS, LLM, transcription, and research APIs: often small relative to video generation but significant at high variation counts.
- GPU/CPU workers: roughly $500-$10,000+/month depending on whether capacity is on-demand, reserved, or self-hosted.
- Database, Redis, object storage, CDN, logs, monitoring, backups, and egress: roughly $300-$8,000+/month by scale.
- Human review, moderation, support, legal, and content operations are not included.

### Example unit economics model

Use a per-video calculator before exposing a generation button:

```text
estimated_video_cost =
  llm_cost
  + research_cost
  + image_cost_per_scene * image_scene_count
  + video_cost_per_clip * video_clip_count
  + tts_cost
  + transcription_cost
  + music_cost
  + gpu_render_cost
  + storage_and_egress_cost
  + retry_reserve
```

For a 6-scene campaign with 10 variations, multiply scene-level costs by 60 and add a retry reserve of 10-20%. Show the estimate, maximum spend, and provider choices to the user before dispatch. The repository's spend guards and cost ledger are the correct foundation for this behavior.

## Delivery Plan

### Phase 0: audit and production baseline, 1-2 weeks

Verify provider credentials and model schemas, run the full test suite, establish a representative render benchmark, fix deployment defaults, define supported output contracts, and document real unit prices.

### Phase 1: usable studio MVP, 6-10 weeks

Build the campaign wizard, identity kit, scene editor, media preview, variation matrix, progress UX, regeneration controls, signed downloads, usage limits, and preflight cost estimates.

### Phase 2: reliability and monetization, 3-5 weeks

Add idempotent workflows, job cancellation, dead-letter handling, provider health routing, billing/credits, audit logs, moderation, provenance, and load tests.

### Phase 3: performance intelligence, 4-8 weeks

Add Meta Ad Library inspiration ingestion where permitted, creative feature extraction, first-party analytics import/connectors, experiments, normalized metrics, and evidence-based recommendations.

### Phase 4: scale, 8-20 weeks

Separate GPU pools, autoscaling, queue admission control, prewarming, batch APIs, warehouse analytics, CDN strategy, regional deployment, and a proven 50-video/minute benchmark.

## Acceptance Criteria

- A new user can create one campaign and receive a playable 15-second 9:16 video without operator intervention.
- A 10-variation campaign preserves the identity kit while producing measurably different hooks and scripts.
- A failed provider call retries safely and does not duplicate charges or corrupt the campaign.
- The user sees estimated maximum spend before generation and actual per-stage cost afterward.
- All media has source/provider/license/provenance metadata.
- Captions remain readable and synchronized after transitions and on mobile-sized output.
- A user can regenerate one failed scene without rerunning the entire campaign.
- The system records generation latency, queue time, provider errors, render failures, and cost.
- The platform can demonstrate sustained throughput with a documented benchmark, rather than relying on theoretical worker counts.
- Analytics recommendations identify evidence and uncertainty; they do not claim that Meta data proves virality.

## Prompt for GPT

Use this report and the repository as the source of truth. Act as a principal product architect and staff engineer. First inspect the existing code and classify each recommendation as implemented, partial, or missing. Then produce an implementation plan for the MVP in dependency order, preserving the current FastAPI, PostgreSQL, Redis/Celery, object-storage, provider-adapter, and FFmpeg architecture unless a change is justified.

The plan must include:

1. The exact frontend screens and user journeys for campaign creation, identity kit setup, scene editing, variant comparison, render progress, exports, and analytics.
2. Backend routes, schemas, database migrations, Celery tasks, provider contracts, and event models.
3. A cost-estimation and spend-guard design with formulas and test cases.
4. A compliant Meta/creative-intelligence design that distinguishes public inspiration signals from private first-party performance data.
5. Security, rights management, moderation, provenance, abuse prevention, observability, and data-retention requirements.
6. Load-test scenarios for 1, 5, 20, and 50 finished videos per minute.
7. A prioritized task list with acceptance criteria, dependencies, estimated engineering effort, and the smallest useful first release.

Do not promise virality, invent unavailable Meta metrics, assume every model endpoint is production-ready, or quote provider prices without labeling them as estimates and verifying the current vendor pricing during implementation.

## Bottom-Line Recommendation

Fund and build the MVP as a **$80,000-$180,000, 10-16 week productization project**, using the current repository as the backend starting point. Budget **$2,000-$12,000/month** for an early production workload of about 5,000 finished videos, with a separate contingency for premium video generation. Treat 50 finished videos per minute as a later capacity tier requiring a dedicated benchmark and likely **$500,000-$1,200,000+** of additional platform engineering and infrastructure investment.
