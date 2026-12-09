"""Data operations: channels, videos, approval flow and the job queue. All SQL lives here."""
import json
import re
from datetime import datetime, time as dtime, timedelta, timezone

from . import db
from .settings import LOCAL_TZ

LANGS = {"tr": "Turkish", "en": "English", "de": "German"}
CONTENT_KINDS = {"script": "Scripted animation", "clip": "Stream clips", "comedy": "Comedy videos"}
CHANNEL_STATUSES = {"active": "Active", "paused": "Paused", "test": "Test"}
VIDEO_STATUSES = {"queued": "Queued", "generating": "Generating", "approval_pending": "Awaiting approval",
                   "approved": "Approved", "rejected": "Rejected", "error": "Error", "published": "Published",
                   "cancel": "Cancelled"}
REJECT_REASONS = {"topic": "Weak topic", "script": "Script / narration", "audio": "Audio", "visual": "Visual error",
                 "info": "Factual error", "other": "Other"}
PRODUCIBLE_KINDS = {"script"}            # clip and comedy pipelines come in stage 5
# Channel design (engine/scene/themes.js). The column is called "backdrop" for backward compatibility.
BACKDROPS = {
    "dark": "Night — dark glass cards, calm lights (general)",
    "space": "Space — starry sky (science, astronomy)",
    "gradient": "Gradient — dark gradient from the accent colour",
    "neon": "Neon — black background, neon grid, glowing frames (technology, gaming)",
    "paper": "Paper — cream background, dark text, hard-shadowed cards (education, language learning)",
    "pop": "Pop — saturated colours, huge headlines, thick frames (entertainment, fun facts)",
    "news": "News — navy studio, red stripe, scrolling ticker (current affairs, tech news)",
    "lux": "Luxury — black and gold, elegant serif headings (history, finance, premium)",
}
STAGES = {"script": "Writing the script", "audio": "Recording voiceover", "visual": "Preparing visuals",
            "render": "Rendering"}
STALL_MINUTES = 20                           # a job stuck in "generating" longer than this is considered crashed
MAX_ATTEMPT = 3


class ValidationError(ValueError):
    def __init__(self, errors):
        super().__init__("; ".join(errors.values()))
        self.errors = errors


def now():
    return datetime.now(timezone.utc)


def _event(c, video_id, event, description=""):
    c.run("INSERT INTO video_events (video_id, event, description) VALUES (%s, %s, %s)",
               (video_id, event, description[:2000]))


# ================================================================ channels
_CHANNEL_COUNTS = """
    SELECT k.*,
      (SELECT COUNT(*) FROM videos v WHERE v.channel_id = k.id AND v.status = 'approval_pending') AS pending,
      (SELECT COUNT(*) FROM videos v WHERE v.channel_id = k.id AND v.status IN ('queued', 'generating')) AS in_production,
      (SELECT COUNT(*) FROM videos v WHERE v.channel_id = k.id AND v.status IN ('approved', 'published')) AS approved,
      (SELECT COUNT(*) FROM videos v WHERE v.channel_id = k.id AND v.status = 'rejected') AS rejected
    FROM channels k
"""


def channels():
    with db.transaction() as c:
        return c.all(_CHANNEL_COUNTS + " ORDER BY k.id")


def channel(channel_id):
    with db.transaction() as c:
        return c.one(_CHANNEL_COUNTS + " WHERE k.id = %s", (channel_id,))


def name_key(name):
    """Comparison key ignoring case and the Turkish İ/ı difference."""
    return " ".join(name.replace("İ", "i").replace("I", "i").replace("ı", "i").casefold().split())


def validate_channel(f):
    """Cleans and validates form data. Returns: the fields to write to the database."""
    h, k = {}, {}
    k["name"] = (f.get("name") or "").strip()
    if not 2 <= len(k["name"]) <= 60:
        h["name"] = "The channel name must be 2-60 characters."
    k["lang"] = f.get("lang", "")
    if k["lang"] not in LANGS:
        h["lang"] = "Pick a valid language."
    k["content_kind"] = f.get("content_kind", "")
    if k["content_kind"] not in CONTENT_KINDS:
        h["content_kind"] = "Pick a valid content type."
    k["niche"] = (f.get("niche") or "").strip()[:500]
    k["style_guide"] = (f.get("style_guide") or "").strip()[:7000]
    k["source_note"] = (f.get("source_note") or "").strip()[:60]
    k["brand_name"] = (f.get("brand_name") or "").strip()[:40]
    k["accent_color"] = (f.get("accent_color") or "#ffd24a").strip().lower()
    if not re.fullmatch(r"#[0-9a-f]{6}", k["accent_color"]):
        h["accent_color"] = "The colour must be in #rrggbb format."
    hours = []
    for s in re.split(r"[,\s]+", (f.get("publish_hours") or "").strip()):
        if not s:
            continue
        m = re.fullmatch(r"([01]?\d|2[0-3])[:.]([0-5]\d)", s)
        if not m:
            h["publish_hours"] = f"'{s}' is not a valid time (example: 12:30, 19:00)."
            break
        hours.append(f"{int(m.group(1)):02d}:{m.group(2)}")
    k["publish_hours"] = sorted(set(hours))
    if not k["publish_hours"] and "publish_hours" not in h:
        h["publish_hours"] = "Enter at least one publish time."
    try:
        k["daily_video"] = int(f.get("daily_video", 1))
        if not 0 <= k["daily_video"] <= 20:
            raise ValueError
    except (TypeError, ValueError):
        h["daily_video"] = "Daily videos must be between 0 and 20."
    k["status"] = f.get("status", "active")
    if k["status"] not in CHANNEL_STATUSES:
        h["status"] = "Pick a valid status."
    k["voice_id"] = (f.get("voice_id") or "").strip()
    if k["voice_id"] and not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", k["voice_id"]):
        h["voice_id"] = "Voice: must be an Edge/Google voice name (e.g. en-US-AndrewNeural) or an ElevenLabs Voice ID."
    k["foreign_voice"] = (f.get("foreign_voice") or "").strip()
    if k["foreign_voice"] and not re.fullmatch(r"[a-z]{2,3}-[A-Z]{2}-[A-Za-z0-9-]{3,50}", k["foreign_voice"]):
        h["foreign_voice"] = "The foreign-word voice must be an Edge/Google voice name (e.g. de-DE-ConradNeural)."
    try:
        k["voice_speed"] = round(float(str(f.get("voice_speed", 1.0)).replace(",", ".")), 2)
        if not 0.7 <= k["voice_speed"] <= 1.2:
            raise ValueError
    except (TypeError, ValueError):
        h["voice_speed"] = "Speech speed must be between 0.7 and 1.2."
    try:
        k["target_duration"] = int(f.get("target_duration", 40))
        if not 20 <= k["target_duration"] <= 90:
            raise ValueError
    except (TypeError, ValueError):
        h["target_duration"] = "Target duration must be between 20 and 90 s."
    k["backdrop"] = f.get("backdrop", "space")
    if k["backdrop"] not in BACKDROPS:
        h["backdrop"] = "Pick a valid design."
    k["web_search"] = 1 if str(f.get("web_search", "")).lower() in ("1", "on", "true", "yes") else 0
    k["auto_approval"] = 1 if str(f.get("auto_approval", "")).lower() in ("1", "on", "true", "yes") else 0
    k["synthetic_disclosure"] = 1 if str(f.get("synthetic_disclosure", "")).lower() in ("1", "on", "true", "yes") else 0
    k["yt_category"] = str(f.get("yt_category") or "27")
    if k["yt_category"] not in ("27", "28", "15", "22", "24", "19", "25", "17"):
        h["yt_category"] = "Pick a valid YouTube category."
    if h:
        raise ValidationError(h)
    return k


