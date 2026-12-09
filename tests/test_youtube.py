"""
Automatic YouTube upload tests (no network: Google is simulated with a fake server).
Run: python -m tests.test_youtube
"""
import json
import re
import os
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

os.environ["DATABASE_KIND"] = "sqlite"
os.environ["SQLITE_PATH"] = os.path.join(tempfile.mkdtemp(), "yt.db")
DATA = tempfile.mkdtemp()
os.environ["DATA_FOLDER"] = DATA
os.environ["AUTO_PRODUCTION_TIME"] = "06:00"

from app import db, repo, worker  # noqa: E402
from app import youtube as ytm  # noqa: E402
from app.plan_generator import generate_plan  # noqa: E402

ERRORS = []
CLIENT = {"installed": {"client_id": "123-abc.apps.googleusercontent.com", "client_secret": "HIDDEN-TEST",
                         "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": "https://oauth2.googleapis.com/token"}}


def check(condition, description):
    print(("  ✓ " if condition else "  ✗ ") + description)
    if not condition:
        ERRORS.append(description)


class Response:
    def __init__(self, code, data=None, titles=None):
        self.status_code, self._data, self.headers = code, data, titles or {}
        self.text = json.dumps(data) if data is not None else ""

    def json(self):
        if self._data is None:
            raise ValueError
        return self._data


