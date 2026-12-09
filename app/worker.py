"""
Render worker: takes videos from the queue in the database one by one, produces them with the engine and stores the result.

- Several workers can run at once (PostgreSQL row locks prevent the same job being taken twice).
- If a video fails it is retried automatically up to 3 times, then it moves to the 'error' status.
- If the worker crashes or is stopped, an unfinished job is recovered automatically on the next start.
"""
import json
import logging
import os
import re
import signal
import socket
import threading
import time
import traceback

from . import repo
from .settings import SETTING

log = logging.getLogger("worker")
_DUR = False
WORKER_NAME = os.environ.get("WORKER_NAME") or f"worker@{socket.gethostname()}"


class Status:
    """The worker's current status; the background heartbeat writes it to the database every few seconds."""

    def __init__(self):
        self.lock = threading.Lock()
        self.d = {"status": "pending", "video_id": None, "stage": "", "detail": "Waiting for the queue", "progress": None}

    def configure(self, **kw):
        with self.lock:
            self.d.update(kw)
        self.write()

    def write(self, new_start=False):
        with self.lock:
            d = dict(self.d)
        try:
            repo.worker_signal(WORKER_NAME, new_start=new_start, **d)
        except Exception:                    # production must not stop if the indicator can't be written
            log.debug("status could not be written", exc_info=True)


STATUS = Status()


def _heart_beat(stop_event):
    while not stop_event.wait(5):
        STATUS.write()


class Cancelled(Exception):
    """The user cancelled production from the dashboard."""


_last_cancel_check = {}


def check_cancel(vid, force=False):
    """Raises Cancelled if a cancel was requested from the dashboard. Checks the database at most once per second."""
    now_ = time.monotonic()
    if not force and now_ - _last_cancel_check.get(vid, 0) < 1.0:
        return
    _last_cancel_check[vid] = now_
    try:
        requested = repo.is_cancel_requested(vid)
    except Exception:                       # don't stop production if it can't be checked
        return
    if requested:
        raise Cancelled()


def report(vid, detail, event=None, progress=None):
    """Sends a detail to the live page; if an event is given it is also written to the video's event history.
    Every report also checks for a cancel request (every pipeline step, every voiceover chunk)."""
    check_cancel(vid)
    STATUS.configure(detail=detail, progress=progress)
    log.info("  #%s %s", vid, detail)
    if event:
        repo.add_event(vid, event, detail)


def _stop(*_):
    global _DUR
    if not _DUR:
        log.info("Stop requested: the worker will exit after the current video (press Ctrl+C again to stop immediately).")
        _DUR = True
    else:
        raise KeyboardInterrupt


def _is_cancelled(vid):
    try:
        check_cancel(vid)
        return False
    except Cancelled:
        return True


def _video_path(video_id):
    return os.path.join(SETTING.video_folder, f"video_{video_id:06d}.mp4")


AUDIO_CACHE = os.path.join(SETTING.data_folder, "audio_cache")


def _script_stage(v, k, record):
    """Writes the plan if there is none. Without an API key it continues with the sample plan (so the system can still be tried)."""
    from .plan_generator import SAMPLE_PLAN
    from .ai.pipeline import Pipeline
    if (v["plan"] or {}).get("scenes"):
        return v["plan"]
    repo.configure_stage(v["id"], "script")
    STATUS.configure(stage="script", detail="Starting the script pipeline", progress=None)
    if not SETTING.anthropic_key:
        log.warning("#%s: no ANTHROPIC_API_KEY → using the sample plan", v["id"])
        plan = json.loads(json.dumps(SAMPLE_PLAN))
        repo.save_plan(v["id"], plan, {"pipeline": "sample_plan", "warning": "No API key; the sample plan was used."})
        return plan
    from .ai.pipeline import PlanProductionError
    # automatic retries share the same video budget (a failed attempt doesn't unlock new money)
    previous_spend = repo.video_ai_spend(v["id"])
    if previous_spend >= SETTING.ai_video_budget * 0.6:
        raise PlanProductionError(f"Previous attempts already spent ${previous_spend:.4f} on this video; to avoid exceeding the video budget "
                               f"(${SETTING.ai_video_budget}), so it is not retried automatically. From the dashboard "
                               f"You can start a new attempt with 'Retry'.", temp=False)
    z = Pipeline(SETTING, record=record, report=lambda m, event=False: report(v["id"], m, "ai" if event else None),
               pool=repo.TopicPool(k["id"], SETTING.topic_pool_day))
    z.spent = previous_spend
    plan, notes = z.generate(k, repo.last_topics(k["id"]), previous=repo.previous_info(v), request=v.get("request") or "",
                          last_outros=repo.last_outros(k["id"]), last_structures=repo.last_structures(k["id"]))
    repo.save_plan(v["id"], plan, notes)
    ed = notes["editor"]
    log.info("#%s script ready: '%s' · editor %s/10%s", v["id"], plan["meta"]["topic"], ed["average"],
             "" if ed["passed"] else " (below the threshold, review carefully)")
    _cost_log(v["id"], "AI")
    return plan


