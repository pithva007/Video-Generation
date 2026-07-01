"""
Prometheus metrics registry for the AI Video Generation Platform.

All 8 custom metrics defined here. Import and instrument them from
service/worker callsites.  The /metrics endpoint is mounted in main.py
via prometheus_fastapi_instrumentator.
"""
from prometheus_client import Counter, Histogram, Gauge

# ─── 1. Job lifecycle counter ─────────────────────────────────────────────────
# Incremented on every job status transition.
video_jobs_total = Counter(
    "video_jobs_total",
    "Total number of video generation jobs, partitioned by terminal/transition status.",
    ["status"],
)

# ─── 2. Per-stage duration histogram ─────────────────────────────────────────
video_jobs_duration_seconds = Histogram(
    "video_jobs_duration_seconds",
    "Observed duration of each pipeline stage in seconds.",
    ["stage"],
    buckets=[0.5, 1, 2, 5, 10, 30, 60, 120, 300, 600],
)

# ─── 3. Cumulative generation cost counter ───────────────────────────────────
video_generation_cost_total = Counter(
    "video_generation_cost_total",
    "Total estimated generation cost in USD, partitioned by pipeline stage.",
    ["stage"],
)

# ─── 4. Cache hit counters ────────────────────────────────────────────────────
cache_hits_total = Counter(
    "cache_hits_total",
    "Total cache hits, partitioned by cache type (research / fuzzy / plan).",
    ["cache_type"],
)

# ─── 5. Circuit-breaker state gauge ──────────────────────────────────────────
# 0 = closed (healthy), 1 = open (failing fast), 2 = half-open (probing)
circuit_breaker_state = Gauge(
    "circuit_breaker_state",
    "Current circuit-breaker state per AI provider. 0=closed 1=open 2=half-open.",
    ["provider"],
)

# ─── 6. Worker queue depth gauge ─────────────────────────────────────────────
worker_queue_depth = Gauge(
    "worker_queue_depth",
    "Approximate number of pending tasks in each Celery queue, polled every 30 s.",
    ["queue_name"],
)

# ─── 7. Active jobs gauge ────────────────────────────────────────────────────
active_jobs_gauge = Gauge(
    "active_jobs_gauge",
    "Current number of in-flight video generation jobs (non-terminal states).",
)

# ─── 8. HTTP request counter (augments instrumentator's auto metrics) ─────────
# Kept here so unit tests can import & assert without instrumentator dep.
http_requests_total = Counter(
    "http_requests_total",
    "Total HTTP requests processed by the FastAPI gateway.",
    ["method", "path", "status_code"],
)


# ─── Helpers ─────────────────────────────────────────────────────────────────

_CIRCUIT_STATE_MAP = {"closed": 0, "open": 1, "half-open": 2}


def record_circuit_state(provider: str, state: str) -> None:
    """Update the circuit_breaker_state gauge for a given provider."""
    circuit_breaker_state.labels(provider=provider).set(
        _CIRCUIT_STATE_MAP.get(state, 0)
    )


def record_cache_hit(cache_type: str) -> None:
    """Increment cache_hits_total for the given cache_type."""
    cache_hits_total.labels(cache_type=cache_type).inc()


def record_job_status(status: str) -> None:
    """Increment video_jobs_total for the given status label."""
    video_jobs_total.labels(status=status).inc()


def record_stage_duration(stage: str, seconds: float) -> None:
    """Observe a stage duration in the histogram."""
    video_jobs_duration_seconds.labels(stage=stage).observe(seconds)


def record_cost(stage: str, usd: float) -> None:
    """Increment the cost counter for the given stage."""
    video_generation_cost_total.labels(stage=stage).inc(usd)
