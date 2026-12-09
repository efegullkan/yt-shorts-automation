"""
Analytics of the connected YouTube channels (dashboard → Analytics).

Two sources:
- YouTube Data API (public numbers: subscribers, total views, videos; works with every connection, 1-2 quota units)
- YouTube Analytics API (daily views, watch time, view rate, subscribers gained, countries, traffic sources,
  top videos, estimated revenue). This requires the channel to be connected with the "analytics" permission and the
  YouTube Analytics API to be enabled in the Google Cloud project. Without the permission the page still works and only shows public numbers.

Reports are stored under data/stats/ (valid for 1 hour by default): Google isn't called every time the page opens,
so no quota is spent. The "Refresh" button refreshes the report immediately. A subscriber/view snapshot is saved once a day;
for channels without the analytics permission growth is computed from these snapshots.
"""
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from .settings import SETTING, LOCAL_TZ
from .youtube import SCOPE_ANALYTICS, SCOPE_REVENUE, YouTubeError

log = logging.getLogger("stats")

VALIDITY = 3600                 # how many seconds a report counts as fresh
SHORTS_THRESHOLD = 10_000_000         # qualified Shorts views needed in 90 days for Shorts ad revenue from 2027
YPP_SUBSCRIBER = 1000

TRAFFIC_NAMES = {
    "SHORTS": "Shorts feed", "YT_SEARCH": "YouTube search", "RELATED_VIDEO": "Suggested videos",
    "SUBSCRIBER": "Subscriptions feed", "YT_CHANNEL": "Channel page", "BROWSE": "Home and browse",
    "YT_OTHER_PAGE": "Other YouTube pages", "EXT_URL": "External sites", "NO_LINK_OTHER": "Direct / unknown",
    "NOTIFICATION": "Notifications", "PLAYLIST": "Playlists", "END_SCREEN": "End screen",
    "HASHTAGS": "Hashtag pages", "SOUND_PAGE": "Sound pages", "VIDEO_REMIXES": "Remix'ler",
    "ADVERTISING": "Advertising", "CAMPAIGN_CARD": "Campaign card", "ANNOTATION": "Cards", "NO_LINK_EMBEDDED": "Embedded player",
    "LIVE_REDIRECT": "Live stream redirect", "PRODUCT_PAGE": "Product page",
}
COUNTRY_NAMES = {
    "US": "United States", "TR": "Türkiye", "DE": "Germany", "AT": "Austria", "CH": "Switzerland", "GB": "United Kingdom",
    "CA": "Canada", "AU": "Australia", "IN": "India", "PH": "Philippines", "NL": "Netherlands", "FR": "France",
    "AZ": "Azerbaijan", "BR": "Brazil", "MX": "Mexico", "ID": "Indonesia", "PK": "Pakistan", "NG": "Nigeria",
    "IE": "Ireland", "NZ": "New Zealand", "ZA": "South Africa", "SE": "Sweden", "NO": "Norway", "DK": "Denmark",
    "PL": "Poland", "IT": "Italy", "ES": "Spain", "BE": "Belgium", "RU": "Russia", "UA": "Ukraine", "SA": "Saudi Arabia",
    "AE": "BAE", "EG": "Egypt", "KZ": "Kazakhstan", "CY": "Cyprus", "BG": "Bulgaria", "GR": "Greece", "JP": "Japan",
    "KR": "South Korea", "SG": "Singapore", "MY": "Malaysia", "VN": "Vietnam", "TH": "Thailand", "BD": "Bangladesh",
}


def _folder():
    k = os.path.join(SETTING.data_folder, "stats")
    os.makedirs(k, exist_ok=True)
    return k