def _tts_sec(voice_id):
    """Provider: TTS_PROVIDER (edge | google | elevenlabs); if empty the channel's voice name and the available keys decide."""
    from .voiceover import (EdgeTTS, ElevenLabs, GoogleTTS, edge_installed, is_edge_voice, is_google_voice)
    # if the format of the voice chosen on the channel identifies the provider, it wins; otherwise TTS_PROVIDER from .env
    if is_edge_voice(voice_id):
        choice = "edge"
    elif is_google_voice(voice_id) and SETTING.google_tts_key:
        choice = "google"
    else:
        choice = (SETTING.tts_provider or "").lower()
    if not choice:
        if voice_id and SETTING.elevenlabs_key:
            choice = "elevenlabs"
        elif SETTING.google_tts_key:
            choice = "google"
        elif edge_installed():
            choice = "edge"
    if choice == "edge":
        return EdgeTTS(cache=AUDIO_CACHE)
    if choice == "google" and SETTING.google_tts_key:
        try:
            remaining = SETTING.google_tts_free - repo.monthly_chars("google")
        except Exception:
            remaining = None
        # free quota only: if this month's free characters are about to run out (5% safety margin), instead of paying
        # the Edge voice is used until the end of the month
        if SETTING.google_tts_only_free and remaining is not None and remaining < SETTING.google_tts_free * 0.05 \
                and edge_installed():
            log.warning("Google TTS: this month's free quota is used up (%s characters left) → Edge voice until the end of the month",
                        max(0, remaining))
            return EdgeTTS(cache=AUDIO_CACHE)
        return GoogleTTS(SETTING.google_tts_key, cache=AUDIO_CACHE, usd_1m=SETTING.google_tts_usd_1m,
                         free_remaining=remaining)
    if choice == "elevenlabs" and SETTING.elevenlabs_key and voice_id and not (is_google_voice(voice_id) or is_edge_voice(voice_id)):
        return ElevenLabs(SETTING.elevenlabs_key, model=SETTING.elevenlabs_model, cache=AUDIO_CACHE,
                          usd_1k=SETTING.elevenlabs_usd_1k)
    return None