def save_channel(form, channel_id=None):
    k = validate_channel(form)
    with db.transaction() as c:
        key = name_key(k["name"])
        same = [r for r in c.all("SELECT id, name FROM channels WHERE id <> %s", (channel_id or 0,))
                if name_key(r["name"]) == key]
        if same:
            raise ValidationError({"name": "A channel with this name already exists."})
        fields = list(k.keys())
        place = {a: ("%s::jsonb" if a in db.JSON_COLUMNS else "%s") for a in fields}
        if channel_id is None:
            sql = (f"INSERT INTO channels ({', '.join(fields)}) VALUES ({', '.join(place[a] for a in fields)}) "
                   "RETURNING id")
            return c.one(sql, [k[a] for a in fields])["id"]
        sql = f"UPDATE channels SET {', '.join(a + ' = ' + place[a] for a in fields)}, updated_at = now() WHERE id = %s"
        c.run(sql, [k[a] for a in fields] + [channel_id])
        return channel_id


def channel_theme(k):
    name = k.get("name") or k.get("channel_name") or ""
    brand = k.get("brand_name") or name
    if (k.get("lang") or "tr") == "tr":            # Turkish upper case: i→İ, ı→I (Python's upper() would produce "VAHŞI")
        brand = brand.replace("i", "İ").replace("ı", "I")
    return {"brand": brand.upper(), "accent": k.get("accent_color") or "#ffd24a",
            "source": k.get("source_note") or "", "bg": k.get("backdrop") or "space",
            "style": k.get("backdrop") or "space", "lang": k.get("lang") or "tr"}


def channel_row(channel_id):
    with db.transaction() as c:
        return c.one("SELECT * FROM channels WHERE id = %s", (channel_id,))


def last_topics(channel_id, count=60):
    with db.transaction() as c:
        return [r["topic"] for r in c.all("SELECT topic FROM videos WHERE channel_id = %s AND topic <> '' "
                                           "ORDER BY id DESC LIMIT %s", (channel_id, count))]


def last_outros(channel_id, count=12, exclude=None):
    """Closing sentences of the channel's recent videos: the new video's ending must not repeat them."""
    with db.transaction() as c:
        lines = c.all("SELECT plan FROM videos WHERE channel_id = %s AND plan IS NOT NULL AND id <> %s "
                           "ORDER BY id DESC LIMIT %s", (channel_id, exclude or 0, count * 2))
    result = []
    for r in lines:
        p = r.get("plan")
        if isinstance(p, str):
            try:
                p = json.loads(p)
            except ValueError:
                continue
        scenes = (p or {}).get("scenes") or []
        if scenes and isinstance(scenes[-1], dict) and (scenes[-1].get("say") or "").strip():
            last = scenes[-1]["say"].strip()
            if last not in result:
                result.append(last)
    return result[:count]


def last_structures(channel_id, count=5, exclude=None):
    """Opening sentence and scene sequence of the channel's recent videos: so a new video doesn't open with the same
    pattern or follow the same order (each video is its own mini documentary). Returns: ["opening: ... | scenes: hook_title > map_story > ..."]."""
    with db.transaction() as c:
        lines = c.all("SELECT plan FROM videos WHERE channel_id = %s AND plan IS NOT NULL AND id <> %s "
                           "ORDER BY id DESC LIMIT %s", (channel_id, exclude or 0, count))
    result = []
    for r in lines:
        p = r.get("plan")
        if isinstance(p, str):
            try:
                p = json.loads(p)
            except ValueError:
                continue
        scenes = [x for x in (p or {}).get("scenes") or [] if isinstance(x, dict)]
        if not scenes:
            continue
        opening = " ".join((scenes[0].get("say") or "").replace("[[", "").replace("]]", "").split())[:110]
        series = " > ".join(str(x.get("type") or "?") for x in scenes)[:260]
        result.append(f"opening: \"{opening}\" | scenes: {series}")
    return result


