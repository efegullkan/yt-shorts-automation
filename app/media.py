"""
Real images and music for the video: completely free sources, no AI call.

Images:
  - Wikimedia Commons (default, NO KEY NEEDED): only licences that allow commercial use and modification are chosen
    (public domain, CC0, CC BY); photographer + licence + link are written to the video description automatically (attribution requirement).
    CC BY-SA is off by default (enable with VISUAL_BY_SA=1).
  - iNaturalist (NO KEY NEEDED): photos of living things by nature observers (CC0 / CC BY only);
    used when Commons finds nothing or hits its rate limit.
  - Pixabay and Pexels (optional, free key): photos + real video clips. No attribution required.
  - Order: Commons → iNaturalist → Pixabay → Pexels. Since 2026 Wikimedia applies a low limit to keyless requests:
    requests are spaced out, Retry-After is honoured on 429, and Commons is skipped for a while if the limit persists.
  - The script writes an English search query ("broll") for every scene; it is searched here and cropped vertically to
    1300x2310 (with a simple edge-density calculation that finds the interesting region). Searches and files are cached;
    a photo used recently on the same channel is not picked again.
Music:
  - If you put tracks into the music/<mood>/ folder they are used (a .txt with the same name next to it is added as attribution).
  - If the folder is empty the engine composes its OWN music for every video (engine/music_gen.py): no copyright, Content ID or attribution.
"""
import hashlib
import html
import io
import json
import logging
import os
import re
import subprocess
import threading
import time
from urllib.parse import urlparse

import requests

log = logging.getLogger("media")
PEXELS_SEARCH = "https://api.pexels.com/v1/search"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
# Wikimedia rule: a descriptive User-Agent (the generic python-requests identity may be blocked)
# Policy: app name/version + contact (e-mail or web address). An identity without contact gets a lower limit.
METADATA = "LicenseShortName|License|Artist|Restrictions|ImageDescription|Categories|ObjectName"
COMMONS_UA = "YTShortsAutomation/1.2 (personal video app) python-requests"


def identity():
    """User-Agent for Wikimedia/iNaturalist: includes WIKIMEDIA_CONTACT (e-mail) from .env if set."""
    from .settings import SETTING
    contact = (SETTING.wikimedia_contact or "").strip()
    if not contact:
        return COMMONS_UA
    return f"ShortsFactory/1.2 ({contact}; personal video app) python-requests/{requests.__version__}"


def _wikimedia_key():
    from .settings import SETTING
    return (SETTING.wikimedia_key or "").strip()


_sleep = time.sleep          # tests change this to avoid waiting


class _Limit:
    """Minimum time between requests per server and a "don't ask at all for a while" penalty after a 429 (shared across the process)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.last, self.penalty_finish = {}, {}

    def queue(self, host, interval):
        with self.lock:
            now = time.monotonic()
            ready = max(self.last.get(host, 0.0) + interval, now)
            self.last[host] = ready
        if ready > now:
            _sleep(ready - now)

    def remaining(self, host):
        return max(0.0, self.penalty_finish.get(host, 0.0) - time.monotonic())

    def penalty(self, host, seconds):
        with self.lock:
            self.penalty_finish[host] = max(self.penalty_finish.get(host, 0.0), time.monotonic() + seconds)


LIMIT = _Limit()


def _wait_duration(r, default):
    try:
        return max(1.0, float((getattr(r, "headers", None) or {}).get("Retry-After")))
    except (TypeError, ValueError):
        return default


def _host(url):
    return urlparse(url).netloc or url


def _crop_download(session, url, path, time_out, titles=None, fallback_url=None):
    """Downloads the photo, checks it is suitable (not black-and-white/dark/washed out), crops it vertically and saves it."""
    LIMIT.queue(_host(url), 0.25)
    r = session.get(url, headers=titles or {"User-Agent": identity()}, timeout=time_out)
    if (r.status_code != 200 or not r.content) and fallback_url and fallback_url != url:
        r = session.get(fallback_url, headers=titles or {"User-Agent": identity()}, timeout=time_out)
    if r.status_code != 200 or not r.content:
        raise MediaError(f"Image could not be downloaded ({r.status_code})")
    issue = visual_issue(r.content)
    if issue:
        raise MediaError(f"Image not suitable ({issue})")
    try:
        from PIL import Image
        if min(Image.open(io.BytesIO(r.content)).size) < 700:
            raise MediaError("Image too small (would be blurry on a vertical screen)")
        data = crop_vertical(r.content)
    except MediaError:
        raise
    except Exception as e:
        raise MediaError(f"Image could not be processed: {e}")
    with open(path + ".part", "wb") as fh:
        fh.write(data)
    os.replace(path + ".part", path)
    return path


def _download_video_file(session, url, path, time_out, titles=None, most=150_000_000):
    if os.path.exists(path) and os.path.getsize(path) > 50_000:
        return path
    LIMIT.queue(_host(url), 0.25)
    r = session.get(url, headers=titles or {"User-Agent": identity()}, timeout=max(time_out, 120))
    content = getattr(r, "content", b"") or b""
    if r.status_code != 200 or len(content) < 50_000 or len(content) > most:
        raise MediaError(f"Video indirilemedi ({r.status_code})")
    with open(path + ".part", "wb") as fh:
        fh.write(content)
    os.replace(path + ".part", path)
    return path


def _relevance(query, text):
    """How many of the query's meaningful words appear in the text (0-1)."""
    words = [w[:5] for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) >= 3 and w not in _CONJUNCTION_EN]
    m = (text or "").lower()
    return sum(1 for w in words if w in m) / len(words) if words else 1.0
# ---------------------------------------------------------------- relevance check (does the image really show the topic?)
# A SINGLE word of the query in the file name used to be enough: a "beetle chemical energy cost" search returned a beauty
# hall's sign, and a "Galatasaray UEFA Cup" search returned a fan-made logo. Now the query's main subject
# (proper nouns; otherwise the first two meaningful words) must appear in the image's name, description or categories.
GENERAL_WORD = {"photo", "photograph", "image", "picture", "view", "aerial", "close", "closeup", "old", "historic",
                "historical", "vintage", "famous", "scene", "shot", "background", "detail", "details", "night", "day",
                "modern", "real", "inside", "outside", "interior", "exterior", "full", "wide", "top", "front", "side",
                "color", "colour", "black", "white", "high", "quality", "vertical", "portrait", "moment", "during",
                "after", "before", "very", "big", "large", "small", "huge", "giant", "general", "typical", "dramatic",
                "slow", "motion", "footage", "clip", "video", "art"}
_ES = [{"football", "soccer", "futbol", "fussball", "fußball", "calcio"},
       {"fan", "fans", "supporter", "supporters", "ultras", "spectator", "spectators", "crowd", "taraftar"},
       {"stadium", "stadion", "arena", "stade", "estadio", "stadio", "stadyum", "ground"},
       {"match", "game", "final", "derby", "fixture"},
       {"trophy", "cup", "kupa", "pokal"},
       {"celebration", "celebrating", "celebrate", "celebrates", "parade", "victory", "champions", "jubilation"},
       {"player", "players", "footballer", "footballers", "squad", "team"},
       {"beetle", "beetles", "coleoptera"}, {"ship", "ships", "vessel", "vessels"},
       {"bridge", "viaduct"}, {"dam", "barrage", "reservoir"}, {"tunnel", "tunnels"},
       {"factory", "plant", "works", "mill"}, {"port", "harbour", "harbor", "terminal"},
       {"painting", "oil", "canvas"}, {"crowd", "people", "audience"}]
_SYNONYM = {}
for _k in _ES:
    for _w in _k:
        _SYNONYM.setdefault(_w[:5], set()).update(x[:5] for x in _k)
# logos, crests, kit designs, fan-made images: both a trademark risk and irrelevant ("Istanbul Bosphorus Football")
LOGO = re.compile(r"\blogos?\b|\bcrests?\b|\bemblems?\b|\bbadges?\b|coat of arms|wappen|escudo|\binsignia|"
                  r"\bicons?\b|kit design|jersey design|fictional|fan[- ]?made|fanmade|\bconcept\b|mock-?up|"
                  r"\bwordmark|\bclip ?art|\bvector\b|\bscreenshot|\bmeme\b|\bai[- ]generated|midjourney|"
                  r"stable diffusion|dall-?e", re.I)


def _plain(text):
    import unicodedata
    m = unicodedata.normalize("NFKD", (text or "").replace("ı", "i").replace("İ", "I"))
    return "".join(c for c in m if not unicodedata.combining(c)).lower()


def _roots(text):
    return {_unique(w)[:5] for w in re.findall(r"[a-z0-9]+", _plain(text)) if len(w) >= 2}