def _voice_stage(v, k, plan, record):
    """Voices plans using the new templates (cached). Continues silently if there is no key or voice selected."""
    from engine import templates
    from .voiceover import VoiceError, voice_scenes
    scenes = plan["scenes"]
    if not all(s.get("type") in templates.TEMPLATES for s in scenes):
        return plan                                     # legacy (stage 1) scenes: no voiceover
    if all(s.get("voice") and os.path.exists(os.path.join(AUDIO_CACHE, s["voice"]["file"])) for s in scenes
           if s.get("say")):
        return plan                                     # already voiced
    voice_id = k.get("voice_id") or SETTING.default_voice_id
    tts = _tts_sec(voice_id)
    if tts is None:
        log.warning("#%s: no usable voiceover (edge-tts not installed, no key) → silent video",
                    v["id"])
        return plan
    repo.configure_stage(v["id"], "audio")
    STATUS.configure(stage="audio", detail=f"Voiceover starting ({tts.provider})", progress=0)
    foreign = (k.get("foreign_voice") or "").strip()
    foreign_tts = _tts_sec(foreign) if foreign else None
    speed = float(k.get("voice_speed") or 1.0)
    pronunciation = (plan.get("meta") or {}).get("pronunciation") or []

    def read(h):
        voice_scenes(scenes, tts, voice_id, speed=h, lang=k.get("lang"), record=record,
                            foreign_tts=foreign_tts, foreign_voice=foreign or None, cache=AUDIO_CACHE, pronunciation=pronunciation,
                            progress=lambda i, n, cache: report(v["id"], f"Voiceover {i}/{n}" + (" (from cache)" if cache else ""),
                                                              progress=i / n))
    try:
        read(speed)
    except VoiceError as e:
        # If Google returns a permanent error (billing disabled, invalid key, API not enabled...) the video
        # isn't dropped: this video is read with the Edge voice
        if getattr(tts, "provider", "") != "google" or e.temp:
            raise
        from .voiceover import EdgeTTS, edge_installed
        if not edge_installed():
            raise
        log.warning("#%s Google TTS unavailable (%s) → this video is read with the Edge voice", v["id"], str(e)[:200])
        report(v["id"], f"Google voice unavailable, switched to the Edge voice: {str(e)[:160]}", event="audio")
        tts = EdgeTTS(cache=AUDIO_CACHE)
        read(speed)
    # Duration safeguard: if the narration came out clearly longer than the target, it is re-read at most 10% faster (Edge is free;
    # the video's characters would be deducted from the free Google quota twice).
    # Going higher was swallowing short words; the real fix is the script's word limit.
    target = float(k.get("target_duration") or 0)
    total = sum(float(s.get("dur") or 0) for s in scenes)
    if target and total > target * 1.12 and getattr(tts, "provider", "") in ("edge", "google"):
        ratio = round(min(1.10, total / (target * 1.04)), 3)
        read(speed * ratio)
        fresh = sum(float(s.get("dur") or 0) for s in scenes)
        report(v["id"], f"The narration was longer than the target ({total:.0f} s, target {target:.0f} s): {round((ratio - 1) * 100)}% "
                        f"read faster → {fresh:.0f} s", event="audio")
    for s in scenes:                                  # keep the file path portable (file name only)
        if s.get("voice"):
            s["voice"]["file"] = os.path.basename(s["voice"]["file"])
    repo.save_plan(v["id"], plan)
    return plan


def _cost_log(vid, title):
    try:
        steps = {}
        for c in repo.video_api_calls(vid):
            name = re.sub(r"_\d+$", "", c["step"])
            steps[name] = steps.get(name, 0.0) + float(c.get("cost_usd") or 0)
        total = sum(steps.values())
        log.info("  #%s %s included total API cost: %.4f $ (%s)", vid, title, total,
                 ", ".join(f"{a} {m:.4f}" for a, m in steps.items()))
    except Exception:
        log.debug("cost summary unavailable", exc_info=True)


VISUAL_CACHE = os.path.join(SETTING.data_folder, "visual_cache")
ART_CACHE = os.path.join(SETTING.data_folder, "art_cache")