# ================================================================ videos
_VIDEO = """
    SELECT v.*, k.name AS channel_name, k.lang, k.content_kind, k.brand_name, k.accent_color, k.source_note,
           k.publish_hours, k.backdrop, k.status AS channel_status, k.auto_approval, k.yt_category, k.synthetic_disclosure
    FROM videos v JOIN channels k ON k.id = v.channel_id
"""


def create_video(channel_id, plan=None, source_video_id=None, c=None, request=""):
    """Adds a video to the queue. plan=None: the script is written by the AI in the worker. request: the user's guidance."""
    plan = plan or {"meta": {}, "scenes": []}
    request = (request or "").strip()[:1000]

    def make(c):
        meta = plan.get("meta", {})
        vid = c.one("INSERT INTO videos (channel_id, plan, title, description, source_video_id, request) "
                    "VALUES (%s, %s::jsonb, %s, %s, %s, %s) RETURNING id",
                    (channel_id, plan, meta.get("title", "")[:100], meta.get("description", "")[:5000],
                     source_video_id, request))["id"]
        _event(c, vid, "created", f"regenerated (#{source_video_id})" if source_video_id
              else (f"request: {request[:120]}" if request else ""))
        return vid
    if c is not None:
        return make(c)
    with db.transaction() as c2:
        return make(c2)


def video(video_id):
    with db.transaction() as c:
        return c.one(_VIDEO + " WHERE v.id = %s", (video_id,))


def videos(status=None, channel_id=None, limit=200, search=None):
    condition, p = [], []
    if search:
        condition.append("(LOWER(v.title) LIKE %s OR LOWER(COALESCE(v.topic, '')) LIKE %s OR CAST(v.id AS TEXT) = %s)")
        q = "%" + search.strip().lower() + "%"
        p += [q, q, search.strip().lstrip("#")]
    if status:
        condition.append("v.status = %s")
        p.append(status)
    if channel_id:
        condition.append("v.channel_id = %s")
        p.append(channel_id)
    where = (" WHERE " + " AND ".join(condition)) if condition else ""
    with db.transaction() as c:
        return c.all(_VIDEO + where + " ORDER BY v.id DESC LIMIT %s", p + [limit])


def approval_queue():
    with db.transaction() as c:
        return c.all(_VIDEO + " WHERE v.status = 'approval_pending' ORDER BY v.id")


def video_events(video_id):
    with db.transaction() as c:
        return c.all("SELECT * FROM video_events WHERE video_id = %s ORDER BY id", (video_id,))


def stats():
    with db.transaction() as c:
        lines = c.all("SELECT status, COUNT(*) AS number FROM videos GROUP BY status")
        ort = c.one("SELECT AVG(render_sec) AS ort FROM videos WHERE render_sec IS NOT NULL")
        channel_count = c.value("SELECT COUNT(*) FROM channels")
    d = {k: 0 for k in VIDEO_STATUSES}
    for r in lines:
        d[r["status"]] = int(r["number"])
    d["ort_render"] = float(ort["ort"]) if ort and ort["ort"] is not None else None
    d["channel_count"] = int(channel_count or 0)
    day = datetime.combine(now().astimezone(LOCAL_TZ).date(), dtime(0, 0), LOCAL_TZ)
    with db.transaction() as c:
        d["today_produced"] = int(c.value("SELECT COUNT(*) FROM videos WHERE finished_at >= %s", (day,)) or 0)
    return d


# ================================================================ job queue (used by the worker)
def claim_job():
    """Locks the next queued video and sets it to 'generating'. Several workers can never take the same job."""
    with db.transaction() as c:
        r = c.one("SELECT id FROM videos WHERE status = 'queued' ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED")
        if not r:
            return None
        c.run("UPDATE videos SET status = 'generating', cancel_requested = 0, started_at = now(), attempt = attempt + 1, "
                   "error = NULL, updated_at = now() WHERE id = %s", (r["id"],))
        _event(c, r["id"], "production_started")
        return c.one(_VIDEO + " WHERE v.id = %s", (r["id"],))


def configure_stage(video_id, stage):
    with db.transaction() as c:
        c.run("UPDATE videos SET stage = %s, updated_at = now() WHERE id = %s", (stage, video_id))
        if stage:
            _event(c, video_id, "stage", STAGES.get(stage, stage))


def save_plan(video_id, plan, notes=None):
    meta = plan.get("meta", {})
    with db.transaction() as c:
        if notes is None:
            c.run("UPDATE videos SET plan = %s::jsonb, updated_at = now() WHERE id = %s", (plan, video_id))
            return
        c.run("UPDATE videos SET plan = %s::jsonb, title = %s, description = %s, topic = %s, "
                   "ai_notes = %s::jsonb, updated_at = now() WHERE id = %s",
                   (plan, meta.get("title", "")[:100], meta.get("description", "")[:5000], meta.get("topic", "")[:300],
                    notes, video_id))
        ed = (notes or {}).get("editor") or {}
        _event(c, video_id, "script_ready", f"topic: {meta.get('topic', '')}"
              + (f" · editor score {ed.get('average')}" if ed else ""))


def update_description(video_id, description):
    with db.transaction() as c:
        c.run("UPDATE videos SET description = %s, updated_at = now() WHERE id = %s", ((description or "")[:5000], video_id))


def used_media(channel_id, day=90):
    """IDs of stock images used on the channel recently (so the same photo isn't picked again)."""
    limit = now() - timedelta(days=day)
    with db.transaction() as c:
        return {r["media_id"] for r in c.all("SELECT media_id FROM media_usage WHERE channel_id = %s AND time >= %s",
                                                (channel_id, limit))}