def evaluate_relevance(query, text):
    """Does the image's text (name + description + categories + tags) really describe the same topic as the query?
    Required words: the proper nouns in the query (capitalised; years excluded) — otherwise the first two meaningful words.
    Returns: (ratio 0-1, required_words_ok)."""
    ham = re.findall(r"[^\W_]+", query or "")
    words = [w for w in ham if (len(w) >= 3 or w.isdigit()) and w.lower() not in _CONJUNCTION_EN
                 and w.lower() not in GENERAL_WORD]
    if not words:
        return 1.0, True
    root = _roots(text)

    def var(w):
        k = _unique(_plain(w))[:5]
        return bool(({k} | _SYNONYM.get(k, set())) & root)
    custom = [w for w in words if w[:1].isupper() and not w.isdigit()]
    years = [w for w in words if re.fullmatch(r"1[5-9]\d\d|20\d\d", w)]
    required = custom or [w for w in words if w not in years][:2]
    ratio = sum(1 for w in words if var(w)) / len(words)
    return ratio, all(var(w) for w in required)


def is_relevant(query, photo):
    """Can the candidate image be used for this query? (not a logo/crest, the subject matches, half of the words match)"""
    if photo.get("reliable"):
        return True
    text = " ".join(str(photo.get(a) or "") for a in ("alt", "description", "label", "context"))
    if LOGO.search(text) and not LOGO.search(query):
        return False
    ratio, done = evaluate_relevance(query, text)
    n = len([w for w in re.findall(r"[^\W_]+", query) if len(w) >= 3 and w.lower() not in _CONJUNCTION_EN
             and w.lower() not in GENERAL_WORD])
    return done and (ratio >= 0.5 or n <= 2)


# Wikimedia's standard thumbnail widths (non-standard widths may be throttled)
COMMONS_WIDTH = (1280, 1920, 3840)
# Files whose title contains these are dropped (adult content, violence, death, medical imagery etc.)
SENSITIVE = re.compile(r"nude|naked|nudity|topless|erotic|sex|porn|genital|penis|vagina|breast|corpse|dead body|"
                    r"cadaver|autopsy|execution|gore|wound|injur|blood|surgery|lynch|hanged|beheading|"
                    r"swastika|nazi|isis|terror|çıplak|ceset|carcass|slaughter|butcher|dissect|bycatch|"
                    r"killed|dead |hunting|hunted|harpoon|caught|catch of|fish market|trophy|confederate|slave|slavery", re.I)
# old book scans (Internet Archive / Biodiversity Heritage Library): titles like "(1895) (14567891234)"
OLD_BOOK = re.compile(r"\(1[4-9]\d\d\)|\(\d{11}\)|internet archive|biodiversity heritage|book images", re.I)
# files that aren't photos or look bad in a video (engraving, drawing, map, stamp, scanned page...)
PHOTO_NOT = re.compile(r"illustrat|drawing|drawn|engraving|lithograph|woodcut|etching|sketch|diagram|map\b|chart|"
                        r"postage stamp|logo|poster|scan|page \d|\bpl(ate)?\.? ?\d|\bfig\.|from the book|"
                        r"specimen|skeleton|fossil cast|museum label|signage|screenshot|x-ray|histolog|microscop", re.I)
# These words, when they appear in the title but not in the query, change the SUBJECT of the photo: a "dolphin swimming" search
# returned an amusement-park building called "Dolphin swimming pool". If these words aren't in the query, the file is dropped.
CONTEXT_CHANGING = {
    "pool", "statue", "sculpture", "toy", "toys", "plush", "figurine", "model", "replica", "mascot", "costume",
    "playground", "fountain", "mural", "graffiti", "cake", "tattoo", "sign", "stamp", "coin", "banknote", "building",
    "hotel", "restaurant", "shop", "store", "cafe", "bar", "pub", "club", "museum", "exhibit", "exhibition", "monument",
    "memorial", "church", "school", "house", "street", "road", "station", "airport", "bridge", "ship", "boat", "car",
    "truck", "bus", "train", "tram", "aircraft", "airplane", "logo", "emblem", "flag", "badge", "sticker", "balloon",
    "lamp", "decoration", "ornament", "souvenir", "costume", "cosplay", "parade", "festival", "carnival", "sculptures",
    "statues", "relief", "head-relief", "carving", "fresco", "mosaic", "tile", "tiles", "window", "glass", "neon",
    "advertisement", "billboard", "packaging", "label", "bottle", "can", "tshirt", "shirt", "mug", "cup", "game",
    # words that change the period/kind: a "ships strait" search returned a tall ships regatta festival
    "regatta", "sailboat", "sailing", "yacht", "schooner", "barque", "clipper", "galleon", "replica", "reenactment",
    "toy", "miniature", "diorama", "lego",
}


def _unique(w):
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def _unique_words(text):
    return {_unique(w) for w in re.findall(r"[a-z]+", (text or "").lower())}


_CONTEXT_UNIQUE = {_unique(w) for w in CONTEXT_CHANGING}
# scenes that could be more disturbing in a video (predation, dismemberment...)
VIDEO_SENSITIVE = re.compile(r"prey|consum|feeding on|eating|devour|kill|dead|blood|carcass|slaughter|injur|rescue|"
                          r"waterlogged", re.I)
CLOSE_PLAN = re.compile(r"\b(skin|scales?|details?|close[- ]?up|closeup|macro|eyes?|heads?|texture|pattern|foot|feet|"
                        r"claws?|tail|mouth|teeth|tongue|crest|portrait|profile|dorsal|ventral|scutes?)\b", re.I)
MUSIC_MOODS = ["energetic", "playful", "mysterious", "calm", "epic", "emotional"]
MUSIC_EXT = (".mp3", ".wav", ".ogg", ".m4a", ".flac")
# the frame is downloaded slightly larger for the Ken Burns move (20% margin on a 1080x1920 screen)
TARGET_G, TARGET_Y = 1300, 2310


_CONJUNCTION_EN = {"the", "and", "with", "from", "for", "of", "in", "on", "at", "a", "an", "to", "its", "near"}


class MediaError(RuntimeError):
    pass


class Pexels:
    name = "pexels"

    def __init__(self, key, cache, session=None, time_out=30, search_ttl_day=30):
        if not key:
            raise MediaError("PEXELS_API_KEY is not set (.env).")
        self.key, self.cache = key, cache
        self.session = session or requests.Session()
        self.time_out, self.ttl = time_out, search_ttl_day * 86400
        os.makedirs(cache, exist_ok=True)

    def search(self, query, count=15):
        """Searches vertical photos. Returns: [{"id", "url", "photographer", "page", "alt"}] (cached)."""
        key = hashlib.sha1(f"{query.lower().strip()}|{count}".encode()).hexdigest()[:16]
        path = os.path.join(self.cache, f"search_{key}.json")
        if os.path.exists(path) and time.time() - os.path.getmtime(path) < self.ttl:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        r = self.session.get(PEXELS_SEARCH, params={"query": query, "orientation": "portrait", "size": "large",
                                                "per_page": count}, headers={"Authorization": self.key},
                            timeout=self.time_out)
        if r.status_code == 429:
            raise MediaError("Pexels rate limit reached (200 per hour); will retry a bit later.")
        if r.status_code != 200:
            raise MediaError(f"Pexels {r.status_code}: {r.text[:200]}")
        result = [{"id": str(p["id"]), "url": p["src"]["original"], "photographer": p.get("photographer", ""),
                  "page": p.get("url", ""), "alt": p.get("alt", "")} for p in r.json().get("photos", [])]
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False)
        return result

    def download(self, photo):
        """Downloads the photo as a 1300x2310 vertically cropped JPEG (the Pexels server crops it). Returns: file path."""
        path = os.path.join(self.cache, f"pexels_{photo['id']}.jpg")
        if os.path.exists(path) and os.path.getsize(path) > 10_000:
            return path
        url = f"{photo['url']}?auto=compress&cs=tinysrgb&fit=crop&w={TARGET_G}&h={TARGET_Y}"
        r = self.session.get(url, timeout=self.time_out)
        if r.status_code != 200 or not r.content:
            raise MediaError(f"Image could not be downloaded ({r.status_code})")
        with open(path + ".part", "wb") as fh:
            fh.write(r.content)
        os.replace(path + ".part", path)
        return path

    def search_video(self, query, count=15):
        """Real video clip (vertical first, otherwise horizontal; a horizontal clip is cropped from the centre)."""
        path = os.path.join(self.cache, "pxv_" + hashlib.sha1(f"pxv1|{query.lower().strip()}".encode()).hexdigest()[:16] + ".json")
        if os.path.exists(path) and time.time() - os.path.getmtime(path) < self.ttl:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        result = []
        for direction in ("portrait", None):
            params = {"query": query, "per_page": count, **({"orientation": direction} if direction else {})}
            LIMIT.queue(_host(PEXELS_VIDEO), 0.5)
            r = self.session.get(PEXELS_VIDEO, params=params, headers={"Authorization": self.key}, timeout=self.time_out)
            if r.status_code == 429:
                raise MediaError("Pexels rate limit reached (200 per hour)")
            if r.status_code != 200:
                raise MediaError(f"Pexels {r.status_code}")
            for v in r.json().get("videos") or []:
                alt = re.sub(r"[-/]+", " ", re.sub(r"^https?://[^/]+/video/|-?\d+/?$", "", v.get("url") or ""))
                if SENSITIVE.search(alt) or VIDEO_SENSITIVE.search(alt) or _relevance(query, alt) < 0.5 or float(v.get("duration") or 0) < 3:
                    continue
                files = [f for f in v.get("video_files") or [] if f.get("link") and "mp4" in str(f.get("file_type"))
                            and 540 <= int(f.get("height") or 0) <= 2160 and int(f.get("width") or 0) <= 2160]
                if not files:
                    continue
                files.sort(key=lambda f: abs(int(f.get("height") or 0) - 1280))
                f = files[0]
                result.append({"id": f"pxv{v['id']}", "url": f["link"], "alt": alt[:120], "video": True,
                              "photographer": (v.get("user") or {}).get("name") or "Pexels", "license": "Pexels License",
                              "page": v.get("url", ""), "en": int(f.get("width") or 0), "size": int(f.get("height") or 0),
                              "duration": float(v.get("duration") or 0)})
            if result:
                break
        if result:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(result, fh, ensure_ascii=False)
        return result

    def download_video(self, v):
        return _download_video_file(self.session, v["url"], os.path.join(self.cache, f"pexels_{v['id']}.mp4"),
                                  self.time_out, titles={"User-Agent": identity()})

    @staticmethod
    def credit(photo):
        return f"{'Video: ' if photo.get('video') else ''}{photo['photographer']} / Pexels"