def _media_stage(v, k, plan):
    """Finds real photos for the scenes' image queries, picks the music and adds attributions to the description.
    No AI call. Images: Commons → iNaturalist (no key) → Pixabay → Pexels (if a key is set).
    Music: a track from the music/<mood>/ folder if there is one; otherwise a custom composition is generated at render time."""
    from engine import templates
    from .media import (ArtInstitute, Commons, INaturalist, Met, Openverse, Pexels, Pixabay, Wikipedia,
                        add_description_credit, prepare_visuals, music_library, pick_music)
    meta = plan.setdefault("meta", {})
    scenes = plan.get("scenes") or []
    if meta.get("media_ready") or not scenes or not all(s.get("type") in templates.TEMPLATES for s in scenes):
        return plan
    repo.configure_stage(v["id"], "visual")
    STATUS.configure(stage="visual", detail="Preparing visuals", progress=None)
    credits = []
    if any(s.get("broll") for s in scenes):
        # order: Commons (most accurate for the topic, real clips) → iNaturalist (living things) → Pixabay → Pexels (stock).
        # If one hits its limit or finds nothing, the next one is tried.
        # order: Wikipedia article (most accurate for a named event/person/structure) → Commons → iNaturalist (living things) →
        # Openverse (Flickr CC) → Pixabay → Pexels (stock) → museums (period paintings only). All free;
        # every candidate is checked against the topic and the first suitable image is used.
        sources = []
        if SETTING.visual_commons and SETTING.visual_wikipedia:
            sources.append(Wikipedia(VISUAL_CACHE, by_sa=SETTING.visual_by_sa))
        if SETTING.visual_commons:
            sources.append(Commons(VISUAL_CACHE, by_sa=SETTING.visual_by_sa))
        if SETTING.visual_inaturalist:
            sources.append(INaturalist(VISUAL_CACHE, by_sa=SETTING.visual_by_sa))
        if SETTING.visual_openverse:
            sources.append(Openverse(VISUAL_CACHE, by_sa=SETTING.visual_by_sa))
        if SETTING.pixabay_key:
            sources.append(Pixabay(SETTING.pixabay_key, VISUAL_CACHE))
        if SETTING.pexels_key:
            sources.append(Pexels(SETTING.pexels_key, VISUAL_CACHE))
        if SETTING.visual_museums:
            sources += [ArtInstitute(VISUAL_CACHE), Met(VISUAL_CACHE)]
        if sources:
            selected, credits = prepare_visuals(plan, sources, repo.used_media(k["id"]),
                                                   report=lambda m: report(v["id"], m))
            repo.save_media(k["id"], v["id"], selected)
            requested = sum(len((s.get("broll") or [])[:2]) for s in scenes)
            distribution = {}
            for name, _ in selected:
                distribution[name] = distribution.get(name, 0) + 1
            report(v["id"], f"{len(selected)}/{requested} real images added"
                   + (" (" + ", ".join(f"{name} {n}" for name, n in distribution.items()) + ")" if distribution else ""), event="ai")
        else:
            log.warning("#%s: image sources disabled → photo scenes will be drawn as graphics", v["id"])
    # a photo scene with no image found never repeats another photo: its sentence is added to the neighbouring shot
    merged = templates.merge_empty_scenes(scenes)
    if merged:
        report(v["id"], f"Scenes without a suitable image were merged with a neighbouring shot: {', '.join(map(str, merged))}",
               event="ai")
    # a scene that can't be merged (its neighbour isn't suitable either) isn't left empty (grey): it becomes a drawn template
    returned = [i + 1 for i, s in enumerate(scenes) if templates.convert_photoless(s)]
    if returned:
        report(v["id"], f"Scenes without a suitable image were turned into animations: {', '.join(map(str, returned))}", event="ai")
    # topic-specific drawings (silhouette, icon, map): downloaded and cached now, read from the cache at render time
    if any(s.get("type") in templates.DRAWN for s in scenes):
        from .art import Art, prepare_art
        copy = json.loads(json.dumps({"scenes": scenes}))
        try:
            credits += prepare_art(copy, Art(ART_CACHE), report=lambda m: report(v["id"], m))
        except Exception:
            log.warning("#%s: drawings could not be prepared, continuing with fallback drawings", v["id"], exc_info=True)
    mood = meta.get("music_mood") or "energetic"
    path = credit = None
    if SETTING.music_mode == "library" or (SETTING.music_mode == "auto"
                                          and music_library(SETTING.music_folder).get(mood)):
        path, credit = pick_music(SETTING.music_folder, mood, v["id"])
    meta["music"] = os.path.relpath(path, SETTING.music_folder) if path else None
    report(v["id"], f"Music: {meta['music']}" if path else f"Music: custom composition for this video ({mood})")
    meta["description"] = add_description_credit(meta.get("description", ""), credits, credit)
    meta["media_ready"] = True
    repo.save_plan(v["id"], plan)
    repo.update_description(v["id"], meta["description"])
    return plan