def save_media(channel_id, video_id, selected):
    if not selected:
        return
    with db.transaction() as c:
        for source, mid in selected:
            c.run("INSERT INTO media_usage (channel_id, video_id, source, media_id) VALUES (%s, %s, %s, %s)",
                       (channel_id, video_id, source, str(mid)))


def save_api(video_id, channel_id, k):
    """Records an API call (tokens, characters, cost) and updates the video's total cost."""
    fields = ["provider", "step", "model", "input", "output", "cache_write", "cache_reading", "search",
               "chars", "cost_usd", "duration_sec", "success", "error"]
    v = {a: k.get(a) for a in fields}
    for a in ("input", "output", "cache_write", "cache_reading", "search", "chars"):
        v[a] = int(v[a] or 0)
    v["cost_usd"] = float(v["cost_usd"] or 0)
    v["success"] = 1 if v["success"] is None else int(v["success"])
    v["model"] = v["model"] or ""
    with db.transaction() as c:
        c.run(f"INSERT INTO api_calls (video_id, channel_id, {', '.join(fields)}) "
                   f"VALUES (%s, %s, {', '.join(['%s'] * len(fields))})", [video_id, channel_id] + [v[a] for a in fields])
        if video_id:
            c.run("UPDATE videos SET cost_usd = (SELECT COALESCE(SUM(cost_usd), 0) FROM api_calls "
                       "WHERE video_id = %s) WHERE id = %s", (video_id, video_id))


def video_ai_spend(video_id):
    """Total AI spend (USD) of this video (since the last manual retry). Automatic retries share the same budget:
    a failed attempt doesn't unlock a new $0.01 allowance."""
    with db.transaction() as c:
        return float(c.value(
            "SELECT COALESCE(SUM(cost_usd), 0) FROM api_calls WHERE video_id = %s AND provider = 'anthropic' "
            "AND time > COALESCE((SELECT MAX(time) FROM video_events WHERE video_id = %s AND event = 'repeat_queued'), "
            "'1970-01-01')", (video_id, video_id)) or 0)


def video_api_calls(video_id):
    with db.transaction() as c:
        return c.all("SELECT * FROM api_calls WHERE video_id = %s ORDER BY id", (video_id,))


def cost_summary(ref=None):
    ref = ref or now()
    tr = ref.astimezone(LOCAL_TZ)
    day = datetime.combine(tr.date(), dtime(0, 0), LOCAL_TZ)
    ay = datetime.combine(tr.date().replace(day=1), dtime(0, 0), LOCAL_TZ)
    with db.transaction() as c:
        today = c.value("SELECT COALESCE(SUM(cost_usd), 0) FROM api_calls WHERE time >= %s", (day,))
        this_month = c.value("SELECT COALESCE(SUM(cost_usd), 0) FROM api_calls WHERE time >= %s", (ay,))
        ort = c.value("SELECT AVG(cost_usd) FROM videos WHERE cost_usd > 0")
    return {"today": float(today or 0), "bu_ay": float(this_month or 0), "video_ort": float(ort) if ort is not None else None}


def configure_channel_status(channel_id, status):
    """Only changes the channel status (active / paused / test); leaves the other settings untouched."""
    if status not in CHANNEL_STATUSES:
        raise ValidationError({"status": f"Invalid status: {status}"})
    with db.transaction() as c:
        c.run("UPDATE channels SET status = %s WHERE id = %s", (status, channel_id))


def save_quality(video_id, quality):
    """Appends the automatic quality-check result to the video's AI notes."""
    with db.transaction() as c:
        r = c.one("SELECT ai_notes FROM videos WHERE id = %s", (video_id,))
        notes = dict((r or {}).get("ai_notes") or {})
        notes["quality"] = quality
        c.run("UPDATE videos SET ai_notes = %s::jsonb, updated_at = now() WHERE id = %s", (notes, video_id))
        _event(c, video_id, "quality_check", f"quality score {quality.get('score')}"
              + ("" if quality.get("passed") else " · below the threshold"))


def video_done(video_id, file, result):
    with db.transaction() as c:
        c.run("UPDATE videos SET status = 'approval_pending', stage = '', file = %s, duration_sec = %s, render_sec = %s, "
                   "finished_at = now(), updated_at = now() WHERE id = %s",
                   (file, result["duration_sec"], result["render_sec"], video_id))
        _event(c, video_id, "production_finished", f"{result['render_sec']} s, {result['size_mb']} MB")


def video_error(video_id, message, repeat=True):
    """On error: re-queues if attempts remain, otherwise moves to the 'error' status."""
    with db.transaction() as c:
        v = c.one("SELECT attempt FROM videos WHERE id = %s", (video_id,))
        fresh = "queued" if repeat and v and v["attempt"] < MAX_ATTEMPT else "error"
        c.run("UPDATE videos SET status = %s, error = %s, stage = '', updated_at = now() WHERE id = %s",
                   (fresh, message[:4000], video_id))
        _event(c, video_id, "production_error", message[:500] + (" — will be retried" if fresh == "queued" else ""))
        return fresh


def recover_stuck():
    """Recovers jobs left in 'generating' when the worker crashes or shuts down."""
    limit = now() - timedelta(minutes=STALL_MINUTES)
    with db.transaction() as c:
        lines = c.all("SELECT id, attempt FROM videos WHERE status = 'generating' AND started_at < %s", (limit,))
        for r in lines:
            fresh = "queued" if r["attempt"] < MAX_ATTEMPT else "error"
            c.run("UPDATE videos SET status = %s, updated_at = now() WHERE id = %s", (fresh, r["id"]))
            _event(c, r["id"], "recovered", f"unfinished production → {VIDEO_STATUSES[fresh]}")
    return len(lines)


