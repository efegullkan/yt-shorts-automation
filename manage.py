#!/usr/bin/env python3
"""
YT Shorts Automation — management commands

    python manage.py check            Checks that everything is installed and connected, one by one
    python manage.py setup-db         Creates the database and sets up/updates the tables
    python manage.py panel            Starts the dashboard (opens in the browser)
    python manage.py worker           Starts the render worker (produces queued videos)
    python manage.py daily            Queues today's missing videos for active channels
    python manage.py sample-channel   Adds a sample channel to try things out
    python manage.py connection-test  Tests the Claude and ElevenLabs keys with a real (very cheap) call
    python manage.py voices           Lists the voices and their IDs in the ElevenLabs account
    python manage.py voice-test en    Generates voice samples (listen and pick one for a channel; Edge or Google)
    python manage.py media-test       Tests the image sources (Wikimedia Commons) and composes sample music
    python manage.py youtube          Checks YouTube connections and pending uploads (does not upload)
    python manage.py channel-add channels/file.json         Adds a channel from a config file (updates it if the name exists)
    python manage.py channel-delete "Channel Name"          Deletes the channel, its dashboard videos and files (YouTube uploads stay)
    python manage.py channel-status "Channel Name" active   Changes the channel status (active / paused / test)
"""
import logging
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)-7s %(message)s", datefmt="%H:%M:%S")


def _done(condition, text, hint=""):
    print(("  [✓] " if condition else "  [✗] ") + text + ("" if condition or not hint else f"\n      → {hint}"))
    return condition


def check():
    print("\nSystem check\n" + "-" * 50)
    all = True
    all &= _done(sys.version_info >= (3, 10), f"Python {sys.version.split()[0]}", "Python 3.10 or newer is required.")
    for modul, package in [("starlette", "starlette"), ("uvicorn", "uvicorn"), ("jinja2", "jinja2"),
                         ("multipart", "python-multipart"), ("dotenv", "python-dotenv"), ("PIL", "pillow"),
                         ("numpy", "numpy"), ("playwright", "playwright"), ("requests", "requests")]:
        try:
            __import__(modul)
            all &= _done(True, f"{package} installed")
        except ImportError:
            all &= _done(False, f"{package} missing", "Run the setup script.")
    all &= _done(bool(shutil.which("ffmpeg")), "FFmpeg", "winget install Gyan.FFmpeg (or your OS package manager) and reopen the terminal.")
    from app.settings import SETTING
    if SETTING.db_kind == "postgres":
        try:
            __import__("psycopg")
            _done(True, "psycopg (PostgreSQL driver) installed")
        except ImportError:
            all &= _done(False, "psycopg missing", "Run the setup script.")
    if not os.path.exists(os.path.join(ROOT, ".env")):
        all &= _done(False, ".env file", "Run the setup script (copies .env.example → .env, then enter your DB password).")
    try:
        from app import db
        with db.transaction() as c:
            c.value("SELECT 1")
        all &= _done(True, f"Database connection ({SETTING.db_kind}: {SETTING.db_name if SETTING.db_kind == 'postgres' else SETTING.sqlite_path})")
        with db.transaction() as c:
            c.value("SELECT COUNT(*) FROM channels")
        all &= _done(True, "Tables are set up")
    except Exception as e:
        all &= _done(False, f"Database: {str(e).strip().splitlines()[0][:150]}",
                        "Is PostgreSQL running and is the password in .env correct? Then: python manage.py setup-db")
    _done(bool(SETTING.anthropic_key), "Claude API key (ANTHROPIC_API_KEY)",
           "Otherwise videos are produced from a sample plan. Add the key to .env, then: python manage.py connection-test")
    _done(bool(SETTING.elevenlabs_key), "ElevenLabs API key (ELEVENLABS_API_KEY)",
           "Otherwise videos are produced without a voiceover.")
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            b.close()
        all &= _done(True, "Headless browser (Chromium) works")
    except Exception as e:
        all &= _done(False, f"Chromium: {str(e).splitlines()[0][:120]}", "python -m playwright install chromium")
    print("-" * 50)
    print("Everything is ready." if all else "Fix what's missing and run it again.")
    return 0 if all else 1