def crop_vertical(data, target=(TARGET_G, TARGET_Y)):
    """Crops the image to the target aspect ratio and resizes it. The crop window is moved to the "busiest" region
    (highest edge density) of the image, so the subject doesn't end up outside the frame on a horizontal photo.
    Returns: JPEG bytes."""
    import numpy as np
    from PIL import Image, ImageFilter, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    w, h = im.size
    hg, hy = target
    ratio = hg / hy
    small = im.convert("L").resize((max(8, int(256 * w / max(w, h))), max(8, int(256 * h / max(w, h)))))
    edge = np.asarray(small.filter(ImageFilter.FIND_EDGES), dtype=np.float64)
    if w / h > ratio:                                     # too wide → pick a column
        kw = int(round(h * ratio))
        profile = edge.sum(axis=0)
        window = max(1, int(round(kw / w * len(profile))))
        best, x0 = -1.0, (w - kw) // 2
        if window < len(profile):
            total = np.convolve(profile, np.ones(window), "valid")
            center = np.abs(np.arange(len(total)) - (len(total) - 1) / 2) / max(1, len(total))
            score = total / (total.max() + 1e-9) - 0.35 * center          # slight centre preference
            x0 = int(round(int(np.argmax(score)) / len(profile) * w))
        x0 = max(0, min(w - kw, x0))
        im = im.crop((x0, 0, x0 + kw, h))
    else:                                                # too tall → slightly favour the top part
        kh = int(round(w / ratio))
        y0 = max(0, min(h - kh, int((h - kh) * 0.35)))
        im = im.crop((0, y0, w, y0 + kh))
    im = im.resize(target, Image.LANCZOS)
    output = io.BytesIO()
    im.save(output, "JPEG", quality=88, optimize=True)
    return output.getvalue()


def whole_size(data, long=2600):
    """Converts the image to JPEG without cropping, with the long edge at most `long` pixels (for paintings)."""
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    im.thumbnail((long, long), Image.LANCZOS)
    output = io.BytesIO()
    im.save(output, "JPEG", quality=88, optimize=True)
    return output.getvalue()


def visual_issue(data):
    """Catches images that would look bad in a video: black-and-white/old engravings, too dark, too washed out. Returns: the issue or None."""
    import numpy as np
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(data)).convert("RGB")
        im.thumbnail((160, 160))
        a = np.asarray(im, dtype=np.float64) / 255
    except Exception as e:
        return f"could not be read: {e}"
    mx, mn = a.max(axis=2), a.min(axis=2)
    saturation = float(np.mean((mx - mn) / (mx + 1e-6)))
    brightness = float(np.mean(0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]))
    contrast = float(np.std(a.mean(axis=2)))
    if saturation < 0.045:
        return "grayscale"
    if brightness < 0.13:
        return "too dark"
    if contrast < 0.06:
        return "too washed out"
    return None


def _license_suitable(code, short, by_sa=False):
    """Only licences that allow commercial use and modification."""
    k = (code or "").lower().strip()
    ks = (short or "").lower().strip()
    if k in ("pd", "cc0", "cc-zero") or ks.startswith(("public domain", "cc0", "pd")):
        return True
    for x in (k, ks.replace(" ", "-")):
        if x.startswith("cc-by"):
            if "nc" in x.split("-") or "nd" in x.split("-"):
                return False
            if "-sa" in x:
                return by_sa
            return True
    return False


def _plain_text(h):
    t = html.unescape(re.sub(r"<[^>]+>", " ", h or ""))
    return re.sub(r"\s+", " ", t).strip()