def recover_on_startup():
    """With a single worker, any job that is 'generating' when the worker starts was left unfinished."""
    with db.transaction() as c:
        lines = c.all("SELECT id, attempt FROM videos WHERE status = 'generating'")
        for r in lines:
            fresh = "queued" if r["attempt"] < MAX_ATTEMPT else "error"
            c.run("UPDATE videos SET status = %s, updated_at = now() WHERE id = %s", (fresh, r["id"]))
            _event(c, r["id"], "recovered", f"worker restarted → {VIDEO_STATUSES[fresh]}")
    return len(lines)


# ================================================================ approval flow
def next_slot(c, k, ref=None):
    """Finds the first free slot among the channel's publish times (at least 15 min from now)."""
    ref = ref or now()
    full = set()
    for r in c.all("SELECT scheduled_publish FROM videos WHERE channel_id = %s AND scheduled_publish IS NOT NULL "
                     "AND status IN ('approved', 'published')", (k["channel_id"] if "channel_id" in k else k["id"],)):
        z = db.take_time(r["scheduled_publish"])
        full.add(z.replace(second=0, microsecond=0))
    today = ref.astimezone(LOCAL_TZ).date()
    for day in range(0, 120):
        date = today + timedelta(days=day)
        for s in sorted(k["publish_hours"]):
            hh, mm = map(int, s.split(":"))
            candidate = datetime.combine(date, dtime(hh, mm), LOCAL_TZ)
            if candidate > ref + timedelta(minutes=15) and candidate.astimezone(timezone.utc) not in full:
                return candidate
    return None


def approve(video_id, title, description):
    title, description = (title or "").strip(), (description or "").strip()
    if not 1 <= len(title) <= 100:
        raise ValidationError({"title": "The title must be 1-100 characters (YouTube limit)."})
    if len(description) > 5000:
        raise ValidationError({"description": "The description can be at most 5000 characters."})
    with db.transaction() as c:
        v = c.one(_VIDEO + " WHERE v.id = %s FOR UPDATE", (video_id,))
        if not v or v["status"] != "approval_pending":
            raise ValidationError({"status": "This video is no longer waiting for approval."})
        slot = next_slot(c, v)
        c.run("UPDATE videos SET status = 'approved', title = %s, description = %s, scheduled_publish = %s, "
                   "upload_status = 'pending', updated_at = now() WHERE id = %s", (title, description, slot, video_id))
        _event(c, video_id, "approved", f"publish: {slot.strftime('%d.%m.%Y %H:%M') if slot else '-'}")
        return slot


# ================================================================ YouTube upload (stage 3)
UPLOAD_STATUSES = {"": "", "pending": "To be uploaded to YouTube", "uploading": "Uploading to YouTube",
                     "scheduled": "Scheduled on YouTube", "live": "Live on YouTube", "error": "Upload error",
                     "connection": "YouTube connection required"}


def to_upload(now_=None, channel_ids=None):
    """Approved videos not yet on YouTube whose retry time has come (nearest publish time first)."""
    now_ = now_ or now()
    with db.transaction() as c:
        # only videos approved after this feature shipped (or sent with "Upload to YouTube" from the dashboard): previously approved
        # test videos must not upload automatically once a connection is made
        lines = c.all(_VIDEO + " WHERE v.status = 'approved' AND v.youtube_id IS NULL "
                           "AND v.upload_status IN ('pending', 'connection') AND k.status <> 'paused' "
                           "ORDER BY v.scheduled_publish, v.id")
    result = []
    for v in lines:
        if channel_ids is not None and v["channel_id"] not in channel_ids:
            continue
        time = db.take_time(v.get("next_upload"))
        if time and time > now_:
            continue
        result.append(v)
    return result


def upload_started(video_id):
    with db.transaction() as c:
        n = c.run("UPDATE videos SET upload_status = 'uploading', updated_at = now() "
                       "WHERE id = %s AND status = 'approved' AND youtube_id IS NULL", (video_id,)).rowcount
        _event(c, video_id, "upload_started", "Uploading to YouTube")
        return n


def upload_finished(video_id, youtube_id, scheduled, privacy=""):
    with db.transaction() as c:
        if scheduled:
            c.run("UPDATE videos SET youtube_id = %s, upload_status = 'scheduled', upload_error = NULL, "
                       "upload = now(), updated_at = now() WHERE id = %s", (youtube_id, video_id))
            _event(c, video_id, "youtube_scheduled", f"https://youtube.com/shorts/{youtube_id} (goes live at the publish time)")
        else:
            c.run("UPDATE videos SET youtube_id = %s, upload_status = 'live', status = 'published', "
                       "upload_error = NULL, upload = now(), scheduled_publish = COALESCE(scheduled_publish, now()), "
                       "updated_at = now() WHERE id = %s", (youtube_id, video_id))
            _event(c, video_id, "youtube_live", f"https://youtube.com/shorts/{youtube_id}")
        if privacy:
            _event(c, video_id, "youtube_warning", privacy)


def upload_error(video_id, message, kind, now_=None):
    """Schedules the next attempt depending on the error type. Permanent (data) errors move to the 'error' status."""
    now_ = now_ or now()
    with db.transaction() as c:
        v = c.one("SELECT upload_attempt FROM videos WHERE id = %s", (video_id,))
        n = int((v or {}).get("upload_attempt") or 0) + 1
        if kind == "quota":                         # the Google quota resets at midnight Pacific time
            pt = now_.astimezone(timezone(timedelta(hours=-8)))
            next = datetime.combine(pt.date() + timedelta(days=1), dtime(0, 10), pt.tzinfo)
        elif kind == "limit":
            next = now_ + timedelta(hours=24)
        elif kind in ("connection", "client"):
            next = now_ + timedelta(minutes=30)   # resumes automatically once connected
        else:
            next = now_ + timedelta(minutes=min(240, 10 * 2 ** min(n, 5)))
        status = "error" if kind == "data" or (kind == "temp" and n >= 8) else ("connection" if kind in ("connection", "client") else "pending")
        c.run("UPDATE videos SET upload_status = %s, upload_error = %s, upload_attempt = %s, "
                   "next_upload = %s, updated_at = now() WHERE id = %s",
                   (status, (message or "")[:900], n, next, video_id))
        _event(c, video_id, "upload_error", f"{message[:300]} → " + ("needs manual fixing" if status == "error"
                                                                 else f"repeat: {next.astimezone(LOCAL_TZ).strftime('%d.%m %H:%M')}"))
        return status


