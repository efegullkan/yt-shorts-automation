"""Settings: read from the .env file. Secrets are never kept in code."""
import os
import re
from dataclasses import dataclass
from datetime import timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, ".env"))
except ImportError:  # without python-dotenv only environment variables are used
    pass

def _local_zone(name):
    """Time zone used for publish slots, daily production and statistics.
    TIMEZONE in .env accepts an IANA name (Europe/Berlin, America/New_York) or a fixed offset (+03:00). Default: UTC."""
    name = (name or "").strip()
    m = re.fullmatch(r"(?:UTC)?([+-])(\d{1,2}):?(\d{2})?", name)
    if m:
        delta = timedelta(hours=int(m.group(2)), minutes=int(m.group(3) or 0))
        return timezone(delta if m.group(1) == "+" else -delta, name)
    if name and name.upper() != "UTC":
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(name)
        except Exception:  # unknown name or no tz database (pip install tzdata on Windows)
            print(f"Warning: unknown TIMEZONE {name!r}, falling back to UTC")
    return timezone.utc


LOCAL_TZ = _local_zone(os.environ.get("TIMEZONE", ""))


def _env(name, default=""):
    return (os.environ.get(name) or default).strip()      # an empty value in .env means "use the default"


@dataclass(frozen=True)
class Settings:
    db_kind: str = _env("DATABASE_KIND", "postgres")          # postgres | sqlite
    db_host: str = _env("DB_HOST", "localhost")
    db_port: int = int(_env("DB_PORT", "5432") or 5432)
    db_user: str = _env("DB_USER", "postgres")
    db_password: str = _env("DB_PASSWORD", "")
    db_name: str = _env("DB_NAME", "youtube_automation")
    sqlite_path: str = _env("SQLITE_PATH", os.path.join(ROOT, "data", "local.db"))
    panel_host: str = _env("PANEL_HOST", "127.0.0.1")
    panel_port: int = int(_env("PANEL_PORT", "8000") or 8000)
    panel_password: str = _env("PANEL_PASSWORD", "")
    render_worker: int = int(_env("RENDER_WORKER", "0") or 0)        # 0 = automatic
    # AI (Claude)
    anthropic_key: str = _env("ANTHROPIC_API_KEY", "")
    ai_cheap_model: str = _env("AI_CHEAP_MODEL", "claude-haiku-5-5")
    ai_strong_model: str = _env("AI_STRONG_MODEL", "claude-sonnet-5-5")
    ai_script_model: str = _env("AI_SCRIPT_MODEL", "claude-haiku-5-5")
    ai_revision_model: str = _env("AI_REVISION_MODEL", "claude-haiku-5-5")
    # legacy revision threshold (unused since pipeline_v3: the editor fixes the script directly)
    ai_revision_threshold: float = float(_env("AI_REVISION_THRESHOLD", "7") or 0)
    # AI budget per video (USD): the fixing editor step is skipped if it would exceed this limit
    ai_video_budget: float = float(_env("AI_VIDEO_BUDGET", "0.013") or 0.013)
    # topic gate: no script is written for ideas scoring below this (no money spent on ideas nobody would watch)
    ai_topic_threshold: float = float(_env("AI_TOPIC_THRESHOLD", "7.6") or 7.6)
    # Automatic YouTube upload (stage 3): approved videos are uploaded to the connected channel and scheduled for their publish time
    youtube_upload: bool = _env("YOUTUBE_UPLOAD", "1") == "1"
    youtube_folder: str = _env("YOUTUBE_FOLDER", "") or ""
    # every day after this time the daily videos of active channels are queued automatically ("" = off, e.g. 06:00)
    auto_production_time: str = _env("AUTO_PRODUCTION_TIME", "") or ""
    # automatic quality check (AI-free, free): videos scoring below this wait in the dashboard with a warning
    ai_quality_threshold: float = float(_env("AI_QUALITY_THRESHOLD", "6.5") or 6.5)
    # low score for visual reasons: only the visual plan is rebuilt and the video re-rendered (audio stays the same;
    # ~$0.002, only if the video budget allows). 0 = off
    repair_quality_visual: bool = _env("REPAIR_QUALITY_VISUAL", "1") == "1"
    # low score caused by the script: if 1 the video is rejected and regenerated once (topic + research kept, ~$0.005 extra)
    generate_quality_again: bool = _env("GENERATE_QUALITY_AGAIN", "0") == "1"
    topic_pool_day: int = int(_env("TOPIC_POOL_DAY", "21") or 21)       # how many days a topic in the pool counts as fresh
    ai_editor_threshold: float = float(_env("AI_EDITOR_THRESHOLD", "7.5") or 7.5)
    anthropic_version: str = _env("ANTHROPIC_VERSION", "2023-06-01")
    # images (free): Wikimedia Commons needs no key; if a Pexels key is set it is tried first
    pexels_key: str = _env("PEXELS_API_KEY", "")
    visual_commons: bool = _env("VISUAL_COMMONS", "1") not in ("0", "false", "no")
    visual_by_sa: bool = _env("VISUAL_BY_SA", "0") in ("1", "true", "yes")
    # iNaturalist: nature photos of living things (no key; CC0/CC BY only). Used when Commons finds nothing or hits its limit
    visual_inaturalist: bool = _env("VISUAL_INATURALIST", "1") not in ("0", "false", "no")
    # extra free, keyless sources: Wikipedia article photos (only free files hosted on Commons),
    # Openverse (CC photos from Flickr etc.), museums (Art Institute of Chicago, the Met: public-domain paintings)
    visual_wikipedia: bool = _env("VISUAL_WIKIPEDIA", "1") not in ("0", "false", "no")
    visual_openverse: bool = _env("VISUAL_OPENVERSE", "1") not in ("0", "false", "no")
    visual_museums: bool = _env("VISUAL_MUSEUMS", "1") not in ("0", "false", "no")
    # Pixabay (free key, pixabay.com/api/docs): photos + real video clips, no attribution required
    pixabay_key: str = _env("PIXABAY_API_KEY", "")
    # Wikimedia identity: a contact e-mail gives a higher rate limit; an access token (OAuth 2) allows ~10,000 requests/hour
    wikimedia_contact: str = _env("WIKIMEDIA_CONTACT", "")
    wikimedia_key: str = _env("WIKIMEDIA_ACCESS_KEY", "")
    # music: auto (a track from the folder for that mood if there is one, otherwise our own composition) | generate | library
    music_mode: str = _env("MUSIC_MODE", "auto").strip().lower()
    music_folder: str = _env("MUSIC_FOLDER", os.path.join(ROOT, "music"))
    # voiceover: google (Chirp 3 HD, 1M characters/month free) | elevenlabs
    google_tts_key: str = _env("GOOGLE_TTS_API_KEY", "")
    tts_provider: str = _env("TTS_PROVIDER", "")                         # empty = google if a google key is set
    google_tts_free: int = int(_env("GOOGLE_TTS_FREE_CHARS", "1000000") or 0)
    google_tts_usd_1m: float = float(_env("GOOGLE_TTS_USD_1M_CHARS", "30") or 30)
    # 1 (default): once the month's free quota is used up, switch to the Edge voice instead of paying
    google_tts_only_free: bool = _env("GOOGLE_TTS_ONLY_FREE", "1") not in ("0", "false", "no")
    elevenlabs_key: str = _env("ELEVENLABS_API_KEY", "")
    elevenlabs_model: str = _env("ELEVENLABS_MODEL", "eleven_multilingual_v2")
    default_voice_id: str = _env("DEFAULT_VOICE_ID", "")
    elevenlabs_usd_1k: float = float(_env("ELEVENLABS_USD_1K_CHARS", "0.10") or 0.10)
    data_folder: str = _env("DATA_FOLDER", os.path.join(ROOT, "data"))

    @property
    def video_folder(self):
        return os.path.join(self.data_folder, "videos")

    @property
    def temp_folder(self):
        return os.path.join(self.data_folder, "temp")


SETTING = Settings()