class Commons:
    """Keyless photo search on Wikimedia Commons. Same interface as Pexels: search(query) / download(photo)."""
    name = "commons"
    art_support = True

    def __init__(self, cache, session=None, time_out=30, search_ttl_day=30, by_sa=False):
        self.cache = cache
        self.session = session or requests.Session()
        self.time_out, self.ttl, self.by_sa = time_out, search_ttl_day * 86400, by_sa
        os.makedirs(cache, exist_ok=True)

    def _get(self, url, api=False, **kw):
        """Wikimedia request: sent with spacing (API 1 s, files 0.25 s); on 429/503 it waits for Retry-After.
        If the limit persists Commons isn't asked at all for a while (MediaError → the next source is tried)."""
        host = _host(url)
        remaining = LIMIT.remaining(host)
        if remaining > 0:
            raise MediaError(f"Wikimedia rate limit: waiting {int(remaining)} s more, trying other sources")
        kw.setdefault("timeout", self.time_out)
        titles = {"User-Agent": identity()}
        if api and _wikimedia_key():
            titles["Authorization"] = f"Bearer {_wikimedia_key()}"     # authorised: ~10,000 requests per hour
        kw.setdefault("headers", titles)
        for attempt in range(3):
            LIMIT.queue(host, 1.0 if api else 0.25)
            r = self.session.get(url, **kw)
            if r.status_code not in (429, 503):
                return r
            wait = _wait_duration(r, 5.0 * 2 ** attempt)
            if attempt < 2 and wait <= 20:
                log.info("Wikimedia %s: waiting %.0f s", r.status_code, wait)
                _sleep(wait)
                continue
            LIMIT.penalty(host, min(3600.0, max(120.0, wait)))
            raise MediaError(f"Wikimedia {r.status_code}: rate limited ({int(wait)} s); skipping Commons for a while, "
                              "trying other sources")
        return r

    def search(self, query, count=30, art=False):
        """art=True: period painting/engraving/old map search (the photo filter and the "old date" penalty don't apply)."""
        key = hashlib.sha1(f"commons4|{query.lower().strip()}|{count}|{self.by_sa}{'|art' if art else ''}".encode()).hexdigest()[:16]
        path = os.path.join(self.cache, f"search_{key}.json")
        if os.path.exists(path) and time.time() - os.path.getmtime(path) < self.ttl:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        result, seen = [], set()
        # first the quality/featured photos picked by the Commons community, then the general search
        kinds = ((True, " incategory:Quality_images|Featured_pictures_on_Wikimedia_Commons", 20), (False, "", count))
        if art:      # paintings: the query itself first, then with "painting" appended
            kinds = ((False, "", count),) + (((False, " painting", 20),) if "painting" not in query.lower() else ())
        for quality, ek, limit in kinds:
            for f in self._search_page(f"{query}{ek} filetype:bitmap", limit, art=art):
                if f["id"] not in seen:
                    seen.add(f["id"])
                    f["quality"] = quality
                    result.append(f)
        # relevance: share of query words appearing in the file name. The "quality" category can return beautiful but unrelated photos
        # (e.g. "stone money" → a bank building): quality ones must match at least half of the words,
        # general results must match at least one word.
        words = [w[:5] for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) >= 3 and w not in _CONJUNCTION_EN]

        def ratio(f):
            name = f["alt"].lower()
            return sum(1 for w in words if w in name) / len(words) if words else 1.0
        query_word = _unique_words(query)

        def context_broken(f):
            return bool((_unique_words(f["alt"]) & _CONTEXT_UNIQUE) - query_word)
        result = [f for f in result if (ratio(f) >= 0.5 if f["quality"] else ratio(f) > 0) and not context_broken(f)]
        # quality photos first; then by relevance and popularity; very wide images (lose a lot when cropped) go to the back
        # if the query doesn't name a period, files dated before 1950 (old banknotes, engravings...) are pushed back
        periodless = not re.search(r"\d", query) and not art
        old = lambda f: periodless and re.search(r"\b(1[5-8]\d\d|19[0-4]\d)\b", f["alt"]) is not None
        # close-ups the viewer can't recognise (skin texture, scales, eye, foot) go to the back unless the query asks for them
        close = (lambda f: bool(CLOSE_PLAN.search(f["alt"])) and not CLOSE_PLAN.search(query))
        result.sort(key=lambda f: (0 if f["quality"] else 10) + f["queue"] + 8 * (1 - ratio(f)) + (12 if old(f) else 0)
                   + (25 if close(f) else 0)
                   + (4 if f["aspect"] > 1.7 else 2 if f["aspect"] > 1.25 else 0))
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False)
        return result

    def _search_page(self, search, limit, art=False):
        r = self._get(COMMONS_API, api=True, params={
            "action": "query", "format": "json", "formatversion": "2", "generator": "search",
            "gsrnamespace": "6", "gsrsearch": search, "gsrlimit": str(limit),
            "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata|badfile",
            "iiurlwidth": "1280", "iiextmetadatafilter": METADATA})
        if r.status_code != 200:
            raise MediaError(f"Wikimedia {r.status_code}: {r.text[:200]}")
        pages = ((r.json() or {}).get("query") or {}).get("pages") or []
        return self._resolve_pages(pages, art)

    def _resolve_pages(self, pages, art=False, only_commons=False):
        """Turns Wikimedia API file pages into a candidate list (licence, size and type filters)."""
        if isinstance(pages, dict):
            pages = list(pages.values())
        result = []
        for p in pages:
            if only_commons and p.get("imagerepository") != "shared":
                continue                    # Wikipedia's own (local) files are mostly fair use: not taken
            ii = (p.get("imageinfo") or [{}])[0]
            em = ii.get("extmetadata") or {}
            value = lambda a: (em.get(a) or {}).get("value") or ""
            title = p.get("title", "")
            w, h = int(ii.get("width") or 0), int(ii.get("height") or 0)
            if art:
                if (ii.get("mime") not in ("image/jpeg", "image/png") or ii.get("badfile") or not w or not h
                        or SENSITIVE.search(title) or min(w, h) < 700):
                    continue
            elif (ii.get("mime") != "image/jpeg" or ii.get("badfile") or not w or not h
                    or SENSITIVE.search(title) or PHOTO_NOT.search(title) or OLD_BOOK.search(title)
                    or OLD_BOOK.search(value("Artist")) or min(w, h) < 900 or h < 1100):
                continue
            if re.search(r"personality|trademark|insignia", value("Restrictions"), re.I):
                continue
            if not _license_suitable(value("License"), value("LicenseShortName"), self.by_sa):
                continue
            # a suitable thumbnail width for enough resolution after cropping
            a = w / h
            need = 2100 * a if a > TARGET_G / TARGET_Y else 1350
            width = next((g for g in COMMONS_WIDTH if g >= need), None)
            thumb = ii.get("thumburl") or ""
            if width is None or width >= w or "/1280px-" not in thumb:
                url = ii.get("url")                          # original (the thumbnail isn't big enough)
            else:
                url = thumb.replace("/1280px-", f"/{width}px-")
            artist = _plain_text(value("Artist"))[:80] or "Unknown"
            name = re.sub(r"^File:|\.[a-zA-Z]{3,4}$", "", title)
            if LOGO.search(title) or LOGO.search(value("Categories")):
                continue
            identity_ = p.get("pageid") if p.get("pageid", -1) > 0 else hashlib.sha1(title.encode()).hexdigest()[:10]
            result.append({"id": f"c{identity_}", "url": url, "original": ii.get("url"), "photographer": artist,
                          "license": _plain_text(value("LicenseShortName"))[:30] or "CC",
                          "page": ii.get("descriptionurl") or (f"https://commons.wikimedia.org/w/index.php?curid={p['pageid']}"
                                                                if p.get("pageid", -1) > 0 else
                                                                "https://commons.wikimedia.org/wiki/" + title.replace(" ", "_")),
                          "alt": name[:120], "queue": p.get("index", 99), "aspect": round(a, 3),
                          "description": (_plain_text(value("ImageDescription"))[:400] + " " + _plain_text(value("ObjectName"))[:100]).strip(),
                          "label": value("Categories").replace("|", ", ")[:500],
                          **({"art": True} if art else {})})
        return result

    def download(self, photo):
        art = bool(photo.get("art"))
        path = os.path.join(self.cache, f"commons_{photo['id']}{'_whole' if art else ''}.jpg")
        if os.path.exists(path) and os.path.getsize(path) > 10_000:
            return path
        r = self._get(photo["url"])
        if (r.status_code != 200 or not r.content) and photo.get("original") and photo["original"] != photo["url"]:
            r = self._get(photo["original"])                  # original file if no thumbnail could be generated
        if r.status_code != 200 or not r.content:
            raise MediaError(f"Image could not be downloaded ({r.status_code})")
        issue = visual_issue(r.content)
        if issue and not (art and issue == "grayscale"):      # engravings may be black and white
            raise MediaError(f"Image not suitable ({issue})")
        try:
            # paintings are not cropped: the scene pans over the painting with the camera (a vertical crop would cut most of it)
            data = whole_size(r.content) if art else crop_vertical(r.content)
        except Exception as e:
            raise MediaError(f"Image could not be processed: {e}")
        with open(path + ".part", "wb") as fh:
            fh.write(data)
        os.replace(path + ".part", path)
        return path

    @staticmethod
    def credit(photo):
        on = "Video: " if photo.get("video") else ""
        return f"{on}{photo['photographer']} / Wikimedia Commons, {photo.get('license', 'CC')} ({photo.get('page', '')})"

    # -- real video footage (freely licensed clips on Commons)
    def search_video(self, query, count=20):
        """filetype:video search. Returns: [{id, url, alt, photographer, license, page, en, boy, duration, video: True}]"""
        key = hashlib.sha1(f"commonsv2|{query.lower().strip()}|{count}|{self.by_sa}".encode()).hexdigest()[:16]
        path = os.path.join(self.cache, f"arav_{key}.json")
        if os.path.exists(path) and time.time() - os.path.getmtime(path) < self.ttl:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        r = self._get(COMMONS_API, api=True, params={
            "action": "query", "format": "json", "formatversion": "2", "generator": "search", "gsrnamespace": "6",
            "gsrsearch": f"{query} filetype:video", "gsrlimit": str(count), "prop": "videoinfo",
            "viprop": "url|size|mime|extmetadata|derivatives",
            "viextmetadatafilter": "LicenseShortName|License|Artist|Restrictions"})
        if r.status_code != 200:
            raise MediaError(f"Wikimedia {r.status_code}: {r.text[:200]}")
        pages = ((r.json() or {}).get("query") or {}).get("pages") or []
        if isinstance(pages, dict):
            pages = list(pages.values())
        words = [w[:5] for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) >= 3 and w not in _CONJUNCTION_EN]
        query_word = _unique_words(query)
        result = []
        for p in pages:
            vi = (p.get("videoinfo") or p.get("imageinfo") or [{}])[0]
            em = vi.get("extmetadata") or {}
            value = lambda a: (em.get(a) or {}).get("value") or ""
            title = p.get("title", "")
            name = re.sub(r"^File:|\.[a-zA-Z0-9]{2,5}$", "", title)
            w, h = int(vi.get("width") or 0), int(vi.get("height") or 0)
            if (not w or not h or min(w, h) < 360 or SENSITIVE.search(title) or OLD_BOOK.search(title)
                    or VIDEO_SENSITIVE.search(title)
                    or re.search(r"personality|trademark|insignia", value("Restrictions"), re.I)
                    or not _license_suitable(value("License"), value("LicenseShortName"), self.by_sa)):
                continue
            if words and not any(k in name.lower() for k in words):
                continue
            if (_unique_words(name) & _CONTEXT_UNIQUE) - query_word:
                continue
            # the transcoded version that is easy for the browser/FFmpeg: the webm/mp4 whose height is closest to 720
            derived = [d for d in vi.get("derivatives") or []
                     if isinstance(d, dict) and d.get("src") and re.search(r"webm|mp4", str(d.get("type", "")) + d["src"])
                     and 360 <= int(d.get("height") or 0) <= 1080]
            derived.sort(key=lambda d: abs(int(d.get("height") or 0) - 720))
            url = derived[0]["src"] if derived else (vi.get("url") if int(vi.get("size") or 0) < 150_000_000 else None)
            if not url:
                continue
            result.append({"id": f"cv{p.get('pageid')}", "url": url, "alt": name[:120], "video": True,
                          "photographer": _plain_text(value("Artist"))[:80] or "Unknown",
                          "license": _plain_text(value("LicenseShortName"))[:30] or "CC",
                          "page": f"https://commons.wikimedia.org/w/index.php?curid={p.get('pageid')}",
                          "en": w, "size": h, "duration": float(vi.get("duration") or 0), "queue": p.get("index", 99)})
        result.sort(key=lambda v: v["queue"] + (6 if v["duration"] and v["duration"] < 2.5 else 0))
        log.info("Commons video '%s': %d results, %d suitable", query, len(pages), len(result))
        if result:                                    # empty results are not cached (so clips added later aren't missed)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(result, fh, ensure_ascii=False)
        return result

    def download_video(self, v):
        ext = ".mp4" if ".mp4" in v["url"].lower() else ".webm"
        path = os.path.join(self.cache, f"commons_{v['id']}{ext}")
        if os.path.exists(path) and os.path.getsize(path) > 50_000:
            return path
        r = self._get(v["url"], timeout=max(self.time_out, 120))
        if r.status_code != 200 or len(r.content or b"") < 50_000:
            raise MediaError(f"Video indirilemedi ({r.status_code})")
        with open(path + ".part", "wb") as fh:
            fh.write(r.content)
        os.replace(path + ".part", path)
        return path