class FakeGoogle:
    """Google OAuth + YouTube Data API simulation. drop: on which PUT the connection drops."""

    def __init__(self, drop=None, quota=False, channel_none=False):
        self.requests, self.taken, self.size = [], 0, 0
        self.drop, self.quota, self.channel_none = drop, quota, channel_none
        self.put_count, self.refresh = 0, 0
        self.meta = None

    def post(self, url, data=None, params=None, headers=None, timeout=None):
        self.requests.append(("POST", url, data, params, headers))
        if url == ytm.TOKEN_URL and data.get("grant_type") == "authorization_code":
            if data.get("code") != "GOOD-CODE" or not data.get("code_verifier"):
                return Response(400, {"error": "invalid_grant"})
            return Response(200, {"access_token": "access-1", "refresh_token": "refresh-1", "expires_in": 3599,
                               "scope": " ".join(ytm.SCOPES)})
        if url == ytm.TOKEN_URL and data.get("grant_type") == "refresh_token":
            self.refresh += 1
            if data.get("refresh_token") == "CANCEL":
                return Response(400, {"error": "invalid_grant"})
            return Response(200, {"access_token": f"access-{self.refresh + 1}", "expires_in": 3599})
        if url == ytm.CANCEL_URL:
            return Response(200, {})
        if url == ytm.UPLOAD_URL:
            if self.quota:
                return Response(403, {"error": {"message": "quota", "errors": [{"reason": "quotaExceeded"}]}})
            self.meta = json.loads(data)
            self.size = int(headers["X-Upload-Content-Length"])
            return Response(200, {}, {"Location": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=X"})
        return Response(404)

    def get(self, url, params=None, headers=None, timeout=None):
        self.requests.append(("GET", url, None, params, headers))
        if url.endswith("/channels"):
            if self.channel_none:
                return Response(200, {"items": []})
            return Response(200, {"items": [{"id": "UC123", "snippet": {"title": "Wild Records",
                                          "thumbnails": {"default": {"url": "https://yt3.example/k.jpg"}}},
                                          "contentDetails": {"relatedPlaylists": {"uploads": "UU123"}},
                                          "statistics": {"subscriberCount": "1520", "viewCount": "2500000", "videoCount": "84",
                                                         "hiddenSubscriberCount": False}}]})
        if url.endswith("/playlistItems"):
            return Response(200, {"items": [{"contentDetails": {"videoId": v}} for v in ("vidA", "vidB")]})
        if url.endswith("/videos"):
            return Response(200, {"items": [{"id": i, "snippet": {"title": f"Video {i}", "publishedAt": "2026-11-20T18:00:00Z",
                                                                "thumbnails": {"medium": {"url": f"https://i.example/{i}.jpg"}}},
                                          "statistics": {"viewCount": "4321", "likeCount": "210", "commentCount": "12"}}
                                         for i in params["id"].split(",")]})
        if url == ytm.ANALYTICS_URL:
            self.analytics_requests = getattr(self, "analytics_requests", 0) + 1
            if getattr(self, "analytics_off", False):
                return Response(403, {"error": {"message": "YouTube Analytics API has not been used in project 1 before or it is disabled",
                                             "errors": [{"reason": "accessNotConfigured"}]}})
            m, b = params["metrics"].split(","), params.get("dimensions")
            head = datetime.fromisoformat(params["startDate"]).date()
            line = {"day": [[str(head + timedelta(days=i)), 100 + i, 50.0, 3, 1, 5] for i in range(90)],
                     "creatorContentType": [["SHORTS", 9000], ["VIDEO_ON_DEMAND", 500]],
                     "country": [["US", 600], ["TR", 300]],
                     "insightTrafficSourceType": [["SHORTS", 800], ["YT_SEARCH", 200]],
                     "video": [["vidA", 500, 85.5, 20, 3], ["vidB", 300, 64.0, 8, 0]]}
            if b:
                return Response(200, {"columnHeaders": [{"name": b}] + [{"name": x} for x in m], "rows": line[b]})
            if m == ["estimatedRevenue"]:
                return Response(200, {"columnHeaders": [{"name": "estimatedRevenue"}], "rows": [[12.5]]})
            return Response(200, {"columnHeaders": [{"name": x} for x in m], "rows": [[78.2, 31.0, 5, 7][:len(m)]]})
        return Response(404)

    def put(self, url, data=None, headers=None, timeout=None):
        import requests
        self.put_count += 1
        interval = headers.get("Content-Range", "")
        if interval.startswith("bytes */"):                       # status query
            return Response(308, None, {"Range": f"bytes=0-{self.taken - 1}"} if self.taken else {})
        if self.drop and self.put_count == self.drop:
            raise requests.ConnectionError("bağlantı koptu")
        head, last = interval.split(" ")[1].split("/")[0].split("-")
        assert int(head) == self.taken, f"resumed from the wrong place: {head} != {self.taken}"
        self.taken = int(last) + 1
        if self.taken >= self.size:
            privacy = self.meta["status"]["privacyStatus"]
            return Response(200, {"id": "yt_VIDEO1", "status": {"privacyStatus": privacy}})
        return Response(308, None, {"Range": f"bytes=0-{self.taken - 1}"})


def create_yt(g):
    folder = tempfile.mkdtemp()
    yt = ytm.YouTube(folder, session=g, sleep=lambda s: None)
    yt.save_client(json.dumps(CLIENT))
    return yt


def connect(yt, channel_id):
    address = yt.auth_address(channel_id, "http://127.0.0.1:8000/")
    q = parse_qs(urlparse(address).query)
    return yt.exchange_code(q["state"][0], "GOOD-CODE"), q


def client_tests():
    print("Client and connection (OAuth):")
    g = FakeGoogle()
    yt = ytm.YouTube(tempfile.mkdtemp(), session=g, sleep=lambda s: None)
    check(not yt.has_client(), "no connection requested while there's no client file")
    try:
        yt.save_client('{"foo": 1}')
        check(False, "broken client file rejected")
    except ytm.YouTubeError:
        check(True, "broken client file rejected")
    yt.save_client(json.dumps(CLIENT))
    (kid, channel), q = connect(yt, 7)
    check(q["code_challenge_method"] == ["S256"] and q["access_type"] == ["offline"]
            and "youtube.upload" in q["scope"][0] and q["redirect_uri"] == ["http://127.0.0.1:8000/"],
            "Google consent URL: PKCE, offline access, upload + read scopes only, 127.0.0.1 redirect")
    check(kid == 7 and channel["name"] == "Wild Records" and yt.connection(7)["connected"],
            "code exchanged for a refresh token, the connected YouTube channel was read")
    file = open(os.path.join(yt.folder, "channel_7.json")).read()
    check("refresh-1" in file and "HIDDEN-TEST" not in file, "the token is in the channel file, the client secret was not written there")
    try:
        yt.exchange_code(q["state"][0], "GOOD-CODE")
        check(False, "the same consent redirect can't be used twice")
    except ytm.YouTubeError:
        check(True, "the same consent redirect can't be used twice (state is single-use)")
    g2 = FakeGoogle(channel_none=True)
    yt2 = create_yt(g2)
    try:
        connect(yt2, 1)
        check(False, "account without a YouTube channel")
    except ytm.YouTubeError as e:
        check("No YouTube channel found" in str(e), "a Google account without a YouTube channel is reported clearly")
    # an expired access token is refreshed; if the permission was revoked the connection becomes "broken"
    t = json.load(open(os.path.join(yt.folder, "channel_7.json")))
    t["finished_at"] = 0
    json.dump(t, open(os.path.join(yt.folder, "channel_7.json"), "w"))
    check(yt.access(7) == "access-2" and g.refresh == 1, "expired access token refreshed on its own")
    t = json.load(open(os.path.join(yt.folder, "channel_7.json")))
    t.update(finished_at=0, refresh_token="CANCEL")
    json.dump(t, open(os.path.join(yt.folder, "channel_7.json"), "w"))
    try:
        yt.access(7)
        check(False, "geri alınan izin")
    except ytm.YouTubeError as e:
        check(e.kind == "connection" and yt.connection(7)["dropped"] and "7 days" in str(e),
                "after the permission was revoked the channel became 'needs reconnecting' (with the Testing mode warning)")
    yt.remove_connection(7)
    check(not yt.connection(7)["connected"], "connection removed")


def stats_tests():
    print("\nStatistics:")
    from app import stats as ist
    g = FakeGoogle()
    yt = create_yt(g)
    connect(yt, 1)
    k = {"id": 1, "name": "Test channel"}
    r = ist.channel_report(yt, k, refresh=True)
    last = sum(100 + i for i in range(62, 90))
    prev = sum(100 + i for i in range(34, 62))
    check(r["summary"]["subscriber"] == 1520 and r["summary"]["video"] == 84 and r["analytics_permission"] and r["revenue_permission"],
            "channel summary (subscribers, videos) read, analytics and revenue scopes recognized")
    check(r["last28"]["views"] == last and r["last28"]["subscriber_net"] == 56 and r["last28"]["change"] == round(100 * (last - prev) / prev, 1),
            f"last 28 days views, net subscribers and change vs. the previous 28 days are correct ({r['last28']})")
    check(r["last28"]["ratio"] == 78.2 and r["last28"]["duration"] == 31 and r["last28"]["revenue"] == 12.5
            and r["last28"]["rpm"] == round(12500 / last, 3), "view percentage, average duration, revenue and RPM computed")
    check(r["shorts_90"] == 9000 and r["shorts_90_exact"] and len(r["daily"]) == 90,
            "Shorts views (90 days, for the threshold) counted separately; the daily series covers 90 days")
    check(r["countries"][0]["name"] == "United States" and r["traffic"][0]["name"] == "Shorts feed" and r["traffic"][0]["share"] == 80.0,
            "countries and traffic sources with readable names and percentages")
    check(r["best"][0]["title"] == "Video vidA" and r["best"][0]["ratio"] == 85.5, "top videos came with their titles")
    n = g.analytics_requests
    r2 = ist.channel_report(yt, k)
    check(g.analytics_requests == n and r2["last28"]["views"] == last, "report came from the cache (no quota spent)")
    ist.channel_report(yt, k, refresh=True)
    check(g.analytics_requests > n, "“Refresh” fetched the report again from YouTube")
    lines, t = ist.general_report(yt, [k, {"id": 2, "name": "Unlinked"}])
    check(len(lines) == 1 and t["subscriber"] == 1520 and t["views28"] == last and t["revenue28"] == 12.5
            and len(t["daily"]) == 90, "overall report: connected channels only, totals correct")
    svg = ist.line_chart(r["daily"], bar="subscriber")
    check(svg.startswith("<svg") and "g-line" in svg and "g-bar" in svg and svg.count("<circle") == 90,
            "daily views chart (SVG) is drawn")
    check(ist.short_number(1234567) == "1.2M" and ist.short_number(15300) == "15.3K" and ist.whole_number(1520) == "1,520",
            "numbers are abbreviated")
    # old connection: no analytics permission → public numbers only, no analytics request is made
    t_ = json.load(open(os.path.join(yt.folder, "channel_1.json")))
    t_["scope"] = " ".join(ytm.SCOPES[:2])
    json.dump(t_, open(os.path.join(yt.folder, "channel_1.json"), "w"))
    n = g.analytics_requests
    r3 = ist.channel_report(yt, k, refresh=True)
    check(not r3["analytics_permission"] and "last28" not in r3 and g.analytics_requests == n and r3["summary"]["subscriber"] == 1520,
            "the page still works on an old connection without the analytics permission (reconnect warning)")
    # Analytics API disabled in the project → clear warning
    t_["scope"] = " ".join(ytm.SCOPES)
    json.dump(t_, open(os.path.join(yt.folder, "channel_1.json"), "w"))
    g.analytics_off = True
    r4 = ist.channel_report(yt, k, refresh=True)
    check("YouTube Analytics API" in r4.get("analytics_error", "") and r4["summary"]["subscriber"] == 1520,
            "says what to do when the Analytics API is disabled in Google Cloud")
    g.analytics_off = False
    last_v = ist.last_videos(yt, 1, [{"id": 5, "youtube_id": "vidX"}, {"id": 6, "youtube_id": None}])
    check(len(last_v) == 1 and last_v[0]["views"] == 4321 and last_v[0]["video_id"] == 5,
            "current numbers of the videos uploaded by the system were read")
    # today (live): difference between hourly snapshots
    check(ist.save_snapshot(yt, 1) == 1 and ist.today(1)["views"] == 0,
            "snapshot (channel + recent videos) saved; with a single record today's growth is 0")
    gb = ist._day_start_ts(time.time())
    now_ = gb + 15 * 3600 + 120                      # today 15:02
    rec = [{"t": gb - 3600 * 30, "channel": 0, "subscriber": 1500, "v": {"vidA": 100}},
           {"t": gb - 50, "channel": 0, "subscriber": 1510, "v": {"vidA": 1000, "vidB": 200}},           # 23:59 yesterday
           {"t": gb + 3600 * 9, "channel": 0, "subscriber": 1515, "v": {"vidA": 1300, "vidB": 260}},
           {"t": gb + 3600 * 15, "channel": 0, "subscriber": 1520, "v": {"vidA": 1500, "vidB": 300, "vidC": 80}}]
    json.dump({"records": rec, "info": {}}, open(ist._snapshot_path(9), "w"))
    b = ist.today(9, now_ts=now_)
    check(b["views"] == 500 + 100 + 80 and b["subscriber_diff"] == 10 and [x["views"] for x in b["hourly"]] == [360, 320],
            f"today's views computed from the midnight baseline, the new video counted in full, hourly breakdown ({b})")
    check(b["video24"]["vidA"] == 1400 and b["video24"]["vidC"] == 80, "last 24 hours growth of the videos")
    check(ist.hourly_chart(b["hourly"]).startswith("<svg"), "today's hourly chart is drawn")
    # the last days Analytics hasn't processed yet (0) are dropped from the window
    old_get = g.get

    def empty_last_days(url, params=None, **kw):
        y = old_get(url, params=params, **kw)
        if url == ytm.ANALYTICS_URL and params.get("dimensions") == "day":
            j = y.json()
            for line in j["rows"][-2:]:
                line[1:] = [0, 0, 0, 0, 0]
            return Response(200, j)
        return y
    g.get = empty_last_days
    r5 = ist.channel_report(yt, k, refresh=True)
    g.get = old_get
    check(len(r5["daily"]) == 88 and r5["daily"][-1]["views"] > 0
            and r5["last28"]["views"] == sum(100 + i for i in range(60, 88)),
            "the last days YouTube hasn't processed yet are not shown as a drop; 28 days relative to the last day with data")
    # ready report for the dashboard test: the dashboard process shows this cache without going to Google
    ist.channel_report(yt, k, refresh=True)
    STATS_KEY.append(os.path.join(yt.folder, "channel_1.json"))


STATS_KEY = []


def meta_tests():
    print("\nVideo metadata:")
    now = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)
    v = {"title": "Şahin <dalışı> 300 km/sa", "description": "Description\n\n#animals #records",
         "scheduled_publish": now + timedelta(hours=8), "plan": {"meta": {"labels": ["şahin", "speed"]}}}
    k = {"lang": "tr", "yt_category": "15", "synthetic_disclosure": 0}
    body, time = create_meta = ytm.create_meta(v, k, now)
    check(time == "2026-12-02T17:00:00.000Z" and body["status"]["privacyStatus"] == "private"
            and body["status"]["publishAt"] == time, "publish time in the future: uploaded private and scheduled on YouTube")
    check("<" not in body["snippet"]["title"] and "#Shorts" in body["snippet"]["description"]
            and body["snippet"]["tags"][:2] == ["şahin", "speed"] and "animals" in body["snippet"]["tags"]
            and body["snippet"]["categoryId"] == "15" and body["snippet"]["defaultAudioLanguage"] == "tr",
            "title cleaned, #Shorts added, tags/category/language set")
    check(body["status"]["selfDeclaredMadeForKids"] is False and body["status"]["containsSyntheticMedia"] is False,
            "not made for kids, synthetic content disclosure from the channel setting")
    body2, time2 = ytm.create_meta(dict(v, scheduled_publish=now - timedelta(hours=1)), k, now)
    check(time2 is None and body2["status"]["privacyStatus"] == "public", "if the publish time has passed, public right away")


def upload_tests():
    print("\nUpload (resumable):")
    video = os.path.join(tempfile.mkdtemp(), "v.mp4")
    with open(video, "wb") as fh:
        fh.write(os.urandom(ytm.PART * 2 + 12345))
    g = FakeGoogle()
    yt = create_yt(g)
    connect(yt, 1)
    body, _ = ytm.create_meta({"title": "T", "description": "A", "scheduled_publish": None}, {"lang": "tr"})
    result = yt.upload(1, video, body)
    check(result["id"] == "yt_VIDEO1" and g.taken == os.path.getsize(video) and g.put_count == 3,
            "video uploaded in 8 MB chunks (3 chunks)")
    g2 = FakeGoogle(drop=2)
    yt2 = create_yt(g2)
    connect(yt2, 1)
    result = yt2.upload(1, video, body)
    check(result["id"] == "yt_VIDEO1" and g2.taken == os.path.getsize(video),
            "connection dropped → asked the server how much arrived, resumed from there")
    g3 = FakeGoogle(quota=True)
    yt3 = create_yt(g3)
    connect(yt3, 1)
    try:
        yt3.upload(1, video, body)
        check(False, "quota error")
    except ytm.YouTubeError as e:
        check(e.kind == "quota", "'quota' error when the daily quota is used up (retried the next day)")


class FakeYt:
    """For the worker flow: the public face of the YouTube class."""

    def __init__(self, connected=True, error=None):
        self.connected, self.error, self.uploaded = connected, error, []

    def connection(self, channel_id):
        return {"connected": self.connected, "name": "Channel", "id": "UC1", "dropped": False}

    def upload(self, channel_id, file, body, progress=None):
        if not os.path.exists(file):
            raise ytm.YouTubeError(f"Video file not found: {file}", "data")
        if self.error:
            raise self.error
        self.uploaded.append((channel_id, file, body))
        return {"id": f"yt{len(self.uploaded)}", "status": {"privacyStatus": body["status"]["privacyStatus"]}}


def flow_tests():
    print("\nPublishing flow (database + worker):")
    db.apply_migrations(log=lambda m: None)
    kid = repo.save_channel({"name": "Wild Records", "lang": "tr", "content_kind": "script", "niche": "Animals",
                             "style_guide": "", "brand_name": "Wild Records", "accent_color": "#ffd24a",
                             "publish_hours": "12:30, 20:00", "daily_video": "1", "status": "active",
                             "auto_approval": "1", "yt_category": "15"})
    check(repo.channel(kid)["auto_approval"] == 1 and repo.channel(kid)["yt_category"] == "15", "channel publishing settings saved")
    # like the real system: only the file name in the database, the file in the video folder
    os.makedirs(worker.SETTING.video_folder, exist_ok=True)
    file = "video_test.mp4"
    open(os.path.join(worker.SETTING.video_folder, file), "wb").write(b"x" * 1000)

    def ready_video():
        vid = repo.create_video(kid, generate_plan(repo.channel(kid)))
        repo.claim_job()
        repo.video_done(vid, file, {"duration_sec": 40, "render_sec": 50, "size_mb": 1})
        return vid

    # a video approved earlier (before this feature) must not upload on its own once the connection is made
    old = ready_video()
    repo.approve(old, "Old", "Description")
    with db.transaction() as c:
        c.run("UPDATE videos SET upload_status = '' WHERE id = %s", (old,))
    v1 = ready_video()
    slot = repo.approve_auto(v1)
    check(slot is not None and repo.video(v1)["status"] == "approved" and repo.video(v1)["upload_status"] == "pending",
            f"auto-approval: a video that passed the quality check was scheduled for the publish time ({slot:%d.%m %H:%M})")
    yt = FakeYt()
    now = repo.now()
    n = worker.upload_kind(yt, now)
    v = repo.video(v1)
    check(n == 1 and v["youtube_id"] == "yt1" and v["upload_status"] == "scheduled" and v["status"] == "approved"
            and yt.uploaded[0][2]["status"].get("publishAt") and os.path.isabs(yt.uploaded[0][1])
            and os.path.exists(yt.uploaded[0][1]),
            "video uploaded and scheduled for the publish time on YouTube")
    check(not repo.video(old)["youtube_id"], "an old video approved before did not upload on its own")
    check(worker.upload_kind(yt, now) == 0, "the same video isn't uploaded twice")
    repo.publish_time_passed(db.take_time(v["scheduled_publish"]) + timedelta(minutes=1))
    check(repo.video(v1)["status"] == "published", "became 'Published' when the publish time came")
    # no connection → waits, continues once connected
    v2 = ready_video()
    repo.approve(v2, "Second", "A")
    worker.upload_kind(FakeYt(connected=False), now)
    check(repo.video(v2)["upload_status"] == "connection", "while the channel isn't connected the video waits in 'connection required' status")
    check(repo.connected_channel_uploads(kid) == 1 and worker.upload_kind(yt, now) == 1
            and repo.video(v2)["youtube_id"], "the pending video was uploaded right after the channel was connected")
    # quota → next day; data error → manual
    v3 = ready_video()
    repo.approve(v3, "Third", "A")
    worker.upload_kind(FakeYt(error=ytm.YouTubeError("kota doldu", "quota")), now)
    v = repo.video(v3)
    check(v["upload_status"] == "pending" and db.take_time(v["next_upload"]) > now + timedelta(hours=1)
            and worker.upload_kind(yt, now) == 0, "when the quota is used up it is retried after Pacific midnight")
    repo.retry_upload(v3)
    worker.upload_kind(FakeYt(error=ytm.YouTubeError("başlık reddedildi", "data")), now)
    check(repo.video(v3)["upload_status"] == "error", "stopped for manual fixing when YouTube rejects the metadata")
    check(repo.retry_upload(v3) == 1 and worker.upload_kind(yt, now) == 1, "'retry' from the dashboard worked")
    # if the publish time has passed, publish immediately
    v4 = ready_video()
    repo.approve(v4, "Fourth", "A")
    with db.transaction() as c:
        c.run("UPDATE videos SET scheduled_publish = %s WHERE id = %s", (now - timedelta(hours=2), v4))
    worker.upload_kind(yt, now)
    check(repo.video(v4)["status"] == "published" and yt.uploaded[-1][2]["status"]["privacyStatus"] == "public",
            "a video whose publish time had passed was published publicly right away")
    # daily automatic production
    tr = repo.LOCAL_TZ
    early = datetime.combine(now.astimezone(tr).date() + timedelta(days=1), datetime.min.time(), tr).replace(hour=5)
    check(worker.auto_daily_production(early) is None, "daily production doesn't start before the configured time (06:00)")
    # with real time: existing videos count as produced yesterday, the hour boundary is midnight
    with db.transaction() as c:
        c.run("UPDATE videos SET created_at = %s", (repo.now() - timedelta(days=1),))
    object.__setattr__(worker.SETTING, "auto_production_time", "00:00")
    result = worker.auto_daily_production()
    repeat = worker.auto_daily_production()
    check(result and result.get("Wild Records") == 1 and repeat.get("Wild Records") == 0,
            "after 06:00 the day's video was queued on its own, calling again didn't add a duplicate")


def panel_tests():
    print("\nDashboard (real server):")
    import requests
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    env = dict(os.environ, PANEL_PASSWORD="")
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.panel:app", "--host", "127.0.0.1", "--port", str(port)],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(60):
            try:
                requests.get(base + "/youtube", timeout=1)
                break
            except requests.RequestException:
                time.sleep(0.25)
        r = requests.get(base + "/youtube", timeout=10)
        check(r.status_code == 200 and "Google Cloud client file" in r.text and "Required" in r.text,
                "the YouTube setup page opens (client required)")
        r = requests.post(base + "/youtube/client", files={"file": ("c.json", b'{"x":1}', "application/json")},
                          headers={"Origin": base}, allow_redirects=False, timeout=10)
        check(r.status_code in (303, 302) and "warning" in r.headers.get("location", ""), "wrong file rejected")
        r = requests.post(base + "/youtube/client", files={"file": ("c.json", json.dumps(CLIENT).encode(), "application/json")},
                          headers={"Origin": base}, allow_redirects=False, timeout=10)
        r2 = requests.get(base + "/youtube", timeout=10)
        check("Ready" in r2.text and "HIDDEN-TEST" not in r2.text and "Connect to YouTube" in r2.text,
                "client file uploaded, the secret isn't shown on the page, channels can be connected")
        r = requests.get(base + "/channels/1/youtube/connect", allow_redirects=False, timeout=10)
        target = r.headers.get("location", "")
        q = parse_qs(urlparse(target).query)
        check(target.startswith(ytm.AUTH_URL) and q["redirect_uri"] == [f"http://127.0.0.1:{port}/"],
                "“Connect to YouTube” redirects to Google's consent page")
        r = requests.get(base + f"/?state={q['state'][0]}&error=access_denied", allow_redirects=False, timeout=10)
        check("/channels/1" in r.headers.get("location", "") and "cancel" in requests.utils.unquote(r.headers.get("location", "")),
                "if the user denies permission it returns to the channel with a message")
        # dashboard on a server (opened from the internet): connects by pasting the Google redirect address
        far = {"Host": "panel.sample.test"}
        r = requests.get(base + "/channels/1/youtube/connect", headers=far, allow_redirects=False, timeout=10)
        import html as _html
        m = re.search(r'href="(https://accounts\.google\.com[^"]+)"', r.text)
        q2 = parse_qs(urlparse(_html.unescape(m.group(1))).query) if m else {}
        check(r.status_code == 200 and "Complete connection" in r.text and q2.get("redirect_uri") == ["http://127.0.0.1:8799/"],
                "dashboard on a server: the Google page opens in a new tab, there is a form to paste the redirect address")
        far_post = dict(far, Origin="http://panel.sample.test")
        r = requests.post(base + "/youtube/redirect", data={"address": "merhaba"}, headers=far_post, allow_redirects=False, timeout=10)
        check("warning" in r.headers.get("location", ""), "a wrongly pasted address is rejected")
        r = requests.post(base + "/youtube/redirect", data={"address": "http://127.0.0.1:8799/?state=NONE&code=x"},
                          headers=far_post, allow_redirects=False, timeout=10)
        check("expired" in requests.utils.unquote(r.headers.get("location", "")),
                "unknown/expired request is reported clearly")
        r = requests.post(base + "/youtube/redirect",
                          data={"address": f"http://127.0.0.1:8799/?state={q2['state'][0]}&error=access_denied"},
                          headers=far_post, allow_redirects=False, timeout=10)
        check("/channels/1" in r.headers.get("location", "") and "cancel" in requests.utils.unquote(r.headers.get("location", "")),
                "the pasted redirect address is processed (permission denied → back to the channel)")
        r = requests.get(base + "/channels/1", timeout=10)
        check(r.status_code == 200 and "YouTube connection" in r.text and "Auto-approval" in r.text,
                "the channel page has the YouTube connection and publishing settings")
        vids = [v["id"] for v in repo.videos(channel_id=1)]
        pages = [requests.get(base + f"/videos/{i}", timeout=10) for i in vids]
        check(all(x.status_code == 200 for x in pages) and any("on YouTube" in x.text for x in pages)
                and any("Open video" in x.text for x in pages), "video pages show the upload status")
        r = requests.post(base + f"/videos/{vids[-1]}/upload", headers={"x-request": "js", "Origin": base}, timeout=10)
        check(r.status_code == 200, "the “Upload to YouTube / retry” button works")
        import shutil
        os.makedirs(os.path.join(DATA, "youtube"), exist_ok=True)
        shutil.copy(STATS_KEY[0], os.path.join(DATA, "youtube", "channel_1.json"))
        kid2 = repo.save_channel({"name": "Unlinked Channel", "lang": "en", "content_kind": "script", "publish_hours": "19:00",
                                  "status": "test", "backdrop": "dark"})
        r = requests.get(base + "/stats", timeout=20)
        check(r.status_code == 200 and "Total subscribers" in r.text and "1,520" in r.text and "Shorts revenue threshold" in r.text
                and "<svg" in r.text and "Today" in r.text, "Statistics page: today, totals, channel table, chart")
        r = requests.get(base + "/stats/1", timeout=20)
        check(r.status_code == 200 and "Most viewed videos" in r.text and "Video vidA" in r.text
                and "Monetization goals" in r.text and "Shorts feed" in r.text and "United States" in r.text,
                "channel statistics page: top videos, goals, traffic and countries")
        r = requests.get(base + f"/stats/{kid2}", timeout=20)
        check(r.status_code == 200 and "not connected to YouTube" in r.text, "an unconnected channel's page says what to do")
    finally:
        p.terminate()
        try:
            out = p.communicate(timeout=10)[0].decode(errors="replace")
        except Exception:
            out = ""
        if ERRORS:
            print(out[-2000:])


def main():
    client_tests()
    stats_tests()
    meta_tests()
    upload_tests()
    flow_tests()
    panel_tests()
    print("\n" + ("ALL TESTS PASSED [youtube]" if not ERRORS else f"{len(ERRORS)} TESTS FAILED [youtube]"))
    return 0 if not ERRORS else 1


if __name__ == "__main__":
    sys.exit(main())
