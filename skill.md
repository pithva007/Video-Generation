# System Modules & Execution Contracts: Skill.md

This document specifies the technical design, capabilities, dependencies, and recovery profiles for all system modules to be implemented in the AI-Powered Short-Form Video Generation Platform.

---

## 1. Research Module

### Purpose
Extract context, visual styles, historical details, and factual information from a project title and script to augment LLM scene-planning tasks.
* **Inputs**: `title: str`, `script: str`
* **Outputs**: `search_context: str` (markdown payload summarizing research findings), `visual_suggestions: List[str]`
* **Dependencies**: Web Search API (e.g., Tavily, Brave Search, Google Custom Search), LLM Summarizer.
* **Possible Failures**: Search API rate limit, empty query responses, networking timeout.
* **Retry Strategy**: Exponential backoff with jitter on network requests. Max 3 retries.
* **Future Improvements**: RAG pipeline connecting local knowledge repositories or specific YouTube transcripts as structural references.

### Caching Contract
To prevent redundant web scraping operations, the Research module implements Redis-backed caching using the following conventions:
* **Key Pattern**: `research:{topic_hash}:{artifact_type}`
  - `{topic_hash}`: SHA-256 hash of the lowercase, trimmed, alphabetically sorted keyword tokens representing the research query.
  - `{artifact_type}`: The target `ArtifactType` value (e.g., `fact`, `statistic`, `image`).
* **TTL Policy Defaults**:
  - `statistic` / `fact`: 30 days (2,592,000 seconds) - static information decays slowly.
  - `reference_url`: 14 days (1,209,600 seconds).
  - `image` / `video_clip`: 7 days (604,800 seconds) - visual trends require periodic updates.

---

## 2. Planning Module

### Purpose
Divide the user's raw script into a chronological sequence of scenes, determining visual content, pacing, aspect ratio, text-to-speech cues, and background audio directions.
* **Inputs**: `title: str`, `script: str`, `research_context: str`, `aspect_ratio: str`, `duration_seconds: float`
* **Outputs**: `scene_list: List[SceneSchema]` (structured array of scenes containing narrative, timing, visual description, text overlay, and voiceover script).
* **Dependencies**: LLM Planner (e.g., Qwen-2.5-Coder, GPT-4o).
* **Possible Failures**: Non-parseable JSON response from LLM, context length limit, token usage limit.
* **Retry Strategy**: Re-run LLM task with dynamic system message forcing structural constraints. Max 2 retries.
* **Future Improvements**: Visual canvas layout coordination dynamically shifting based on target ratio (9:16 vs 16:9).

---

## 3. Prompt Engineering Module

### Purpose
Compile, sanitize, and optimize raw visual descriptions from the Planning module into high-quality negative/positive generative prompts customized for downstream image/video diffusion models.
* **Inputs**: `raw_scene_description: str`, `style: str`
* **Outputs**: `optimized_visual_prompt: str`, `negative_prompt: str`
* **Dependencies**: LLM Prompt Compiler, Local prompt templates.
* **Possible Failures**: Prompt length overflow, safety/moderation filter match.
* **Retry Strategy**: Non-retryable if moderation flag hit. Fallback to basic safety templates.
* **Future Improvements**: Direct CLIP embedding validation to confirm prompt semantic density before submitting to diffusion models.

---

## 4. Video Generation Module

### Purpose
Synthesize a realistic video segment based on the optimized scene prompt.
* **Inputs**: `optimized_visual_prompt: str`, `duration_seconds: float`, `aspect_ratio: str`, `seed: int`
* **Outputs**: `video_url: str` (S3 path to raw MP4 output)
* **Dependencies**: Video Diffusion API / Model (e.g., Wan-2.1, CogVideoX, LTX-Video, Replicate).
* **Possible Failures**: GPU OOM, generation timeout, API failures.
* **Retry Strategy**: Queue fallback path (e.g., switch provider endpoint or revert to high-quality Image-to-Video scaling).
* **Future Improvements**: Image-to-Video generation using a keyframe from FLUX, followed by motion synthesis using Wan.

---

## 5. Image Generation Module

