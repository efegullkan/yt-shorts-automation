"""Admin dashboard (Starlette + Jinja2). To start: python manage.py panel"""
import base64
import json
import logging
import os
import re
import secrets
from urllib.parse import quote, urlparse

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates

from . import db, repo
from .settings import SETTING, LOCAL_TZ

HERE = os.path.dirname(os.path.abspath(__file__))
template = Jinja2Templates(directory=os.path.join(HERE, "templates"))


# ---------------------------------------------------------------- template helpers
def _date(v, format="%d.%m.%Y %H:%M"):
    z = db.take_time(v)
    return z.astimezone(LOCAL_TZ).strftime(format) if z else "—"


def _sure(sn):
    if sn is None:
        return "—"
    sn = float(sn)
    return f"{sn:.0f} sn" if sn < 90 else f"{sn / 60:.1f} dk"


# version of the stylesheet: the URL changes when the file changes, so the browser doesn't use a stale (cached) CSS
template.env.globals.update(style_version=lambda: int(os.path.getmtime(os.path.join(HERE, "static", "style.css"))))
template.env.globals.update(cover=lambda d: _cover(d), EVENT_NAMES={
    "created": "Queued", "production_started": "Production started", "stage": "Stage", "script_ready": "Script ready",
    "production_finished": "Ready", "production_error": "Error", "approved": "Approved", "rejected": "Rejected",
    "cancel": "Cancelled", "cancel_requested": "Cancel requested", "ai": "AI", "repeat_queued": "Queued again",
    "recovered": "Recovered", "upload_started": "Uploading to YouTube", "youtube_scheduled": "Scheduled on YouTube",
    "youtube_live": "Live on YouTube", "published": "Published", "upload_error": "Upload error",
    "upload_again": "Upload retried", "youtube_warning": "YouTube warning", "auto_approval": "Auto-approval",
    "quality_check": "Quality check"})
template.env.filters.update(date=_date, duration=_sure, json_pretty=lambda v: json.dumps(v, ensure_ascii=False, indent=2))
template.env.globals.update(LANGS=repo.LANGS, CONTENT_KINDS=repo.CONTENT_KINDS, CHANNEL_STATUSES=repo.CHANNEL_STATUSES,
                          VIDEO_STATUSES=repo.VIDEO_STATUSES, REJECT_REASONS=repo.REJECT_REASONS,
                          PRODUCIBLE=repo.PRODUCIBLE_KINDS, BACKDROPS=repo.BACKDROPS,
                          STAGES=repo.STAGES, EDITOR_THRESHOLD=SETTING.ai_editor_threshold,
                          UPLOAD_STATUSES=repo.UPLOAD_STATUSES)


def _yt():
    from .worker import youtube_client
    return youtube_client()


def _yt_categories():
    from .youtube import CATEGORIES
    return CATEGORIES


template.env.globals.update(YT_CATEGORIES=_yt_categories())


def _usd(v):
    return "—" if v is None else (f"${v:.4f}" if v < 0.01 else f"${v:.2f}")


template.env.filters["usd"] = _usd


def _page(request, name, **ctx):
    ctx.setdefault("ist", repo.stats())
    ctx.setdefault("cost", repo.cost_summary())
    ctx.setdefault("worker", repo.worker_summary())
    ctx.setdefault("keys", {"claude": bool(SETTING.anthropic_key), "audio": bool(SETTING.elevenlabs_key)})
    ctx["info"] = request.query_params.get("info", "")
    ctx["warning"] = request.query_params.get("warning", "")
    return template.TemplateResponse(request, name, ctx)


def _wants_json(request):
    return request.headers.get("x-request") == "js"


def _result(request, path, info="", warning="", **ek):
    """Returns JSON if dashboard buttons call it in the background (fetch), a redirect for a normal form submission."""
    if _wants_json(request):
        return JSONResponse({"ok": not warning, "message": warning or info, **ek}, status_code=200 if not warning else 400)
    return _go(path, info=info, warning=warning)