INAT_API = "https://api.inaturalist.org/v1"
PIXABAY_API = "https://pixabay.com/api/"
PEXELS_VIDEO = "https://api.pexels.com/videos/search"


class INaturalist:
    """iNaturalist: real nature photos of living things (no key). Photos are only returned if the query EXACTLY matches
    a creature's name (place names like "Caroline Islands" don't match even if they resemble a bird's name).
    Licence: CC0 / CC BY (CC BY-SA only with VISUAL_BY_SA=1). NC (non-commercial) photos are never chosen."""
    name = "inaturalist"

    def __init__(self, cache, session=None, time_out=30, search_ttl_day=30, by_sa=False):
        self.cache = cache
        self.session = session or requests.Session()
        self.time_out, self.ttl, self.by_sa = time_out, search_ttl_day * 86400, by_sa
        os.makedirs(cache, exist_ok=True)

    def _get(self, path, params):
        host = _host(INAT_API)
        if LIMIT.remaining(host) > 0:
            raise MediaError("iNaturalist is rate limited; try a bit later")
        LIMIT.queue(host, 1.1)                       # iNaturalist recommendation: ~1 request per second
        r = self.session.get(INAT_API + path, params=params, headers={"User-Agent": identity(), "Accept": "application/json"},
                            timeout=self.time_out)
        if r.status_code == 429:
            LIMIT.penalty(host, max(60.0, _wait_duration(r, 60.0)))
            raise MediaError("iNaturalist rate limit (429)")
        if r.status_code != 200:
            raise MediaError(f"iNaturalist {r.status_code}")
        return r.json() or {}

    def taxon(self, query):
        """The living thing carrying the same name as the query (common or scientific name); otherwise None."""
        target = _unique_words(query) - _CONJUNCTION_EN
        if not target:
            return None
        j = self._get("/taxa/autocomplete", {"q": query, "per_page": 6, "is_active": "true", "locale": "en"})
        for t in j.get("results") or []:
            names = (t.get("matched_term"), t.get("preferred_common_name"), t.get("english_common_name"), t.get("name"))
            if any(a and (_unique_words(a) - _CONJUNCTION_EN) == target for a in names):
                return t
        return None

    def _license(self, code):
        k = (code or "").lower()
        return k in ("cc0", "cc-by") or (self.by_sa and k == "cc-by-sa")

    def _photo(self, f, t):
        if not isinstance(f, dict) or not self._license(f.get("license_code")):
            return None
        size = f.get("original_dimensions") or {}
        w, h = int(size.get("width") or 0), int(size.get("height") or 0)
        url = f.get("original_url") or re.sub(r"/(square|small|medium|large|thumb)\.", "/original.", f.get("url") or "")
        if not url or (w and h and (min(w, h) < 900 or h < 1100)):      # if the size is unknown it is checked at download time
            return None
        name = t.get("preferred_common_name") or t.get("name") or ""
        owner = re.sub(r"^\(c\)\s*|,?\s*(some|no) rights reserved.*$", "", f.get("attribution") or "", flags=re.I).strip()
        return {"id": f"in{f.get('id')}", "url": url, "photographer": owner[:80] or "iNaturalist user",
                "license": (f.get("license_code") or "").upper().replace("CC-", "CC ").replace("CC0", "CC0"),
                "page": f"https://www.inaturalist.org/photos/{f.get('id')}",
                "alt": f"{name} ({t.get('name', '')})"[:120], "aspect": round(w / h, 3) if w and h else 1.33}

    def search(self, query, count=20):
        key = hashlib.sha1(f"inat1|{query.lower().strip()}|{self.by_sa}".encode()).hexdigest()[:16]
        path = os.path.join(self.cache, f"search_{key}.json")
        if os.path.exists(path) and time.time() - os.path.getmtime(path) < self.ttl:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        word_list = query.split()
        to_try = []
        for q in (query, video_subject(query), " ".join(word_list[:3]) if len(word_list) > 3 else None, _shorten(query)):
            if q and q not in to_try:
                to_try.append(q)
        t = None
        for q in to_try[:3]:
            t = self.taxon(q)
            if t:
                break
        if not t:
            return []
        result, seen = [], set()

        def add(f):
            x = self._photo(f, t)
            if x and x["id"] not in seen:
                seen.add(x["id"])
                result.append(x)
        # first the showcase photos iNaturalist picked for that species, then the most liked research-grade observations
        for tp in ((self._get(f"/taxa/{t['id']}", {}).get("results") or [{}])[0].get("taxon_photos") or []):
            add(tp.get("photo"))
        if len(result) < 4:
            licenses = "cc0,cc-by" + (",cc-by-sa" if self.by_sa else "")
            j = self._get("/observations", {"taxon_id": t["id"], "photo_license": licenses, "quality_grade": "research",
                                             "order_by": "votes", "per_page": 30, "photos": "true"})
            for g in j.get("results") or []:
                for f in (g.get("photos") or [])[:1]:     # the observation's first photo (usually the sharpest)
                    add(f)
        result.sort(key=lambda f: 3 if f["aspect"] > 1.7 else 0)      # very wide photos last
        result = result[:count]
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False)
        return result

    def download(self, photo):
        path = os.path.join(self.cache, f"inat_{photo['id']}.jpg")
        if os.path.exists(path) and os.path.getsize(path) > 10_000:
            return path
        return _crop_download(self.session, photo["url"], path, self.time_out,
                           fallback_url=photo["url"].replace("/original.", "/large."))

    @staticmethod
    def credit(photo):
        return f"{photo['photographer']} / iNaturalist, {photo.get('license', 'CC BY')} ({photo.get('page', '')})"