def retry_upload(video_id):
    with db.transaction() as c:
        n = c.run("UPDATE videos SET upload_status = 'pending', next_upload = NULL, upload_attempt = 0, "
                       "upload_error = NULL, "
                       "updated_at = now() WHERE id = %s AND status = 'approved' AND youtube_id IS NULL", (video_id,)).rowcount
        if n:
            _event(c, video_id, "upload_again", "YouTube upload restarted manually")
        return n


def connected_channel_uploads(channel_id):
    """When a channel is reconnected, videos waiting for a connection are retried immediately."""
    with db.transaction() as c:
        return c.run("UPDATE videos SET upload_status = 'pending', next_upload = NULL, updated_at = now() "
                          "WHERE channel_id = %s AND status = 'approved' AND youtube_id IS NULL "
                          "AND upload_status IN ('connection', 'pending')", (channel_id,)).rowcount


def half_remaining_uploads():
    """If the worker shut down during an upload: will be retried."""
    with db.transaction() as c:
        return c.run("UPDATE videos SET upload_status = 'pending', updated_at = now() "
                          "WHERE upload_status = 'uploading' AND youtube_id IS NULL").rowcount


def publish_time_passed(now_=None):
    """Marks videos scheduled on YouTube whose time has come as 'Published' (YouTube publishes them itself)."""
    now_ = now_ or now()
    with db.transaction() as c:
        lines = c.all("SELECT id, scheduled_publish, youtube_id FROM videos WHERE status = 'approved' "
                           "AND upload_status = 'scheduled'")
        n = 0
        for v in lines:
            z = db.take_time(v["scheduled_publish"])
            if z and z <= now_:
                c.run("UPDATE videos SET status = 'published', upload_status = 'live', updated_at = now() "
                           "WHERE id = %s", (v["id"],))
                _event(c, v["id"], "published", f"Live on YouTube: https://youtube.com/shorts/{v['youtube_id']}")
                n += 1
        return n


def approve_auto(video_id):
    """If the channel auto-approves, schedules a video that passed the quality check without waiting for approval. Returns: slot|None."""
    v = video(video_id)
    if not v or v["status"] != "approval_pending" or not v.get("auto_approval"):
        return None
    meta = (v.get("plan") or {}).get("meta") or {}
    title = (v.get("title") or meta.get("title") or "").strip()[:100]
    description = (v.get("description") or meta.get("description") or "").strip()[:5000]
    slot = approve(video_id, title, description)
    with db.transaction() as c:
        _event(c, video_id, "auto_approval", "passed the quality check, scheduled without waiting for approval")
    return slot


def reject(video_id, reason, note, again, generate_plan=None):
    if reason not in REJECT_REASONS:
        raise ValidationError({"reason": "Pick a reject reason."})
    with db.transaction() as c:
        v = c.one(_VIDEO + " WHERE v.id = %s FOR UPDATE", (video_id,))
        if not v or v["status"] != "approval_pending":
            raise ValidationError({"status": "This video is no longer waiting for approval."})
        c.run("UPDATE videos SET status = 'rejected', reject_reason = %s, reject_note = %s, updated_at = now() "
                   "WHERE id = %s", (reason, (note or "").strip()[:1000], video_id))
        _event(c, video_id, "rejected", REJECT_REASONS[reason] + (f": {note.strip()}" if note and note.strip() else ""))
        if again:
            new_plan = None
            if generate_plan:                       # legacy behaviour / tests: generate the plan immediately
                k = c.one("SELECT * FROM channels WHERE id = %s", (v["channel_id"],))
                new_plan = generate_plan(k, previous=v, red={"reason": reason, "not": note})
            return create_video(v["channel_id"], new_plan, source_video_id=video_id, c=c, request=v.get("request") or "")
    return None


def previous_info(video):
    """Reject info and AI notes of the source of a regenerated video."""
    if not video.get("source_video_id"):
        return None
    with db.transaction() as c:
        r = c.one("SELECT reject_reason, reject_note, topic, ai_notes FROM videos WHERE id = %s", (video["source_video_id"],))
    if not r:
        return None
    return {"reason": r["reject_reason"], "not": r["reject_note"], "topic": r["topic"], "notes": r["ai_notes"]}


def retry(video_id, reset_plan=False):
    with db.transaction() as c:
        v = c.one("SELECT status FROM videos WHERE id = %s", (video_id,))
        if not v or v["status"] not in ("error", "cancel"):
            raise ValidationError({"status": "Only failed or cancelled videos can be re-queued."})
        if reset_plan:
            c.run("UPDATE videos SET plan = %s::jsonb, ai_notes = NULL WHERE id = %s",
                       ({"meta": {}, "scenes": []}, video_id))
        c.run("UPDATE videos SET status = 'queued', attempt = 0, error = NULL, updated_at = now() "
                   "WHERE id = %s", (video_id,))
        _event(c, video_id, "repeat_queued", "manual retry" + (" (the script will be rewritten from scratch)" if reset_plan else ""))