def _go(path, info="", warning=""):
    q = []
    if info:
        q.append("info=" + quote(info))
    if warning:
        q.append("warning=" + quote(warning))
    return RedirectResponse(path + ("?" + "&".join(q) if q else ""), status_code=303)


async def _form(request):
    return {k: v for k, v in (await request.form()).items()}


def _id(request, name="id"):
    try:
        return int(request.path_params[name])
    except (KeyError, ValueError):
        return 0


# ---------------------------------------------------------------- pages
async def homepage(request):
    q = request.query_params
    # Return from the Google consent screen (OAuth): http://127.0.0.1:<port>/?state=...&code=...
    if q.get("state") and (q.get("code") or q.get("error")) and _yt().is_pending(q["state"]):
        return _youtube_redirect(q)
    return _page(request, "dashboard.html", channels=repo.channels(), page="dashboard")


# ---------------------------------------------------------------- analytics
def _ist_modul():
    from . import stats
    return stats


template.env.filters.update(short=lambda n: _ist_modul().short_number(n), whole=lambda n: _ist_modul().whole_number(n))


async def stats_page(request):
    from starlette.concurrency import run_in_threadpool
    ist_ = _ist_modul()
    yt = _yt()
    refresh = request.query_params.get("refresh") == "1"
    channels_ = repo.channels()
    if not yt.has_client():
        return _page(request, "stats.html", page="stats", client=False, lines=[], total={}, unconnected=channels_)
    lines, total = await run_in_threadpool(ist_.general_report, yt, channels_, refresh)
    connected = {s["channel"]["id"] for s in lines}
    if refresh:
        return _go("/stats", info="Analytics refreshed from YouTube.")
    return _page(request, "stats.html", page="stats", client=True, lines=lines, total=total,
                  unconnected=[k for k in channels_ if k["id"] not in connected], chart=ist_.line_chart(total.get("daily")),
                  time=ist_.time_text(total.get("time")), threshold=ist_.SHORTS_THRESHOLD, ypp_subscriber=ist_.YPP_SUBSCRIBER,
                  hour=ist_.hour_text, day_name=ist_._day_name)


async def stats_channel(request):
    from starlette.concurrency import run_in_threadpool
    ist_ = _ist_modul()
    kid = _id(request)
    k = repo.channel(kid)
    if not k:
        return _go("/stats", warning="Channel not found.")
    yt = _yt()
    refresh = request.query_params.get("refresh") == "1"
    r = await run_in_threadpool(ist_.channel_report, yt, k, refresh, True) if yt.has_client() else {"connected": False}
    if refresh and r.get("connected"):
        try:
            await run_in_threadpool(ist_.save_snapshot, yt, kid)
        except Exception as e:
            logging.getLogger("panel").info("Could not fetch live views: %s", e)
    if refresh:
        return _go(f"/stats/{kid}", info="Analytics refreshed from YouTube.")
    last = []
    if r.get("connected"):
        record = [v for v in repo.videos(channel_id=kid, limit=80) if v.get("youtube_id")][:15]
        last = await run_in_threadpool(ist_.last_videos, yt, kid, record)
    b = ist_.today(kid) if r.get("connected") else None
    return _page(request, "stats_channel.html", page="stats", k=k, r=r, last=last, b=b,
                  chart=ist_.line_chart(r.get("daily"), bar="subscriber"), time=ist_.time_text(r.get("time")),
                  hourly=ist_.hourly_chart((b or {}).get("hourly")), hour=ist_.hour_text, day_name=ist_._day_name,
                  threshold=ist_.SHORTS_THRESHOLD, ypp_subscriber=ist_.YPP_SUBSCRIBER)