def setup_db():
    from app import db
    from app.settings import SETTING
    if SETTING.db_kind == "postgres":
        if db.create_database():
            print(f"Database created: {SETTING.db_name}")
        else:
            print(f"Database already exists: {SETTING.db_name}")
    n = db.apply_migrations()
    print(f"Tables are up to date ({n} new migrations applied).")
    return 0


def panel():
    import uvicorn
    from app.settings import SETTING
    print(f"\nDashboard: http://{SETTING.panel_host}:{SETTING.panel_port}  (Ctrl+C to stop)\n")
    uvicorn.run("app.panel:app", host=SETTING.panel_host, port=SETTING.panel_port, log_level="warning")
    return 0


def worker():
    from logging.handlers import RotatingFileHandler
    from app import worker as i
    from app.settings import SETTING
    os.makedirs(SETTING.data_folder, exist_ok=True)
    file = RotatingFileHandler(os.path.join(SETTING.data_folder, "worker.log"), maxBytes=2_000_000, backupCount=3,
                                encoding="utf-8")
    file.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s", "%d.%m %H:%M:%S"))
    logging.getLogger().addHandler(file)        # the dashboard's "Live" page shows this file
    i.run(single_once="--single-once" in sys.argv)
    return 0


def daily():
    from app import repo
    result = repo.daily_production()               # the script is written by the AI in the worker
    if not result:
        print("There is no active script channel to produce for.")
    for name, n in result.items():
        print(f"  {name}: " + ("a video is waiting for approval, skipped" if n < 0 else f"{n} videos added to the queue"))
    return 0


def sample_channel():
    from app import repo
    try:
        kid = repo.save_channel({
            "name": "Cosmic Scale", "lang": "en", "content_kind": "script",
            "niche": "Short videos explaining the planets and the scales of the universe with visual comparisons.",
            "style_guide": "Short sentences that spark curiosity. One surprising comparison per video. "
                            "Numbers are sourced and rounded. End with a question to the viewer.",
            "brand_name": "Cosmic Scale", "accent_color": "#ffd24a", "source_note": "Source: NASA",
            "publish_hours": "12:30, 19:00", "daily_video": "1", "status": "test"})
        print(f"Sample channel added (#{kid}). Open it on the dashboard and click 'Generate video'.")
    except repo.ValidationError as e:
        print(f"Channel could not be added: {e}")
    return 0