def generate_for_channel(channel_id, generate_plan=None, count=1, request=""):
    with db.transaction() as c:
        k = c.one("SELECT * FROM channels WHERE id = %s", (channel_id,))
        if not k:
            raise ValidationError({"channel": "Channel not found."})
        if k["content_kind"] not in PRODUCIBLE_KINDS:
            raise ValidationError({"channel": f"The '{CONTENT_KINDS[k['content_kind']]}' pipeline is not ready yet."})
        return [create_video(channel_id, generate_plan(k) if generate_plan else None, c=c, request=request)
                for _ in range(max(1, min(count, 20)))]


def daily_production(generate_plan=None, ref=None):
    """Queues today's missing videos for active channels. Returns: {channel_name: added}.
    A channel with a video waiting for approval gets no new video (that one must be decided first). Skipped ones return -1."""
    ref = ref or now()
    day_start = datetime.combine(ref.astimezone(LOCAL_TZ).date(), dtime(0, 0), LOCAL_TZ)
    result = {}
    with db.transaction() as c:
        for k in c.all("SELECT * FROM channels WHERE status = 'active' ORDER BY id"):
            if k["content_kind"] not in PRODUCIBLE_KINDS or k["daily_video"] <= 0:
                continue
            if int(c.value("SELECT COUNT(*) FROM videos WHERE channel_id = %s AND status = 'approval_pending'",
                           (k["id"],)) or 0):
                result[k["name"]] = -1
                continue
            today = c.value("SELECT COUNT(*) FROM videos WHERE channel_id = %s AND created_at >= %s "
                            "AND source_video_id IS NULL", (k["id"], day_start))
            missing = k["daily_video"] - int(today or 0)
            for _ in range(max(0, missing)):
                create_video(k["id"], generate_plan(k) if generate_plan else None, c=c)
            result[k["name"]] = max(0, missing)
    return result


# ================================================================ live worker status
WORKER_LIVE_SEC = 25          # if no heartbeat arrives for longer than this the worker counts as "offline"


def worker_signal(name, status, video_id=None, stage="", detail="", progress=None, new_start=False):
    with db.transaction() as c:
        c.run("INSERT INTO worker_status (name, status, video_id, stage, detail, progress, start, last_signal) "
                   "VALUES (%s, %s, %s, %s, %s, %s, now(), now()) "
                   "ON CONFLICT (name) DO UPDATE SET status = excluded.status, video_id = excluded.video_id, "
                   "stage = excluded.stage, detail = excluded.detail, progress = excluded.progress, last_signal = now()"
                   + (", start = now()" if new_start else ""),
                   (name, status, video_id, stage, (detail or "")[:300], progress))


def worker_statuses():
    with db.transaction() as c:
        lines = c.all("SELECT * FROM worker_status ORDER BY last_signal DESC")
    an = now()
    for r in lines:
        r["age_sec"] = round((an - db.take_time(r["last_signal"])).total_seconds(), 1)
        r["live"] = r["age_sec"] < WORKER_LIVE_SEC and r["status"] != "closed"
    return lines


def worker_summary():
    live = [r for r in worker_statuses() if r["live"]]
    if not live:
        return {"status": "off", "number": 0}
    return {"status": "running" if any(r["status"] == "running" for r in live) else "pending", "number": len(live)}


def in_flight_videos():
    with db.transaction() as c:
        return c.all(_VIDEO + " WHERE v.status IN ('queued', 'generating') ORDER BY v.id")


def add_event(video_id, event, description=""):
    with db.transaction() as c:
        _event(c, video_id, event, description)


def last_events(limit=40):
    with db.transaction() as c:
        return c.all("SELECT o.*, k.name AS channel_name FROM video_events o JOIN videos v ON v.id = o.video_id "
                       "JOIN channels k ON k.id = v.channel_id ORDER BY o.id DESC LIMIT %s", (limit,))


# ================================================================ topic pool
class TopicPool:
    """The pool used by the pipeline: keeps fresh, unused topic candidates for a channel."""

    def __init__(self, channel_id, fresh_day=21):
        self.channel_id, self.fresh_day = channel_id, fresh_day

    def take(self, is_suitable):
        limit = now() - timedelta(days=self.fresh_day)
        with db.transaction() as c:
            lines = c.all("SELECT id, data, created_at FROM topic_pool WHERE channel_id = %s AND used_at IS NULL "
                               "ORDER BY score DESC, id LIMIT 40 FOR UPDATE SKIP LOCKED", (self.channel_id,))
            for r in lines:
                c.run("UPDATE topic_pool SET used_at = now() WHERE id = %s", (r["id"],))
                if db.take_time(r["created_at"]) >= limit and is_suitable(r["data"]):
                    return r["data"]            # unsuitable ones are marked as used too (not retried)
        return None

    def add(self, candidates):
        if not candidates:
            return
        with db.transaction() as c:
            for data, score in candidates:
                c.run("INSERT INTO topic_pool (channel_id, data, score) VALUES (%s, %s::jsonb, %s)",
                           (self.channel_id, json.dumps(data, ensure_ascii=False), score))


def pool_count(channel_id):
    with db.transaction() as c:
        return int(c.value("SELECT COUNT(*) FROM topic_pool WHERE channel_id = %s AND used_at IS NULL",
                           (channel_id,)) or 0)


def monthly_chars(provider):
    """Total characters sent to a voiceover provider this month (UTC) (free quota tracking)."""
    head = now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    with db.transaction() as c:
        return int(c.value("SELECT COALESCE(SUM(chars), 0) FROM api_calls WHERE provider = %s "
                           "AND success = 1 AND time >= %s", (provider, head)) or 0)


# ================================================================ cancel, delete, bulk actions
CANCEL_CANCELLABLE = ("queued", "generating")
DELETABLE = ("queued", "approval_pending", "approved", "rejected", "error", "cancel")