def _render_plan(plan):
    """Prepares the copy that goes to render by adding the full paths of audio and image files.
    Drawn scenes get silhouette/icon/map data from the cache (the plan stays light in the database)."""
    from pathlib import Path
    from engine import templates
    copy = json.loads(json.dumps(plan["scenes"]))
    if any(s.get("type") in templates.DRAWN for s in copy):
        from .art import Art, prepare_art
        try:
            prepare_art({"scenes": copy}, Art(ART_CACHE))
        except Exception:
            log.warning("Drawings could not be loaded, fallback drawings will be used", exc_info=True)
    for s in copy:
        if s.get("voice"):
            s["voice"]["file"] = os.path.join(AUDIO_CACHE, s["voice"]["file"])
        for e in s.get("voice_ek") or []:
            e["file"] = os.path.join(AUDIO_CACHE, os.path.basename(e["file"]))
        for m in s.get("media") or []:
            path = os.path.join(VISUAL_CACHE, m["file"])
            m["url"] = Path(path).resolve().as_uri() if os.path.exists(path) else ""
            if m.get("video") and m["url"]:              # real video: pattern of the frame files (engine.js Photo)
                m["video"]["pattern"] = Path(os.path.join(VISUAL_CACHE, m["video"]["folder"])).resolve().as_uri() + "/k_%04d.jpg"
        if s.get("media"):
            s["media"] = [m for m in s["media"] if m.get("url")]
    return copy


def _video_theme(plan, k, video_id=0):
    """Channel theme + the video's own design (palette, motif, drawing style). Derived from the topic for legacy plans."""
    from engine import design
    meta = plan.get("meta") or {}
    choice = design.resolve_design(meta.get("design"), meta.get("topic") or meta.get("title") or "",
                                meta.get("music_mood") or "", video_id)
    return design.apply_to_theme(repo.channel_theme(k), choice)


def _music_path(plan, video_id=0):
    """Path of a library track; otherwise a recipe for our own composition ({"generate": mood, "seed": id})."""
    meta = plan.get("meta") or {}
    name = meta.get("music")
    path = os.path.join(SETTING.music_folder, name) if name else None
    if path and os.path.exists(path):
        return path
    if SETTING.music_mode == "library":
        return None                                     # legacy synth music
    return {"generate": meta.get("music_mood") or "energetic", "seed": video_id}


def _quality_and_repair(v, k, plan, render_plan, result, record, progress=None):
    """Free quality check after rendering. If the low score is caused by the visual stage ONLY the visual plan is rebuilt
    (narration and audio stay the same), images are searched again and the video is re-rendered; the better version is kept.
    If the budget (AI_VIDEO_BUDGET) isn't enough or the problem is the script, the video goes to approval with a warning.
    Returns: (render result, quality result or None)."""
    from engine.render import generate_video
    from .quality import NAMES, evaluate
    from .ai.claude import AiError
    from .ai.pipeline import Pipeline
    vid = v["id"]

    outros = repo.last_outros(k["id"], exclude=vid)

    def meas(rp, path, rs):
        return evaluate({"scenes": rp}, (repo.video(vid) or {}).get("ai_notes") or {}, path,
                           target_duration=k.get("target_duration"), threshold=SETTING.ai_quality_threshold,
                           audit=(rs or {}).get("audit"), last_outros=outros)
    try:
        q = meas(render_plan, _video_path(vid), result)
    except Exception:
        log.warning("#%s quality check could not be run", vid, exc_info=True)
        return result, None
    summary = lambda x: ", ".join(f"{NAMES[a]} {p}" for a, p in x["criteria"].items())
    if q["passed"]:
        repo.save_quality(vid, q)
        report(vid, f"Quality check: {q['score']}/10 ({summary(q)})", event="ai")
        return result, q
    log.warning("#%s quality check %s/10 (threshold %s, weak stage: %s): %s", vid, q["score"], q["threshold"],
                q["weak_stage"], " ".join(q["issues"]))
    if (q["weak_stage"] == "visual" and SETTING.repair_quality_visual and SETTING.anthropic_key
            and not (plan.get("meta") or {}).get("visual_again")):
        spent = sum(float(c.get("cost_usd") or 0) for c in repo.video_api_calls(vid)
                       if not str(c.get("step", "")).startswith("audio"))
        if spent + 0.0025 > SETTING.ai_video_budget:
            report(vid, f"Visual plan repair skipped because it would exceed the budget (${spent:.4f})", event="ai")
        else:
            try:
                notes = (repo.video(vid) or {}).get("ai_notes") or {}
                fresh = Pipeline(SETTING, record=record, report=lambda m, event=False: report(vid, m, "ai" if event else None)
                              ).visual_again(k, plan, notes.get("facts") or [], q["issues"])
            except AiError as e:
                log.warning("#%s visual plan repair failed: %s", vid, e)
                fresh = None
            if fresh:
                fresh = _media_stage(v, k, fresh)
                rp2 = _render_plan(fresh)
                path2 = _video_path(vid)[:-4] + "_new.mp4"
                repo.configure_stage(vid, "render")
                STATUS.configure(stage="render", detail="Re-rendering with the new visual plan", progress=0)
                result2 = generate_video(rp2, path2, theme=_video_theme(fresh, k, vid), worker=SETTING.render_worker or None,
                                    progress=progress, temp_root=SETTING.temp_folder, stop=lambda: _is_cancelled(vid),
                                    music=_music_path(fresh, vid))
                q2 = meas(rp2, path2, result2)
                if q2["score"] > q["score"]:
                    os.replace(path2, _video_path(vid))
                    q2.update(previous_score=q["score"], visual_again=True)
                    repo.save_quality(vid, q2)
                    report(vid, f"Visual plan rebuilt: quality {q['score']} → {q2['score']}/10 ({summary(q2)})", event="ai")
                    return result2, q2
                try:
                    os.remove(path2)
                except OSError:
                    pass
                repo.save_plan(vid, plan)              # the new version isn't better: the first plan and video are kept
                q["visual_again_tried"] = q2["score"]
    repo.save_quality(vid, q)
    return result, q