def connection_test():
    import requests
    from app.settings import SETTING
    from app.ai.claude import Claude, AiError
    print("\nConnection test\n" + "-" * 50)
    if SETTING.anthropic_key:
        try:
            r = Claude(SETTING.anthropic_key, version=SETTING.anthropic_version).call(
                "test", SETTING.ai_cheap_model, "Reply with a JSON object.", "Return {\"ok\": true}.",
                schema={"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"],
                      "additionalProperties": False}, max_tokens=200, effort="low")
            _done(r["json"] == {"ok": True}, f"Claude ({SETTING.ai_cheap_model}) responded, JSON output works "
                                              f"[{r['cost']['cost_usd']:.6f} $, {r['duration_sec']} s]")
            from app.ai.pipeline import TOPIC_SCHEMA
            r2 = Claude(SETTING.anthropic_key, version=SETTING.anthropic_version).call(
                "test", SETTING.ai_strong_model, "Propose YouTube Shorts topics.",
                "Give 1 candidate about the Moon. Scores 1-10.", schema=TOPIC_SCHEMA, max_tokens=1500, effort="medium")
            _done(bool(r2["json"] and r2["json"].get("candidates")),
                   f"Claude ({SETTING.ai_strong_model}) worked with the pipeline's JSON schema [{r2['cost']['cost_usd']:.6f} $]")
        except AiError as e:
            _done(False, f"Claude: {e}", "Check the key and the account balance (console.anthropic.com).")
    else:
        _done(False, "No Claude key", "Add ANTHROPIC_API_KEY to the .env file.")
    if SETTING.elevenlabs_key:
        try:
            r = requests.get("https://api.elevenlabs.io/v1/user/subscription",
                             headers={"xi-api-key": SETTING.elevenlabs_key}, timeout=30)
            if r.status_code == 200:
                d = r.json()
                _done(True, f"ElevenLabs connected: plan {d.get('tier', '?')}, characters used this month "
                             f"{d.get('character_count', '?')} / {d.get('character_limit', '?')}")
            else:
                _done(False, f"ElevenLabs {r.status_code}: {r.text[:150]}", "Check the key.")
        except requests.RequestException as e:
            _done(False, f"ElevenLabs connection error: {e}")
        _done(bool(SETTING.default_voice_id), "Default voice ID (DEFAULT_VOICE_ID)",
               "Pick a voice with `python manage.py voices` and put it in .env or the channel settings.")
    else:
        _done(False, "No ElevenLabs key", "Add ELEVENLABS_API_KEY to the .env file.")
    if SETTING.google_tts_key:
        try:
            from app.voiceover import GoogleTTS
            os.makedirs(os.path.join(SETTING.data_folder, "audio_samples"), exist_ok=True)
            r = GoogleTTS(SETTING.google_tts_key, cache=os.path.join(SETTING.data_folder, "audio_samples")
                          ).voice("Hello, this is a connection test.", "", lang="en")
            _done(True, f"Google TTS connected (Chirp 3 HD, {r['duration']} s of audio generated)")
        except Exception as e:
            _done(False, f"Google TTS: {e}"[:300], "Check the key and that the 'Cloud Text-to-Speech API' is enabled.")
    else:
        print("  - No Google TTS key (GOOGLE_TTS_API_KEY) — recommended for cheap voiceovers")
    return 0


GOOGLE_SAMPLE_VOICES = ["Charon", "Puck", "Fenrir", "Orus", "Algieba", "Kore", "Aoede", "Leda", "Zephyr", "Achernar"]
SAMPLE_TEXT = {
    "tr": "Almanya'da iş çıkışında herkes birbirine aynı şeyi söyler: Schönen Feierabend! Peki bu ne demek?",
    "de": "Wusstest du, dass in einen Jupiter mehr als tausend Erden passen? Schauen wir uns das genauer an.",
    "en": "Did you know that more than a thousand Earths could fit inside Jupiter? Let's look closer.",
}


EDGE_SAMPLE_VOICES = {
    "tr": ["tr-TR-AhmetNeural", "tr-TR-EmelNeural"],
    "de": ["de-DE-ConradNeural", "de-DE-KatjaNeural", "de-DE-KillianNeural", "de-DE-AmalaNeural"],
    "en": ["en-US-AndrewNeural", "en-US-AvaNeural", "en-US-BrianNeural", "en-US-EmmaNeural", "en-US-ChristopherNeural"],
}
# multilingual voices: detect the language of the text themselves (can read a German word in German inside a Turkish narration)
EDGE_MULTI_LINGUAL = ["de-DE-FlorianMultilingualNeural", "de-DE-SeraphinaMultilingualNeural",
                  "en-US-AndrewMultilingualNeural", "en-US-AvaMultilingualNeural",
                  "en-US-BrianMultilingualNeural", "en-US-EmmaMultilingualNeural"]