def cancel(video_id):
    """A queued video is cancelled immediately; a video in production gets a cancel request and the worker stops at the next chance.
    Returns: "cancel" (immediately) or "requested" (the worker will stop it)."""
    with db.transaction() as c:
        v = c.one("SELECT status FROM videos WHERE id = %s FOR UPDATE", (video_id,))
        if not v or v["status"] not in CANCEL_CANCELLABLE:
            raise ValidationError({"status": "Only queued or in-production videos can be cancelled."})
        if v["status"] == "queued":
            c.run("UPDATE videos SET status = 'cancel', stage = '', updated_at = now() WHERE id = %s", (video_id,))
            _event(c, video_id, "cancel", "cancelled while queued")
            return "cancel"
        c.run("UPDATE videos SET cancel_requested = 1, updated_at = now() WHERE id = %s", (video_id,))
        _event(c, video_id, "cancel_requested", "the worker will stop it at the next chance")
        return "requested"


def is_cancel_requested(video_id):
    with db.transaction() as c:
        return bool(c.value("SELECT cancel_requested FROM videos WHERE id = %s", (video_id,)))


def video_cancel_cancelled(video_id, stage=""):
    with db.transaction() as c:
        c.run("UPDATE videos SET status = 'cancel', cancel_requested = 0, stage = '', updated_at = now() "
                   "WHERE id = %s", (video_id,))
        _event(c, video_id, "cancel", f"production stopped ({STAGES.get(stage, stage) or 'start'})")


def delete_channel(channel_id, approval_name):
    """Deletes the channel with all its videos in the dashboard and its topic pool (videos uploaded to YouTube stay on YouTube).
    The confirmation name must equal the channel name (guards against accidental deletion). Not deleted while a video is in production.
    Returns: the names of the video files to delete."""
    with db.transaction() as c:
        k = c.one("SELECT id, name FROM channels WHERE id = %s FOR UPDATE", (channel_id,))
        if not k:
            raise ValidationError({"channel": "Channel not found."})
        if (approval_name or "").strip().casefold() != k["name"].strip().casefold():
            raise ValidationError({"approval": f"Type the channel name exactly to confirm: {k['name']}"})
        if c.value("SELECT COUNT(*) FROM videos WHERE channel_id = %s AND status = 'generating'", (channel_id,)):
            raise ValidationError({"status": "A video is being produced on this channel; cancel it first or wait for it to finish."})
        files = [r["file"] for r in c.all("SELECT file FROM videos WHERE channel_id = %s AND file IS NOT NULL "
                                                "AND file <> ''", (channel_id,))]
        ids = [r["id"] for r in c.all("SELECT id FROM videos WHERE channel_id = %s", (channel_id,))]
        for vid in ids:
            c.run("DELETE FROM video_events WHERE video_id = %s", (vid,))
            c.run("UPDATE videos SET source_video_id = NULL WHERE source_video_id = %s", (vid,))
            c.run("UPDATE api_calls SET video_id = NULL WHERE video_id = %s", (vid,))
        c.run("UPDATE api_calls SET channel_id = NULL WHERE channel_id = %s", (channel_id,))
        c.run("DELETE FROM topic_pool WHERE channel_id = %s", (channel_id,))
        c.run("DELETE FROM media_usage WHERE channel_id = %s", (channel_id,))
        c.run("DELETE FROM videos WHERE channel_id = %s", (channel_id,))
        c.run("DELETE FROM channels WHERE id = %s", (channel_id,))
        return files


def delete_video(video_id):
    """Deletes a video and its history. Returns: the file name to delete (if any). A video in production cannot be deleted."""
    with db.transaction() as c:
        v = c.one("SELECT status, file FROM videos WHERE id = %s FOR UPDATE", (video_id,))
        if not v:
            raise ValidationError({"status": "Video not found."})
        if v["status"] not in DELETABLE:
            raise ValidationError({"status": "A video in production cannot be deleted; cancel it first."})
        c.run("DELETE FROM video_events WHERE video_id = %s", (video_id,))
        c.run("UPDATE videos SET source_video_id = NULL WHERE source_video_id = %s", (video_id,))
        c.run("UPDATE api_calls SET video_id = NULL WHERE video_id = %s", (video_id,))
        c.run("DELETE FROM videos WHERE id = %s", (video_id,))
        return v["file"]


def bulk_transaction(ids, transaction):
    """Applies the same action to several videos. Returns: (success count, [error messages], [deleted files])."""
    done, errors, files = 0, [], []
    for vid in ids:
        try:
            if transaction == "cancel":
                cancel(vid)
            elif transaction == "repeat":
                retry(vid)
            elif transaction == "delete":
                d = delete_video(vid)
                if d:
                    files.append(d)
            else:
                raise ValidationError({"transaction": "Unknown action."})
            done += 1
        except ValidationError as e:
            errors.append(f"#{vid}: {'; '.join(e.errors.values())}")
    return done, errors, files


def channel_summaries():
    """For the channel cards: produced in the last 7 days, waiting for approval, in progress, total cost."""
    week = now() - timedelta(days=7)
    with db.transaction() as c:
        lines = c.all(
            "SELECT channel_id, "
            "SUM(CASE WHEN status = 'approval_pending' THEN 1 ELSE 0 END) AS pending, "
            "SUM(CASE WHEN status IN ('queued', 'generating') THEN 1 ELSE 0 END) AS in_progress, "
            "SUM(CASE WHEN status IN ('approved', 'published') THEN 1 ELSE 0 END) AS approved, "
            "SUM(CASE WHEN finished_at >= %s THEN 1 ELSE 0 END) AS week, "
            "COALESCE(SUM(cost_usd), 0) AS cost, COUNT(*) AS total "
            "FROM videos GROUP BY channel_id", (week,))
    return {r["channel_id"]: {k: (float(v) if k == "cost" else int(v or 0)) for k, v in r.items() if k != "channel_id"}
            for r in lines}