# ================================================================ YouTube upload (stage 3)
_YT = None


def youtube_client():
    """The dashboard and the worker use the same files: data/youtube/client.json and channel_<id>.json."""
    global _YT
    if _YT is None:
        from .youtube import YouTube
        _YT = YouTube(SETTING.youtube_folder or os.path.join(SETTING.data_folder, "youtube"))
    return _YT


def upload_kind(yt=None, now_=None):
    """Performs uploads that are due. Returns: number of uploaded videos. No error stops the worker."""
    from .youtube import YouTubeError, create_meta
    yt = yt or youtube_client()
    repo.publish_time_passed(now_)
    if not SETTING.youtube_upload:
        return 0
    n = 0
    for v in repo.to_upload(now_):
        if _DUR:
            break
        vid = v["id"]
        if not yt.connection(v["channel_id"])["connected"]:
            repo.upload_error(vid, "The channel is not connected to YouTube: use 'Connect YouTube' on the channel page in the dashboard.",
                                "connection", now_)
            continue
        body, time = create_meta(v, v, now_)
        if not repo.upload_started(vid):
            continue
        # only the file name is stored in the database (video_000029.mp4): the full path is built from the video folder
        file = v.get("file") or ""
        if not os.path.isabs(file):
            file = os.path.join(SETTING.video_folder, os.path.basename(file) or f"video_{vid:06d}.mp4")
        log.info("#%s uploading to YouTube (%s)", vid, f"publish {time}" if time else "publish immediately")
        try:
            result = yt.upload(v["channel_id"], file, body)
            yt_id = result.get("id")
            if not yt_id:
                raise YouTubeError("No video id in the YouTube response.", "temp")
            privacy = ((result.get("status") or {}).get("privacyStatus") or "")
            expected = body["status"]["privacyStatus"]
            warning = ""
            if privacy and privacy != expected:
                warning = (f"YouTube saved the video as '{privacy}' (requested: {expected}). "
                         f"Please check it in YouTube Studio.")
                log.warning("#%s %s", vid, warning)
            repo.upload_finished(vid, yt_id, bool(time), warning)
            log.info("#%s uploaded to YouTube: https://youtube.com/shorts/%s (%s)", vid, yt_id,
                     "goes live at the publish time" if time else "live")
            n += 1
        except YouTubeError as e:
            status = repo.upload_error(vid, str(e), e.kind, now_)
            log.warning("#%s YouTube upload failed (%s): %s → %s", vid, e.kind, e, status)
        except Exception as e:                       # unexpected: retried later
            repo.upload_error(vid, f"{type(e).__name__}: {e}", "temp", now_)
            log.exception("#%s unexpected error during YouTube upload", vid)
    return n