def voice_test():
    import shutil
    from app.settings import SETTING
    from app.voiceover import GOOGLE_LANG, EdgeTTS, GoogleTTS, edge_installed
    lang = sys.argv[2] if len(sys.argv) > 2 else "en"
    text = " ".join(sys.argv[3:]) or SAMPLE_TEXT.get(lang, SAMPLE_TEXT["en"])
    folder = os.path.join(SETTING.data_folder, "audio_samples")
    os.makedirs(folder, exist_ok=True)
    provider = (SETTING.tts_provider or "").lower() or ("google" if SETTING.google_tts_key else "edge")
    if provider == "google":
        tts = GoogleTTS(SETTING.google_tts_key, cache=folder)
        voices_ = [f"{GOOGLE_LANG.get(lang, 'en-US')}-Chirp3-HD-{name}" for name in GOOGLE_SAMPLE_VOICES]
    else:
        if not edge_installed():
            print("edge-tts is not installed. Run this first:  python -m pip install edge-tts")
            return 1
        tts = EdgeTTS(cache=folder)
        voices_ = EDGE_SAMPLE_VOICES.get(lang, EDGE_SAMPLE_VOICES["en"]) + EDGE_MULTI_LINGUAL
    print(f"\nProvider: {provider}\nText: {text}\n")
    for audio in voices_:
        try:
            r = tts.voice(text, audio, lang=lang)
            shutil.copyfile(r["file"], os.path.join(folder, f"{audio}.mp3"))
            print(f"  ✓ {audio:<36} {r['duration']:.1f} s, {len(r['words'])} word timings")
        except Exception as e:
            print(f"  ✗ {audio}: {str(e)[:140]}")
    print(f"\nFiles: {folder}\nEnter the name of the voice you like in the channel's 'Voice' field on the dashboard.")
    if hasattr(os, "startfile"):
        os.startfile(folder)
    return 0


