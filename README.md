# YT Shorts Automation

**An end-to-end pipeline that researches, writes, voices, animates, quality-checks and publishes YouTube Shorts — with a human approval step in the middle.**

You describe a channel once (niche, tone, voice, design, publish times). From then on the system picks a topic, researches it, writes a documentary-style script, records the voiceover, finds properly licensed images and footage, renders a 1080×1920 / 60 fps video with an animated scene engine, checks the result for common quality problems and waits for your approval. Approved videos are uploaded to YouTube and scheduled automatically.

<p align="center">
  <img src="docs/images/pop.gif" width="200" alt="Pop design">
  <img src="docs/images/paper.gif" width="200" alt="Paper design">
  <img src="docs/images/neon.gif" width="200" alt="Neon design">
  <img src="docs/images/space.gif" width="200" alt="Space design">
</p>
<p align="center"><sub>The same scene engine rendered with four of the eight built-in channel designs. No stock templates, no video editor: every frame is drawn by code.</sub></p>

---

## Highlights

- **Multi-step AI pipeline, not a single prompt.** Topic gate → research with sourced facts → story outline → script & scene plan → a *fixing* editor that rewrites the draft instead of just grading it. Every step uses structured JSON output and a shared, cached system prompt.
- **Cost-aware by design.** A per-video AI budget (default **≈ $0.013**) is enforced at runtime. Cheap repairs (patches for only the broken scenes) are preferred over full rewrites, a topic pool reuses good ideas without new API calls, and an AI-free "last resort" repair keeps a video alive when the budget is spent.
- **Animated scene engine.** 40+ templates (bar races, scale comparisons, maps with moving borders, mechanisms, crowds, timelines, period art, football tactics…) written in plain JavaScript and rendered frame-by-frame in headless Chromium via Playwright, then encoded with FFmpeg.
- **Voiceover with word-level timing.** Free Microsoft Edge voices, Google Chirp 3 HD (with a free-quota guard) or ElevenLabs. Narration is read in one pass and cut at scene boundaries; word timings drive kinetic subtitles. A second "native" voice can read foreign words (great for language-learning channels).
- **Licensing-safe media.** Wikimedia Commons, Wikipedia, iNaturalist, Openverse, museum open-access collections, Pexels and Pixabay — filtered for commercial-use licences, relevance-checked against the scene, attributed automatically in the video description.
- **Original music, no Content ID.** A procedural composer writes a track for every video, fitted to its exact length and mood, with automatic ducking under speech. You can also drop in your own tracks.
- **Automatic quality check.** Every render is scored (visual variety, real footage, text overflow, narration/screen mismatch, pacing, generic endings…). Low visual scores trigger a cheap visual re-plan that keeps the recorded audio.
- **Human in the loop.** A dashboard to generate, review, approve or reject (with reasons that feed the next attempt), plus a live worker log and per-video cost breakdown.
- **YouTube integration.** OAuth 2.0 with PKCE, resumable uploads that survive dropped connections, scheduled publishing, quota handling and a statistics page (views, retention, revenue, Shorts monetization threshold).
- **Two databases, one codebase.** PostgreSQL in production, SQLite for local runs and tests, with numbered SQL migrations.

## How it works

```mermaid
flowchart LR
    A[Channel config] --> B[Topic gate<br/>idea scoring + pool]
    B --> C[Research<br/>sourced facts]
    C --> D[Story outline]
    D --> E[Script &amp; scene plan]
    E --> F[Fixing editor]
    F --> G[Voiceover<br/>Edge / Google / ElevenLabs]
    G --> H[Media search<br/>licence + relevance filters]
    H --> I[Render<br/>Playwright + FFmpeg]
    I --> J[Quality check]
    J -->|visual issues| E2[Visual re-plan<br/>audio kept]
    E2 --> I
    J --> K[Dashboard approval]
    K -->|reject + reason| B
    K -->|approve| L[YouTube upload<br/>scheduled publish]
```

The dashboard (Starlette) and the render worker are separate processes that share the database. The worker claims jobs with row locks (`FOR UPDATE SKIP LOCKED` on PostgreSQL), so you can run several workers on one or more machines.

## Tech stack

| Area | Technology |
|---|---|
| Backend | Python 3.10+, Starlette, Uvicorn, Jinja2 |
| Database | PostgreSQL (psycopg 3) or SQLite, plain SQL migrations |
| AI | Anthropic Claude (Messages API, structured output, prompt caching, optional web search) |
| Voice | Microsoft Edge TTS, Google Cloud Text-to-Speech (Chirp 3 HD), ElevenLabs |
| Rendering | Headless Chromium via Playwright, vanilla JS scene engine, FFmpeg, NumPy for audio |
| Media | Wikimedia Commons, Wikipedia, iNaturalist, Openverse, Art Institute of Chicago, The Met, Pexels, Pixabay, PhyloPic, Iconify, Natural Earth |
| Publishing | YouTube Data API v3 + YouTube Analytics API |

## Quick start

**Requirements:** Python 3.10+, FFmpeg on your `PATH`. PostgreSQL is optional (SQLite works out of the box).

```bash
git clone https://github.com/efegullkan/yt-shorts-automation.git
cd yt-shorts-automation

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium

cp .env.example .env               # Windows: copy .env.example .env
# edit .env: set DATABASE_KIND=sqlite for a local trial, add ANTHROPIC_API_KEY when you're ready

python manage.py setup-db          # create tables
python manage.py check             # verify everything is installed and connected
python manage.py channel-add channels/cosmic_scale.json
python manage.py panel             # dashboard at http://127.0.0.1:8000
python manage.py worker            # in a second terminal: renders queued videos
```

