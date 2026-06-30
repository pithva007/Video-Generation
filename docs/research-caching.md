# Research Cache Reuse & Topic Hashing Strategy

This document outlines the design specification for detecting visual and factual query similarity in Phase 4. It ensures the platform avoids redundant scraping of identical or closely related subject matters (e.g. "World War 2 history" vs "WW2 history").

---

## 1. Hashing Pipeline Architecture

When a video generation request is initiated, the platform runs the Title and Script through a sanitization pipeline to produce a unique `topic_hash`.

```
[Raw Title + Script] 
        │
        ▼
[Extract Key Entities / Subject Keywords (via LLM or NLTK)]
        │
        ▼
[Normalize: Lowercase, Strip Punctuation, Trim Whitespace]
        │
        ▼
[Sort Tokens Alphabetically (guarantees order invariance)]
        │
        ▼
[SHA-256 Hash Function] ──► [topic_hash]
```

---

## 2. Tokenization & Normalization Protocol

To ensure search inputs mapping to identical concepts yield the exact same cache keys, we apply a strict normalization protocol:

1. **Entity Extraction**: Filter out filler verbs/articles (e.g. "the", "and", "is", "about"). Keep nouns, locations, historical events, and technical terms.
   * *Example*: `"The Science of Quantum Computing in 2026"` ──► `["science", "quantum", "computing", "2026"]`
2. **Alphabetical Sorting**: Sort keyword array alphabetically to eliminate sentence structure variance.
   * *Example Input A*: `"quantum computing science"` ──► Sorted: `["computing", "quantum", "science"]`
   * *Example Input B*: `"science of quantum computing"` ──► Sorted: `["computing", "quantum", "science"]`
3. **Concatenation**: Join terms using a colon (`:`) separator: `"computing:quantum:science"`.
4. **Hashing**: Generate SHA-256 hex digest:
   * `hash("computing:quantum:science")` = `5b8a6f88...`

---

## 3. Redis Cache Hit/Miss Strategy

When executing a research task:
1. Generate the `topic_hash` for the current project.
2. Check Redis for keys matching `research:5b8a6f88...:*`.
3. If records exist:
   * Validate that the artifacts are still fresh (`cached_until` has not expired).
   * Pull the cached records (scraped images, facts, statistics) and map them to the new job's `ResearchArtifact` database table directly.
   * Skip external Search APIs, saving latency and API cost.
4. If records do not exist:
   * Perform search scraping.
   * Save the scraped outputs to `ResearchArtifact` and write to Redis with the corresponding TTL.