# ---------------------------------------------------------------- YouTube connection (stage 3)
def _youtube_redirect(q):
    from .youtube import YouTubeError
    yt = _yt()
    if q.get("error"):
        kid = yt._pending.pop(q["state"], (None,))[0]
        return _go(f"/channels/{kid}" if kid else "/youtube",
                    warning="YouTube connection cancelled." if q["error"] == "access_denied" else f"Google: {q['error']}")
    try:
        kid, channel = yt.exchange_code(q["state"], q["code"])
    except YouTubeError as e:
        return _go("/youtube", warning=str(e))
    n = repo.connected_channel_uploads(kid)
    return _go(f"/channels/{kid}", info=f"YouTube channel connected: {channel['name']}."
                + (f" {n} pending video(s) will be uploaded." if n else ""))


async def youtube_page(request):
    yt = _yt()
    channels_ = [dict(k, yt=yt.connection(k["id"])) for k in repo.channels()]
    return _page(request, "youtube.html", client=yt.has_client(), channels=channels_, page="youtube",
                  port=request.url.port or SETTING.panel_port, upload=SETTING.youtube_upload, local=_local(request),
                  production_time=SETTING.auto_production_time)


async def youtube_client(request):
    from .youtube import YouTubeError
    form = await request.form()
    file = form.get("file")
    if not file or not hasattr(file, "read"):
        return _go("/youtube", warning="Choose a file (the client_secret_....json downloaded from Google Cloud).")
    content = await file.read()
    if len(content) > 20000:
        return _go("/youtube", warning="File too large; it must be a Google OAuth client file.")
    try:
        web = _yt().save_client(content.decode("utf-8", "replace"))
    except YouTubeError as e:
        return _go("/youtube", warning=str(e))
    return _go("/youtube", info="Client file saved." + (
        " Note: this is a 'Web application' client; as an authorised redirect URI in Google Cloud "
        f"add http://127.0.0.1:{request.url.port or SETTING.panel_port}/ or use a 'Desktop app' client."
        if web else " You can now connect your channels."))


# When the dashboard runs on a server (opened over the internet), Google can only send a desktop client back to 127.0.0.1.
# This address won't open on the user's own computer; the user pastes the address from the browser's address bar into the dashboard.
REMOTE_REDIRECT = "http://127.0.0.1:8799/"


def _local(request):
    return (request.url.hostname or "") in ("127.0.0.1", "localhost", "::1")


async def connect_channel_youtube(request):
    from .youtube import YouTubeError
    kid = _id(request)
    k = repo.channel(kid)
    if not k:
        return PlainTextResponse("Channel not found", status_code=404)
    port = request.url.port or SETTING.panel_port
    redirect = f"http://127.0.0.1:{port}/" if _local(request) else REMOTE_REDIRECT
    try:
        address = _yt().auth_address(kid, redirect)
    except YouTubeError as e:
        return _go("/youtube", warning=str(e))
    if _local(request):
        return RedirectResponse(address, status_code=303)
    return _page(request, "connect_youtube.html", k=k, address=address, page="youtube")


async def youtube_redirect_paste(request):
    """For a dashboard on a server: finishes connecting by pasting the 127.0.0.1 address Google returned to (which doesn't open)."""
    from urllib.parse import parse_qs
    text = str((await request.form()).get("address") or "").strip()
    q = {a: d[0] for a, d in parse_qs(urlparse(text).query or text.split("?")[-1]).items() if d}
    if not q.get("state") or not (q.get("code") or q.get("error")):
        return _go("/youtube", warning="The pasted address doesn't contain Google's return data. Copy the address from the address bar "
                                      "in full (starting with http://127.0.0.1:8799/?state=...).")
    if not _yt().is_pending(q["state"]):
        return _go("/youtube", warning="This connection request was not found or has expired (15 min). "
                                      "Press “Connect YouTube” again and retry.")
    return _youtube_redirect(q)


async def remove_channel_youtube(request):
    kid = _id(request)
    _yt().remove_connection(kid)
    return _result(request, f"/channels/{kid}", info="YouTube connection removed.")


