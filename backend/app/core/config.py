import os
from typing import List, Optional
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # Core Runtimes
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    PORT: int = 8000
    HOST: str = "0.0.0.0"
    PROJECT_NAME: str = "AI Video Generation Platform"

    # Security
    JWT_SECRET: str = "super_secret_signing_key_change_me_in_production_1234567890"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440
    CORS_ALLOWED_ORIGINS: str = "http://localhost:3000,https://video-generation-rhfp.vercel.app"
    TRUSTED_HOSTS: str = "localhost,127.0.0.1,testserver"

    # Databases
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/video_generation"
    REDIS_URL: str = "redis://localhost:6379/0"

    # Storage
    STORAGE_PROVIDER: str = "minio"
    STORAGE_ENDPOINT: str = "localhost:9000"
    STORAGE_ACCESS_KEY: str = "minioadmin"
    STORAGE_SECRET_KEY: str = "minioadmin"
    STORAGE_BUCKET_NAME: str = "video-generation-assets"
    STORAGE_SECURE: bool = False

    # Directories
    FFMPEG_PATH: str = "/usr/bin/ffmpeg"
    FFPROBE_PATH: str = "/usr/probe"
    TEMP_DIRECTORY: str = "./temp"
    OUTPUT_DIRECTORY: str = "./storage/outputs"
    UPLOAD_DIRECTORY: str = "./storage/uploads"

    # GPU
    CUDA_VISIBLE_DEVICES: str = "0"
    MODEL_CACHE_DIR: str = "./storage/model_checkpoints"

    # External Provider Keys
    OPENAI_API_KEY: Optional[str] = None
    ANTHROPIC_API_KEY: Optional[str] = None
    GROQ_API_KEY: Optional[str] = None
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    QWEN_API_KEY: Optional[str] = None
    TAVILY_API_KEY: Optional[str] = None
    PEXELS_API_KEY: Optional[str] = None
    REPLICATE_API_TOKEN: Optional[str] = None
    ELEVENLABS_API_KEY: Optional[str] = None
    HF_TOKEN: Optional[str] = None

    # AI Model Adapter Endpoints (Phase 6)
    FLUX_API_URL: Optional[str] = None
    WAN_API_URL: Optional[str] = None
    LTX_API_URL: Optional[str] = None
    COGVIDEOX_API_URL: Optional[str] = None
    XTTS_API_URL: Optional[str] = None
    AUDIOCRAFT_API_URL: Optional[str] = None

    # Alternative provider routing (pragmatic alternatives to self-hosted GPU
    # endpoints above; additive, does not replace the *_API_URL path)
    TTS_PROVIDER: str = "self_hosted"  # self_hosted, replicate, kokoro_local, elevenlabs, piper
    PIPER_VOICE_PATH: str = ""  # explicit .onnx voice; else MODEL_CACHE_DIR/piper/*.onnx
    REPLICATE_XTTS_MODEL: Optional[str] = None
    VIDEO_PROVIDER: str = "self_hosted"  # self_hosted, replicate, hf_space, motion, i2v
    REPLICATE_WAN_MODEL: Optional[str] = None
    # Comma-separated list of Hugging Face Space IDs ("owner/name") hosting a
    # text-to-video Gradio API, tried in order (Spaces come and go, so more
    # than one can be configured as fallbacks).
    HF_VIDEO_SPACES: str = "Lightricks/ltx-video-distilled"
    # Bypasses the stock-asset short-circuit in generate_scene_visual so every
    # scene goes through AI video generation instead. Default off (stock is
    # cheaper/faster in production); flip on only to validate an AI provider path.
    FORCE_AI_VIDEO_GENERATION: bool = False
    # AI-generated visuals are the product default. Licensed stock can be
    # enabled deliberately for campaigns that provide enough distinct clips;
    # it must not silently suppress the configured image/video providers.
    STOCK_ASSETS_ENABLED: bool = False

    # Cost Calculation Token Rates (per 1k tokens)
    LLM_PROMPT_TOKEN_RATE: float = 0.015  # e.g., $0.015/1k tokens
    LLM_COMPLETION_TOKEN_RATE: float = 0.075  # e.g., $0.075/1k tokens
    
    # Redis TTL defaults (in seconds)
    TTL_FACT: int = 2592000          # 30 days
    TTL_STATISTIC: int = 2592000     # 30 days
    TTL_REFERENCE_URL: int = 1209600 # 14 days
    TTL_IMAGE: int = 604800          # 7 days
    TTL_VIDEO_CLIP: int = 604800     # 7 days

    # Optimization Configs (Phase 9)
    BATCH_WINDOW_SECONDS: int = 10
    FUZZY_CACHE_THRESHOLD: float = 0.75
    CIRCUIT_BREAKER_FAILURE_THRESHOLD: int = 5
    CIRCUIT_BREAKER_RESET_TIMEOUT_SECONDS: int = 60
    CACHE_TTL_LLM_PLAN: int = 3600
    WHISPER_MODEL_SIZE: str = "base"

    # --- Consistency Engine & Campaign Providers ---
    GEMINI_API_KEY: Optional[str] = None
    GEMINI_IMAGE_MODEL: str = "gemini-2.5-flash-image"  # "gemini-3-pro-image-preview" for Nano Banana Pro
    FAL_KEY: Optional[str] = None
    FAL_IMAGE_MODEL: str = "fal-ai/flux/schnell"
    FAL_IMAGE_EDIT_MODEL: str = "fal-ai/flux-kontext/dev"
    FAL_I2V_MODEL: str = "fal-ai/ltx-video/image-to-video"  # VERIFY current slug at https://fal.ai/models
    FAL_I2V_EXTRA_INPUT: str = "{}"  # extra model-specific JSON params merged into the i2v payload
    IMAGE_PROVIDER: str = "auto"  # auto, gemini, fal, flux, pollinations
    POLLINATIONS_ENABLED: bool = True  # free keyless open-weight image API (last resort in chain)
    POLLINATIONS_IMAGE_MODEL: str = "flux"
    # The anonymous tier allows roughly one generation every few seconds per
    # IP; parallel scene fan-out must queue behind a shared Redis cooldown or
    # every concurrent request 429s. 0 disables the gate (unit tests).
    POLLINATIONS_MIN_INTERVAL_SECONDS: float = 8.0
    ELEVENLABS_VOICE_ID: str = "21m00Tcm4TlvDq8ikWAM"  # stock voice; replace only with voices you own/licensed
    ELEVENLABS_MODEL: str = "eleven_multilingual_v2"
    DEFAULT_VOICE_ID: str = "standard_male"
    CAMPAIGN_DISPATCH_SPACING_SECONDS: int = 2
    CAMPAIGN_MAX_VARIATIONS: int = 100

    # --- Throughput ---
    # Concurrent image tasks across the whole worker fleet. Must match the Celery
    # worker's --concurrency (docker-compose) times the number of worker replicas,
    # or the throughput model lies about the ceiling.
    #
    # Raising this does NOTHING while IMAGE_PROVIDER=pollinations: that tier serialises
    # every generation behind one fleet-wide Redis lock, so extra workers just queue.
    # See services/throughput.py — the image stage sets the ceiling for the whole
    # pipeline, and it is ~40x short of 50 videos/min on the keyless tier.
    WORKER_CONCURRENCY: int = 2

    # --- Spend guard ---
    # Paid lanes are cheap per clip and brutal at scale: 500 variations x 6 scenes on
    # Replicate i2v is ~$750 of video generation, dispatched in a single loop. The
    # CostLedger only records spend after it happens, so these caps reject BEFORE any
    # paid work is queued. The free 'motion' lane prices to $0 and always passes.
    SPEND_GUARD_ENABLED: bool = True
    MAX_CAMPAIGN_SPEND_USD: float = 25.0  # single campaign; catches the fat-fingered 500
    DAILY_SPEND_CAP_USD: float = 100.0  # rolling 24h; catches the slow bleed of many small ones

    # --- Replicate image-to-video (premium lane) ---
    # Image-to-video, not text-to-video: the still is generated once with the pinned
    # IdentityKit character/seed and the video model may only ANIMATE it. A t2v model
    # redraws the subject every scene, which is what makes generated video look
    # generated. REPLICATE_WAN_MODEL remains the (weaker) t2v fallback.
    #
    # Model slugs and their input schemas drift often — verify at replicate.com/explore
    # before trusting these defaults. The image input is named differently per model
    # (Kling: start_image, Minimax: first_frame_image), hence REPLICATE_I2V_IMAGE_PARAM.
    # THESE COST REAL MONEY per generation. See CampaignLane before enabling.
    I2V_PROVIDER: str = "fal"  # fal, replicate — which engine drives the i2v lane
    REPLICATE_I2V_MODEL: str = "kwaivgi/kling-v1.6-standard"
    REPLICATE_I2V_IMAGE_PARAM: str = "start_image"
    REPLICATE_I2V_EXTRA_INPUT: str = "{}"  # extra model-specific JSON params merged into the payload
    REPLICATE_I2V_COST_PER_CLIP: float = 0.25  # ledgered per clip; update if you switch models

    # --- Hook Intelligence ---
    # Meta's Ad Library API is the only ToS-clean programmatic window onto live ad
    # creative, but it is far narrower than it looks. Read before relying on it:
    #   - It exposes NO clicks, CTR, watch-time, or spend for commercial ads. Those
    #     numbers are private. Any "virality score" built on it would be invented.
    #   - ad_type=ALL (commercial ads) returns results ONLY when ad_reached_countries
    #     is an EU member state or the UK. Everywhere else it silently serves
    #     political/social-issue ads only.
    # What it DOES give us is the creative plus its run dates, and an advertiser who
    # is still paying to run a creative after N days is the strongest public proxy
    # that it converts. Longevity is the signal; everything else is inference.
    META_ACCESS_TOKEN: Optional[str] = None
    META_AD_LIBRARY_COUNTRIES: str = "GB,IE,DE,FR,NL"  # must be EU/UK or commercial ads return empty
    # Below this, an ad has not survived long enough to distinguish a winner from
    # something the advertiser has not switched off yet.
    META_MIN_DAYS_RUNNING: int = 21
    META_AD_LIBRARY_PAGE_SIZE: int = 50

    # --- Engagement Upgrade (Phase C) ---
    # Word-level animated captions burned at render time from the pipeline's
    # word timestamps. "minimal" keeps the legacy SRT lower-thirds.
    CAPTIONS_ENABLED: bool = True
    CAPTION_STYLE: str = "pop"  # pop, karaoke, minimal
    CAPTION_UPPERCASE: bool = True
    CAPTION_ACTIVE_COLOR: str = "&H0000D7FF&"  # ASS &HAABBGGRR& — gold active word
    CAPTION_FONT: str = "Anton"  # bundled at assets/fonts (OFL licensed)
    CAPTION_FONTS_DIR: str = "/workspace/assets/fonts"
    # "none" leaves non-aligned local voices on readable SRT captions. Set to
    # "elevenlabs" to force-align locally generated audio before animated
    # word-level captions are rendered.
    CAPTION_ALIGNMENT_PROVIDER: str = "none"  # none, elevenlabs

    # Render polish (Task 3)
    TRANSITION_STYLE: str = "crossfade"  # crossfade, cut
    KENBURNS_GRAIN: bool = False  # subtle film-grain pass on Ken Burns clips

    # Music bed (Task 5) — "silent" keeps today's silent-track fallback;
    # "local_library" picks deterministically from assets/music/{style}/*.mp3
    MUSIC_PROVIDER: str = "silent"
    MUSIC_LIBRARY_DIR: str = "/workspace/assets/music"

    # Gemini TEXT model - using gemini-pro (most widely available)
    GEMINI_TEXT_MODEL: str = "gemini-pro"
    # Ordered LLM fallback chain; each entry must have its key configured
    LLM_PROVIDER_ORDER: str = "groq,gemini"
    # Per-scene visual-prompt refinement makes ONE extra LLM call per scene
    # (planning cost = 1 + N calls). Off by default to conserve scarce free-tier
    # tokens: the scene breakdown's visual_description is used directly and the
    # consistency engine still injects the character card verbatim. Turn on only
    # when token budget is plentiful and you want richer per-scene prompts.
    PLANNER_REFINE_SCENE_PROMPTS: bool = False

    # Split each scene concept into a still prompt, a motion prompt, and overlay
    # instructions (see prompts/asset_decomposition_prompt.md). Costs ONE extra LLM call
    # per scene — the same 1+N shape as PLANNER_REFINE_SCENE_PROMPTS — but defaults ON,
    # because the alternative is worse than expensive: handing one prompt to both the
    # diffusion model and the video model bakes hologram/UI/text language into the still
    # as garbled pseudo-lettering, and a video with fake writing in it is unwatchable at
    # any price. Turn off only if the token budget is truly exhausted.
    ASSET_DECOMPOSITION_ENABLED: bool = True

    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"  # json, console

    class Config:
        env_file = ".env"
        extra = "ignore"

    def csv(self, value: str) -> List[str]:
        """Return normalized comma-separated configuration values."""
        return [item.strip() for item in value.split(",") if item.strip()]

    @property
    def cors_allowed_origins(self) -> List[str]:
        return self.csv(self.CORS_ALLOWED_ORIGINS)

    @property
    def trusted_hosts(self) -> List[str]:
        return self.csv(self.TRUSTED_HOSTS)

    def production_configuration_errors(self) -> List[str]:
        """Return actionable errors for configurations that cannot safely run jobs.

        Development and tests intentionally support local fallbacks. Production
        must be explicit: accepting a job which can only produce mock output or
        wait on a missing provider is worse than rejecting it at startup.
        """
        errors: List[str] = []
        if self.JWT_SECRET == "super_secret_signing_key_change_me_in_production_1234567890":
            errors.append("JWT_SECRET must be replaced in production.")
        if "*" in self.cors_allowed_origins:
            errors.append("CORS_ALLOWED_ORIGINS must list explicit production origins.")
        if not self.cors_allowed_origins:
            errors.append("CORS_ALLOWED_ORIGINS must not be empty in production.")
        if "*" in self.trusted_hosts:
            errors.append("TRUSTED_HOSTS must list explicit production hosts.")
        if not self.trusted_hosts:
            errors.append("TRUSTED_HOSTS must not be empty in production.")
        if self.STORAGE_PROVIDER not in {"s3", "minio"}:
            errors.append("STORAGE_PROVIDER must be 's3' or 'minio' in production.")
        if not all((self.STORAGE_ENDPOINT, self.STORAGE_ACCESS_KEY, self.STORAGE_SECRET_KEY)):
            errors.append("Object storage endpoint and credentials are required in production.")

        llm_names = set(self.csv(self.LLM_PROVIDER_ORDER))
        if not (("groq" in llm_names and self.GROQ_API_KEY) or ("gemini" in llm_names and self.GEMINI_API_KEY)):
            errors.append("Configure a keyed provider from LLM_PROVIDER_ORDER (groq or gemini).")
        if not self.TAVILY_API_KEY:
            errors.append("TAVILY_API_KEY is required for real production research.")

        image_provider = self.IMAGE_PROVIDER.lower()
        has_image_provider = (
            (image_provider in {"auto", "gemini"} and self.GEMINI_API_KEY)
            or (image_provider in {"auto", "fal"} and self.FAL_KEY)
            or (image_provider in {"auto", "flux"} and self.FLUX_API_URL)
        )
        if not has_image_provider:
            errors.append("Configure a real image provider (GEMINI_API_KEY, FAL_KEY, or FLUX_API_URL).")

        if self.VIDEO_PROVIDER in {"i2v", "fal_i2v"} and self.I2V_PROVIDER == "fal" and not self.FAL_KEY:
            errors.append("FAL_KEY is required when VIDEO_PROVIDER uses fal image-to-video.")
        if self.VIDEO_PROVIDER in {"i2v", "fal_i2v"} and self.I2V_PROVIDER == "replicate" and not self.REPLICATE_API_TOKEN:
            errors.append("REPLICATE_API_TOKEN is required when VIDEO_PROVIDER uses Replicate image-to-video.")
        if self.VIDEO_PROVIDER == "replicate" and not self.REPLICATE_API_TOKEN:
            errors.append("REPLICATE_API_TOKEN is required when VIDEO_PROVIDER=replicate.")
        if self.VIDEO_PROVIDER == "self_hosted" and not any((self.WAN_API_URL, self.LTX_API_URL, self.COGVIDEOX_API_URL)):
            errors.append("A self-hosted video endpoint is required when VIDEO_PROVIDER=self_hosted.")

        if self.TTS_PROVIDER == "elevenlabs" and not self.ELEVENLABS_API_KEY:
            errors.append("ELEVENLABS_API_KEY is required when TTS_PROVIDER=elevenlabs.")
        if self.TTS_PROVIDER == "replicate" and not self.REPLICATE_API_TOKEN:
            errors.append("REPLICATE_API_TOKEN is required when TTS_PROVIDER=replicate.")
        if self.TTS_PROVIDER == "self_hosted" and not self.XTTS_API_URL:
            errors.append("XTTS_API_URL is required when TTS_PROVIDER=self_hosted.")
        if self.CAPTION_ALIGNMENT_PROVIDER == "elevenlabs" and not self.ELEVENLABS_API_KEY:
            errors.append("ELEVENLABS_API_KEY is required when CAPTION_ALIGNMENT_PROVIDER=elevenlabs.")
        return errors

    def validate_startup_configuration(self) -> None:
        if self.ENVIRONMENT.lower() != "production":
            return
        errors = self.production_configuration_errors()
        if errors:
            raise RuntimeError("Invalid production configuration: " + " ".join(errors))

settings = Settings()