def _upload_loop(dur):
    """A separate thread inside the worker: uploads and scheduled-publish tracking continue while rendering."""
    try:
        repo.half_remaining_uploads()
    except Exception:
        log.warning("Unfinished uploads could not be checked", exc_info=True)
    last_production = 0.0
    last_snapshot = ""
    while not dur.wait(60):
        try:
            upload_kind()
        except Exception:
            log.warning("YouTube upload round failed; retrying in 1 min", exc_info=True)
        # every hour the live views of connected channels are recorded (Analytics → "Today"; ~3 quota units/channel)
        hour = repo.now().astimezone(repo.LOCAL_TZ).strftime("%Y-%m-%d %H")
        if hour != last_snapshot:
            last_snapshot = hour
            try:
                yt = youtube_client()
                if yt.has_client():
                    from . import stats
                    stats.save_all_snapshot(yt, repo.channels())
            except Exception:
                log.warning("Live views could not be recorded", exc_info=True)
        # checked every minute: when the configured time comes (e.g. 00:01) that day's videos are queued immediately;
        # not added again if already added that day
        if SETTING.auto_production_time and time.time() - last_production > 55:
            last_production = time.time()
            try:
                auto_daily_production()
            except Exception:
                log.warning("Automatic daily production failed", exc_info=True)


def auto_daily_production(now_=None):
    """Every day after the configured time (in the configured TIMEZONE) queues the missing videos of active channels in channel
    order. A channel with a video waiting for approval is skipped. Calling it again is harmless: nothing is added if already added that day."""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", (SETTING.auto_production_time or "").strip())
    if not m:
        return None
    now_ = (now_ or repo.now()).astimezone(repo.LOCAL_TZ)
    if (now_.hour, now_.minute) < (int(m.group(1)), int(m.group(2))):
        return None
    result = repo.daily_production(ref=now_)
    added = sum(x for x in result.values() if x > 0)
    if added:
        log.info("Automatic daily production: %s video(s) queued (%s)", added,
                 ", ".join(f"{a}: {x}" for a, x in result.items() if x > 0))
    return result