async def delete_channel(request):
    kid = _id(request)
    f = await request.form()
    try:
        files = repo.delete_channel(kid, f.get("approval") or "")
    except repo.ValidationError as e:
        return _result(request, f"/channels/{kid}", warning=str(e))
    for d in files:
        _delete_files(d)
    try:
        _yt().delete_token(kid)              # only this channel's YouTube token file (the Google permission itself is not revoked)
    except Exception:
        pass
    return _result(request, "/channels", info="Channel deleted.")


async def upload_video(request):
    vid = _id(request)
    n = repo.retry_upload(vid)
    return _result(request, f"/videos/{vid}", info="YouTube upload queued; the worker will upload it within 1 min." if n
                  else "", warning="" if n else "This video is not ready to upload (it must be approved and not yet uploaded).")


async def approval(request):
    return _page(request, "approval.html", videos=repo.approval_queue(), page="approval")


async def channels(request):
    return _page(request, "channels.html", channels=repo.channels(), summary=repo.channel_summaries(), page="channels")


async def channel_new(request):
    if request.method == "POST":
        f = await _form(request)
        try:
            kid = repo.save_channel(f)
            return _go(f"/channels/{kid}", info="Channel added.")
        except repo.ValidationError as e:
            return _page(request, "channel_form.html", k=f, errors=e.errors, fresh=True, page="channels")
    empty = {"lang": "en", "content_kind": "script", "accent_color": "#ffd24a", "publish_hours": "19:00",
           "daily_video": 1, "status": "test", "source_note": "", "voice_id": "", "voice_speed": 1.0, "target_duration": 50,
           "backdrop": "space", "web_search": 1}
    return _page(request, "channel_form.html", k=empty, errors={}, fresh=True, page="channels")


async def channel_detail(request):
    kid = _id(request)
    k = repo.channel(kid)
    if not k:
        return PlainTextResponse("Channel not found", status_code=404)
    errors = {}
    if request.method == "POST":
        f = await _form(request)
        try:
            repo.save_channel(f, channel_id=kid)
            return _go(f"/channels/{kid}", info="Channel settings saved.")
        except repo.ValidationError as e:
            errors, k = e.errors, {**k, **f}
    if isinstance(k.get("publish_hours"), list):
        k = {**k, "publish_hours": ", ".join(k["publish_hours"])}
    yt = _yt()
    return _page(request, "channel_form.html", k=k, errors=errors, fresh=False, page="channels",
                  videos=repo.videos(channel_id=kid, limit=30),
                  yt=dict(yt.connection(kid), client=yt.has_client()), port=request.url.port or SETTING.panel_port,
                  local=_local(request))


async def generate_channel(request):
    kid = _id(request)
    f = await _form(request)
    try:
        ids = repo.generate_for_channel(kid, count=int(f.get("count", 1) or 1), request=f.get("request", ""))
        return _result(request, f.get("back") or f"/channels/{kid}",
                      info=f"{len(ids)} video(s) queued" + ("" if repo.worker_summary()["number"] else " (worker is offline: run start.bat)"))
    except (repo.ValidationError, ValueError) as e:
        return _result(request, f"/channels/{kid}", warning=str(e))


async def generate_daily(request):
    result = repo.daily_production()
    if not result:
        return _result(request, "/", warning="No active scripted channel (test channels are not included in daily production).")
    total = sum(v for v in result.values() if v > 0)
    skipped = [name for name, v in result.items() if v < 0]
    message = (f"Daily production: {total} video(s) queued." if total else "No new video added.")
    if skipped:
        message += f" Skipped because they have videos awaiting approval: {', '.join(skipped)}."
    elif not total:
        message += " Today's videos are already queued or produced."
    return _result(request, "/", info=message)


async def videos(request):
    q = request.query_params
    status = q.get("status") or None
    if status not in repo.VIDEO_STATUSES:
        status = None
    try:
        channel_id = int(q.get("channel") or 0) or None
    except ValueError:
        channel_id = None
    search = (q.get("search") or "").strip()[:80] or None
    return _page(request, "videos.html", videos=repo.videos(status=status, channel_id=channel_id, search=search),
                  status=status, channel_id=channel_id, search=search or "", channels=repo.channels(), page="videos")