def media_test():
    from app.settings import SETTING
    from app.media import MUSIC_MOODS, Commons, Pexels, music_library
    cache = os.path.join(SETTING.data_folder, "visual_cache")
    error = 0
    print("\nImages — Wikimedia Commons (no key needed):")
    if not SETTING.visual_commons:
        print("  - Disabled (VISUAL_COMMONS=0).")
    else:
        try:
            cm = Commons(cache, by_sa=SETTING.visual_by_sa)
            for q in ("peregrine falcon", "Brandenburg Gate", "blue whale"):
                result = cm.search(q)
                path = cm.download(result[0]) if result else None
                print(f"  ✓ '{q}': {len(result)} suitably licensed photos" + (f" → {path}" if path else ""))
                if result:
                    print(f"      attribution: {Commons.credit(result[0])}")
        except Exception as e:
            error = 1
            print(f"  ✗ {e}")
    print("\nReal video footage — Wikimedia Commons clips (no key needed):")
    if SETTING.visual_commons:
        try:
            from app.media import video_frames
            cm = Commons(cache, by_sa=SETTING.visual_by_sa)
            for q in ("peregrine falcon", "Falco peregrinus", "Basiliscus"):
                result = cm.search_video(q)
                print(f"  {'✓' if result else '·'} '{q}': {len(result)} suitably licensed clips"
                      + (f" (ilki: {result[0]['alt'][:60]})" if result else ""))
            if result:
                file = cm.download_video(result[0])
                n = video_frames(file, os.path.join(cache, "vid_test"), 3.0)
                print(f"  ✓ Downloaded and split into frames: {n} frames")
        except Exception as e:
            error = 1
            print(f"  ✗ {e}")
    print("\nWildlife photos — iNaturalist (no key needed):")
    if not SETTING.visual_inaturalist:
        print("  - Disabled (VISUAL_INATURALIST=0).")
    else:
        try:
            from app.media import INaturalist
            result = INaturalist(cache, by_sa=SETTING.visual_by_sa).search("peregrine falcon")
            print(f"  {'✓' if result else '·'} 'peregrine falcon': {len(result)} suitably licensed photos")
        except Exception as e:
            print(f"  ✗ {e}")
    print("\nImages + video — Pixabay (optional, free key):")
    if not SETTING.pixabay_key:
        print("  · No key (PIXABAY_API_KEY); that's fine.")
    else:
        try:
            from app.media import Pixabay
            pb = Pixabay(SETTING.pixabay_key, cache)
            print(f"  ✓ photos: {len(pb.search('cheetah'))}, videos: {len(pb.search_video('cheetah'))} results")
        except Exception as e:
            print(f"  ✗ {e}")
    print("\nWikimedia identity: " + ("contact e-mail set" if SETTING.wikimedia_contact else "no contact (WIKIMEDIA_CONTACT recommended)")
          + (", access key present (higher limit)" if SETTING.wikimedia_key else ", no access key"))
    print("\nImages — Pexels (optional):")
    if not SETTING.pexels_key:
        print("  · No key; that's fine, Commons is used.")
    else:
        try:
            px = Pexels(SETTING.pexels_key, cache)
            result = px.search("peregrine falcon", count=3)
            print(f"  ✓ Search works ({len(result)} results)")
        except Exception as e:
            print(f"  ✗ {e}")
    print("\nDrawings (no key needed):")
    try:
        from app.art import Art
        sn = Art(os.path.join(SETTING.data_folder, "art_cache"))
        for name in ("Somniosus microcephalus>Squaliformes", "Panthera leo"):
            steps = []
            v = sn.silhouette(name, diagnosis=steps)
            print(f"  {'✓' if v else '·'} PhyloPic silhouette ({name}): {'found' if v else 'not found'}")
            if not v:
                for a in steps[:12]:
                    print(f"      {a}")
        v = sn.icon("snowflake")
        print(f"  {'✓' if v else '·'} Iconify icon: {v['id'] if v else 'not found'}")
        u = sn.world()
        print(f"  ✓ World map: {len(u)} countries")
    except Exception as e:
        error = 1
        print(f"  ✗ {e}")
    print(f"\nMusic (mode: {SETTING.music_mode}):")
    say = music_library(SETTING.music_folder) if os.path.isdir(SETTING.music_folder) else {r: 0 for r in MUSIC_MOODS}
    for r in MUSIC_MOODS:
        print(f"  {r:<10} " + (f"{say[r]} tracks in the folder" if say[r] and SETTING.music_mode != "generate" else "our own composition"))
    try:
        from engine.generate_music import music_file
        sample = os.path.join(SETTING.data_folder, "music_sample")
        for r in MUSIC_MOODS:
            path = music_file(r, 1, 20, sample)
        print(f"  ✓ Sample compositions written (have a listen): {sample}")
    except Exception as e:
        error = 1
        print(f"  ✗ Music could not be generated: {e}")
    return error


def voices():
    import requests
    from app.settings import SETTING
    if not SETTING.elevenlabs_key:
        print("ELEVENLABS_API_KEY is not set.")
        return 1
    r = requests.get("https://api.elevenlabs.io/v1/voices", headers={"xi-api-key": SETTING.elevenlabs_key}, timeout=30)
    if r.status_code != 200:
        print(f"Error {r.status_code}: {r.text[:200]}")
        return 1
    print(f"\n{'VOICE ID':<26} {'NAME':<22} TRAITS")
    for v in r.json().get("voices", []):
        label = ", ".join(f"{a}" for a in (v.get("labels") or {}).values() if a)
        print(f"{v.get('voice_id', ''):<26} {v.get('name', '')[:21]:<22} {label[:60]}")
    print("\nEnter the ID of the voice you like in the channel settings' 'ElevenLabs voice ID' field.")
    return 0


