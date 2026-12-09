"""
Automatic YouTube upload (YouTube Data API v3) — no extra library needed, only requests.

Flow:
  1. The user creates a "Desktop app" OAuth client in Google Cloud and uploads the downloaded JSON in the dashboard
     (data/youtube/client.json). The secret inside is never shown or logged anywhere.
  2. On the channel page in the dashboard, "Connect YouTube" → Google's own sign-in/consent screen (PKCE + 127.0.0.1 redirect).
     The refresh token obtained is stored in data/youtube/channel_<id>.json. The password is never
     entered into this program.
  3. Approved videos are uploaded in chunks with the resumable method. If the publish time is in the
     future the video is uploaded as "private + publishAt": YouTube publishes it ITSELF at that time (the computer doesn't
     need to be on). If the time has passed it is published publicly right away.

Quota (since June 2026): uploads have their own bucket, 100 calls per project per day.
The lock to "private" for videos uploaded from unverified projects was lifted on 2 November 2026; the privacy status
in the response is still read and a warning is given if it differs from what was expected.
"""
import base64
import hashlib
import json
import logging
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import requests

log = logging.getLogger(__name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
CANCEL_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
ANALYTICS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
SCOPE_ANALYTICS = "https://www.googleapis.com/auth/yt-analytics.readonly"
SCOPE_REVENUE = "https://www.googleapis.com/auth/yt-analytics-monetary.readonly"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly",
             SCOPE_ANALYTICS, SCOPE_REVENUE]
PART = 8 * 1024 * 1024                 # must be a multiple of 256 KiB
CATEGORIES = {"27": "Education", "28": "Science & Technology", "15": "Pets & Animals",
               "22": "People & Blogs", "24": "Entertainment", "19": "Travel & Events", "25": "News & Politics",
               "17": "Sports"}


class YouTubeError(Exception):
    """kind: 'client' (client file missing/broken), 'connection' (needs reconnecting), 'quota' (daily quota
    exhausted → after Pacific midnight), 'limit' (the channel's daily upload limit → after 24 h), 'temp'
    (network/server → shortly), 'data' (title/description rejected → must be fixed)."""

    def __init__(self, message, kind="temp"):
        super().__init__(message)
        self.kind = kind


def _b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def clean_text(s, limit):
    """YouTube rejects < and > in titles/descriptions; the limit is in characters (title) or bytes (description)."""
    s = (s or "").replace("<", "‹").replace(">", "›").strip()
    return s[:limit]


def extract_labels(description, ek=()):
    labels = list(ek) + re.findall(r"#(\w+)", description or "")
    result, total = [], 0
    for t in labels:
        t = t.strip().strip("#")
        if not t or t.lower() in (x.lower() for x in result):
            continue
        if total + len(t) + 2 > 450:                     # YouTube: tags total 500 characters
            break
        result.append(t)
        total += len(t) + 2
    return result[:20]


def create_meta(video, channel, now=None):
    """YouTube metadata + publish time from the video and channel rows. Returns: (body, publishAt|None)."""
    now = now or datetime.now(timezone.utc)
    plan_meta = ((video.get("plan") or {}).get("meta") or {}) if isinstance(video.get("plan"), dict) else {}
    title = clean_text(video.get("title") or plan_meta.get("title") or "", 100)
    description = clean_text(video.get("description") or plan_meta.get("description") or "", 4900)
    if "#shorts" not in description.lower():
        description = (description + "\n\n#Shorts").strip()
    lang = channel.get("lang") or "en"
    publish = video.get("scheduled_publish")
    if publish is not None and not isinstance(publish, datetime):
        publish = datetime.fromisoformat(str(publish).replace("Z", "+00:00"))
    if publish is not None and publish.tzinfo is None:
        publish = publish.replace(tzinfo=timezone.utc)
    schedule = publish is not None and publish > now + timedelta(minutes=10)
    status = {"privacyStatus": "private" if schedule else "public", "selfDeclaredMadeForKids": False,
              "embeddable": True, "license": "youtube",
              "containsSyntheticMedia": bool(channel.get("synthetic_disclosure"))}
    if schedule:
        status["publishAt"] = publish.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    body = {"snippet": {"title": title, "description": description,
                         "tags": extract_labels(description, plan_meta.get("labels") or []),
                         "categoryId": str(channel.get("yt_category") or "27"),
                         "defaultLanguage": lang, "defaultAudioLanguage": lang},
             "status": status}
    return body, (status.get("publishAt") if schedule else None)