### Purpose
Fallback or supplemental image generation for static slides, Ken Burns transitions, or keyframes.
* **Inputs**: `optimized_visual_prompt: str`, `aspect_ratio: str`
* **Outputs**: `image_url: str` (S3 path to PNG asset)
* **Dependencies**: Image Diffusion API (e.g., FLUX.1-schnell/dev, Midjourney API).
* **Possible Failures**: Queue timeout, safety filter rejection.
* **Retry Strategy**: Re-prompt with generic description tags. Max 3 retries.
* **Future Improvements**: Local LoRA model loading for custom styling controls.

---

## 6. Speech (TTS) Module

### Purpose
Synthesize natural voiceovers from the planned scene voiceover scripts, ensuring uniform tone, pitch, and timing.
* **Inputs**: `voiceover_text: str`, `voice_profile_id: str`
* **Outputs**: `audio_url: str` (S3 path to WAV file), `word_timestamps: List[WordTimestampSchema]`
* **Dependencies**: TTS Engine (e.g., XTTS-v2, ElevenLabs, OpenAI Audio).
* **Possible Failures**: Synthesizer latency, voice profile database lookup failure, character limit.
* **Retry Strategy**: Attempt fallback voice ID, split text into smaller paragraphs. Max 3 retries.
* **Future Improvements**: Emotional pacing alignment to match local high-action script segments.

---

## 7. Music Module

### Purpose
Select or synthesize appropriate background audio matching the style and emotional trajectory of the video.
* **Inputs**: `music_style: str`, `duration_seconds: float`
* **Outputs**: `music_url: str` (S3 path to MP3 file)
* **Dependencies**: Music Synthesis Engine (e.g., AudioCraft / MusicGen, Suno, Udio).
* **Possible Failures**: Synthesis generation time exceeds job limit, output corruption.
* **Retry Strategy**: Fallback to a static, high-quality, royalty-free audio catalog matching the style tag.
* **Future Improvements**: Audio-to-audio mixing matching the rhythm of voice narration.

---

## 8. Subtitle Module

### Purpose
Generate exact subtitle sequences, timestamps, and style properties for rendering dynamic overlays on the video.
* **Inputs**: `word_timestamps: List[WordTimestampSchema]`, `subtitle_style: str`
* **Outputs**: `subtitle_file_url: str` (S3 path to generated ASS/SRT file)
* **Dependencies**: Whispering/alignment algorithms, ASS format compilers.
* **Possible Failures**: Timestamp misalignment, word overlap.
* **Retry Strategy**: Recalculate alignments using precise character length ratios. Max 2 retries.
* **Future Improvements**: Auto-highlight keywords matching active voice emphasis.

---

## 9. Rendering Module

### Purpose
Assemble video files, audio voiceovers, background tracks, and subtitles into a single consolidated, high-definition MP4.
* **Inputs**: `scene_videos: List[str]`, `voiceovers: List[str]`, `music_track: str`, `subtitles: str`, `output_resolution: str`
* **Outputs**: `final_video_url: str` (S3 path to public MP4 output)
* **Dependencies**: FFmpeg CLI / Python-FFmpeg wrappers.
* **Possible Failures**: Input codec mismatch, scale mismatch, disk out of space, worker timeout.
* **Retry Strategy**: Re-encode intermediate files to standard H.264 profile before assembling. Max 2 retries.
* **Future Improvements**: GPU-accelerated rendering utilizing NVENC on CUDA instances.

---

## 10. Storage Module

### Purpose
Provide a clean abstraction layer for uploading, downloading, and listing object files in local development (MinIO) or cloud production (AWS S3, Cloudflare R2).
* **Inputs**: `file_stream: BytesIO`, `destination_key: str`, `content_type: str`
* **Outputs**: `public_url: str`
* **Dependencies**: Boto3 client, MinIO client.
* **Possible Failures**: Storage timeout, network route issue, credential expiration.
* **Retry Strategy**: Exponential backoff. Max 5 retries.
* **Future Improvements**: Pre-signed URL uploads directly from frontend client to S3, bypassing backend load.

---

## 11. Caching Module