class Pixabay:
    """Pixabay (free key): photos + real video clips; commercial use allowed, no attribution required
    (the source is still written to the description). Limit: 100 requests per minute; results are cached (a Pixabay requirement)."""
    name = "pixabay"

    def __init__(self, key, cache, session=None, time_out=30, search_ttl_day=30):
        if not key:
            raise MediaError("PIXABAY_API_KEY is not set (.env).")
        self.key, self.cache = key, cache
        self.session = session or requests.Session()
        self.time_out, self.ttl = time_out, search_ttl_day * 86400
        os.makedirs(cache, exist_ok=True)

    def _get(self, url, params):
        host = _host(url)
        if LIMIT.remaining(host) > 0:
            raise MediaError("Pixabay is rate limited; try a bit later")
        LIMIT.queue(host, 0.7)
        r = self.session.get(url, params=dict(params, key=self.key), timeout=self.time_out)
        if r.status_code == 429:
            LIMIT.penalty(host, 60.0)
            raise MediaError("Pixabay rate limit (100 per minute)")
        if r.status_code != 200:
            raise MediaError(f"Pixabay {r.status_code}")      # the body is not logged (the URL may contain a key)
        return r.json() or {}

    def _cache(self, kind, query):
        return os.path.join(self.cache, f"pb{kind}_" + hashlib.sha1(f"pb1|{query.lower().strip()}".encode()).hexdigest()[:16] + ".json")

    def search(self, query, count=20):
        path = self._cache("f", query)
        if os.path.exists(path) and time.time() - os.path.getmtime(path) < self.ttl:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        j = self._get(PIXABAY_API, {"q": query[:100], "image_type": "photo", "orientation": "vertical",
                                    "safesearch": "true", "per_page": count, "min_height": 1100})
        result = []
        for h in j.get("hits") or []:
            if SENSITIVE.search(h.get("tags", "")) or _relevance(query, h.get("tags", "")) == 0 or not h.get("largeImageURL"):
                continue
            result.append({"id": f"pb{h['id']}", "url": h["largeImageURL"], "photographer": h.get("user") or "Pixabay",
                          "page": h.get("pageURL", ""), "alt": h.get("tags", "")[:120], "license": "Pixabay License"})
        if result:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(result, fh, ensure_ascii=False)
        return result

    def download(self, photo):
        path = os.path.join(self.cache, f"pixabay_{photo['id']}.jpg")
        if os.path.exists(path) and os.path.getsize(path) > 10_000:
            return path
        return _crop_download(self.session, photo["url"], path, self.time_out, titles={"User-Agent": identity()})

    def search_video(self, query, count=20):
        path = self._cache("v", query)
        if os.path.exists(path) and time.time() - os.path.getmtime(path) < self.ttl:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        j = self._get(PIXABAY_API + "videos/", {"q": query[:100], "safesearch": "true", "per_page": count})
        result = []
        for h in j.get("hits") or []:
            label = h.get("tags", "")
            if SENSITIVE.search(label) or VIDEO_SENSITIVE.search(label) or _relevance(query, label) < 0.5:
                continue
            versions = [x for x in (h.get("videos") or {}).values() if isinstance(x, dict) and x.get("url")
                        and 540 <= int(x.get("height") or 0) <= 1920 and int(x.get("width") or 0) <= 2160]
            if not versions or float(h.get("duration") or 0) < 3:
                continue
            versions.sort(key=lambda x: abs(int(x.get("height") or 0) - 1080))
            x = versions[0]
            result.append({"id": f"pbv{h['id']}", "url": x["url"], "alt": label[:120], "video": True,
                          "photographer": h.get("user") or "Pixabay", "license": "Pixabay License",
                          "page": h.get("pageURL", ""), "en": int(x.get("width") or 0), "size": int(x.get("height") or 0),
                          "duration": float(h.get("duration") or 0)})
        log.info("Pixabay video '%s': %d results, %d suitable", query, len(j.get("hits") or []), len(result))
        if result:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(result, fh, ensure_ascii=False)
        return result

    def download_video(self, v):
        return _download_video_file(self.session, v["url"], os.path.join(self.cache, f"pixabay_{v['id']}.mp4"),
                                  self.time_out, titles={"User-Agent": identity()})

    @staticmethod
    def credit(photo):
        return f"{'Video: ' if photo.get('video') else ''}{photo['photographer']} / Pixabay"


# ================================================================ extra free sources (no key needed)
WIKI_API = "https://en.wikipedia.org/w/api.php"
OPENVERSE_API = "https://api.openverse.org/v1/images/"
ARTIC_API = "https://api.artic.edu/api/v1/artworks/search"
MET_API = "https://collectionapi.metmuseum.org/public/collection/v1"


class Wikipedia(Commons):
    """Photos in the topic's Wikipedia article: the "2000 UEFA Cup final" article contains photos of that match's stadium,
    players and trophy — the most accurate source for named events, people and structures.
    Only files hosted on Commons (freely licensed) are taken; the article's own local files (logo, match poster, fair
    use) are not. Licence/attribution work as on Commons."""
    name = "wikipedia"
    art_support = True

    def search(self, query, count=20, art=False):
        key = hashlib.sha1(f"wiki1|{query.lower().strip()}|{self.by_sa}{'|art' if art else ''}".encode()).hexdigest()[:16]
        path = os.path.join(self.cache, f"search_{key}.json")
        if os.path.exists(path) and time.time() - os.path.getmtime(path) < self.ttl:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        r = self._get(WIKI_API, params={"action": "query", "format": "json", "formatversion": "2", "list": "search",
                                        "srsearch": query, "srlimit": "4", "srprop": "snippet"})
        if r.status_code != 200:
            raise MediaError(f"Wikipedia {r.status_code}")
        article = context = None
        for a in ((r.json() or {}).get("query") or {}).get("search") or []:
            text = a.get("title", "") + " " + _plain_text(a.get("snippet", ""))
            ratio, done = evaluate_relevance(query, text)
            # the article title must overlap with the query's subjects (don't take photos from a random article)
            if done and ratio >= 0.5 and evaluate_relevance(query, a.get("title", ""))[0] > 0:
                article, context = a["title"], text
                break
        result = []
        if article:
            r = self._get(WIKI_API, params={"action": "query", "format": "json", "formatversion": "2", "titles": article,
                                            "prop": "pageimages", "piprop": "name"})
            head = ((((r.json() or {}).get("query") or {}).get("pages") or [{}])[0]).get("pageimage") if r.status_code == 200 else None
            r = self._get(WIKI_API, params={
                "action": "query", "format": "json", "formatversion": "2", "generator": "images", "titles": article,
                "gimlimit": "50", "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata|badfile",
                "iiurlwidth": "1280", "iiextmetadatafilter": METADATA})
            if r.status_code == 200:
                result = self._resolve_pages(((r.json() or {}).get("query") or {}).get("pages") or [], art,
                                            only_commons=True)
            for f in result:
                f["context"] = context            # article title + summary: the article tells the topic even when the file name doesn't
                f["head_visual"] = bool(head) and f["alt"].replace(" ", "_") in head.replace(" ", "_")
            # the article's main image and the ones overlapping the query most go first
            result.sort(key=lambda f: (0 if f["head_visual"] else 1,
                                      -evaluate_relevance(query, f["alt"] + " " + f.get("description", ""))[0],
                                      3 if f["aspect"] > 1.7 else 0))
        result = result[:count]
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False)
        return result

    def _get(self, url, api=False, **kw):
        # Wikipedia request: the same polite spacing and rate-limit penalty as Commons; no key is sent (anonymous is enough)
        return super()._get(url, api=False, **kw) if url != WIKI_API else self._wiki_get(url, **kw)

    def _wiki_get(self, url, **kw):
        host = _host(url)
        if LIMIT.remaining(host) > 0:
            raise MediaError("Wikipedia is rate limited; trying other sources")
        kw.setdefault("timeout", self.time_out)
        kw.setdefault("headers", {"User-Agent": identity()})
        LIMIT.queue(host, 1.0)
        r = self.session.get(url, **kw)
        if r.status_code in (429, 503):
            LIMIT.penalty(host, min(3600.0, max(120.0, _wait_duration(r, 120.0))))
            raise MediaError(f"Wikipedia {r.status_code}: rate limited")
        return r


class Openverse:
    """Openverse (WordPress Foundation): searches Creative Commons photos from Flickr and museums in one place; no key.
    Only licences that allow commercial use and modification (CC0, public domain, CC BY, CC BY-SA if enabled)."""
    name = "openverse"

    def __init__(self, cache, session=None, time_out=30, search_ttl_day=30, by_sa=False):
        self.cache, self.session = cache, session or requests.Session()
        self.time_out, self.ttl, self.by_sa = time_out, search_ttl_day * 86400, by_sa
        os.makedirs(cache, exist_ok=True)

    def search(self, query, count=20):
        path = os.path.join(self.cache, "ov_" + hashlib.sha1(f"ov1|{query.lower().strip()}|{self.by_sa}".encode()).hexdigest()[:16] + ".json")
        if os.path.exists(path) and time.time() - os.path.getmtime(path) < self.ttl:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        host = _host(OPENVERSE_API)
        if LIMIT.remaining(host) > 0:
            raise MediaError("Openverse is rate limited; trying other sources")
        LIMIT.queue(host, 2.0)
        license = "cc0,pdm,by" + (",by-sa" if self.by_sa else "")
        r = self.session.get(OPENVERSE_API, params={"q": query[:200], "license": license, "page_size": str(count),
                                                   "mature": "false", "extension": "jpg,jpeg"},
                            headers={"User-Agent": identity()}, timeout=self.time_out)
        if r.status_code == 429:
            LIMIT.penalty(host, 900.0)
            raise MediaError("Openverse rate limited; skipped for a while")
        if r.status_code != 200:
            raise MediaError(f"Openverse {r.status_code}")
        result = []
        for x in (r.json() or {}).get("results") or []:
            w, h = int(x.get("width") or 0), int(x.get("height") or 0)
            label = ", ".join(t.get("name", "") for t in x.get("tags") or [] if isinstance(t, dict))
            title = x.get("title") or ""
            if not x.get("url") or (w and h and (min(w, h) < 900 or h < 1000)) or SENSITIVE.search(title + " " + label):
                continue
            lis = (x.get("license") or "").upper()
            license_name = {"CC0": "CC0", "PDM": "Public domain"}.get(lis, f"CC {lis} {x.get('license_version') or ''}".strip())
            result.append({"id": f"ov{x.get('id')}", "url": x["url"], "photographer": (x.get("creator") or "Unknown")[:80],
                          "page": x.get("foreign_landing_url") or "", "alt": title[:120], "label": label[:400],
                          "license": license_name, "source_name": x.get("source") or "Openverse",
                          "aspect": round(w / h, 3) if w and h else 1.33})
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False)
        return result

    def download(self, photo):
        path = os.path.join(self.cache, f"openverse_{photo['id'][:40]}.jpg")
        if os.path.exists(path) and os.path.getsize(path) > 10_000:
            return path
        return _crop_download(self.session, photo["url"], path, self.time_out, titles={"User-Agent": identity()})

    @staticmethod
    def credit(photo):
        return f"{photo['photographer']} / {photo.get('source_name', 'Openverse')}, {photo.get('license', 'CC')} ({photo.get('page', '')})"


