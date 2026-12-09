# Architecture

This document explains how a video travels through the system and why the main design decisions were made.

## Processes

| Process | Entry point | Responsibility |
|---|---|---|
| Dashboard | `python manage.py panel` (`app/panel.py`) | Channel settings, queue, approval, statistics, YouTube connection. Starlette + Jinja2, no front-end build step. |
| Render worker | `python manage.py worker` (`app/worker.py`) | Claims queued videos and runs the production pipeline. Also uploads approved videos, takes hourly statistics snapshots and queues the daily videos. |

Both talk only to the database. Workers claim jobs with `SELECT … FOR UPDATE SKIP LOCKED` (PostgreSQL), write a heartbeat every few seconds and recover jobs left half-finished by a crashed worker, so any number of workers can run in parallel on one or several machines.

## Video lifecycle

```
queued ──► generating ──► approval_pending ──► approved ──► (uploaded + scheduled) ──► published
   ▲            │                 │
   │            ▼                 ▼
   └──── error (retried up to 3×)  rejected ──► replacement queued with the reject reason
```

Every transition is recorded in `video_events`, which powers the dashboard's live log and the per-video history.

## Production pipeline (`app/worker.py`)

1. **Script** – `app/ai/pipeline.py`
   - *Topic gate*: candidates are scored on curiosity, hook strength, payoff, visual potential, originality and verifiability. Weak ideas are dropped **before** any money is spent on research; strong leftovers go into a topic pool for later videos.
   - *Research*: a cheap model (optionally with one web search) returns a fact sheet with sources and confidence levels. Too few reliable facts → a different topic.
   - *Story outline*: the topic is turned into one connected story (hook → context → mechanism → escalation → climax → turning point → result) before any scene is designed.
   - *Script & scene plan*: structured JSON (narration, template, template data, footage queries, fact ids) validated against the template catalog in `engine/templates.py`.
   - *Repairs*: rule violations are first fixed for free in code, then with a small **patch** request that rewrites only the broken scenes.
   - *Fixing editor*: rewrites the draft into a final version (returned as a patch). Skipped if it would exceed `AI_VIDEO_BUDGET`; if the budget is gone and a template error remains, an AI-free last resort converts the broken scenes into safe templates without touching the narration.
   - All steps share one cached system prompt and one JSON schema, so the large rules text is paid for once per video.
2. **Voiceover** – `app/voiceover.py`
   - The whole narration is synthesized in one pass (more natural intonation) and cut at scene boundaries using word timings; falls back to scene-by-scene synthesis if the boundaries cannot be matched.
   - Foreign names get a channel-language pronunciation for the voice while subtitles keep the original spelling; foreign phrases marked `[[like this]]` can be read by a second, native voice.
   - Providers: Edge (free), Google Chirp 3 HD (switches to Edge when the monthly free quota is used up) and ElevenLabs. Every call is logged with characters and cost.
3. **Media** – `app/media.py`, `app/art.py`
   - Photos and clips from Wikimedia Commons, Wikipedia, iNaturalist, Openverse, museum open-access APIs, Pexels and Pixabay. Each candidate is filtered by licence (commercial use required), size, sensitivity and **relevance** (title/description must match the scene's subject), then cropped to 9:16 with a saliency-aware crop.
   - Silhouettes (PhyloPic), icons (Iconify) and world maps (Natural Earth / TopoJSON) for drawn scenes.
   - Attributions are collected and written into the YouTube description automatically.
   - Rate limits (HTTP 429) are honoured: short waits are respected, long penalties make the source sit out for a while.
4. **Render** – `engine/render.py`
   - The scene engine (`engine/scene/*.js`) is a single HTML page. Playwright opens it in headless Chromium, calls `renderFrame(t)` for every frame and captures screenshots; several browsers render scene ranges in parallel.
   - FFmpeg concatenates the segments, `engine/audio.py` mixes voice, procedural music (`engine/generate_music.py`) and sound effects with ducking, and the result is loudness-normalised to −14 LUFS.
5. **Quality check** – `app/quality.py`
   - Scores the rendered video and the plan: visual variety between scenes (frame signatures), real footage share, text overflow reported by the engine, narration/screen mismatches, pacing, repeated sentences, generic endings.
   - A low *visual* score triggers a visual re-plan: the AI rebuilds only the visuals while the narration stays identical, so the recorded audio is reused.
6. **Approval and upload** – `app/panel.py`, `app/youtube.py`
   - The video waits for approval (or is auto-approved if the channel allows it and the quality check passed).
   - Approved videos are uploaded with the resumable upload protocol (8 MB chunks, resumes after dropped connections) and scheduled for the channel's next free publish slot.

## Data model (simplified)

| Table | Purpose |
|---|---|
| `channels` | Channel settings: language, niche, style guide, voice, design, publish times |
| `videos` | One row per video: status, plan (JSON), notes, files, cost, YouTube state |
| `video_events` | Event log per video |
| `api_calls` | Every paid/free API call with tokens, characters and cost |
| `topic_pool` | Scored topic candidates for reuse |
| `media_usage` | Which photos a channel already used (avoids repeats) |
| `worker_status` | Heartbeats of running workers |
| `schema_migrations` | Applied migration files |

Migrations live in `app/migrations/NNN_name.sql`. Blocks between `-- @postgres` / `-- @sqlite` and `-- @end` run only on that database.

## Configuration and secrets

`app/settings.py` reads everything from environment variables (loaded from `.env`). Nothing secret is stored in code or committed. YouTube tokens live in `data/youtube/` with owner-only permissions. See [SECURITY.md](../SECURITY.md).

## Testing strategy

- External services are replaced by fake sessions that record requests, so tests assert on *what would have been sent* (models, headers, licence filters, cache use, retries) without network access.
- The repository tests run against SQLite and against a real PostgreSQL (through `psql` or `psycopg`).
- The end-to-end test runs the full worker with a real render: channel → queue → script → voice → render → quality check → approval → rejection → regeneration, and checks the AI cost per video.