def process_one_job():
    """Takes a job from the queue and runs it through the script → voice → render stages.
    Returns: the processed video id or None (queue empty)."""
    from engine.render import PlanError, RenderError, RenderCancel, generate_video
    from .voiceover import VoiceError
    from .ai.claude import AiError

    v = repo.claim_job()
    if not v:
        return None
    vid = v["id"]
    STATUS.configure(status="running", video_id=vid, stage="", detail="Job taken", progress=None)
    k = repo.channel_row(v["channel_id"])
    log.info("Processing video #%s (channel: %s, attempt %s/%s)", vid, v["channel_name"], v["attempt"], repo.MAX_ATTEMPT)

    def record(c):
        repo.save_api(vid, k["id"], c)

    last_percent = [-1]

    def progress(finished, total):
        percent = int(100 * finished / total)
        STATUS.configure(detail=f"Render: {finished}/{total} seconds", progress=finished / total)
        if percent >= last_percent[0] + 10 or finished == total:
            last_percent[0] = percent
            log.info("  #%s render: %%%s", vid, percent)

    try:
        plan = _script_stage(v, k, record)
        check_cancel(vid, force=True)
        plan = _voice_stage(v, k, plan, record)
        check_cancel(vid, force=True)
        plan = _media_stage(v, k, plan)
        check_cancel(vid, force=True)
        repo.configure_stage(vid, "render")
        STATUS.configure(stage="render", detail="Starting headless browsers", progress=0)
        os.makedirs(SETTING.temp_folder, exist_ok=True)
        render_plan = _render_plan(plan)
        result = generate_video(render_plan, _video_path(vid), theme=_video_theme(plan, k, vid),
                           worker=SETTING.render_worker or None, progress=progress, temp_root=SETTING.temp_folder,
                           stop=lambda: _is_cancelled(vid), music=_music_path(plan, vid))
        result, quality = _quality_and_repair(v, k, plan, render_plan, result, record, progress)
        repo.video_done(vid, os.path.basename(_video_path(vid)), result)
        log.info("Video #%s ready: %s s video, %s s render, %s MB → awaiting approval",
                 vid, result["duration_sec"], result["render_sec"], result["size_mb"])
        if quality and quality["passed"]:
            try:                                   # if the channel auto-approves: straight to the publish time without waiting for approval
                slot = repo.approve_auto(vid)
                if slot:
                    log.info("#%s auto-approved → publish %s", vid, slot.strftime("%d.%m.%Y %H:%M"))
            except Exception:
                log.warning("#%s could not be auto-approved; waiting in the approval queue", vid, exc_info=True)
        if quality and not quality["passed"] and quality.get("weak_stage") == "script" and SETTING.generate_quality_again \
                and not v.get("source_video_id"):
            # if the problem is the script (topic/story/pacing), optionally: regenerate once (topic and research are kept)
            fresh = repo.reject(vid, "script", "Automatic quality check: " + " ".join(quality["issues"])[:900], True)
            log.info("#%s weak script → automatic regeneration queued (%s)", vid, fresh)
    except (Cancelled, RenderCancel):
        stage = (repo.video(vid) or {}).get("stage") or ""
        repo.video_cancel_cancelled(vid, stage)
        log.warning("Video #%s was cancelled at the user's request (during %s).", vid, stage or "start")
    except PlanError as e:
        repo.video_error(vid, f"Invalid plan: {e}", repeat=False)
        log.error("Video #%s has an invalid plan and will not be retried: %s", vid, e)
    except (AiError, VoiceError) as e:
        fresh = repo.video_error(vid, str(e), repeat=e.temp)
        log.error("Video #%s %s error: %s → %s", vid, "AI" if isinstance(e, AiError) else "voiceover",
                  e, repo.VIDEO_STATUSES[fresh])
    except RenderError as e:
        fresh = repo.video_error(vid, str(e))
        log.error("Video #%s render error: %s → %s", vid, e, repo.VIDEO_STATUSES[fresh])
    except Exception as e:  # every unexpected error is logged and the worker keeps running
        fresh = repo.video_error(vid, f"{type(e).__name__}: {e}\n{traceback.format_exc()[-2500:]}")
        log.exception("Video #%s unexpected error → %s", vid, repo.VIDEO_STATUSES[fresh])
    finally:
        STATUS.configure(status="pending", video_id=None, stage="", detail="Waiting for the queue", progress=None)
    return vid


def run(wait_sec=3.0, single_once=False):
    signal.signal(signal.SIGINT, _stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _stop)
    os.makedirs(SETTING.video_folder, exist_ok=True)
    try:                                   # new tables shipped with an update are created without waiting for a manual "setup-db"
        from . import db
        fresh = db.apply_migrations(log=lambda m: log.info("Database: %s", m))
        if fresh:
            log.info("Database updated (%s new migration(s)).", fresh)
    except Exception:
        log.warning("Database migrations could not be applied; run 'python manage.py setup-db'.", exc_info=True)
    n = repo.recover_on_startup()
    if n:
        log.warning("%s unfinished video(s) re-queued.", n)
    log.info("Worker ready (%s). Waiting for the queue... (Ctrl+C to stop)", WORKER_NAME)
    STATUS.write(new_start=True)
    heart = threading.Event()
    threading.Thread(target=_heart_beat, args=(heart,), daemon=True).start()
    threading.Thread(target=_upload_loop, args=(heart,), daemon=True, name="youtube").start()
    last_check = 0.0
    while not _DUR:
        try:
            if time.time() - last_check > 300:
                repo.recover_stuck()
                last_check = time.time()
            vid = process_one_job()
            if vid is None:
                if single_once:
                    break
                time.sleep(wait_sec)
        except KeyboardInterrupt:
            raise
        except Exception:
            # database connection lost etc.: wait a bit and retry, don't bring the worker down
            log.exception("Loop error; retrying in 10 s")
            time.sleep(10)
    heart.set()
    STATUS.configure(status="closed", video_id=None, stage="", detail="Worker shut down", progress=None)
    log.info("Worker stopped.")