### Purpose
Store query embeddings, processed prompt schemas, and intermediate tasks in memory to reduce API execution costs.
* **Inputs**: `cache_key: str`, `payload: Any`, `ttl_seconds: int`
* **Outputs**: `cached_payload: Any`
* **Dependencies**: Redis instance.
* **Possible Failures**: Redis connection refused, cache eviction.
* **Retry Strategy**: Fail-silent (fall back to direct computation/lookup).
* **Future Improvements**: Vector database caching utilizing semantic similarity.

---

## 12. Workers Module

### Purpose
Coordinate, distribute, and execute tasks across cluster instances using message broker structures.
* **Inputs**: `task_name: str`, `task_payload: dict`
* **Outputs**: `task_id: str`, `execution_result: dict`
* **Dependencies**: Celery, Redis broker.
* **Possible Failures**: Worker down, broker connection loss, deserialization error.
* **Retry Strategy**: Celery auto-retry settings, tasks routing to dedicated failure queues.
* **Future Improvements**: Autoscaling worker nodes based on queue depth metrics.

---

## 13. Monitoring Module

### Purpose
Observe system metrics, GPU execution loads, queue latency, task error rates, and API cost budgets.
* **Inputs**: `metric_name: str`, `value: float`, `tags: dict`
* **Outputs**: Prometheus export metrics, Grafana push logs.
* **Dependencies**: Prometheus client, Sentry SDK.
* **Possible Failures**: Collector endpoint down.
* **Retry Strategy**: Buffer metrics locally. Fail-silent to prevent task blocking.
* **Future Improvements**: Cost allocation calculations per video generated.

---

## 14. Logging Module

### Purpose
Enforce standard JSON logging format across all backend and worker runtimes.
* **Inputs**: `log_message: str`, `log_level: str`, `meta_properties: dict`
* **Outputs**: JSON standard out stream.
* **Dependencies**: Python standard logging, `structlog`.
* **Possible Failures**: Standard out blocking.
* **Retry Strategy**: Drop log or write to backup local disk file.
* **Future Improvements**: Real-time log aggregation into ElasticSearch/Kibana or Vector.dev.

---

## 15. Authentication Module

### Purpose
Handle user registration, login, session issuance, and token verification.
* **Inputs**: `credentials / jwt_token`
* **Outputs**: `user_identity: UserSchema`
* **Dependencies**: JWT engine, Passlib/Bcrypt.
* **Possible Failures**: Database timeout, key expiration.
* **Retry Strategy**: Return clear HTTP 401 error. Non-retryable.
* **Future Improvements**: OAuth2 integration with Google and GitHub.

---

## 16. Projects Module

### Purpose
Store, retrieve, edit, and delete video project records and their configurations (Title, Script, Style).
* **Inputs**: `project_data: ProjectCreateSchema`
* **Outputs**: `project: ProjectResponseSchema`
* **Dependencies**: Database adapter.
* **Possible Failures**: Integrity constraint, database connection timeout.
* **Retry Strategy**: Relational check on inputs, DB transaction retry.
* **Future Improvements**: Multi-user collaboration with shared workspace boards.

---

## 17. Jobs Module

### Purpose
Monitor progress, failures, and transitions of video generation jobs.
* **Inputs**: `project_id: str`
* **Outputs**: `job_status: JobResponseSchema`
* **Dependencies**: Database entity, Celery inspect mechanisms.
* **Possible Failures**: Lost task tracking.
* **Retry Strategy**: Re-sync worker task ID with database record.
* **Future Improvements**: Websocket events publishing updates in real-time.

---

## 18. Uploads Module

### Purpose
Manage secure uploads of audio tracks, custom overlay fonts, or image references.
* **Inputs**: `multipart_file`
* **Outputs**: `asset_metadata: AssetSchema`
* **Dependencies**: Storage provider, file type validation engines.
* **Possible Failures**: Size limit exceeded, file signature spoofing.
* **Retry Strategy**: Prompt user with clean rejection error.
* **Future Improvements**: Deep malware scanning on incoming files.

---

## 19. Downloads Module

### Purpose
Generate high-speed, secure, expiring links for downloading rendered outputs.
* **Inputs**: `project_id: str`
* **Outputs**: `download_url: str`
* **Dependencies**: Storage provider.
* **Possible Failures**: S3 signature error.
* **Retry Strategy**: Regenerate authorization signature.
* **Future Improvements**: Multi-CDN routing for rapid regional file downloads.