async def video_detail(request):
    v = repo.video(_id(request))
    if not v:
        return PlainTextResponse("Video not found", status_code=404)
    return _page(request, "video.html", v=v, events=repo.video_events(v["id"]), page="videos",
                  calls=repo.video_api_calls(v["id"]))


async def approve_video(request):
    vid = _id(request)
    f = await _form(request)
    back = f.get("back") or f"/videos/{vid}"
    try:
        slot = repo.approve(vid, f.get("title"), f.get("description"))
        time = slot.strftime("%d.%m.%Y %H:%M") if slot else "no suitable time found"
        return _go(back, info=f"#{vid} approved. Scheduled publish: {time}")
    except repo.ValidationError as e:
        return _go(back, warning=f"#{vid}: {e}")


async def reject_video(request):
    vid = _id(request)
    f = await _form(request)
    back = f.get("back") or f"/videos/{vid}"
    try:
        fresh = repo.reject(vid, f.get("reason", ""), f.get("not", ""), f.get("again") == "1")
        return _go(back, info=f"#{vid} rejected." + (f" #{fresh} was queued in its place." if fresh else ""))
    except repo.ValidationError as e:
        return _go(back, warning=f"#{vid}: {e}")


async def video_retry(request):
    vid = _id(request)
    f = await _form(request)
    try:
        repo.retry(vid, reset_plan=f.get("reset") == "1")
        return _result(request, f.get("back") or f"/videos/{vid}", info=f"#{vid} re-queued.")
    except repo.ValidationError as e:
        return _result(request, f.get("back") or f"/videos/{vid}", warning=str(e))


def _delete_files(file):
    if not file or not re.fullmatch(r"video_\d{6}\.mp4", file):
        return
    for name in (file, file[:-4] + ".jpg"):
        try:
            os.remove(os.path.join(SETTING.video_folder, name))
        except OSError:
            pass


async def video_cancel(request):
    vid = _id(request)
    f = await _form(request)
    try:
        r = repo.cancel(vid)
        return _result(request, f.get("back") or f"/videos/{vid}",
                      info=f"#{vid} cancelled." if r == "cancel" else f"Cancel requested for #{vid}; the worker will stop it within a few seconds.")
    except repo.ValidationError as e:
        return _result(request, f.get("back") or f"/videos/{vid}", warning=str(e))


async def delete_video(request):
    vid = _id(request)
    f = await _form(request)
    try:
        _delete_files(repo.delete_video(vid))
        return _result(request, f.get("back") or "/videos", info=f"#{vid} deleted.")
    except repo.ValidationError as e:
        return _result(request, f.get("back") or f"/videos/{vid}", warning=str(e))


async def video_bulk(request):
    form = await request.form()
    transaction = form.get("transaction", "")
    try:
        ids = sorted({int(x) for x in form.getlist("id")})[:500]
    except ValueError:
        ids = []
    back = form.get("back") or "/videos"
    if not ids:
        return _result(request, back, warning="Select videos first.")
    done, errors, files = repo.bulk_transaction(ids, transaction)
    for d in files:
        _delete_files(d)
    name = {"cancel": "cancelled", "repeat": "re-queued", "delete": "deleted"}.get(transaction, "processed")
    message = f"{done} video {name}." + (f" {len(errors)} video(s) skipped: " + "; ".join(errors[:3]) if errors else "")
    return _result(request, back, info=message if done else "", warning="" if done else message)


async def media(request):
    name = request.path_params["file"]
    if not re.fullmatch(r"video_\d{6}\.(mp4|jpg)", name):
        return PlainTextResponse("Invalid file", status_code=400)
    path = os.path.join(SETTING.video_folder, name)
    if not os.path.exists(path):
        return PlainTextResponse("File not found", status_code=404)
    if name.endswith(".jpg"):
        return FileResponse(path, media_type="image/jpeg")
    if request.query_params.get("download"):
        return FileResponse(path, media_type="video/mp4", filename=name)
    return FileResponse(path, media_type="video/mp4")


