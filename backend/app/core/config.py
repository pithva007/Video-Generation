import os
from typing import Optional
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

    # --- Engagement Upgrade (Phase C) ---
    # Word-level animated captions burned at render time from the pipeline's
    # word timestamps. "minimal" keeps the legacy SRT lower-thirds.
    CAPTIONS_ENABLED: bool = True
    CAPTION_STYLE: str = "pop"  # pop, karaoke, minimal
    CAPTION_UPPERCASE: bool = True
    CAPTION_ACTIVE_COLOR: str = "&H0000D7FF&"  # ASS &HAABBGGRR& — gold active word
    CAPTION_FONT: str = "Anton"  # bundled at assets/fonts (OFL licensed)
    CAPTION_FONTS_DIR: str = "/workspace/assets/fonts"

    # Render polish (Task 3)
    TRANSITION_STYLE: str = "crossfade"  # crossfade, cut
    KENBURNS_GRAIN: bool = False  # subtle film-grain pass on Ken Burns clips

    # Music bed (Task 5) — "silent" keeps today's silent-track fallback;
    # "local_library" picks deterministically from assets/music/{style}/*.mp3
    MUSIC_PROVIDER: str = "silent"
    MUSIC_LIBRARY_DIR: str = "/workspace/assets/music"

    # Gemini free-tier TEXT model (Task 4) — image quota is zero, text is fine
    GEMINI_TEXT_MODEL: str = "gemini-2.0-flash"
    # Ordered LLM fallback chain; each entry must have its key configured
    LLM_PROVIDER_ORDER: str = "groq,gemini"
    # Per-scene visual-prompt refinement makes ONE extra LLM call per scene
    # (planning cost = 1 + N calls). Off by default to conserve scarce free-tier
    # tokens: the scene breakdown's visual_description is used directly and the
    # consistency engine still injects the character card verbatim. Turn on only
    # when token budget is plentiful and you want richer per-scene prompts.
    PLANNER_REFINE_SCENE_PROMPTS: bool = False

    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"  # json, console

    class Config:
        env_file = ".env"
        extra = "ignore"

settings = Settings()