class _Museum:
    """Public-domain artworks (only for "art:" period painting/engraving queries)."""
    only_art = art_support = True

    def __init__(self, cache, session=None, time_out=30, search_ttl_day=30):
        self.cache, self.session = cache, session or requests.Session()
        self.time_out, self.ttl = time_out, search_ttl_day * 86400
        os.makedirs(cache, exist_ok=True)

    def _json(self, url, params=None, interval=1.0):
        host = _host(url)
        if LIMIT.remaining(host) > 0:
            raise MediaError(f"{self.name} is rate limited")
        LIMIT.queue(host, interval)
        r = self.session.get(url, params=params, headers={"User-Agent": identity()}, timeout=self.time_out)
        if r.status_code in (403, 429, 503):
            LIMIT.penalty(host, 600.0)
            raise MediaError(f"{self.name} {r.status_code}: skipped for a while")
        if r.status_code != 200:
            raise MediaError(f"{self.name} {r.status_code}")
        return r.json() or {}

    def _cached(self, query, generate):
        path = os.path.join(self.cache, f"{self.name}_" + hashlib.sha1(f"{self.name}1|{query.lower().strip()}".encode()).hexdigest()[:16] + ".json")
        if os.path.exists(path) and time.time() - os.path.getmtime(path) < self.ttl:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        result = generate()
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False)
        return result

    def download(self, photo):
        path = os.path.join(self.cache, f"{self.name}_{photo['id']}_whole.jpg")
        if os.path.exists(path) and os.path.getsize(path) > 10_000:
            return path
        host = _host(photo["url"])
        LIMIT.queue(host, 0.5)
        r = self.session.get(photo["url"], headers={"User-Agent": identity()}, timeout=self.time_out)
        if r.status_code != 200 or not r.content:
            raise MediaError(f"Image could not be downloaded ({r.status_code})")
        issue = visual_issue(r.content)
        if issue and issue != "grayscale":
            raise MediaError(f"Image not suitable ({issue})")
        with open(path + ".part", "wb") as fh:
            fh.write(whole_size(r.content))
        os.replace(path + ".part", path)
        return path

    @staticmethod
    def credit(photo):
        return f"{photo['photographer']} / {photo['museum']}, public domain ({photo.get('page', '')})"


class ArtInstitute(_Museum):
    """Art Institute of Chicago: public-domain works CC0, high resolution via IIIF; no key."""
    name = "artic"

    def search(self, query, count=15, art=True):
        def generate():
            j = self._json(ARTIC_API, {"q": query[:150], "limit": str(count), "query[term][is_public_domain]": "true",
                                       "fields": "id,title,image_id,artist_title,date_display,classification_title,thumbnail"})
            out = []
            for x in j.get("data") or []:
                th = x.get("thumbnail") or {}
                w, h = int(th.get("width") or 0), int(th.get("height") or 0)
                if not x.get("image_id") or (w and h and min(w, h) < 700):
                    continue
                out.append({"id": f"aic{x['id']}", "url": f"https://www.artic.edu/iiif/2/{x['image_id']}/full/1686,/0/default.jpg",
                            "photographer": (x.get("artist_title") or "Unknown artist")[:80], "museum": "Art Institute of Chicago",
                            "page": f"https://www.artic.edu/artworks/{x['id']}", "art": True, "license": "CC0",
                            "alt": f"{x.get('title', '')} ({x.get('date_display', '')})"[:120],
                            "label": f"{x.get('classification_title', '')} {x.get('artist_title', '')}",
                            "aspect": round(w / h, 3) if w and h else 1.0})
            return out
        return self._cached(query, generate)


class Met(_Museum):
    """The Metropolitan Museum of Art: public-domain works (Open Access, CC0); no key."""
    name = "met"

    def search(self, query, count=8, art=True):
        def generate():
            j = self._json(f"{MET_API}/search", {"q": query[:150], "hasImages": "true"})
            out = []
            for oid in (j.get("objectIDs") or [])[:count]:
                try:
                    x = self._json(f"{MET_API}/objects/{oid}", interval=0.3)
                except MediaError:
                    break
                if not x.get("isPublicDomain") or not x.get("primaryImage"):
                    continue
                out.append({"id": f"met{oid}", "url": x["primaryImage"], "museum": "The Metropolitan Museum of Art",
                            "photographer": (x.get("artistDisplayName") or x.get("culture") or "Unknown artist")[:80],
                            "page": x.get("objectURL") or "", "art": True, "license": "CC0",
                            "alt": f"{x.get('title', '')} ({x.get('objectDate', '')})"[:120],
                            "label": " ".join(str(x.get(a) or "") for a in ("medium", "classification", "culture", "period")),
                            "aspect": 1.0})
            return out
        return self._cached(query, generate)


VIDEO_FPS = 30
VIDEO_SIZE = (900, 1600)          # the browser scales up to 1080x1920; frame files stay small


def video_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True, timeout=60)
    try:
        return float(r.stdout.strip())
    except ValueError:
        raise MediaError("Video could not be read")