def add_channel():
    import json
    from app import repo
    if len(sys.argv) < 3:
        print("Usage: python manage.py channel-add channels/file.json")
        return 1
    path = sys.argv[2]
    if not os.path.isabs(path):
        path = os.path.join(ROOT, path)
    with open(path, encoding="utf-8") as fh:
        k = json.load(fh)
    if isinstance(k.get("publish_hours"), list):
        k["publish_hours"] = ", ".join(k["publish_hours"])
    k = {a: (str(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v) for a, v in k.items()}
    var = next((r for r in repo.channels() if repo.name_key(r["name"]) == repo.name_key(k.get("name", ""))), None)
    if var:                                  # the status of an existing channel (active/test/paused) is preserved
        k["status"] = var["status"]
    try:
        kid = repo.save_channel(k, channel_id=var["id"] if var else None)
    except repo.ValidationError as e:
        print("Channel could not be added:")
        for field, message in e.errors.items():
            print(f"  - {field}: {message}")
        return 1
    print(f"Channel {'updated' if var else 'added'}: {k['name']} (#{kid})")
    if not k.get("voice_id"):
        print("  Note: voice_id is empty → DEFAULT_VOICE_ID from .env will be used. Add a channel-specific voice on the dashboard.")
    return 0


def delete_channel():
    from app import repo
    from app.panel import _delete_files, _yt
    if len(sys.argv) < 3:
        print('Usage: python manage.py channel-delete "Channel Name"')
        return 1
    name = " ".join(sys.argv[2:]).strip()
    k = next((r for r in repo.channels() if repo.name_key(r["name"]) == repo.name_key(name)), None)
    if not k:
        print(f"Channel not found (it may already be deleted): {name}")
        return 0
    try:
        files = repo.delete_channel(k["id"], k["name"])
    except repo.ValidationError as e:
        print(f"Channel could not be deleted: {e}")
        return 1
    for d in files:
        _delete_files(d)
    try:
        _yt().delete_token(k["id"])
    except Exception:
        pass
    print(f"Channel deleted: {k['name']} (#{k['id']}, {len(files)} video files)")
    return 0


def channel_status():
    from app import repo
    if len(sys.argv) < 4:
        print('Usage: python manage.py channel-status "Channel Name" active|paused|test')
        return 1
    name, status = " ".join(sys.argv[2:-1]).strip(), sys.argv[-1].strip().lower()
    k = next((r for r in repo.channels() if repo.name_key(r["name"]) == repo.name_key(name)), None)
    if not k:
        print(f"Channel not found (will be retried on the next update): {name}")
        return 1
    try:
        repo.configure_channel_status(k["id"], status)
    except repo.ValidationError as e:
        print(f"Status could not be changed: {e}")
        return 1
    print(f"{k['name']}: {repo.CHANNEL_STATUSES.get(k['status'], k['status'])} → {repo.CHANNEL_STATUSES[status]}")
    return 0


def youtube():
    """Tests the YouTube setup: the client file and each channel's connection (the access token is refreshed, the channel is read)."""
    from app import repo
    from app.worker import youtube_client
    from app.youtube import YouTubeError
    yt = youtube_client()
    print("\nAutomatic YouTube upload:")
    if not yt.has_client():
        print("  ✗ No Google client file. Follow the steps on the dashboard → YouTube page.")
        return 1
    print("  ✓ Google client file present")
    error = 0
    for k in repo.channels():
        b = yt.connection(k["id"])
        if not b["connected"]:
            print(f"  · {k['name']}: not connected (dashboard → 'Connect to YouTube')")
            continue
        try:
            access = yt.access(k["id"], force=True)
            channel = yt._read_channel(access)
            print(f"  ✓ {k['name']} → YouTube channel: {channel['name']}" + (" · auto-approval on" if k.get("auto_approval") else ""))
        except YouTubeError as e:
            error = 1
            print(f"  ✗ {k['name']}: {e}")
    pending = repo.to_upload()
    print(f"  Videos waiting to be uploaded: {len(pending)}")
    return error


COMMANDS = {"check": check, "setup-db": setup_db, "panel": panel, "worker": worker, "daily": daily,
            "sample-channel": sample_channel, "connection-test": connection_test, "voices": voices, "voice-test": voice_test, "media-test": media_test,
            "channel-add": add_channel, "channel-delete": delete_channel, "channel-status": channel_status, "youtube": youtube}

if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command not in COMMANDS:
        print(__doc__)
        sys.exit(1)
    sys.exit(COMMANDS[command]())
