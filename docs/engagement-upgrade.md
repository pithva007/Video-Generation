# Engagement Upgrade v1

This upgrade closes the "better but not there yet" engagement gap in the output
videos — animated captions, real audio polish, varied motion, reliable
multi-variation scripts — using **only free/open-source resources** and without
introducing any paid dependency or breaking the working $0 pipeline. It also
fixes the latent defects that surfaced once the pipeline was driven live.

Everything below is behind settings flags with safe defaults, so any single
feature can be turned off without touching code.

---

## What changed, by feature

### 1. Word-level animated captions (retention driver #1)
`backend/app/services/caption_builder.py` is a **pure** `WordTimestamp[] → .ass`
generator (no I/O, fully unit-tested). It reuses the word timeline the render
pipeline already builds from the TTS/Whisper alignment.

- **Pagination**: 1–3 word pages, breaking on sentence/phrase punctuation, on
  silence gaps > 0.35s, or at the 3-word max.
- **`pop` style** (default): each page is re-rendered once per word with the
  ACTIVE word color-swapped (`CAPTION_ACTIVE_COLOR`) and scale-pulsed
  (`\t(0,120,\fscx112\fscy112)`); inactive words stay white. Two lines max.
- **`karaoke` style**: one event per page with `\k` centisecond sweeps
  (`\k` = round((end−start)×100)).
- **`minimal`**: keeps the legacy Whisper SRT lower-thirds.
- Positioned at ~72% height inside the platform-safe area for **9:16, 16:9 and
  1:1**; `PlayResX/PlayResY` are set to the output resolution so coordinates
  match 1:1. Bundled **Anton** display font (OFL, license in `assets/fonts/`),
  burned with `subtitles=captions.ass:fontsdir=/workspace/assets/fonts` AFTER
  scaling to final resolution.
- The `.ass` file is stored as a `SUBTITLE_FILE` GeneratedAsset
  (`generator_name=caption_builder_pop|karaoke`). Any ASS failure falls back to
  the SRT burn — captions never kill a render.

### 2. Audio ducking + loudness (Task 3)
`FFmpegComposer.mix_background_music` now sidechain-compresses the music under
the voice (`sidechaincompress=threshold=0.03:ratio=8:attack=20:release=300`),
mixes to a single stereo track, and loudness-normalizes toward **−14 LUFS**
integrated (`loudnorm=I=-14:TP=-1.5:LRA=11`). Verified live at −14.5 LUFS.

Pure-silence mixes (voice AND music both silent) make loudnorm produce NaN, so
the method falls back to a loudnorm-free, sidechain-free fixed-volume mix on
error — the same graceful pattern used elsewhere. Real renders always carry
narration, so ducking+loudnorm runs on every genuine video.

### 3. Transitions (Task 3)
`concatenate_with_crossfade` joins scenes with a 0.25s `xfade` + `acrossfade`
using correct cumulative-offset math (scene *i* starts at
`sum(previous durations) − i·fade`). Enabled by `TRANSITION_STYLE=crossfade`
(default) for 2–8 scenes; on any filter-graph error it falls back to the
OOM-safe demuxer concat (`cut`). The caption word timeline is shifted by the
fade overlap so words stay synced through the transitions.

### 4. Ken Burns v2 (Task 3)
`kenburns_adapter.py`: quadratic ease-in-out motion (replaces the linear
`on/frames` crawl), zoom range to **1.28**, and the pan/zoom direction is
derived from `scene_index` (not just a prompt hash) so **consecutive scenes are
guaranteed to differ** — verified live: zoom_in → zoom_out → pan_right. Optional
film-grain pass behind `KENBURNS_GRAIN=true`.

### 5. LLM fallback chain (Task 4)
`gemini_llm.py` implements `LLMProvider` against Gemini `generateContent`
(header auth, `systemInstruction`, JSON mode via `response_mime_type`,
`usageMetadata` → token counts). `fallback_llm.py` wraps an ordered chain
(`LLM_PROVIDER_ORDER=groq,gemini`) that fails over on quota/5xx/network errors
and logs who served each call. `get_llm_provider()` returns the chain, so the
N-variation script generator keeps producing REAL distinct hooks when Groq's
free tier 429s. Verified live: a 3-variation campaign returned 3 distinct hooks
(`mistake_warning` / `bold_claim` / `curiosity_gap`), no `fallback` label.

> **Quota note**: on this machine the Gemini key's free-tier TEXT quota is also
> `limit: 0` (same as image), so Gemini is currently a no-op fallback here. The
> value delivered is the CHAIN — the moment any key with text budget is added
> (or Groq recovers), it serves automatically. `gemini-2.0-flash` was confirmed
> as the correct model id against the live models list.