def video_frames(source, folder, duration, fps=VIDEO_FPS, size=VIDEO_SIZE):
    """Splits the clip into vertical JPEG frames matching the scene duration. A clip that is too short is slowed down (at most 2x),
    a long one skips its intro and takes a section from the middle. Returns: number of frames."""
    var = sorted(f for f in os.listdir(folder) if f.startswith("k_")) if os.path.isdir(folder) else []
    if len(var) >= 8:
        return len(var)
    L = video_duration(source)
    if L < 1.0:
        raise MediaError("Video too short")
    target = float(duration) + 0.4
    head = 0.0 if L < target + 1.0 else min(L * 0.15, L - target)
    source_duration = min(L - head, target)
    slow = min(2.0, target / source_duration) if source_duration < target else 1.0
    os.makedirs(folder + ".part", exist_ok=True)
    gw, gh = size
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{head:.2f}", "-t", f"{source_duration:.2f}", "-i", source,
                        "-an", "-vf", f"setpts={slow:.3f}*PTS,fps={fps},scale={gw}:{gh}:force_original_aspect_ratio=increase,"
                        f"crop={gw}:{gh}", "-q:v", "4", os.path.join(folder + ".part", "k_%04d.jpg")],
                       capture_output=True, text=True, timeout=300)
    frames = sorted(f for f in os.listdir(folder + ".part") if f.startswith("k_"))
    if r.returncode != 0 or len(frames) < 8:
        raise MediaError(f"Video could not be split into frames: {(r.stderr or '')[-200:]}")
    with open(os.path.join(folder + ".part", frames[len(frames) // 2]), "rb") as fh:
        issue = visual_issue(fh.read())
    if issue:
        raise MediaError(f"Video not suitable ({issue})")
    if os.path.isdir(folder):
        import shutil
        shutil.rmtree(folder, ignore_errors=True)
    os.replace(folder + ".part", folder)
    return len(frames)


_ACTION = re.compile(r"\b(running|run|runs|diving|dive|dives|flying|fly|flies|hunting|hunt|swimming|swim|jumping|jump|"
                    r"gliding|glide|stoop|stooping|attacking|attack|catching|catch|eating|feeding|walking|walk|breaching|"
                    r"climbing|landing|taking off|takeoff|in flight|on water|underwater|close[- ]?up|slow motion)\b", re.I)


def video_subject(query):
    """'peregrine falcon diving' → 'peregrine falcon' (action and place words are dropped)."""
    k = re.sub(r"\s+", " ", _ACTION.sub(" ", query)).strip()
    return k if k and k.lower() != query.lower().strip() and len(k) >= 3 else None


def _shorten(query):
    """Commons searches require all words; if there are no results a shorter query is tried."""
    k = query.split()
    return " ".join(k[:2]) if len(k) > 2 else None


def plan_taxa(plan):
    """Scientific names in the scenes' drawing fields: "Ziphius cavirostris>Ziphiidae|whale" → ("Ziphius cavirostris",
    "whale"). Returns: [(latin name, english key)] (unique)."""
    result = []

    def add(value):
        if not isinstance(value, str) or value.lower().startswith("icon:"):
            return
        taxon, _, key = value.partition("|")
        name = taxon.split(">")[0].strip()
        if re.fullmatch(r"[A-Z][a-z]+ [a-z\-]+", name) and all(name != x[0] for x in result):
            result.append((name, key.strip().lower()))
    for s in plan.get("scenes") or []:
        d = s.get("data") or {}
        add(d.get("art"))
        if isinstance(d.get("subject"), dict):
            add(d["subject"].get("art"))
    return result


def prepare_visuals(plan, sources, used=(), report=None):
    """Finds photos for the "broll" queries of the scenes in the plan and adds "media" to each scene (in place).
    sources: providers to try in order (Pexels, Commons; a single object also works).
    used: IDs of photos used recently on this channel (not picked again).
    Returns: (selected [(source, id)], attribution lines). A scene with no image found stays without one (drawn as a graphic)."""
    if not isinstance(sources, (list, tuple)):
        sources = [sources]
    banned = set(used)          # used recently on the channel + selected for this video
    this_video = set()
    selected, credits = [], []
    scenes = plan.get("scenes") or []
    total = sum(1 for s in scenes for _ in (s.get("broll") or [])[:2])
    n = 0
    taxa = plan_taxa(plan)
    pool = []                         # images found for this video: (query, media entry, attribution)

    def find(source, query, art=False):
        try:
            candidates = source.search(query, art=True) if art else source.search(query)
        except (MediaError, requests.RequestException, ValueError) as e:
            log.warning("Image search failed (%s, %s): %s", source.name, query, e)
            return None
        # only the ones that really show the topic (subject name must appear in the description or categories; not a logo/crest)
        # files named by scientific name ("Falco peregrinus.jpg") also count for that species' query
        latin = [lat.lower() for lat, key in taxa if key and key in query.lower()]
        suitable = [f for f in candidates if is_relevant(query, f) or (latin and any(
            lat in " ".join(str(f.get(a) or "") for a in ("alt", "description", "label")).lower() for lat in latin))]
        if len(suitable) < len(candidates):
            log.info("Image: for '%s', out of %s candidates %s were dropped because they didn't match the topic (%s)", query,
                     len(candidates), len(candidates) - len(suitable), source.name)
        # first photos never used on the channel; otherwise at least not repeated within this video (at most 4 candidates)
        return ([f for f in suitable if f["id"] not in banned] + [f for f in suitable if f["id"] in banned
                                                              and f["id"] not in this_video])[:4]

    def find_video(query, duration):
        """Real video footage: searches clips in the sources (Commons → Pixabay → Pexels), downloads them and splits them into frames."""
        for source in sources:
            if not hasattr(source, "search_video"):
                continue
            # Commons file names rarely contain the action ("peregrine falcon diving" → 0 results). In order: full query →
            # the version without the action word → the scientific name of the creature in the video ("Falco peregrinus"). Any
            # footage of it, is better than a still photo.
            to_try = [query]
            latin_names = [lat for lat, key in taxa if (key and key in query.lower()) or len(taxa) == 1]
            for x in [video_subject(query), _shorten(query)] + (latin_names if source.name == "commons" else []):
                if x and x not in to_try:
                    to_try.append(x)
            candidates = []
            for q in to_try:
                try:
                    candidates = [v for v in source.search_video(q) if v["id"] not in banned][:3]
                except (MediaError, requests.RequestException, ValueError) as e:
                    log.warning("Video search failed (%s, %s): %s", source.name, q, e)
                    candidates = []
                    break
                if candidates:
                    if q != query:
                        log.info("Video: no clip for '%s', found with '%s'", query, q)
                    break
            for v in candidates:
                try:
                    file = source.download_video(v)
                    folder = f"vid_{v['id']}_{int(round(duration * 10))}"
                    n_frame = video_frames(file, os.path.join(source.cache, folder), duration)
                except (MediaError, requests.RequestException, OSError, subprocess.SubprocessError) as e:
                    log.info("Video skipped (%s, %s): %s", query, v["id"], e)
                    continue
                return source, v, {"file": f"{folder}/k_0001.jpg", "source": source.name, "id": v["id"],
                                   "credit": v["photographer"], "alt": v.get("alt", "")[:120],
                                   "video": {"folder": folder, "n": n_frame, "fps": VIDEO_FPS}}
        return None

    for s in scenes:
        media = []
        for query in (s.get("broll") or [])[:2]:
            n += 1
            request_video = query.lower().startswith("video:")
            art = query.lower().startswith("art:")             # period painting / engraving / old map
            query = query.split(":", 1)[1].strip() if (request_video or art) else query
            if report:
                report(f"Searching for {'video' if request_video else 'image'} {n}/{total}: {query}")
            if request_video and not media:
                found = find_video(query, float(s.get("dur") or 5.0))
                if found:
                    source, v, intro = found
                    banned.add(v["id"]); this_video.add(v["id"])
                    selected.append((source.name, v["id"]))
                    kr = source.credit(v)
                    if kr not in credits:
                        credits.append(kr)
                    media.append(intro)
                    continue
            for source in sources:
                if art and not getattr(source, "art_support", False):   # paintings: Commons, Wikipedia, museums
                    continue
                if not art and getattr(source, "only_art", False):
                    continue
                candidates = find(source, query, art) or []
                if art:
                    if not candidates and _shorten(query):
                        candidates = find(source, _shorten(query), True) or []
                else:
                    if not candidates and _shorten(query) and source.name == "commons":
                        candidates = find(source, _shorten(query)) or []
                    # Commons files are often named by their scientific name ("Ziphius cavirostris"): with the common name
                    # a living thing that wasn't found is searched again with the scientific name in the scenes' drawing field
                    if not candidates and source.name in ("commons", "inaturalist"):
                        for latin, key in taxa:
                            if (key and key in query.lower()) or len(taxa) == 1:
                                candidates = find(source, latin) or []
                                if candidates:
                                    break
                photo = path = None
                for candidate in candidates:                       # if it comes out black-and-white/dark, try the next one
                    try:
                        path = source.download(candidate)
                        photo = candidate
                        break
                    except (MediaError, requests.RequestException) as e:
                        log.info("Image skipped (%s, %s): %s", query, candidate.get("id"), e)
                if photo is None:
                    continue
                banned.add(photo["id"])
                this_video.add(photo["id"])
                selected.append((source.name, photo["id"]))
                kr = source.credit(photo)
                if kr not in credits:
                    credits.append(kr)
                intro = {"file": os.path.basename(path), "source": source.name, "id": photo["id"],
                         "credit": photo["photographer"], "alt": photo.get("alt", "")[:120]}
                media.append(intro)
                pool.append((query, intro, kr))
                break
            else:
                log.info("No image found for '%s'", query)
        if media:
            s["media"] = media
        elif s.get("media"):
            s.pop("media")
    # A scene with no image found doesn't get another photo of this video (the same image must not appear twice): the scene's sentence
    # is appended to the neighbouring shot (worker → templates.merge_empty_scenes).
    return selected, credits


PHOTO_TEMPLATE = {"photo_hero", "photo_card", "photo_split", "period_art"}


def pick_music(folder, mood, seed):
    """Picks a track that fits the mood (the same video always gets the same track). Returns: (path, credit) or (None, None)."""
    candidates = []
    for r in [mood] + [x for x in MUSIC_MOODS if x != mood]:      # if that mood is empty, use the others
        k = os.path.join(folder, r)
        if os.path.isdir(k):
            candidates = sorted(f for f in os.listdir(k) if f.lower().endswith(MUSIC_EXT))
            if candidates:
                folder_r = k
                break
    if not candidates:
        return None, None
    file = candidates[int(hashlib.sha1(str(seed).encode()).hexdigest(), 16) % len(candidates)]
    path = os.path.join(folder_r, file)
    credit_path = os.path.splitext(path)[0] + ".txt"
    credit = None
    if os.path.exists(credit_path):
        with open(credit_path, encoding="utf-8", errors="replace") as fh:
            credit = fh.read().strip()[:500] or None
    return path, credit


def music_library(folder):
    """How many tracks each mood has: {mood: count}."""
    return {r: len([f for f in os.listdir(os.path.join(folder, r)) if f.lower().endswith(MUSIC_EXT)])
            if os.path.isdir(os.path.join(folder, r)) else 0 for r in MUSIC_MOODS}


def add_description_credit(description, credits, music_credit):
    """Appends the attribution lines to the end of the description (above the tag line)."""
    ek = []
    if credits:
        ek.append("Images:\n" + "\n".join("• " + k for k in credits[:12]))
    if music_credit:
        ek.append("Music: " + music_credit)
    if not ek:
        return description
    # keep the hashtag line at the very end
    lines = (description or "").rstrip().split("\n")
    label = lines.pop() if lines and lines[-1].startswith("#") else None
    body = "\n".join(lines).rstrip()
    # if the visual plan was rebuilt the old attribution section is removed and a new one written (no duplicates)
    body = re.split(r"\n\n(?:Images:|Music: )", body)[0].rstrip()
    text = body + "\n\n" + "\n".join(ek)
    return (text + ("\n\n" + label if label else ""))[:4900]
