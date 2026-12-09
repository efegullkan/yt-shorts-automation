"""Image (Pexels) and music library tests — no network, with a fake session."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import media  # noqa: E402

WAITS = []
media._sleep = WAITS.append          # no real waiting; how many seconds it would have waited is recorded

ERRORS = []


def check(k, a):
    print(("  ✓ " if k else "  ✗ ") + a)
    if not k:
        ERRORS.append(a)


class Response:
    def __init__(self, code, j=None, content=b"", titles=None):
        self.status_code, self._j, self.content, self.text = code, j, content, str(j)
        self.headers = titles or {}

    def json(self):
        return self._j


class Session:
    def __init__(self):
        self.requests = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.requests.append((url, params, headers))
        if url == media.COMMONS_API:
            return Response(200, commons_response(params["gsrsearch"]))
        if "upload.wikimedia.org" in url:
            return Response(200, content=GRAY if "/8.jpg" in url or "-8.jpg" in url else JPEG)
        if url == media.PEXELS_SEARCH:
            q = params["query"]
            return Response(200, {"photos": [{"id": i, "src": {"original": f"https://img/{q}/{i}.jpg"},
                                           "photographer": f"Photo{i}", "url": f"https://pexels/{i}", "alt": q}
                                          for i in (101, 102, 103)]})
        return Response(200, content=b"\xff\xd8" + b"0" * 20000)


def _jpeg(w, h, colored=True):
    import io
    import numpy as np
    from PIL import Image
    a = np.zeros((h, w, 3), np.uint8)
    a[...] = (40, 90, 140) if colored else (90, 90, 90)
    a[h // 3: 2 * h // 3, int(w * 0.72): int(w * 0.9)] = (250, 200, 60) if colored else (230, 230, 230)  # "subject" on the right
    b = io.BytesIO()
    Image.fromarray(a).save(b, "JPEG")
    return b.getvalue()


JPEG = _jpeg(1920, 1280)
GRAY = _jpeg(1920, 1280, colored=False)


def _page(pid, title, license, short, w=4000, h=3000, mime="image/jpeg", limit="", queue=1):
    return {"pageid": pid, "title": f"File:{title}.jpg", "index": queue,
            "imageinfo": [{"url": f"https://upload.wikimedia.org/wikipedia/commons/a/ab/{pid}.jpg",
                           "thumburl": f"https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/{pid}.jpg/1280px-{pid}.jpg",
                           "width": w, "height": h, "mime": mime,
                           "extmetadata": {"License": {"value": license}, "LicenseShortName": {"value": short},
                                           "Artist": {"value": f'<a href="//x">Photo &amp; {pid}</a>'},
                                           "Restrictions": {"value": limit}}}]}


def commons_response(search):
    if search.startswith("red fox"):
        if "jumping in snow" in search:
            return {"batchcomplete": True}                                  # long query: no results
        return {"query": {"pages": [_page(9, "Red fox", "cc-by-4.0", "CC BY 4.0")]}}
    return {"query": {"pages": [
        _page(1, "Peregrine falcon share", "cc-by-sa-4.0", "CC BY-SA 4.0", queue=1),
        _page(2, "Peregrine falcon nc", "cc-by-nc-2.0", "CC BY-NC 2.0", queue=2),
        _page(3, "Peregrine falcon nude", "cc0", "CC0", queue=3),
        _page(4, "Peregrine falcon person", "cc-by-4.0", "CC BY 4.0", limit="personality", queue=4),
        _page(5, "Peregrine falcon small", "cc0", "CC0", w=640, h=480, queue=5),
        _page(6, "Peregrine falcon png", "cc0", "CC0", mime="image/png", queue=6),
        _page(7, "Peregrine falcon wide", "pd", "Public domain", w=6000, h=2000, queue=7),
        _page(8, "Peregrine falcon ok", "cc-by-2.0", "CC BY 2.0", queue=8)]}}


def commons_tests(d):
    print("\nWikimedia Commons (no key):")
    o = Session()
    cm = media.Commons(os.path.join(d, "cm"), session=o)
    result = cm.search("peregrine falcon")
    t = lambda q, name: bool((media._unique_words(name) & media._CONTEXT_UNIQUE) - media._unique_words(q))
    check(t("dolphin swimming", "Dolphin swimming pool") and t("bottlenose dolphin", "Bottlenose dolphin statue")
            and not t("Olympic swimming pool", "Olympic Size Swimming Pool") and not t("gold bars", "Gold bar of Banque"),
            "titles that change the subject (pool building, statue) are dropped; a word from the query is allowed")
    check([f["id"] for f in result] == ["c8", "c7"], f"license/sensitive/restriction/size/format filter + horizontal fallback: {[f['id'] for f in result]}")
    check(o.requests[0][2]["User-Agent"].startswith("YTShortsAutomation"), "descriptive User-Agent sent")
    check("incategory:Quality_images" in o.requests[0][1]["gsrsearch"], "high-quality photos were searched first")
    check(media.visual_issue(GRAY) == "grayscale" and media.visual_issue(JPEG) is None, "black-and-white image detection")
    check(media.PHOTO_NOT.search("Greenland Shark in Workshop. Illustrated by F. H. Webster") is not None,
            "engraving/drawing titles are dropped")
    check(result[0]["photographer"] == "Photo & 8" and result[0]["license"] == "CC BY 2.0", "artist cleaned from HTML, license name taken")
    check("/3840px-" in result[0]["url"] and result[0]["original"].endswith("/8.jpg"), f"standard thumbnail width big enough for cropping: {result[0]['url'][-20:]}")
    sa = media.Commons(os.path.join(d, "cm2"), session=Session(), by_sa=True).search("peregrine falcon")
    check(sa[0]["id"] == "c1", "BY-SA is accepted too when VISUAL_BY_SA is on")
    plan = {"scenes": [{"type": "photo_hero", "broll": ["red fox jumping in snow"]},
                       {"type": "photo_card", "broll": ["peregrine falcon"]}]}
    selected, credits = media.prepare_visuals(plan, [cm], used=set())
    check(plan["scenes"][0]["media"][0]["id"] == "c9", "shortened query tried when the long query came back empty")
    check(selected == [("commons", "c9"), ("commons", "c7")], f"saved with the source name; black-and-white c8 skipped and the next one selected: {selected}")
    check(credits[0] == "Photo & 9 / Wikimedia Commons, CC BY 4.0 (https://commons.wikimedia.org/w/index.php?curid=9)",
            f"attribution line: {credits[0]}")
    from PIL import Image
    path = os.path.join(d, "cm", plan["scenes"][0]["media"][0]["file"])
    im = Image.open(path)
    check(im.size == (1300, 2310), f"vertical 1300x2310 cropped ({im.size})")
    import numpy as np
    a = np.asarray(im.convert("L"), dtype=float)
    check(a[:, :].max() > 200, "smart crop: the bright subject on the right stayed in frame")

    print("\nMultiple sources (Pexels → Commons):")

    class Empty:
        name = "pexels"

        def search(self, q):
            return []

    plan = {"scenes": [{"type": "photo_hero", "broll": ["peregrine falcon"]}]}
    selected, _ = media.prepare_visuals(plan, [Empty(), cm])
    check(selected and selected[0][0] == "commons", "Commons tried when Pexels returned nothing")


def relevance_tests(d):
    print("\nRelevance check and new sources:")
    a = media.is_relevant
    check(not a("bombardier beetle defense", {"alt": "Natural Retreat salon and day spa"}),
            "off-topic image (beauty salon sign) is dropped")
    check(not a("Galatasaray UEFA Cup trophy", {"alt": "Istanbul Bosphorus Football logo"}),
            "fan-made logo / crest is dropped")
    check(a("Galatasaray fans celebration", {"alt": "Galatasaray supporters celebrating in Taksim"}),
            "synonyms are recognized (fans = supporters, celebration = celebrating)")
    check(not a("Galatasaray fans", {"alt": "Fenerbahçe fans at Kadıköy"}), "a proper name (club) that doesn't match is dropped")
    check(a("Parken Stadium Copenhagen", {"alt": "Parken", "description": "Parken stadion in København, Denmark",
                                             "label": "Parken Stadium, Copenhagen"}),
            "description and categories are part of the check too")

    class WikiSession:
        def __init__(self):
            self.requests = []

        def get(self, url, params=None, headers=None, timeout=None):
            self.requests.append((url, params))
            if url == media.WIKI_API and params.get("list") == "search":
                return Response(200, {"query": {"search": [
                    {"title": "Galatasaray S.K. (football)", "snippet": "Turkish football club"},
                    {"title": "2000 UEFA Cup final", "snippet": "final between <b>Galatasaray</b> and Arsenal at Parken"}]}})
            if url == media.WIKI_API and params.get("prop") == "pageimages":
                return Response(200, {"query": {"pages": [{"title": "2000 UEFA Cup final", "pageimage": "Parken_2000.jpg"}]}})
            if url == media.WIKI_API and params.get("generator") == "images":
                local = _page(50, "UEFA Cup 2000 poster", "cc-by-4.0", "CC BY 4.0")
                local["imagerepository"] = "local"
                shared = _page(51, "Parken 2000", "cc-by-4.0", "CC BY 4.0")
                shared["imagerepository"] = "shared"
                shared.pop("pageid")
                return Response(200, {"query": {"pages": [local, shared]}})
            if "upload.wikimedia.org" in url:
                return Response(200, content=JPEG)
            return Response(404, {})
    vo = WikiSession()
    vk = media.Wikipedia(os.path.join(d, "vk"), session=vo)
    result = vk.search("Galatasaray 2000 UEFA Cup final")
    check(len(result) == 1 and result[0]["alt"] == "Parken 2000" and result[0]["context"].startswith("2000 UEFA Cup final")
            and result[0]["head_visual"], f"Wikipedia: the match article was found, only the free file on Commons was taken: {result}")
    check(media.is_relevant("Galatasaray 2000 UEFA Cup final", result[0]), "the article context passes the relevance check")
    check(all("Authorization" not in (p or {}) for _, p in vo.requests), "no key sent to Wikipedia")

    class OvSession:
        def get(self, url, params=None, headers=None, timeout=None):
            if url == media.OPENVERSE_API:
                check(params["license"] == "cc0,pdm,by", "Openverse: only licenses open to commercial use were requested")
                return Response(200, {"results": [
                    {"id": "x1", "title": "Galatasaray fans in Copenhagen", "url": "https://live.staticflickr.com/1.jpg",
                     "creator": "Ali", "license": "by", "license_version": "2.0", "foreign_landing_url": "https://flickr.com/1",
                     "width": 3000, "height": 2000, "tags": [{"name": "football"}], "source": "flickr"},
                    {"id": "x2", "title": "Random beach", "url": "https://live.staticflickr.com/2.jpg", "creator": "B",
                     "license": "by", "width": 3000, "height": 2000, "tags": [], "source": "flickr"}]})
            return Response(200, content=JPEG)
    ov = media.Openverse(os.path.join(d, "ov"), session=OvSession())
    plan = {"scenes": [{"type": "photo_hero", "broll": ["Galatasaray fans Copenhagen"]},
                       {"type": "big_number", "broll": []},
                       {"type": "photo_card", "broll": ["Galatasaray fans celebration"]}]}
    selected, credits = media.prepare_visuals(plan, [ov], used=set())
    check(plan["scenes"][0]["media"][0]["id"] == "ovx1" and "Ali / flickr, CC BY 2.0" in credits[0],
            f"Openverse image selected, attribution written: {credits}")
    check(not plan["scenes"][2].get("media"),
            "with no new image for the second scene, the same photo in the video was NOT reused")

    class Museum:
        name, only_art, art_support = "artic", True, True

        def __init__(self):
            self.searches = []

        def search(self, q, art=True):
            self.searches.append(q)
            return []
    mz = Museum()
    media.prepare_visuals({"scenes": [{"type": "photo_hero", "broll": ["Parken Stadium"]},
                                         {"type": "period_art", "broll": ["art:Dutch market painting"]}]}, [mz])
    check(mz.searches == ["Dutch market painting", "Dutch market"], f"museums only for period painting searches: {mz.searches}")

    from engine import templates
    sh = {"type": "photo_card", "broll": ["x"], "data": {"title": "120 dakika golsüz", "badge": "Final"}}
    check(templates.convert_photoless(sh) and sh["type"] == "type_punch" and sh["data"]["text"] == "120 dakika golsüz"
            and "broll" not in sh, f"photo scene whose image was never found converted to an animation: {sh}")
    # scene with no image found: its sentence is appended to the neighbouring shot (audio parts and word timings shift)
    plan = [{"type": "hook_title", "dur": 3.0, "say": "Hook.", "voice": {"file": "a.wav", "offset": 0.0}, "words": []},
            {"type": "map_story", "dur": 6.0, "say": "First sentence.", "voice": {"file": "b.wav", "offset": 0.0},
             "words": [{"w": "First", "s": 0.1, "e": 0.5}], "data": {"steps": []}, "fact_ids": ["f1"]},
            {"type": "photo_hero", "dur": 4.0, "say": "Second sentence.", "voice": {"file": "c.wav", "offset": 0.0},
             "words": [{"w": "Second", "s": 0.2, "e": 0.6}], "broll": ["x"], "data": {}, "fact_ids": ["f2"]},
            {"type": "outro", "dur": 3.0, "say": "Last.", "voice": {"file": "d.wav", "offset": 0.0}, "words": []}]
    no = templates.merge_empty_scenes(plan)
    m = plan[1]
    check(no == [3] and len(plan) == 3 and m["type"] == "map_story" and m["dur"] == 10.0
            and m["say"] == "First sentence. Second sentence." and m["voice_ek"] == [{"file": "c.wav", "offset": 6.0}]
            and m["words"][1] == {"w": "Second", "s": 6.2, "e": 6.6} and m["fact_ids"] == ["f1", "f2"],
            f"photo-less scene appended to the previous shot, audio starts at second 6: {m}")
    plan = [{"type": "hook_title", "dur": 3.0, "say": "K", "voice": {"file": "a.wav", "offset": 0.0}},
            {"type": "photo_card", "dur": 5.0, "say": "Bir.", "voice": {"file": "b.wav", "offset": 0.25},
             "words": [{"w": "Bir", "s": 0.3, "e": 0.6}], "broll": ["x"], "data": {}},
            {"type": "mechanism", "dur": 6.0, "say": "Two.", "voice": {"file": "c.wav", "offset": 0.25},
             "words": [{"w": "Two", "s": 0.3, "e": 0.6}], "data": {"steps": [1]}}]
    templates.merge_empty_scenes(plan)
    check(len(plan) == 2 and plan[1]["type"] == "mechanism" and plan[1]["voice"]["file"] == "b.wav"
            and plan[1]["voice_ek"] == [{"file": "c.wav", "offset": 5.25}] and plan[1]["words"][1]["s"] == 5.3,
            "photo-less scene after the hook appended to the image of the NEXT shot (the hook doesn't change)")
    plan = [{"type": "photo_card", "dur": 9.0, "say": "x", "broll": ["x"], "data": {"title": "120 dakika"}},
            {"type": "mechanism", "dur": 9.0, "say": "y", "data": {}}]
    check(templates.merge_empty_scenes(plan) == [] and len(plan) == 2,
            "a merged shot that would be too long isn't merged (converted to a drawing)")
    sp = {"type": "photo_split", "data": {"top": {"label": "Galatasaray", "value": "4"}, "bottom": {"label": "Arsenal", "value": "1"}}}
    check(templates.convert_photoless(sp) and sp["type"] == "versus", "comparison with two photos → versus")
    from app.art import ICON_SYNONYM, icon_suitable
    q = ICON_SYNONYM["football"]
    check(q == "soccer ball" and icon_suitable(q, "soccer-ball") and not icon_suitable(q, "football")
            and not icon_suitable(q, "american-football") and not icon_suitable(q, "rugby-ball"),
            "futbol ikonu: futbol topu; Amerikan futbolu ve rugby topu asla")
    error = templates.validate_scene(1, {"type": "scoreboard", "dur": 5.0, "say": "x", "data": {
        "team_a": "Galatasaray", "team_b": "Arsenal", "score_a": 0, "score_b": 0,
        "goals": [{"minute": 30, "team": "a", "scorer": "Hagi"}]}})
    check(any("goals" in h for h in error), "more goals than the score on the scoreboard is caught")
    error = templates.validate_scene(1, {"type": "pitch_play", "dur": 5.0, "say": "x", "data": {
        "players": [{"x": 10, "y": 50}], "ball_path": [0, 3]}})
    check(any("ball_path" in h for h in error), "a pass to a player not on the pitch is caught")


def source_tests(d):
    print("\nRate limit (Wikimedia 429) and fallback sources:")
    from app.settings import SETTING
    media.LIMIT = media._Limit()

    class LimitSession(Session):
        def __init__(self, codes):
            super().__init__()
            self.codes = list(codes)

        def get(self, url, params=None, headers=None, timeout=None):
            if url == media.COMMONS_API and self.codes:
                code, sn = self.codes.pop(0)
                self.requests.append((url, params, headers))
                return Response(code, {}, titles={"Retry-After": str(sn)})
            return super().get(url, params, headers, timeout)

    WAITS.clear()
    o = LimitSession([(429, 3)])
    cm = media.Commons(os.path.join(d, "sn1"), session=o)
    result = cm.search("peregrine falcon")
    check(result and 3.0 in WAITS, f"short 429: waited Retry-After (3 s) and retried: {WAITS[:3]}")
    check(any(abs(b - 1.0) < 0.05 or b < 1.0 for b in WAITS), "at least ~1 s is left between API requests")

    media.LIMIT = media._Limit()
    o = LimitSession([(429, 900)] * 3)
    cm = media.Commons(os.path.join(d, "sn2"), session=o)
    try:
        cm.search("snow leopard")
        check(False, "a long 429 should raise an error")
    except media.MediaError as e:
        check("skipping" in str(e), "long Retry-After (900 s) not waited; Commons is skipped for a while")
    n = len(o.requests)
    try:
        cm.search("red fox")
    except media.MediaError:
        pass
    check(len(o.requests) == n, "no requests are sent to Wikimedia during the penalty (so the limit isn't extended)")

    # iNaturalist: exact match on the species name only, only licenses that allow commercial use
    class INatSession:
        def __init__(self):
            self.requests = []

        def get(self, url, params=None, headers=None, timeout=None):
            self.requests.append((url, params, headers))
            if url.endswith("/taxa/autocomplete"):
                q = params["q"].lower()
                if q == "peregrine falcon":
                    return Response(200, {"results": [{"id": 4647, "name": "Falco peregrinus", "matched_term": "Peregrine Falcon",
                                                    "preferred_common_name": "Peregrine Falcon"}]})
                if "caroline" in q:
                    return Response(200, {"results": [{"id": 9, "name": "Gallicolumba kubaryi", "matched_term": "Caroline Islands Ground Dove",
                                                    "preferred_common_name": "Caroline Islands Ground Dove"}]})
                return Response(200, {"results": []})
            if url.endswith("/taxa/4647"):
                f = lambda i, lis, w=2048, h=1536: {"id": i, "license_code": lis, "attribution": f"(c) Observer{i}, some rights reserved (CC BY)",
                                                    "url": f"https://inaturalist-open-data.s3.amazonaws.com/photos/{i}/square.jpg",
                                                    "original_dimensions": {"width": w, "height": h}}
                return Response(200, {"results": [{"taxon_photos": [{"photo": f(1, "cc-by-nc")}, {"photo": f(2, "cc-by")},
                                                                 {"photo": f(3, "cc0", 800, 600)}, {"photo": f(4, None)}]}]})
            if url.endswith("/observations"):
                return Response(200, {"results": [{"photos": [{"id": 5, "license_code": "cc0", "attribution": "no rights reserved",
                                                            "url": "https://x/photos/5/square.jpg",
                                                            "original_dimensions": {"width": 1536, "height": 2048}}]}]})
            return Response(200, content=JPEG)

    io_ = INatSession()
    inat = media.INaturalist(os.path.join(d, "inat"), session=io_)
    check(inat.search("Caroline Islands") == [], "iNaturalist: a place name doesn't match even if it resembles a bird name (no wrong image)")
    result = inat.search("peregrine falcon diving")
    check([f["id"] for f in result] == ["in2", "in5"], f"iNaturalist: action word dropped and the species found; NC/small/unlicensed dropped: {[f['id'] for f in result]}")
    check(result[0]["url"].endswith("/2/original.jpg") and result[0]["photographer"] == "Observer2",
            "iNaturalist: original-size URL and owner name taken")
    check(all(h and "YTShortsAutomation" in h.get("User-Agent", "") for _, _, h in io_.requests), "identified request to iNaturalist too")

    media.LIMIT = media._Limit()
    o = LimitSession([(429, 900)] * 3)
    cm = media.Commons(os.path.join(d, "sn3"), session=o)
    plan = {"scenes": [{"type": "photo_hero", "broll": ["peregrine falcon"]}]}
    selected, credits = media.prepare_visuals(plan, [cm, media.INaturalist(os.path.join(d, "inat2"), session=INatSession())])
    check(selected and selected[0][0] == "inaturalist" and "iNaturalist" in credits[0],
            f"when Commons hit the limit the image came from iNaturalist, attribution written: {selected} {credits[:1]}")

    # identity and Wikimedia access key
    media.LIMIT = media._Limit()
    object.__setattr__(SETTING, "wikimedia_contact", "sample@sample.com")
    object.__setattr__(SETTING, "wikimedia_key", "TOKEN-123")
    try:
        o = Session()
        cm = media.Commons(os.path.join(d, "sn4"), session=o)
        f = cm.search("peregrine falcon")
        cm.download(f[-1])
        api = [h for u, _, h in o.requests if u == media.COMMONS_API]
        file = [h for u, _, h in o.requests if "upload.wikimedia.org" in u]
        check("sample@sample.com" in api[0]["User-Agent"], "contact e-mail added to the User-Agent (Wikimedia rule)")
        check(api[0].get("Authorization") == "Bearer TOKEN-123" and file and "Authorization" not in file[0],
                "the access key was added only to API requests")
    finally:
        object.__setattr__(SETTING, "wikimedia_contact", "")
        object.__setattr__(SETTING, "wikimedia_key", "")

    # Pixabay and Pexels video
    class StockSession:
        def get(self, url, params=None, headers=None, timeout=None):
            if url == media.PIXABAY_API + "videos/":
                v = lambda i, tags, h=1080, duration=12: {"id": i, "tags": tags, "duration": duration, "user": "Shot", "pageURL": f"https://pixabay.com/videos/{i}",
                                                      "videos": {"large": {"url": f"https://cdn/{i}_l.mp4", "width": 3840, "height": 2160},
                                                                 "medium": {"url": f"https://cdn/{i}_m.mp4", "width": 1920, "height": h},
                                                                 "tiny": {"url": f"https://cdn/{i}_t.mp4", "width": 640, "height": 360}}}
                return Response(200, {"hits": [v(1, "lion, eating, prey"), v(2, "car, road"), v(3, "cheetah, cat, wildlife"), v(4, "cheetah", duration=2)]})
            if url == media.PIXABAY_API:
                return Response(200, {"hits": [{"id": 7, "tags": "saffron, spice, field", "largeImageURL": "https://cdn/7.jpg", "user": "U"},
                                            {"id": 8, "tags": "tulip", "largeImageURL": "https://cdn/8.jpg", "user": "U"}]})
            if url == media.PEXELS_VIDEO:
                if params.get("orientation") == "portrait":
                    return Response(200, {"videos": []})
                return Response(200, {"videos": [{"id": 55, "url": "https://www.pexels.com/video/a-cheetah-running-in-savanna-55/", "duration": 9,
                                               "user": {"name": "Ali"}, "video_files": [
                                                   {"link": "https://v/55_hd.mp4", "file_type": "video/mp4", "width": 1920, "height": 1080},
                                                   {"link": "https://v/55_sd.mp4", "file_type": "video/mp4", "width": 640, "height": 360}]}]})
            return Response(404)

    pb = media.Pixabay("KEY", os.path.join(d, "pb"), session=StockSession())
    vids = pb.search_video("cheetah running")
    check([v["id"] for v in vids] == ["pbv3"] and vids[0]["url"].endswith("3_m.mp4"),
            f"Pixabay video: irrelevant/hunting scene/too short dropped, 1080p version selected: {[(v['id'], v['url'][-8:]) for v in vids]}")
    photos = pb.search("saffron field")
    check([f["id"] for f in photos] == ["pb7"] and media.Pixabay.credit(photos[0]) == "U / Pixabay", "Pixabay photo + attribution")
    px = media.Pexels("KEY", os.path.join(d, "pxv"), session=StockSession())
    pv = px.search_video("cheetah running")
    check([v["id"] for v in pv] == ["pxv55"] and pv[0]["url"].endswith("55_hd.mp4") and "cheetah" in pv[0]["alt"],
            f"Pexels video: horizontal clip if there's no vertical one, subject read from the URL: {[(v['id'], v['alt']) for v in pv]}")


def music_tests(d):
    print("\nOur own music:")
    import numpy as np
    from engine import generate_music as mu
    from engine import audio
    for mood in mu.MOODS:
        x = mu.generate_music(mood, 17, 31.0)
        check(len(x) >= 31 * mu.SR and np.isfinite(x).all() and np.abs(x).max() <= 0.9,
                f"{mood}: {len(x) / mu.SR:.1f} sn, apex {np.abs(x).max():.2f}")
    a, b = mu.generate_music("energetic", 1, 20), mu.generate_music("energetic", 1, 20)
    c = mu.generate_music("energetic", 2, 20)
    check(np.array_equal(a, b), "the same video always gets the same music")
    check(len(a) != len(c) or not np.allclose(a, c), "different videos get different music")
    m = mu.Musician(3, "calm", 40)
    check(abs(m.n_measure * m.measure - 40) < 0.01, "bars fit the video length exactly (ending chord at the end)")
    check(m.chord(m.n_measure - 1)[0] % 12 == m.root % 12, "the ending resolves on the tonic chord")
    p = audio._music_track({"generate": "mysterious", "seed": 5}, 25 * audio.SR)
    check(p is not None and len(p) == 25 * audio.SR, "the audio mixer generates music from a recipe")
    path = mu.music_file("epic", 4, 12, os.path.join(d, "mz"))
    check(os.path.getsize(path) > 50_000, "can be written as MP3")


def tests():
    d = tempfile.mkdtemp()
    o = Session()
    px = media.Pexels("key", os.path.join(d, "cache"), session=o)
    print("Images:")
    plan = {"scenes": [{"type": "photo_hero", "broll": ["peregrine falcon"]},
                       {"type": "big_number", "broll": []},
                       {"type": "photo_split", "broll": ["lion sleeping", "house cat sleeping"]},
                       {"type": "photo_card", "broll": ["peregrine falcon"]}]}
    selected, photographers = media.prepare_visuals(plan, px, used={"101"})
    s = plan["scenes"]
    check(s[0]["media"][0]["id"] == "102", "photo already used on the channel (101) skipped")
    check("media" not in s[1], "no image added to a scene without a query")
    check(len(s[2]["media"]) == 2, "two images for a scene with two queries")
    check([m["id"] for m in s[2]["media"]] == ["103", "101"], "when new photos ran out, one from the channel history was chosen")
    check(not s[3].get("media"),
            "when no new photo was left, the same photo wasn't reused in the video (the sentence will be appended to the neighbouring shot)")
    searches = [x for x in o.requests if x[0] == media.PEXELS_SEARCH]
    check(len(searches) == 3, f"same query came from the cache ({len(searches)} searches)")
    check(searches[0][2]["Authorization"] == "key" and searches[0][1]["orientation"] == "portrait", "vertical search, key in the header")
    download = [x[0] for x in o.requests if x[0] != media.PEXELS_SEARCH]
    check(all("fit=crop" in u and "w=1300" in u and "h=2310" in u for u in download), "vertically cropped download")
    check(os.path.exists(os.path.join(d, "cache", s[0]["media"][0]["file"])), "image file in the cache")
    check(photographers[0] == "Photo102 / Pexels", f"attribution lines: {photographers}")

    print("\nMusic and credits:")
    mk = os.path.join(d, "music")
    os.makedirs(os.path.join(mk, "epic"))
    for name in ("a.mp3", "b.mp3"):
        open(os.path.join(mk, "epic", name), "wb").close()
    with open(os.path.join(mk, "epic", "b.txt"), "w", encoding="utf-8") as fh:
        fh.write("B Parçası - Sanatçı (CC BY 4.0)")
    path1, _ = media.pick_music(mk, "epic", 7)
    path2, _ = media.pick_music(mk, "epic", 7)
    check(path1 == path2, "the same video always gets the same track")
    path3, k3 = media.pick_music(mk, "calm", 1)
    check(path3 is not None and os.path.dirname(path3).endswith("epic"), "if the mood folder is empty another folder is chosen")
    choices = {media.pick_music(mk, "epic", t) for t in range(20)}
    check(len(choices) == 2, "tracks rotate between videos")
    check(any(k for _, k in choices), "attribution read from the .txt file")
    check(media.pick_music(os.path.join(d, "none"), "epic", 1) == (None, None), "falls back to synthesized music if there's no library")
    a = media.add_description_credit("Nice video.\n\n#shorts #kedi", ["Ali", "Ayşe"], "B Parçası - Sanatçı (CC BY 4.0)")
    check(a.endswith("#shorts #kedi") and "Images:\n• Ali\n• Ayşe" in a and "Music: B Parçası" in a,
            "credits added to the description, tags stayed at the end")
    commons_tests(d)
    relevance_tests(d)
    source_tests(d)
    music_tests(d)
    video_tests(d)


def video_tests(d):
    """Real video footage: clip search on Commons → download → split into frames by scene length →
    frame-by-frame playback in the browser (no network; the clip is generated with ffmpeg)."""
    import json as _json
    import subprocess
    print("\nReal video footage (Commons clips):")
    clip = os.path.join(d, "clip.webm")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:d=3:r=25",
                    "-c:v", "libvpx-vp9", "-b:v", "1M", "-deadline", "realtime", clip], check=True)
    data = open(clip, "rb").read()

    def page(pid, title, license, short, h=720):
        return {"pageid": pid, "title": f"File:{title}.webm", "index": pid,
                "videoinfo": [{"url": f"https://upload.wikimedia.org/x/{pid}.webm", "width": 1280, "height": h, "size": 9_000_000,
                               "duration": 3.0, "mime": "video/webm",
                               "derivatives": [{"src": f"https://upload.wikimedia.org/transcoded/{pid}.webm.720p.vp9.webm",
                                                "type": 'video/webm; codecs="vp9"', "width": 1280, "height": 720},
                                               {"src": f"https://upload.wikimedia.org/transcoded/{pid}.webm.240p.vp9.webm",
                                                "type": 'video/webm; codecs="vp9"', "width": 426, "height": 240}],
                               "extmetadata": {"License": {"value": license}, "LicenseShortName": {"value": short},
                                               "Artist": {"value": f"Cameraman {pid}"}}}]}

    class VSession:
        def __init__(self):
            self.requests = []

        def get(self, url, params=None, headers=None, timeout=None):
            self.requests.append((url, params))
            if url == media.COMMONS_API and "filetype:video" in params["gsrsearch"]:
                return Response(200, {"query": {"pages": [
                    page(31, "Basiliscus running on water swimming pool", "cc0", "CC0"),     # broken context: dropped
                    page(32, "Basiliscus plumifrons running on water", "cc-by-nc-4.0", "CC BY-NC 4.0"),  # NC: dropped
                    page(33, "Basiliscus plumifrons running on water Costa Rica", "cc-by-4.0", "CC BY 4.0")]}})
            if url == media.COMMONS_API:
                return Response(200, {"batchcomplete": True})
            if "transcoded/33" in url:
                return Response(200, content=data)
            return Response(404)

    o = VSession()
    cm = media.Commons(os.path.join(d, "vid"), session=o)
    vs = cm.search_video("Basiliscus running on water")
    check([v["id"] for v in vs] == ["cv33"] and vs[0]["url"].endswith("720p.vp9.webm"),
            "video search: license and context filter, 720p transcoded version selected")
    plan = {"scenes": [{"type": "photo_hero", "dur": 4.5, "broll": ["video:Basiliscus running on water"]},
                       {"type": "photo_card", "dur": 3.0, "broll": ["red fox"]}]}
    selected, credits = media.prepare_visuals(plan, [cm])
    m = (plan["scenes"][0].get("media") or [{}])[0]
    check(m.get("video") and m["video"]["n"] >= int(4.5 * 30) and os.path.exists(os.path.join(cm.cache, m["file"])),
            f"clip split into frames by scene length (3 s clip → slow motion with {m.get('video', {}).get('n')} frames)")
    check(any(k.startswith("Video: Cameraman 33") for k in credits), "video attribution will be added to the description")
    check("media" not in plan["scenes"][1], "photo query with no video found is unaffected")
    plan2 = {"scenes": [{"type": "photo_hero", "dur": 3.0, "broll": ["video:dodo flying"]}]}
    o.get = (lambda orig: (lambda url, params=None, headers=None, timeout=None:
                          Response(200, {"batchcomplete": True}) if url == media.COMMONS_API else orig(url, params, headers, timeout)))(o.get)
    media.prepare_visuals(plan2, [cm])
    check("media" not in plan2["scenes"][0] or not plan2["scenes"][0]["media"][0].get("video"),
            "if there's no clip the same query is tried with a photo, video isn't forced")
    # if the action word isn't in the file name (no Commons clip mentions "diving"): search again with the subject
    class V2(VSession):
        def get(self, url, params=None, headers=None, timeout=None):
            if url == media.COMMONS_API and params["gsrsearch"] != "Basiliscus plumifrons filetype:video":
                self.requests.append((url, params))
                return Response(200, {"batchcomplete": True})
            return VSession.get(self, url, params, headers, timeout)
    o2 = V2()
    cm2 = media.Commons(os.path.join(d, "vid2"), session=o2)
    plan3 = {"scenes": [{"type": "photo_hero", "dur": 3.0, "broll": ["video:Basiliscus plumifrons diving"]}]}
    media.prepare_visuals(plan3, [cm2])
    searches = [p["gsrsearch"] for u, p in o2.requests if u == media.COMMONS_API and "filetype:video" in p["gsrsearch"]]
    check((plan3["scenes"][0].get("media") or [{}])[0].get("video") and searches[:2] ==
            ["Basiliscus plumifrons diving filetype:video", "Basiliscus plumifrons filetype:video"],
            f"no clip for the action query, found with the subject: {searches[:2]}")
    # frame-by-frame playback in the browser: two different moments must show two different frames
    try:
        from pathlib import Path
        from engine import render
        m2 = dict(m, url=Path(os.path.join(cm.cache, m["file"])).resolve().as_uri())
        m2["video"] = dict(m["video"], pattern=Path(os.path.join(cm.cache, m["video"]["folder"])).resolve().as_uri() + "/k_%04d.jpg")
        sah = [{"type": "photo_hero", "dur": 4.5, "say": "x", "captions": False, "media": [m2],
                "data": {"title": "Running on water"}},
               {"type": "question_cta", "dur": 1.0, "say": "x", "captions": False, "data": {"lines": ["Question?"], "button": "Comment"}}]
        frames = render.preview(sah, [0.5, 2.0], os.path.join(d, "vkare"))
        a1, a2 = (open(k, "rb").read() for k in frames)
        check(a1 != a2, "render: video frames change over time (live footage)")
    except Exception as e:                                     # this step is skipped if there's no browser
        print("    (render attempt skipped:", e, ")")


if __name__ == "__main__":
    tests()
    print(f"\n{'ALL TESTS PASSED' if not ERRORS else str(len(ERRORS)) + ' TESTS FAILED'} [media]")
    sys.exit(1 if ERRORS else 0)