def _read(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _write(path, data):
    with open(path + ".part", "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    os.replace(path + ".part", path)


def _today():
    return datetime.now(LOCAL_TZ).date()


def _save_history(channel_id, summary):
    """One snapshot a day (subscribers, total views, videos). The last 400 days are kept."""
    path = os.path.join(_folder(), f"history_{int(channel_id)}.json")
    g = _read(path, []) or []
    today = str(_today())
    g = [x for x in g if x.get("date") != today]
    g.append({"date": today, "subscriber": summary["subscriber"], "views": summary["views"], "video": summary["video"]})
    _write(path, g[-400:])
    return g


def _from_history_diff(g, day, field):
    """Difference versus 'day' days ago from the snapshot history (None if there aren't enough records)."""
    if not g:
        return None
    target = str(_today() - timedelta(days=day))
    old = [x for x in g if x["date"] <= target]
    if not old:
        return None
    return g[-1][field] - old[-1][field]


def _collect(lines, field):
    return sum(float(r.get(field) or 0) for r in lines)


def _change(now, prev):
    if not prev:
        return None
    return round(100.0 * (now - prev) / prev, 1)


def _error_text(e):
    m = str(e)
    if "accessNotConfigured" in m or "has not been used" in m or "disabled" in m.lower():
        return ("The YouTube Analytics API is disabled in the Google Cloud project: console.cloud.google.com → API Library → "
                "“YouTube Analytics API” → Enable.")
    if "insufficient" in m.lower() or "forbidden" in m.lower():
        return "No analytics permission: reconnect the channel once."
    return m[:300]


def channel_report(yt, channel, refresh=False, detail=True):
    """Report of a single channel (cached). detail=False: a light report for the overview page (no countries, traffic, top videos).
    Returns: the report dict; {"connected": False} if not connected."""
    kid = int(channel["id"])
    b = yt.connection(kid)
    if not b["connected"]:
        return {"connected": False}
    path = os.path.join(_folder(), f"report_{kid}.json")
    old = _read(path)
    if (old and not refresh and time.time() - old.get("time", 0) < VALIDITY
            and (old.get("detail") or not detail)):
        return old
    r = {"connected": True, "dropped": b["dropped"], "time": time.time(), "detail": detail, "errors": []}
    try:
        r["summary"] = yt.channel_summary(kid)
    except YouTubeError as e:
        r["errors"].append(f"Could not fetch channel info: {e}")
        if old:                                        # Google unreachable: the last known report is shown
            old["errors"] = r["errors"]
            old["old"] = True
            return old
        return r
    g = _save_history(kid, r["summary"])
    r["history_subscriber_28"] = _from_history_diff(g, 28, "subscriber")
    r["history_views_28"] = _from_history_diff(g, 28, "views")
    scope = yt.scopes(kid)
    r["analytics_permission"] = SCOPE_ANALYTICS in scope
    r["revenue_permission"] = SCOPE_REVENUE in scope
    if r["analytics_permission"]:
        try:
            _add_analytics(yt, kid, r, detail)
        except YouTubeError as e:
            r["analytics_error"] = _error_text(e)
    _write(path, r)
    return r


def _add_analytics(yt, kid, r, detail):
    finished_at = _today() - timedelta(days=1)              # YouTube data lags 1-3 days behind
    head90 = finished_at - timedelta(days=89)
    daily = yt.analytics(kid, ["views", "estimatedMinutesWatched", "subscribersGained", "subscribersLost", "likes"],
                         head90, finished_at, sizes=["day"], sort="day")
    every = {str(head90 + timedelta(days=i)): {"day": str(head90 + timedelta(days=i)), "views": 0, "estimatedMinutesWatched": 0,
                                           "subscribersGained": 0, "subscribersLost": 0, "likes": 0} for i in range(90)}
    for s in daily:
        if s.get("day") in every:
            every[s["day"]].update({k: v for k, v in s.items() if v is not None})
    day = [every[k] for k in sorted(every)]
    # YouTube Analytics may not have processed the last 1-3 days yet: empty trailing days are dropped, the 28-day window
    # is built from the last day with data (otherwise it would wrongly look like "views are dropping")
    cut = 0
    while cut < 3 and len(day) > 60 and not float(day[-1 - cut]["views"] or 0):
        cut += 1
    if cut and any(float(x["views"] or 0) for x in day):
        day = day[:len(day) - cut]
        finished_at = finished_at - timedelta(days=cut)
        head90 = finished_at - timedelta(days=89)
    r["data_date"] = str(finished_at)
    r["daily"] = [{"day": x["day"], "views": int(x["views"]), "minutes": float(x["estimatedMinutesWatched"]),
                    "subscriber": int(x["subscribersGained"]) - int(x["subscribersLost"])} for x in day]
    last, prev = day[-28:], day[-56:-28]
    r["last28"] = {"views": int(_collect(last, "views")), "hour": round(_collect(last, "estimatedMinutesWatched") / 60, 1),
                  "subscriber_net": int(_collect(last, "subscribersGained") - _collect(last, "subscribersLost")),
                  "likes": int(_collect(last, "likes"))}
    r["last28"]["change"] = _change(r["last28"]["views"], _collect(prev, "views"))
    r["views_90"] = int(_collect(day, "views"))
    r["period"] = {"head": str(finished_at - timedelta(days=27)), "bit": str(finished_at)}
    # view rate and average duration (28 days)
    try:
        o = yt.analytics(kid, ["averageViewPercentage", "averageViewDuration", "shares", "comments"],
                        finished_at - timedelta(days=27), finished_at)
        if o:
            r["last28"].update(ratio=round(float(o[0].get("averageViewPercentage") or 0), 1),
                              duration=round(float(o[0].get("averageViewDuration") or 0)),
                              share=int(o[0].get("shares") or 0), comment=int(o[0].get("comments") or 0))
    except YouTubeError as e:
        log.info("Could not fetch view rate (%s): %s", kid, e)
    # Shorts views (90 days): for the 2027 threshold
    try:
        kind = yt.analytics(kid, ["views"], head90, finished_at, sizes=["creatorContentType"])
        r["shorts_90"] = int(sum(float(x.get("views") or 0) for x in kind
                                 if str(x.get("creatorContentType", "")).upper() == "SHORTS"))
        r["shorts_90_exact"] = True
    except YouTubeError:
        r["shorts_90"], r["shorts_90_exact"] = r["views_90"], False
    # estimated revenue (only filled for channels in the YPP)
    if r.get("revenue_permission"):
        try:
            g = yt.analytics(kid, ["estimatedRevenue"], finished_at - timedelta(days=27), finished_at)
            revenue = float(g[0].get("estimatedRevenue") or 0) if g else 0.0
            r["last28"]["revenue"] = round(revenue, 2)
            r["last28"]["rpm"] = round(1000 * revenue / r["last28"]["views"], 3) if r["last28"]["views"] else None
        except YouTubeError:
            r["last28"]["revenue"] = None
    if not detail:
        return
    b28 = finished_at - timedelta(days=27)
    try:
        u = yt.analytics(kid, ["views"], b28, finished_at, sizes=["country"], sort="-views", at_most=6)
        top = sum(float(x["views"]) for x in u) or 1
        r["countries"] = [{"code": x["country"], "name": COUNTRY_NAMES.get(x["country"], x["country"]), "views": int(x["views"]),
                         "share": round(100 * float(x["views"]) / max(top, r["last28"]["views"] or 1), 1)} for x in u]
    except YouTubeError as e:
        log.info("Could not fetch countries (%s): %s", kid, e)
    try:
        t = yt.analytics(kid, ["views"], b28, finished_at, sizes=["insightTrafficSourceType"], sort="-views", at_most=6)
        top = sum(float(x["views"]) for x in t) or 1
        r["traffic"] = [{"name": TRAFFIC_NAMES.get(x["insightTrafficSourceType"], x["insightTrafficSourceType"]),
                        "views": int(x["views"]), "share": round(100 * float(x["views"]) / top, 1)} for x in t]
    except YouTubeError as e:
        log.info("Could not fetch traffic sources (%s): %s", kid, e)
    try:
        v = yt.analytics(kid, ["views", "averageViewPercentage", "likes", "subscribersGained"], b28, finished_at,
                        sizes=["video"], sort="-views", at_most=10)
        info = yt.videos(kid, [x["video"] for x in v])
        r["best"] = [{"id": x["video"], "views": int(x["views"]), "ratio": round(float(x.get("averageViewPercentage") or 0), 1),
                        "likes": int(x.get("likes") or 0), "subscriber": int(x.get("subscribersGained") or 0),
                        **{k: info.get(x["video"], {}).get(k, "") for k in ("title", "publish", "image")}} for x in v]
    except YouTubeError as e:
        log.info("Could not fetch top videos (%s): %s", kid, e)


# ---------------------------------------------------------------- today's (live) views
KEEP_SNAPSHOT = 3 * 24 * 3600            # snapshots are kept for 3 days


def _snapshot_path(channel_id):
    return os.path.join(_folder(), f"snapshot_{int(channel_id)}.json")


def save_snapshot(yt, channel_id, now_ts=None):
    """Records the live view counts of the last 50 videos and of the channel (the worker every hour; "Refresh" also calls it).
    Returns: number of records."""
    a = yt.last_uploads(channel_id)
    t = now_ts or time.time()
    path = _snapshot_path(channel_id)
    d = _read(path, {}) or {}
    record = [x for x in d.get("records") or [] if t - x["t"] < KEEP_SNAPSHOT and x["t"] < t - 60]
    record.append({"t": t, "channel": a["channel_views"], "subscriber": a["subscriber"],
                  "v": {i: v["views"] for i, v in a["videos"].items()}})
    info = d.get("info") or {}
    for i, v in a["videos"].items():
        info[i] = {"title": v["title"], "publish": v["publish"], "image": v["image"]}
    live = set().union(*[set(x["v"]) for x in record])
    _write(path, {"records": record, "info": {i: b for i, b in info.items() if i in live}})
    return len(record)


def _day_start_ts(now_ts):
    g = datetime.fromtimestamp(now_ts, LOCAL_TZ)
    return g.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def _diff(last, prev):
    """View increase of the recent videos between two snapshots (a new video: all of it is new)."""
    return sum(max(0, n - prev["v"].get(i, 0)) for i, n in last["v"].items())


def today(channel_id, now_ts=None):
    """Estimated views today (since 00:00 local time), the hourly breakdown and the last 24 hours of the videos.
    Returns: None (no records yet) or {"views", "base", "last", "hourly": [{hour, views}], "video24": {id: increase}}."""
    d = _read(_snapshot_path(channel_id), {}) or {}
    k = d.get("records") or []
    if not k:
        return None
    now_ts = now_ts or time.time()
    gb = _day_start_ts(now_ts)
    last = k[-1]
    prev = [x for x in k if x["t"] <= gb]
    after = [x for x in k if x["t"] > gb]
    # the record closest to midnight is the baseline: the last record before 00:00 (today's first record if that one is older than 2 hours)
    baz = prev[-1] if prev and gb - prev[-1]["t"] <= 7200 else (after[0] if after else None)
    if baz is None or last["t"] < gb:
        return {"views": None, "baz": None, "last": last["t"], "hourly": [], "video24": {}, "subscriber_diff": None}
    hourly, previous = [], baz
    for x in [x for x in k if x["t"] > baz["t"]]:
        hourly.append({"hour": datetime.fromtimestamp(x["t"], LOCAL_TZ).strftime("%H:%M"), "views": _diff(x, previous)})
        previous = x
    day24 = [x for x in k if x["t"] <= last["t"] - 24 * 3600]
    base24 = day24[-1] if day24 else k[0]
    video24 = {i: max(0, n - base24["v"].get(i, 0)) for i, n in last["v"].items()} if base24 is not last else {}
    return {"views": _diff(last, baz), "baz": baz["t"], "last": last["t"], "hourly": hourly, "video24": video24,
            "hour24_whole": bool(day24), "subscriber_diff": last.get("subscriber", 0) - baz.get("subscriber", 0),
            "videos": {i: {**(d.get("info") or {}).get(i, {}), "views": n} for i, n in last["v"].items()}}


def save_all_snapshot(yt, channels):
    """Snapshot of all connected channels (the worker calls it every hour). An error skips one channel, it doesn't stop the others."""
    n = 0
    for k in channels:
        if not yt.connection(k["id"])["connected"]:
            continue
        try:
            save_snapshot(yt, k["id"])
            n += 1
        except YouTubeError as e:
            log.info("Could not fetch live views (%s): %s", k.get("name"), e)
    return n


def hourly_chart(hourly, en=920, size=150):
    """Small bar chart (SVG) of today's hourly views."""
    if not hourly:
        return ""
    left, alt, upper = 8, 24, 18
    W, H = en - 2 * left, size - alt - upper
    apex = max(x["views"] for x in hourly) or 1
    gen = W / max(len(hourly), 12)
    p = []
    for i, x in enumerate(hourly):
        h = max(2, H * x["views"] / apex)
        xx = left + i * gen
        p.append(f'<rect x="{xx + gen * 0.15:.1f}" y="{upper + H - h:.1f}" width="{gen * 0.7:.1f}" height="{h:.1f}" rx="3" '
                 f'class="g-hour"><title>{x["hour"]}: +{whole_number(x["views"])} views</title></rect>')
        if len(hourly) <= 12 or i % 2 == 0 or i == len(hourly) - 1:
            p.append(f'<text x="{xx + gen / 2:.1f}" y="{size - 6}" class="g-axis" text-anchor="middle">{x["hour"][:2]}</text>')
        if x["views"] == apex:
            p.append(f'<text x="{xx + gen / 2:.1f}" y="{upper + H - h - 5:.1f}" class="g-axis" text-anchor="middle">{short_number(apex)}</text>')
    return f'<svg viewBox="0 0 {en} {size}" class="chart" role="img" aria-label="Hourly views today">' + "".join(p) + "</svg>"


def last_videos(yt, channel_id, records):
    """Current public numbers of the latest videos uploaded by the system. records: [{id, youtube_id, title, ...}]."""
    ids = [k["youtube_id"] for k in records if k.get("youtube_id")]
    if not ids:
        return []
    try:
        info = yt.videos(channel_id, ids)
    except YouTubeError as e:
        log.info("Could not fetch video counts: %s", e)
        return []
    out = []
    for k in records:
        b = info.get(k.get("youtube_id"))
        if b:
            out.append({**b, "youtube_id": k["youtube_id"], "video_id": k["id"]})
    return out


def general_report(yt, channels, refresh=False):
    """Lightweight reports of all connected channels + totals. Channels are queried in parallel."""
    connected = [k for k in channels if yt.connection(k["id"])["connected"]]
    with ThreadPoolExecutor(max_workers=6) as h:
        reports = list(h.map(lambda k: channel_report(yt, k, refresh=refresh, detail=False), connected))
    if refresh:
        save_all_snapshot(yt, connected)
    lines = [{"channel": k, "r": r, "today": today(k["id"])} for k, r in zip(connected, reports)]
    t = {"subscriber": 0, "views28": 0, "hour28": 0.0, "subscriber28": 0, "revenue28": None, "channel": len(lines),
         "change": None, "today": None, "today_last": None}
    for s in lines:
        b = s["today"]
        if b and b.get("views") is not None:
            t["today"] = (t["today"] or 0) + b["views"]
            t["today_last"] = max(t["today_last"] or 0, b["last"])
    prev = 0
    daily = {}
    for s in lines:
        r = s["r"]
        t["subscriber"] += (r.get("summary") or {}).get("subscriber", 0)
        if r.get("last28"):
            t["views28"] += r["last28"]["views"]
            t["hour28"] += r["last28"]["hour"]
            t["subscriber28"] += r["last28"]["subscriber_net"]
            if r["last28"].get("revenue") is not None:
                t["revenue28"] = (t["revenue28"] or 0) + r["last28"]["revenue"]
            if r["last28"].get("change") is not None:
                prev += r["last28"]["views"] / (1 + r["last28"]["change"] / 100)
            for x in r.get("daily") or []:
                daily[x["day"]] = daily.get(x["day"], 0) + x["views"]
        elif r.get("history_subscriber_28") is not None:
            t["subscriber28"] += r["history_subscriber_28"]
    t["change"] = _change(t["views28"], prev) if prev else None
    t["hour28"] = round(t["hour28"], 1)
    t["daily"] = [{"day": g, "views": daily[g]} for g in sorted(daily)]
    times = [s["r"].get("time") for s in lines if s["r"].get("time")]
    t["time"] = min(times) if times else None
    t["data_date"] = max((s["r"].get("data_date") or "" for s in lines), default="") or None
    return lines, t


# ---------------------------------------------------------------- drawing and formatting helpers for the dashboard
def short_number(n):
    """1234 → 1.2K; 1234567 → 1.2M (short format)."""
    if n is None:
        return "—"
    n = float(n)
    for limit, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(n) >= limit:
            v = n / limit
            return (f"{v:.1f}" if v < 100 else f"{v:.0f}") + suffix
    return f"{n:.0f}"


def whole_number(n):
    return "—" if n is None else f"{int(n):,}"


def line_chart(series, en=920, size=220, field="views", bar=None):
    """Inline SVG for a daily series (no external library). series: [{"day": "2026-12-01", field: number, ...}].
    bar: a second measure (e.g. net subscribers) as thin bars at the bottom."""
    if not series:
        return ""
    left, right, upper, alt = 56, 12, 14, 30
    W, H = en - left - right, size - upper - alt
    value = [float(x.get(field) or 0) for x in series]
    apex = max(value) or 1
    step = [1, 2, 2.5, 5, 10]
    us = 10 ** max(0, len(str(int(apex))) - 1)
    scale = next((a * us for a in step if a * us * 4 >= apex), 10 * us)
    ceiling = scale * 4
    X = lambda i: left + (W * i / max(1, len(series) - 1))
    Y = lambda v: upper + H - H * v / ceiling
    p = []
    for k in range(5):
        v = scale * k
        y = Y(v)
        p.append(f'<line x1="{left}" x2="{left + W}" y1="{y:.1f}" y2="{y:.1f}" class="g-grid"/>'
                 f'<text x="{left - 8}" y="{y + 4:.1f}" class="g-axis" text-anchor="end">{short_number(v)}</text>')
    if bar:
        cv = [float(x.get(bar) or 0) for x in series]
        ct = max(1.0, max(abs(c) for c in cv))
        gen = max(1.5, W / len(series) * 0.6)
        for i, c in enumerate(cv):
            h = 34 * abs(c) / ct
            p.append(f'<rect x="{X(i) - gen / 2:.1f}" y="{upper + H - h:.1f}" width="{gen:.1f}" height="{h:.1f}" '
                     f'class="{"g-bar" if c >= 0 else "g-bar-eksi"}"><title>{series[i]["day"]}: {int(c):+d} subscriber</title></rect>')
    path = " ".join(f"{'M' if i == 0 else 'L'}{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(value))
    p.append(f'<path d="{path} L{X(len(value) - 1):.1f},{upper + H} L{left},{upper + H} Z" class="g-field"/>')
    p.append(f'<path d="{path}" class="g-line"/>')
    for i, x in enumerate(series):
        p.append(f'<circle cx="{X(i):.1f}" cy="{Y(value[i]):.1f}" r="7" class="g-point"><title>{_day_name(x["day"])}: '
                 f'{whole_number(value[i])} views</title></circle>')
    for i in sorted({0, len(series) // 3, 2 * len(series) // 3, len(series) - 1}):
        align = "start" if i == 0 else "end" if i == len(series) - 1 else "middle"
        p.append(f'<text x="{X(i):.1f}" y="{size - 8}" class="g-axis" text-anchor="{align}">{_day_name(series[i]["day"], short=True)}</text>')
    return (f'<svg viewBox="0 0 {en} {size}" class="chart" role="img" aria-label="Daily views">' + "".join(p) + "</svg>")


MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _day_name(g, short=False):
    try:
        d = date.fromisoformat(g)
    except ValueError:
        return g
    return f"{d.day} {MONTHS[d.month - 1]}" + ("" if short else f" {d.year}")


def hour_text(ts):
    return datetime.fromtimestamp(ts, LOCAL_TZ).strftime("%H:%M") if ts else "—"


def time_text(ts):
    if not ts:
        return "—"
    diff = time.time() - ts
    if diff < 90:
        return "just now"
    if diff < 3600:
        return f"{int(diff // 60)} min ago"
    return datetime.fromtimestamp(ts, timezone.utc).astimezone(LOCAL_TZ).strftime("%d.%m %H:%M")