async def api_status(request):
    return JSONResponse({**repo.stats(), "worker": repo.worker_summary()})


def _cover(file):
    if not file:
        return None
    jpg = file[:-4] + ".jpg"
    return "/media/" + jpg if os.path.exists(os.path.join(SETTING.video_folder, jpg)) else None


def _active_provider():
    from .voiceover import edge_installed
    s = (SETTING.tts_provider or "").lower()
    if s in ("edge", "google", "elevenlabs"):
        return s
    if SETTING.google_tts_key:
        return "google"
    if edge_installed() or not SETTING.elevenlabs_key:
        return "edge"
    return "elevenlabs"


async def api_voices(request):
    from starlette.concurrency import run_in_threadpool
    from .voiceover import voice_catalog, foreign_voice_catalog
    lang = request.query_params.get("lang", "en")
    right = _active_provider()
    if request.query_params.get("foreign"):
        right_y = "google" if right == "google" else "edge"           # ElevenLabs has no per-language list
        return JSONResponse({"provider": right_y, "voices": await run_in_threadpool(foreign_voice_catalog, right_y, lang)})
    voices = await run_in_threadpool(voice_catalog, right, lang, SETTING.elevenlabs_key)
    return JSONResponse({"provider": right, "voices": voices})


async def api_voice_preview(request):
    """Reads a short sample with the selected voice (cached: the same voice is free and instant the second time)."""
    from starlette.concurrency import run_in_threadpool
    from .worker import _tts_sec
    from .voiceover import SAMPLE_TEXT
    audio = (request.query_params.get("audio") or "").strip()
    lang = request.query_params.get("lang", "en")
    if lang not in SAMPLE_TEXT:                      # foreign voice: let it read the sample in its own language
        lang = "de" if audio.startswith("de-") else "en"
    if not re.fullmatch(r"[A-Za-z0-9_-]{0,64}", audio):
        return PlainTextResponse("Invalid voice", status_code=400)
    tts = _tts_sec(audio)
    if tts is None:
        return PlainTextResponse("Voiceover not configured (edge-tts not installed or no key).", status_code=409)
    try:
        r = await run_in_threadpool(lambda: tts.voice(SAMPLE_TEXT[lang], audio, lang=lang))
    except Exception as e:
        return PlainTextResponse(f"Could not generate audio: {e}"[:300], status_code=502)
    return FileResponse(r["file"], media_type="audio/mpeg")


async def api_dashboard(request):
    """Live data for the dashboard page: worker, queue, latest ready videos, events, counts and cost."""
    workers = repo.worker_statuses()
    live = next((r for r in workers if r["live"]), None)
    in_progress = repo.in_flight_videos()
    ready = repo.approval_queue()[-8:][::-1]
    ist, mal = repo.stats(), repo.cost_summary()
    return JSONResponse({
        "worker": _json_suitable(live) if live else ({"live": False, "last": _json_suitable(workers[0])} if workers else None),
        "in_progress": [{"id": v["id"], "channel": v["channel_name"], "color": v["accent_color"], "status": v["status"],
                   "stage": v.get("stage") or "", "topic": v.get("topic") or "", "attempt": v.get("attempt"),
                   "cancel_requested": bool(v.get("cancel_requested")), "request": (v.get("request") or "")[:120]} for v in in_progress],
        "ready": [{"id": v["id"], "channel": v["channel_name"], "title": v.get("title") or v.get("topic") or "",
                   "cover": _cover(v.get("file")), "editor": ((v.get("ai_notes") or {}).get("editor") or {}).get("average")}
                  for v in ready],
        "events": [_json_suitable(r) for r in repo.last_events(12)],
        "ist": ist, "cost": mal,
    })


def _log_queue(line=250):
    path = os.path.join(SETTING.data_folder, "worker.log")
    if not os.path.exists(path):
        return []
    with open(path, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 120_000))
        return f.read().decode("utf-8", "replace").splitlines()[-line:]