class YouTube:
    def __init__(self, folder, client_file=None, session=None, sleep=time.sleep):
        self.folder = folder
        self.client_file = client_file or os.path.join(folder, "client.json")
        self.session = session or requests.Session()
        self.sleep = sleep
        self._pending = {}                    # state -> (channel_id, pkce verifier, redirect address, time)
        os.makedirs(folder, exist_ok=True)

    # ---------------------------------------------------------------- client (Google Cloud OAuth client)
    def client(self):
        if not os.path.exists(self.client_file):
            raise YouTubeError("No Google OAuth client file uploaded (Dashboard → Channels → YouTube setup).",
                                "client")
        try:
            with open(self.client_file, encoding="utf-8") as fh:
                j = json.load(fh)
            i = j.get("installed") or j.get("web") or {}
            if not i.get("client_id") or not i.get("client_secret"):
                raise ValueError
            return {"client_id": i["client_id"], "client_secret": i["client_secret"], "web": "web" in j}
        except (ValueError, OSError):
            raise YouTubeError("The client file could not be read: it must be the OAuth JSON file downloaded from Google Cloud.",
                                "client")

    def save_client(self, content):
        """Validates and saves the client JSON uploaded from the dashboard (its content is not shown)."""
        try:
            j = json.loads(content)
            i = j.get("installed") or j.get("web") or {}
            if not (i.get("client_id", "").endswith(".apps.googleusercontent.com") and i.get("client_secret")):
                raise ValueError
        except (ValueError, AttributeError):
            raise YouTubeError("This file is not a Google OAuth client file (it should be client_secret_....json).",
                                "client")
        tmp = self.client_file + ".part"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(j, fh)
        os.replace(tmp, self.client_file)
        return "web" in j

    def has_client(self):
        try:
            self.client()
            return True
        except YouTubeError:
            return False

    # ---------------------------------------------------------------- connecting (OAuth, PKCE)
    def auth_address(self, channel_id, redirect):
        ist = self.client()
        validator = _b64(secrets.token_bytes(48))
        status = _b64(secrets.token_bytes(24))
        self._pending = {s: v for s, v in self._pending.items() if time.time() - v[3] < 900}
        self._pending[status] = (channel_id, validator, redirect, time.time())
        q = {"client_id": ist["client_id"], "redirect_uri": redirect, "response_type": "code",
             "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent select_account",
             "include_granted_scopes": "true", "state": status,
             "code_challenge": _b64(hashlib.sha256(validator.encode()).digest()), "code_challenge_method": "S256"}
        return f"{AUTH_URL}?{urlencode(q)}"

    def is_pending(self, status):
        return status in self._pending

    def exchange_code(self, status, code):
        """Exchanges the code returned by Google for a refresh token and reads the connected channel. Returns: (channel_id, {id, name})."""
        if status not in self._pending:
            raise YouTubeError("Connection request not found or expired; please try again.", "connection")
        channel_id, validator, redirect, _ = self._pending.pop(status)
        ist = self.client()
        r = self.session.post(TOKEN_URL, data={"code": code, "client_id": ist["client_id"],
                                              "client_secret": ist["client_secret"], "redirect_uri": redirect,
                                              "grant_type": "authorization_code", "code_verifier": validator},
                             timeout=30)
        j = self._json(r)
        if r.status_code != 200 or not j.get("access_token"):
            raise YouTubeError(f"Google authorisation could not be completed: {j.get('error_description') or j.get('error') or r.status_code}",
                                "connection")
        if not j.get("refresh_token"):
            raise YouTubeError("Google did not return a refresh token; in Google account → Security → Third-party access "
                                "remove this app's access and reconnect.", "connection")
        token = {"refresh_token": j["refresh_token"], "access_token": j["access_token"],
                 "finished_at": time.time() + int(j.get("expires_in", 3600)) - 60, "scope": j.get("scope", "")}
        channel = self._read_channel(token["access_token"])
        token.update(channel_yt_id=channel["id"], channel_yt_name=channel["name"], connection=datetime.now(timezone.utc).isoformat())
        self._write_token(channel_id, token)
        return channel_id, channel

    def _read_channel(self, access):
        r = self.session.get(f"{API}/channels", params={"part": "snippet", "mine": "true"},
                            headers={"Authorization": f"Bearer {access}"}, timeout=30)
        j = self._json(r)
        items = j.get("items") or []
        if r.status_code != 200 or not items:
            raise YouTubeError("No YouTube channel found on this Google account (create a channel on YouTube first).",
                                "connection")
        return {"id": items[0]["id"], "name": items[0]["snippet"]["title"]}

    def connection(self, channel_id):
        """For the dashboard: {"connected", "name", "id"} (tokens are not shown)."""
        t = self._read_token(channel_id)
        return {"connected": bool(t), "name": (t or {}).get("channel_yt_name", ""), "id": (t or {}).get("channel_yt_id", ""),
                "dropped": bool((t or {}).get("dropped"))}

    def remove_connection(self, channel_id):
        t = self._read_token(channel_id)
        if t:
            try:
                self.session.post(CANCEL_URL, data={"token": t["refresh_token"]}, timeout=15)
            except requests.RequestException:
                pass
        path = self._token_path(channel_id)
        if os.path.exists(path):
            os.remove(path)

    def delete_token(self, channel_id):
        """When a channel is deleted: only deletes this channel's token file. The Google permission is not revoked, so if the
        same Google account is connected to another channel that connection keeps working."""
        path = self._token_path(channel_id)
        if os.path.exists(path):
            os.remove(path)

    # ---------------------------------------------------------------- token files
    def _token_path(self, channel_id):
        return os.path.join(self.folder, f"channel_{int(channel_id)}.json")

    def _read_token(self, channel_id):
        path = self._token_path(channel_id)
        if not os.path.exists(path):
            return None
        try:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        except (ValueError, OSError):
            return None

    def _write_token(self, channel_id, t):
        path = self._token_path(channel_id)
        with open(path + ".part", "w", encoding="utf-8") as fh:
            json.dump(t, fh)
        os.replace(path + ".part", path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass

    def access(self, channel_id, force=False):
        t = self._read_token(channel_id)
        if not t:
            raise YouTubeError("The channel is not connected to YouTube.", "connection")
        if not force and t.get("access_token") and t.get("finished_at", 0) > time.time():
            return t["access_token"]
        ist = self.client()
        r = self.session.post(TOKEN_URL, data={"client_id": ist["client_id"], "client_secret": ist["client_secret"],
                                              "refresh_token": t["refresh_token"], "grant_type": "refresh_token"},
                             timeout=30)
        j = self._json(r)
        if r.status_code in (400, 401) and j.get("error") in ("invalid_grant", "unauthorized_client", "invalid_client"):
            t["dropped"] = True
            self._write_token(channel_id, t)
            raise YouTubeError("The YouTube connection has expired or the permission was revoked: reconnect the channel "
                                "from the dashboard. (If the app in Google Cloud is in 'Testing' mode the connection drops after 7 days; set it to "
                                "'In production'.)", "connection")
        if r.status_code != 200 or not j.get("access_token"):
            raise YouTubeError(f"Could not refresh the Google access token ({r.status_code})", "temp")
        t.update(access_token=j["access_token"], finished_at=time.time() + int(j.get("expires_in", 3600)) - 60, dropped=False)
        self._write_token(channel_id, t)
        return t["access_token"]

    # ---------------------------------------------------------------- analytics (read only)
    def scopes(self, channel_id):
        """Scopes Google granted when connecting (older connections may lack the analytics scope)."""
        return set(((self._read_token(channel_id) or {}).get("scope") or "").split())

    def _read(self, channel_id, url, params):
        """Authorised GET; an expired access token is refreshed once. Returns: JSON."""
        access = self.access(channel_id)
        for attempt in range(2):
            try:
                r = self.session.get(url, params=params, headers={"Authorization": f"Bearer {access}"}, timeout=30)
            except requests.RequestException as e:
                raise YouTubeError(f"Could not connect to YouTube: {e}", "temp")
            if r.status_code == 401 and attempt == 0:
                access = self.access(channel_id, force=True)
                continue
            j = self._json(r)
            if r.status_code != 200:
                raise self._error_class(r, j)
            return j
        raise YouTubeError("Authorisation denied.", "connection")

    def channel_summary(self, channel_id):
        """Public numbers (YouTube Data API, 1 quota unit)."""
        j = self._read(channel_id, f"{API}/channels", {"part": "snippet,statistics", "mine": "true"})
        o = (j.get("items") or [{}])[0]
        st, sn = o.get("statistics") or {}, o.get("snippet") or {}
        image = ((sn.get("thumbnails") or {}).get("default") or {}).get("url", "")
        return {"id": o.get("id", ""), "name": sn.get("title", ""), "image": image,
                "subscriber": int(st.get("subscriberCount") or 0), "subscriber_hidden": bool(st.get("hiddenSubscriberCount")),
                "views": int(st.get("viewCount") or 0), "video": int(st.get("videoCount") or 0)}

    def last_uploads(self, channel_id, count=50):
        """The channel's total views and the LIVE public numbers of its latest uploads (3 quota units).
        Analytics lags 1-3 days; today's views are computed from the hourly difference of these numbers."""
        j = self._read(channel_id, f"{API}/channels", {"part": "contentDetails,statistics", "mine": "true"})
        o = (j.get("items") or [{}])[0]
        st = o.get("statistics") or {}
        load = ((o.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
        ids = []
        if load:
            p = self._read(channel_id, f"{API}/playlistItems", {"part": "contentDetails", "playlistId": load,
                                                             "maxResults": min(50, int(count))})
            ids = [(x.get("contentDetails") or {}).get("videoId") for x in p.get("items") or []]
        return {"channel_views": int(st.get("viewCount") or 0), "subscriber": int(st.get("subscriberCount") or 0),
                "videos": self.videos(channel_id, [i for i in ids if i])}

    def videos(self, channel_id, ids):
        """Video title, publish date and public numbers (groups of 50, 1 unit per group)."""
        out = {}
        ids = [i for i in dict.fromkeys(ids) if i]
        for k in range(0, len(ids), 50):
            j = self._read(channel_id, f"{API}/videos", {"part": "snippet,statistics", "id": ",".join(ids[k:k + 50])})
            for o in j.get("items") or []:
                st, sn = o.get("statistics") or {}, o.get("snippet") or {}
                out[o["id"]] = {"title": sn.get("title", ""), "publish": sn.get("publishedAt", ""),
                                "image": ((sn.get("thumbnails") or {}).get("medium") or {}).get("url", ""),
                                "views": int(st.get("viewCount") or 0), "likes": int(st.get("likeCount") or 0),
                                "comment": int(st.get("commentCount") or 0)}
        return out

    def analytics(self, channel_id, metrics, start, finished_at, sizes=None, sort=None, at_most=None, filter=None):
        """YouTube Analytics report. Returns: a list of row dicts ({"day": "...", "views": 12, ...})."""
        q = {"ids": "channel==MINE", "startDate": str(start), "endDate": str(finished_at), "metrics": ",".join(metrics)}
        if sizes:
            q["dimensions"] = ",".join(sizes)
        if sort:
            q["sort"] = sort
        if at_most:
            q["maxResults"] = int(at_most)
        if filter:
            q["filters"] = filter
        j = self._read(channel_id, ANALYTICS_URL, q)
        names = [b.get("name") for b in j.get("columnHeaders") or []]
        return [dict(zip(names, line)) for line in j.get("rows") or []]

    # ---------------------------------------------------------------- upload
    @staticmethod
    def _json(r):
        try:
            return r.json() or {}
        except ValueError:
            return {}

    @staticmethod
    def _error_class(r, j):
        error = j.get("error") if isinstance(j.get("error"), dict) else {}
        reason = ((error.get("errors") or [{}])[0].get("reason") or "") if error else ""
        message = error.get("message") or str(j.get("error") or r.status_code)
        if reason in ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded"):
            return YouTubeError(f"YouTube API daily quota exhausted ({reason}).", "quota")
        if reason in ("uploadLimitExceeded",):
            return YouTubeError("The channel's daily upload limit has been reached.", "limit")
        if r.status_code in (400,) or reason in ("invalidTitle", "invalidDescription", "invalidTags", "invalidCategoryId",
                                                 "invalidPublishAt", "invalidVideoMetadata", "mediaBodyRequired"):
            return YouTubeError(f"YouTube rejected the video metadata: {reason or message}", "data")
        if r.status_code in (401,):
            return YouTubeError("Authorisation denied.", "connection")
        if r.status_code == 403:
            return YouTubeError(f"YouTube denied permission: {reason or message} (channel verification or API permission)", "data"
                                 if reason in ("forbidden", "insufficientPermissions") else "connection")
        return YouTubeError(f"YouTube temporary error: {r.status_code} {reason or message}"[:300], "temp")

    def upload(self, channel_id, file, body, progress=None):
        """Uploads the video with the resumable method. Returns: the YouTube video resource (id, status...)."""
        if not os.path.exists(file):
            raise YouTubeError(f"Video file not found: {file}", "data")
        size = os.path.getsize(file)
        access = self.access(channel_id)

        def start(access):
            return self.session.post(
                UPLOAD_URL, params={"uploadType": "resumable", "part": "snippet,status", "notifySubscribers": "true"},
                headers={"Authorization": f"Bearer {access}", "Content-Type": "application/json; charset=UTF-8",
                         "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"},
                data=json.dumps(body), timeout=60)
        try:
            r = start(access)
            if r.status_code == 401:
                access = self.access(channel_id, force=True)
                r = start(access)
        except requests.RequestException as e:
            raise YouTubeError(f"Could not connect to YouTube: {e}", "temp")
        if r.status_code not in (200, 201) or not r.headers.get("Location"):
            raise self._error_class(r, self._json(r))
        address = r.headers["Location"]
        sent, attempt = 0, 0
        with open(file, "rb") as fh:
            while True:
                fh.seek(sent)
                part = fh.read(PART)
                last = sent + len(part) - 1
                try:
                    r = self.session.put(address, data=part, timeout=300,
                                        headers={"Authorization": f"Bearer {access}", "Content-Type": "video/mp4",
                                                 "Content-Range": f"bytes {sent}-{last}/{size}"})
                except requests.RequestException:
                    r = None
                if r is not None and r.status_code in (200, 201):
                    j = self._json(r)
                    if progress:
                        progress(100)
                    return j
                if r is not None and r.status_code == 308:
                    interval = r.headers.get("Range")       # "bytes=0-12345": the last byte the server received
                    sent = int(interval.split("-")[-1]) + 1 if interval else 0
                    attempt = 0
                    if progress:
                        progress(round(100 * sent / size))
                    continue
                if r is not None and r.status_code == 401:
                    access = self.access(channel_id, force=True)
                elif r is not None and r.status_code < 500 and r.status_code not in (408, 429):
                    raise self._error_class(r, self._json(r))
                # network drop / 5xx: ask the server how much it received and resume from there
                attempt += 1
                if attempt > 6:
                    raise YouTubeError("The upload was interrupted repeatedly (network or YouTube server).", "temp")
                self.sleep(min(60, 2 ** attempt))
                try:
                    q = self.session.put(address, data=b"", timeout=60,
                                        headers={"Authorization": f"Bearer {access}", "Content-Range": f"bytes */{size}"})
                    if q.status_code in (200, 201):
                        return self._json(q)
                    if q.status_code == 308:
                        interval = q.headers.get("Range")
                        sent = int(interval.split("-")[-1]) + 1 if interval else 0
                    elif q.status_code == 404:
                        raise YouTubeError("The upload session expired; it will be uploaded from scratch.", "temp")
                except requests.RequestException:
                    pass