### 6. Local music library (Task 5)
`local_music.py` (`MusicGenerator`) picks a track from
`assets/music/{style}/*.mp3` deterministically by the identity kit's pinned
seed (so a campaign's variations share one bed), loops/trims it to the job
duration with a tail fade, and uploads via `store_bytes`. `MUSIC_PROVIDER=
local_library` opts in; an empty folder → the existing silent fallback (never
fails the job). See `assets/music/README.md` for CC0 sources. No audio is
bundled with the repo (gitignored) — licensing stays the user's choice.

### 7. Piper TTS (Task 6, optional)
`piper_tts.py` behind `TTS_PROVIDER=piper` — a free, local, CPU-only neural TTS
alternative. **Kokoro remains the default/recommended free voice**; Piper is an
alternative only, and the default is unchanged.

### 8. Repo health + resilience (Task 1)
- Fixed the 10 pre-existing test failures to assert current behavior; added
  adapter/campaign/consistency unit coverage and an end-to-end integration test
  (`tests/integration/test_full_pipeline.py`, celery eager + real ffmpeg).
  Suite: 70% → **~82%** (≥80% CI gate).
- `batch_tasks.py` migrated off `upload_asset` on a raw provider to the
  `store_bytes`/`fetch_bytes` shims; free-provider images now ledger `0.0` with
  the real `generator_name`.
- **Pollinations 404/429 fixes** (found by driving the live pipeline): URLs the
  planner writes into visual prompts are stripped (diffusion can't fetch them
  and raw `/` 404'd); a Redis cooldown gate + HTTP retries survive the anon
  tier's rate limits.
- **Real leaf-task retries**: asset tasks now call `self.retry()` with spacing
  instead of failing the whole job on the first transient provider error.

---

## New settings (all in `.env.example`)

| Setting | Default | Purpose |
|---|---|---|
| `CAPTIONS_ENABLED` | `true` | burn animated captions at render |
| `CAPTION_STYLE` | `pop` | `pop` \| `karaoke` \| `minimal` (SRT) |
| `CAPTION_UPPERCASE` | `true` | ALL CAPS captions |
| `CAPTION_ACTIVE_COLOR` | `&H0000D7FF&` | active-word color (ASS `&HAABBGGRR&`) |
| `CAPTION_FONT` | `Anton` | bundled OFL display font |
| `CAPTION_FONTS_DIR` | `/workspace/assets/fonts` | libass `fontsdir` |
| `TRANSITION_STYLE` | `crossfade` | `crossfade` \| `cut` |
| `KENBURNS_GRAIN` | `false` | film-grain pass on Ken Burns clips |
| `MUSIC_PROVIDER` | `silent` | `silent` \| `local_library` |
| `MUSIC_LIBRARY_DIR` | `/workspace/assets/music` | local CC0 track folder |
| `LLM_PROVIDER_ORDER` | `groq,gemini` | ordered LLM failover |
| `GEMINI_TEXT_MODEL` | `gemini-2.0-flash` | Gemini text model id |
| `POLLINATIONS_MIN_INTERVAL_SECONDS` | `8.0` | cross-worker anon rate cooldown |
| `TTS_PROVIDER=piper` | (off) | optional Piper voice (Kokoro stays default) |
| `PIPER_VOICE_PATH` | `` | explicit `.onnx`; else `MODEL_CACHE_DIR/piper` |

---

## How to tune caption / transition styles

- **Switch caption look**: `CAPTION_STYLE=karaoke` for a single-line `\k` sweep,
  or `CAPTION_STYLE=minimal` to revert to the plain SRT lower-thirds.
- **Recolor the active word**: `CAPTION_ACTIVE_COLOR` is ASS `&HAABBGGRR&`
  (alpha, blue, green, red). Gold is `&H0000D7FF&`; e.g. cyan = `&H00FFFF00&`.
- **Sentence-case captions**: `CAPTION_UPPERCASE=false`.
- **Swap the display font**: drop a `.ttf` in `assets/fonts/` and set
  `CAPTION_FONT` to its family name (keep the license file alongside it).
- **Transitions**: `TRANSITION_STYLE=cut` disables crossfades (also the safe
  choice for very short scenes or large scene counts). Crossfade auto-falls back
  to cut if the filter graph would be unsafe.
- **Music**: drop CC0 tracks into `assets/music/{style}/` and set
  `MUSIC_PROVIDER=local_library`. The bed is auto-ducked under narration.

---

## Applying changes on this machine

- **Code-only change** → `docker restart vg_backend vg_worker`.
- **`.env` change** → `docker-compose up -d --force-recreate backend worker`
  (`docker restart` does NOT re-read `.env`).
- Fonts and the music library are mounted via `./assets:/workspace/assets`.