def _json_suitable(r):
    return {k: (_date(v, "%d.%m %H:%M:%S") if k in ("start", "last_signal", "time", "created_at") else v)
            for k, v in r.items() if not isinstance(v, (bytes, memoryview))}


async def live(request):
    return _page(request, "worker.html", page="log")


async def api_worker(request):
    in_flight = [{"id": v["id"], "channel": v["channel_name"], "status": v["status"], "stage": v.get("stage") or "",
                   "topic": v.get("topic") or "", "attempt": v.get("attempt")} for v in repo.in_flight_videos()]
    return JSONResponse({"workers": [_json_suitable(r) for r in repo.worker_statuses()],
                         "summary": repo.worker_summary(), "in_flight": in_flight,
                         "events": [_json_suitable(r) for r in repo.last_events(30)], "log": _log_queue()})


# ---------------------------------------------------------------- security
class Security(BaseHTTPMiddleware):
    """Asks for a password if PANEL_PASSWORD is set; blocks form submissions coming from other sites."""

    async def dispatch(self, request, call_next):
        if SETTING.panel_password:
            ok = False
            h = request.headers.get("authorization", "")
            if h.startswith("Basic "):
                try:
                    _, _, password = base64.b64decode(h[6:]).decode("utf-8").partition(":")
                    ok = secrets.compare_digest(password, SETTING.panel_password)
                except Exception:
                    ok = False
            if not ok:
                return PlainTextResponse("Login required", status_code=401,
                                         headers={"WWW-Authenticate": 'Basic realm="Panel"'})
        if request.method == "POST":
            origin = request.headers.get("origin") or request.headers.get("referer")
            if origin and urlparse(origin).netloc != request.headers.get("host"):
                return PlainTextResponse("Request from another site rejected", status_code=403)
        return await call_next(request)


app = Starlette(
    routes=[
        Route("/", homepage),
        Route("/approval", approval),
        Route("/channels", channels),
        Route("/channels/fresh", channel_new, methods=["GET", "POST"]),
        Route("/channels/{id:int}", channel_detail, methods=["GET", "POST"]),
        Route("/channels/{id:int}/generate", generate_channel, methods=["POST"]),
        Route("/daily-generate", generate_daily, methods=["POST"]),
        Route("/videos", videos),
        Route("/videos/{id:int}", video_detail),
        Route("/videos/{id:int}/approve", approve_video, methods=["POST"]),
        Route("/videos/{id:int}/reject", reject_video, methods=["POST"]),
        Route("/videos/{id:int}/repeat", video_retry, methods=["POST"]),
        Route("/videos/{id:int}/cancel", video_cancel, methods=["POST"]),
        Route("/videos/{id:int}/delete", delete_video, methods=["POST"]),
        Route("/videos/bulk", video_bulk, methods=["POST"]),
        Route("/videos/{id:int}/upload", upload_video, methods=["POST"]),
        Route("/stats", stats_page),
        Route("/stats/{id:int}", stats_channel),
        Route("/youtube", youtube_page),
        Route("/youtube/client", youtube_client, methods=["POST"]),
        Route("/youtube/redirect", youtube_redirect_paste, methods=["POST"]),
        Route("/channels/{id:int}/youtube/connect", connect_channel_youtube),
        Route("/channels/{id:int}/youtube/remove", remove_channel_youtube, methods=["POST"]),
        Route("/channels/{id:int}/delete", delete_channel, methods=["POST"]),
        Route("/media/{file}", media),
        Route("/api/status", api_status),
        Route("/live", live),
        Route("/api/worker", api_worker),
        Route("/api/dashboard", api_dashboard),
        Route("/api/voices", api_voices),
        Route("/api/audio-listen", api_voice_preview),
        Mount("/fontlar", StaticFiles(directory=os.path.join(os.path.dirname(HERE), "engine", "scene", "assets")), name="fontlar"),
        Mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static"),
    ],
    middleware=[Middleware(Security)],
)