On Windows you can use `setup.bat` once and `start.bat` afterwards; on Linux/macOS, `scripts/setup.sh` and `scripts/start.sh`.

> **Just want to see it render?** `python scripts/render_demo.py` renders the four demo clips above into `data/demo/` — no database, no API keys, no network.
>
> **No API key yet?** The system still runs: without `ANTHROPIC_API_KEY` videos are produced from a built-in sample plan, and Edge voices need no key at all. It's a good way to see the render pipeline work before spending anything.

### Management commands

| Command | What it does |
|---|---|
| `python manage.py check` | Checks Python, FFmpeg, Chromium, the database and every API key, one by one |
| `python manage.py setup-db` | Creates the database (PostgreSQL) and applies migrations |
| `python manage.py panel` | Starts the dashboard |
| `python manage.py worker` | Starts the render worker |
| `python manage.py daily` | Queues today's missing videos for active channels |
| `python manage.py channel-add <file.json>` | Adds or updates a channel from a config file |
| `python manage.py channel-status "<name>" active\|paused\|test` | Changes a channel's status |
| `python manage.py channel-delete "<name>"` | Deletes a channel and its local videos |
| `python manage.py connection-test` | Makes a real, very cheap call to Claude / ElevenLabs / Google TTS |
| `python manage.py voices` | Lists ElevenLabs voices |
| `python manage.py voice-test en` | Renders voice samples so you can pick one for a channel |
| `python manage.py media-test` | Tests the image sources and composes sample music |
| `python manage.py youtube` | Checks YouTube connections and pending uploads |
| `python manage.py sample-channel` | Adds a sample channel |

## Configuration

All settings live in `.env` (see [`.env.example`](.env.example) for every option with comments). The important ones:

| Variable | Purpose |
|---|---|
| `DATABASE_KIND` | `postgres` or `sqlite` |
| `PANEL_PASSWORD` | Protects the dashboard. **Required** if the dashboard is reachable from other machines |
| `ANTHROPIC_API_KEY` | Claude API key (scripts) |
| `AI_VIDEO_BUDGET` | Maximum AI spend per video in USD |
| `TTS_PROVIDER` | `edge`, `google` or `elevenlabs` |
| `TIMEZONE` | Time zone for publish slots and statistics (`Europe/Berlin`, `+03:00`, …) |
| `AUTO_PRODUCTION_TIME` | e.g. `06:00` to queue daily videos automatically |
| `YOUTUBE_UPLOAD` | `1` to upload approved videos automatically |

Channels are configured in the dashboard or with JSON files — see [`channels/`](channels) for four examples (an animal facts channel, a space channel, an economic-history channel with web-verified facts, and a German-for-English-speakers channel that uses a second native voice).

## Project structure

```
app/                 dashboard, worker and business logic
  ai/                Claude client, multi-step pipeline, prompt files
  migrations/        numbered SQL migrations (PostgreSQL + SQLite)
  templates/ static/ dashboard UI (Jinja2 + vanilla JS/CSS)
  panel.py           Starlette routes
  worker.py          job queue consumer: script → voice → media → render → quality → upload
  repo.py, db.py     data access and migrations
  voiceover.py       TTS providers, word timings, pronunciation handling
  media.py, art.py   licensed photos/footage, silhouettes, icons, world maps
  quality.py         automatic quality scoring
  youtube.py         OAuth (PKCE), resumable upload, analytics
engine/              rendering
  scene/             JS scene engine and all templates (runs in headless Chromium)
  render.py          frame rendering + FFmpeg encoding
  templates.py       template catalog and strict data validation
  audio.py           voice/music mix, ducking, loudness
  generate_music.py  procedural composer
channels/            example channel configurations
tests/               unit, integration and end-to-end tests
```

More detail in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Tests

No network or API keys are needed: Claude, ElevenLabs, Google and YouTube are replaced with fakes.

```bash
python -m tests.test_repo sqlite     # data layer (also: psql / postgres modes)
python -m tests.test_ai              # AI pipeline: gates, repairs, budget, editor
python -m tests.test_voice           # voiceover and timing
python -m tests.test_media           # media sources, licences, relevance
python -m tests.test_art             # drawings, maps, design system
python -m tests.test_quality         # automatic quality check
python -m tests.test_youtube         # OAuth, uploads, scheduling, statistics, dashboard
python -m tests.test_end_to_end      # channel → queue → worker → real render → approval → regeneration
```

## Security

- Secrets are read only from `.env`, which is git-ignored. Nothing secret is stored in code or in the repository.
- YouTube refresh tokens and the OAuth client file are stored under `data/youtube/` (git-ignored) with owner-only file permissions; the client secret is never rendered in the dashboard.
- OAuth uses PKCE and single-use `state` values that expire after 15 minutes.
- Set `PANEL_PASSWORD` before exposing the dashboard beyond `127.0.0.1`.

See [SECURITY.md](SECURITY.md) for reporting vulnerabilities.

## Licences and credits

The code is released under the [MIT License](LICENSE). Bundled fonts are under the SIL Open Font License (see `engine/scene/assets/fonts/FONTS.txt`). Media fetched at runtime keeps its own licence; the system only accepts licences that allow commercial use and writes the required attributions into each video's description. Map data: Natural Earth (public domain).

YouTube is a trademark of Google LLC. This project is not affiliated with or endorsed by Google or YouTube.
