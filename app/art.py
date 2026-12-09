"""
Topic-specific vector drawings: silhouettes, icons and the world map. Completely free, no keys, no AI call.

  - PhyloPic (phylopic.org): scientifically accurate vector silhouettes of living things. The script writes the scientific name
    ("Somniosus microcephalus"); only licences that allow commercial use and modification are taken
    (CC0 / public domain / CC BY). Attribution for CC BY items is written to the description.
  - Iconify (iconify.design): over 200,000 openly licensed icons and coloured drawings (Fluent Emoji, Noto, Phosphor,
    Tabler, Material Design, Game Icons...). Searched by English keyword.
  - World map: Natural Earth 1:110m country borders (public domain), downloaded once via the world-atlas package and
    stored.

Everything is stored in the data/art_cache folder; the same drawing is never downloaded twice. If a download fails the scene
still looks fine with its own fallback drawing (grid map, emoji etc.).
"""
import hashlib
import json
import logging
import os
import re
import time
import xml.etree.ElementTree as ET

import requests

log = logging.getLogger("art")

PHYLOPIC = "https://api.phylopic.org"
ICONIFY = "https://api.iconify.design"
WORLD_URL = "https://cdn.jsdelivr.net/npm/world-atlas@2/countries-110m.json"
UA = "ShortsFactory/1.0 (desktop video app; personal usage) python-requests"
SVGNS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVGNS)

# Free drawing sources (via Iconify, all open to commercial use; SA/NC/ND/GPL sets are excluded separately).
# prefix: (type, quality priority, attribution). Every search scans ALL sets together; the candidates' name, drawing quality,
# set priority and style consistency within the video are scored and the best one wins.
ICON_SETS = {
    # coloured, flat illustration sets
    "fluent-emoji-flat": ("colored", 3.0, None),                     # Microsoft Fluent (MIT)
    "noto": ("colored", 2.4, None),                                  # Google Noto (Apache 2.0)
    "twemoji": ("colored", 2.0, "Twemoji (CC BY 4.0)"),
    "flat-color-icons": ("colored", 1.6, None),                      # MIT
    "streamline-emojis": ("colored", 1.3, "Streamline (CC BY 4.0)"),
    "circle-flags": ("colored", 1.2, None),                          # bayraklar (MIT)
    # single-colour silhouette / icon sets (fill based; line icons are filtered out)
    "game-icons": ("icon", 3.0, "game-icons.net (CC BY 3.0)"),      # detailed silhouettes: animals, ships, tools...
    "mdi": ("icon", 2.2, None),                                     # Apache 2.0
    "ph": ("icon", 2.0, None),                                      # Phosphor (MIT)
    "material-symbols": ("icon", 1.9, None),                        # Apache 2.0
    "fa6-solid": ("icon", 1.8, "Font Awesome (CC BY 4.0)"),
    "ri": ("icon", 1.6, None),                                      # Remix (Apache 2.0)
    "mingcute": ("icon", 1.5, None),                                # Apache 2.0
    "icon-park-solid": ("icon", 1.4, None),                         # Apache 2.0
    "tabler": ("icon", 1.0, None),                                  # MIT
}
COLORED_SETS = ",".join(k for k, v in ICON_SETS.items() if v[0] == "colored")
SINGLE_COLOR_SETS = ",".join(k for k, v in ICON_SETS.items() if v[0] == "icon")


def icon_quality(svg, kind):
    """Quality score from the drawing itself (None = unusable).
    - in single-colour sets line (outline) icons are dropped: filled in they turned into meaningless blobs (the "ship" in the test)
    - a very simple drawing (a few straight lines) loses points, a detailed but clean drawing gains
    - a single-colour drawing in a coloured set loses points"""
    outline = re.search(r'stroke="(?!none)', svg) and re.search(r'fill="none"', svg)
    if outline and kind == "icon":
        return None
    length = sum(len(x) for x in re.findall(r'\sd="([^"]+)"', svg)) + 60 * len(re.findall(r"<(?:circle|ellipse|rect)\b", svg))
    score = 0.0
    if length < 90:
        score -= 1.5
    elif length < 220:
        score -= 0.5
    elif length > 900:
        score += 0.5
    if length > 60000:
        score -= 0.6
    if kind == "colored":
        colors = set(re.findall(r'fill="(#[0-9a-fA-F]{3,8})"', svg))
        if len(colors) <= 1:
            score -= 0.4
        elif len(colors) >= 4:
            score += 0.3
    return score
# sets that require attribution (the rest are MIT / Apache: attribution not required)
# Style suffixes in an icon name don't change its meaning ("clock-bold", "heart-outline")
STYLE_SUFFIXES = {"outline", "outlined", "filled", "fill", "bold", "duotone", "light", "thin", "regular", "rounded", "round",
               "sharp", "alt", "simple", "solid", "line", "two", "tone", "twotone", "variant", "flat", "color", "icon",
               "small", "sm", "lg", "box", "circle", "square"}
# Ambiguous English words: on their own they lead to the wrong icon ("pool" → billiard ball)
ICON_SYNONYM = {"pool": "swimming pool", "olympic pool": "swimming pool", "olympic swimming pool": "swimming pool",
                "swimming pools": "swimming pool", "billiards": "pool 8 ball",
                # in icon sets "football" is an AMERICAN football (mdi:football): on our channels football = soccer
                "football": "soccer ball", "football ball": "soccer ball", "ball football": "soccer ball",
                "soccer": "soccer ball", "futbol": "soccer ball", "fussball": "soccer ball", "penalty": "soccer ball",
                "penalty kick": "soccer ball", "goal": "soccer goal", "football goal": "soccer goal",
                "football field": "soccer field", "football pitch": "soccer field", "pitch": "soccer field",
                "football player": "soccer player", "footballer": "soccer player", "football shirt": "soccer jersey",
                "jersey": "soccer jersey", "football stadium": "stadium", "football fan": "soccer fan",
                "football boot": "soccer shoe", "football boots": "soccer shoe", "referee": "soccer referee",
                "whistle": "whistle", "yellow card": "card", "red card": "card"}
# Icons never picked unless the query asks for them: American football, rugby (an oval ball showed up in a football video)
ICON_BANNED = re.compile(r"american|rugby|nfl|helmet-football|football-helmet", re.I)


def _icon_root(w):
    return w[:5]


def icon_score(query, name):
    """How well the icon name overlaps the query. +2 for every query word matched, -1 for every meaningful extra word
    not in the query (-0.5 for numbers). Below 1 is rejected: for the query "pool", "pool-8-ball" (billiards) scores 0.5 and is dropped."""
    q = {_icon_root(w) for w in re.findall(r"[a-z0-9]+", query.lower()) if w not in ("of", "the", "a", "and")}
    names = [w for w in re.split(r"[-_]", name.lower()) if w]
    score = 0.0
    for w in names:
        if _icon_root(w) in q:
            score += 2
        elif w in STYLE_SUFFIXES:
            continue
        elif w.isdigit():
            score -= 0.5
        else:
            score -= 1
    return score


def icon_suitable(query, name):
    """Does the icon really show the same thing as the query? For one word the score must be ≥ 1; for several words either all
    words must match, or the main noun (last word) must match with no other meaningful word in the name ("gold bar" → not "bar-chart")."""
    if icon_score(query, name) < 1:
        return False
    if ICON_BANNED.search(name) and not ICON_BANNED.search(query):
        return False
    if re.search(r"(?:^|-)football(?:$|-)", name) and "soccer" not in name and "football" not in query:
        return False                       # most icons called "football" are an oval ball
    q = [_icon_root(w) for w in re.findall(r"[a-z0-9]+", query.lower()) if w not in ("of", "the", "a", "and")]
    if len(q) < 2:
        return True
    names = [w for w in re.split(r"[-_]", name.lower()) if w and w not in STYLE_SUFFIXES and not w.isdigit()]
    roots = {_icon_root(w) for w in names}
    if all(w in roots for w in q):
        return True
    return q[-1] in roots and all(_icon_root(w) in q for w in names)


ATTRIBUTION_SETS = {k: v[2] for k, v in ICON_SETS.items() if v[2]}

ALLOWED_LABEL = {"svg", "g", "path", "circle", "ellipse", "rect", "polygon", "polyline", "line", "defs",
                 "linearGradient", "radialGradient", "stop", "clipPath", "mask"}
ALLOWED_OZ = {"d", "transform", "fill", "fill-rule", "clip-rule", "stroke", "stroke-width", "stroke-linecap",
             "stroke-linejoin", "stroke-miterlimit", "opacity", "fill-opacity", "stroke-opacity", "cx", "cy", "r", "rx",
             "ry", "x", "y", "width", "height", "points", "x1", "y1", "x2", "y2", "offset", "stop-color", "stop-opacity",
             "gradientUnits", "gradientTransform", "id", "clip-path", "mask", "viewBox", "fx", "fy", "style",
             "maskUnits", "clipPathUnits", "spreadMethod"}
COUNTRY_ALIAS = {"usa": "United States of America", "united states": "United States of America", "us": "United States of America",
              "uk": "United Kingdom", "britain": "United Kingdom", "great britain": "United Kingdom",
              "russia": "Russia", "russian federation": "Russia", "south korea": "South Korea", "korea": "South Korea",
              "north korea": "North Korea", "czech republic": "Czechia", "turkey": "Turkey", "türkiye": "Turkey",
              "drc": "Dem. Rep. Congo", "democratic republic of the congo": "Dem. Rep. Congo", "congo": "Congo",
              "ivory coast": "Côte d'Ivoire", "uae": "United Arab Emirates", "holland": "Netherlands",
              "bosnia": "Bosnia and Herz.", "central african republic": "Central African Rep.",
              "dominican republic": "Dominican Rep.", "south sudan": "S. Sudan", "greenland": "Greenland",
              "north macedonia": "Macedonia", "eswatini": "eSwatini", "swaziland": "eSwatini", "east timor": "Timor-Leste",
              "solomon islands": "Solomon Is.", "equatorial guinea": "Eq. Guinea", "western sahara": "W. Sahara",
              "falkland islands": "Falkland Is.", "burma": "Myanmar", "persia": "Iran", "siam": "Thailand",
              "soviet union": "Russia", "ussr": "Russia", "england": "United Kingdom", "scotland": "United Kingdom",
              "palestinian territories": "Palestine", "gaza": "Palestine", "west bank": "Palestine",
              "republic of the congo": "Congo", "the netherlands": "Netherlands", "bosnia and herzegovina": "Bosnia and Herz.",
              "kingdom of saudi arabia": "Saudi Arabia", "vatican": "Vatican", "holy see": "Vatican"}


class ArtError(RuntimeError):
    pass


# ---------------------------------------------------------------- SVG sanitising
def clean_svg(text, most=2_500_000):
    """Makes an SVG from an external source safe: only drawing tags and attributes remain
    (scripts, external links, embedded images and event attributes are removed). Returns: (svg_text, (width, height)).
    The ordinary "<!DOCTYPE svg PUBLIC ...>" line added by Potrace (PhyloPic) is removed; documents with an internal subset ([...])
    or ENTITY declarations are rejected (XML bomb protection)."""
    if not text:
        raise ArtError("SVG is empty")
    if len(text) > most:
        raise ArtError(f"SVG too large ({len(text) // 1024} KB)")
    if "<!ENTITY" in text:
        raise ArtError("SVG contains an ENTITY declaration")
    doctype = re.search(r"<!DOCTYPE[^>]*>", text, re.I)
    if doctype:
        if "[" in doctype.group(0):
            raise ArtError("SVG contains an internal DOCTYPE subset")
        text = text[:doctype.start()] + text[doctype.end():]
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise ArtError(f"SVG could not be read: {e}")

    def name(e):
        return e.tag.split("}")[-1]

    if name(root) != "svg":
        raise ArtError("SVG has no root tag")

    def clean(e):
        for c in list(e):
            if not isinstance(c.tag, str) or name(c) not in ALLOWED_LABEL:
                e.remove(c)
                continue
            clean(c)
        for k in list(e.attrib):
            local = k.split("}")[-1]
            v = e.attrib[k]
            if local not in ALLOWED_OZ or "javascript" in v.lower() or re.search(r"url\((?!\s*['\"]?#)", v):
                del e.attrib[k]
        e.tag = f"{{{SVGNS}}}{name(e)}"

    clean(root)
    vb = root.attrib.get("viewBox")
    if vb:
        p = [float(x) for x in re.split(r"[\s,]+", vb.strip())[:4]]
        size = (p[2], p[3])
    else:
        number = lambda x: float(re.sub(r"[^0-9.]", "", x or "0") or 0)
        size = (number(root.attrib.get("width")), number(root.attrib.get("height")))
        if size[0] and size[1]:
            root.attrib["viewBox"] = f"0 0 {size[0]:g} {size[1]:g}"
    if not size[0] or not size[1]:
        raise ArtError("SVG size is undefined")
    for k in ("width", "height"):
        root.attrib.pop(k, None)
    return ET.tostring(root, encoding="unicode"), size


# ---------------------------------------------------------------- TopoJSON → country polygons
def topojson_countries(topo, decimal=2):
    """Converts the world-atlas TopoJSON into a [{"name", "rings": [[[longitude, latitude], ...], ...]}] list."""
    tr = topo.get("transform")
    arcs = []
    for arc in topo["arcs"]:
        x = y = 0
        points = []
        for p in arc:
            if tr:
                x += p[0]
                y += p[1]
                points.append((x * tr["scale"][0] + tr["translate"][0], y * tr["scale"][1] + tr["translate"][1]))
            else:
                points.append((p[0], p[1]))
        arcs.append(points)

    def ring(indexes):
        out = []
        for i in indexes:
            a = arcs[i] if i >= 0 else arcs[~i][::-1]
            out.extend(a if not out else a[1:])
        return [[round(px, decimal), round(py, decimal)] for px, py in out]

    object = topo["objects"].get("countries") or next(iter(topo["objects"].values()))
    countries = []
    for g in object.get("geometries", []):
        name = (g.get("properties") or {}).get("name") or str(g.get("id", ""))
        if g.get("type") == "Polygon":
            rings = [ring(h) for h in g["arcs"]]
        elif g.get("type") == "MultiPolygon":
            rings = [ring(h) for poly in g["arcs"] for h in poly]
        else:
            continue
        countries.append({"name": name, "rings": [h for h in rings if len(h) >= 3]})
    return countries


def find_country(name, countries):
    """Matches an English country name (with aliases) to the name on the map. Returns: the map name or None."""
    if not name:
        return None
    k = name.strip().lower()
    k = COUNTRY_ALIAS.get(k, name).lower()
    names = {u["name"].lower(): u["name"] for u in countries}
    if k in names:
        return names[k]
    for a, actual in names.items():                     # abbreviations such as "Dem. Rep. Congo"
        if k.replace(".", "") == a.replace(".", "") or (len(k) > 4 and (k in a or a in k)):
            return actual
    return None


# ---------------------------------------------------------------- sources
class Art:
    def __init__(self, cache, session=None, time_out=25):
        self.cache = cache
        self.session = session or requests.Session()
        self.time_out = time_out
        self._build = None
        self._sets = {}
        self._style = {}                # the set chosen in this video (per type): favoured in the next pick for a consistent style
        os.makedirs(cache, exist_ok=True)

    # -- helpers
    def _get(self, url, params=None, **kw):
        for attempt in range(3):
            try:
                r = self.session.get(url, params=params, headers={"User-Agent": UA,
                                                                 "Accept": kw.get("accept", "*/*")},
                                    timeout=self.time_out)
            except requests.RequestException as e:
                if attempt == 2:
                    raise ArtError(f"connection error: {e}")
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code in (429, 502, 503, 504) and attempt < 2:
                time.sleep(2 + 3 * attempt)
                continue
            return r
        return r

    def _cache(self, name):
        return os.path.join(self.cache, name)

    def _read_json(self, name, ttl_day=None):
        path = self._cache(name)
        if os.path.exists(path) and (ttl_day is None or time.time() - os.path.getmtime(path) < ttl_day * 86400):
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        return None

    def _write_json(self, name, data):
        path = self._cache(name)
        with open(path + ".part", "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
        os.replace(path + ".part", path)

    # -- PhyloPic silhouettes
    def _phylopic_build(self, refresh=False):
        if self._build and not refresh:
            return self._build
        if not refresh:
            k = self._read_json("phylopic_build.json", ttl_day=1)
            if k:
                self._build = k["build"]
                return self._build
        r = self._get(PHYLOPIC + "/", accept="application/vnd.phylopic.v2+json")
        if r.status_code != 200:
            raise ArtError(f"PhyloPic {r.status_code}")
        self._build = (r.json() or {}).get("build")
        if not self._build:
            raise ArtError("Could not get the PhyloPic build number")
        self._write_json("phylopic_build.json", {"build": self._build})
        return self._build

    def silhouette(self, taxon, diagnosis=None):
        """Silhouette by scientific name. A chain of names can be given with ">": "Somniosus microcephalus>Squaliformes"
        (if the species is missing, the higher group is tried). For each name: node search → the node's own image → images
        of its descendants (subspecies) → autocomplete. Last resort: the genus (first word).
        diagnosis: if given, what happened at each step is written to this list (manage.py media-test).
        Returns: an asset dict or None."""
        names = []
        for part in (taxon or "").split(">"):
            a = re.sub(r"\s+", " ", re.sub(r"[^a-z ]", " ", part.lower())).strip()
            if a and a not in names:
                names.append(a)
        if not names:
            return None
        if " " in names[0] and names[0].split()[0] not in names:
            names.insert(1, names[0].split()[0])       # species → genus
        key = hashlib.sha1(">".join(names).encode()).hexdigest()[:14]
        k = self._read_json(f"phylo4_{key}.json", ttl_day=30)
        if k is not None and diagnosis is None:
            return k or None
        result = None
        for name in names:
            result = self._phylopic_name(name, diagnosis)
            if result:
                break
        self._write_json(f"phylo4_{key}.json", result or {})
        return result

    def _pp(self, path, params, diagnosis=None):
        """PhyloPic GET (adds the build number; if it's stale it is refreshed and retried). Returns: (status, json)."""
        for attempt in range(2):
            p = dict(params, build=self._phylopic_build(refresh=attempt > 0))
            r = self._get(PHYLOPIC + path, params=p, accept="application/vnd.phylopic.v2+json")
            if r.status_code == 410 and attempt == 0:
                continue
            if diagnosis is not None:
                diagnosis.append(f"{path} {params.get('filter_name') or params.get('query') or params.get('filter_clade', '')[:8]} → {r.status_code}")
            try:
                return r.status_code, (r.json() if r.status_code == 200 else None)
            except ValueError:
                return r.status_code, None
        return 410, None

    @staticmethod
    def _items(j):
        if not isinstance(j, dict):
            return []
        return ((j.get("_embedded") or {}).get("items") or [])

    def _phylopic_name(self, name, diagnosis=None):
        status, j = self._pp("/nodes", {"filter_name": name, "embed_items": "true", "embed_primaryImage": "true",
                                       "page": "0"}, diagnosis)
        nodes = self._items(j) if status == 200 else []
        if not nodes:                                  # no exact name: the closest name from autocomplete
            d2, j2 = self._pp("/autocomplete", {"query": name}, diagnosis)
            match = [m for m in ((j2 or {}).get("matches") or []) if isinstance(m, str)]
            if match:
                close = next((m for m in match if m.lower() == name), match[0]).lower()
                if diagnosis is not None:
                    diagnosis.append(f"autocomplete: {match[:5]}")
                status, j = self._pp("/nodes", {"filter_name": close, "embed_items": "true",
                                               "embed_primaryImage": "true", "page": "0"}, diagnosis)
                nodes = self._items(j) if status == 200 else []
        # Side views are preferred: a vertical silhouette shot from above (a dolphin on its back etc.) ends up small and unclear in a labelled drawing and
        # in a size comparison. Vertical ones are only kept as a fallback.
        fallback, tried = None, 0
        for node in nodes[:2]:
            candidates = []
            primary = (node.get("_embedded") or {}).get("primaryImage")
            if isinstance(primary, dict):
                candidates.append(primary)
            uuid = node.get("uuid") or ((node.get("_links") or {}).get("self") or {}).get("href", "").rstrip("/").split("/")[-1].split("?")[0]
            if uuid:                                      # images of the node and its subgroups (licence filtered)
                d3, j3 = self._pp("/images", {"filter_clade": uuid, "filter_license_nc": "false",
                                              "filter_license_sa": "false", "embed_items": "true", "page": "0"}, diagnosis)
                candidates += self._items(j3)[:6]
            for item in candidates:
                if tried >= 6:
                    break
                v = self._phylopic_visual(item, diagnosis)
                tried += 1
                if not v:
                    continue
                if v["en"] >= v["size"] * 0.9:
                    return v
                v["vertical"] = True
                if diagnosis is not None:
                    diagnosis.append(f"vertical silhouette ({v['en']:.0f}x{v['size']:.0f}), searching for a side view")
                fallback = fallback or v
        return fallback

    def _phylopic_visual(self, item, diagnosis=None):
        links = item.get("_links") or {}
        license = ((links.get("license") or {}).get("href") or "").lower()
        if not license or "-nc" in license or "/nc" in license or "by-nc" in license or "-sa" in license or "by-sa" in license:
            if diagnosis is not None:
                diagnosis.append(f"licence not suitable: {license or '?'}")
            return None
        svg_url = (links.get("vectorFile") or {}).get("href")
        if not svg_url:
            return None
        if svg_url.startswith("/"):
            svg_url = "https://images.phylopic.org" + svg_url
        s = self._get(svg_url)
        if s.status_code != 200:
            if diagnosis is not None:
                diagnosis.append(f"SVG could not be downloaded: {s.status_code}")
            return None
        try:
            svg, size = clean_svg(s.text)
        except ArtError as e:
            if diagnosis is not None:
                diagnosis.append(f"SVG skipped: {e}")
            return None
        by = "/by/" in license
        attribution = (item.get("attribution") or "").strip()
        version = re.search(r"/(\d\.\d)", license)
        license_name = "CC0" if "zero" in license else "Public domain" if "publicdomain" in license else \
            ("CC BY " + (version.group(1) if version else "")).strip()
        return {"kind": "silhouette", "svg": svg, "en": size[0], "size": size[1], "source": "phylopic",
                "credit": (f"Silhouette: {attribution or 'PhyloPic contributor'} / PhyloPic ({license_name})" if by else None)}

    # -- Iconify icons
    def _set_info(self, prefix):
        if prefix in self._sets:
            return self._sets[prefix]
        k = self._read_json("iconify_sets.json", ttl_day=30) or {}
        if prefix not in k:
            try:
                r = self._get(ICONIFY + "/collections", params={"prefixes": prefix})
                if r.status_code == 200:
                    k.update(r.json() or {})
                    self._write_json("iconify_sets.json", k)
            except (ArtError, ValueError):
                pass
        self._sets[prefix] = k.get(prefix) or {}
        return self._sets[prefix]

    def _bodies(self, prefix, names):
        """Fetches several icons from one set in a single request (Iconify JSON); otherwise SVG one by one. Returns: {name: svg text}."""
        result = {}
        try:
            r = self._get(f"{ICONIFY}/{prefix}.json", params={"icons": ",".join(names)})
            j = r.json() if r.status_code == 200 else None
        except (ArtError, ValueError):
            j = None
        if isinstance(j, dict) and isinstance(j.get("icons"), dict):
            alias = j.get("aliases") or {}
            for name in names:
                ic = j["icons"].get(name) or j["icons"].get((alias.get(name) or {}).get("parent") or "")
                if not isinstance(ic, dict) or not ic.get("body"):
                    continue
                w, h = ic.get("width", j.get("width", 16)), ic.get("height", j.get("height", 16))
                left, upper = ic.get("left", j.get("left", 0)), ic.get("top", j.get("top", 0))
                result[name] = f'<svg xmlns="{SVGNS}" viewBox="{left} {upper} {w} {h}" width="{w}" height="{h}">{ic["body"]}</svg>'
        for name in names:
            if name not in result:
                try:
                    r = self._get(f"{ICONIFY}/{prefix}/{name}.svg")
                    if r.status_code == 200 and "<svg" in (r.text or ""):
                        result[name] = r.text
                except ArtError:
                    continue
        return result

    def icon(self, query, colored=False):
        """The best drawing for an English keyword. All free sets are scanned together; score per candidate:
        name match ×2 + set priority + requested type (+1.2) + style consistency within the video (+1) + drawing quality.
        Returns: an asset dict or None."""
        query = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 \-]", " ", (query or "").lower())).strip()
        if not query:
            return None
        query = ICON_SYNONYM.get(query, query)
        requested = "colored" if colored else "icon"
        key = hashlib.sha1(f"v3|{query}|{requested}".encode()).hexdigest()[:14]
        k = self._read_json(f"icon_{key}.json", ttl_day=60)
        if k is not None:
            if k:
                self._style.setdefault(k.get("kind"), (k.get("id") or ":").split(":")[0])
            return k or None
        candidates = []
        for q in [query] + ([query.split()[-1]] if " " in query else []):
            r = self._get(ICONIFY + "/search", params={"query": q, "limit": "96", "prefixes": ",".join(ICON_SETS)})
            if r.status_code != 200:
                raise ArtError(f"Iconify {r.status_code}")
            for x in (r.json() or {}).get("icons") or []:
                prefix, _, name = x.partition(":")
                if prefix not in ICON_SETS or not icon_suitable(query, name):
                    continue
                kind, priority, _ = ICON_SETS[prefix]
                score = 2 * icon_score(query, name) + priority + (1.2 if kind == requested else 0) \
                    + (1.0 if self._style.get(kind) == prefix else 0) \
                    + (0.4 if kind == "icon" and re.search(r"(?:^|-)(?:fill|filled|solid|bold)(?:$|-)", name) else 0)
                candidates.append([score, prefix, name, kind])
            if candidates:
                break
        candidates.sort(key=lambda a: -a[0])
        candidates = candidates[:10]
        best = None
        for prefix in dict.fromkeys(a[1] for a in candidates):
            info = self._set_info(prefix)
            license = ((info.get("license") or {}).get("spdx") or "")
            if license and re.search(r"NC|ND|SA|GPL", license, re.I):      # sets with restricted commercial use
                continue
            body = self._bodies(prefix, [a[2] for a in candidates if a[1] == prefix])
            for a in candidates:
                if a[1] != prefix or a[2] not in body:
                    continue
                try:
                    svg, size = clean_svg(body[a[2]])
                except ArtError:
                    continue
                quality = icon_quality(svg, a[3])
                if quality is None:
                    continue
                ratio = size[0] / max(1e-6, size[1])
                total = a[0] + quality - (1.0 if not 0.2 <= ratio <= 5 else 0)
                if not best or total > best[0]:
                    best = (total, {"kind": a[3], "svg": svg, "en": size[0], "size": size[1], "source": "iconify",
                                       "id": f"{prefix}:{a[2]}", "credit": ATTRIBUTION_SETS.get(prefix)})
        result = best[1] if best else None
        if result:
            self._style.setdefault(result["kind"], result["id"].split(":")[0])
        self._write_json(f"icon_{key}.json", result or {})
        return result

    # -- world map
    def world(self, resolution="110m"):
        """Country borders (Natural Earth, public domain). 110m: world view; 50m: close-up of straits/coasts."""
        resolution = "50m" if resolution == "50m" else "110m"
        k = self._read_json(f"world_{resolution}.json")
        if k:
            return k
        r = self._get(WORLD_URL.replace("110m", resolution))
        if r.status_code != 200:
            raise ArtError(f"Map data could not be downloaded ({r.status_code})")
        try:
            countries = topojson_countries(r.json())
        except (ValueError, KeyError, TypeError) as e:
            raise ArtError(f"Map data could not be read: {e}")
        self._write_json(f"world_{resolution}.json", countries)
        return countries


# ---------------------------------------------------------------- apply to plan
WITH_ART = {"illus_hero", "anatomy", "size_compare", "map_focus", "map_story", "depth_scale", "icon_stats", "speed_race", "mechanism",
           "price_rise", "purchasing_power", "process_flow", "crowd_scene", "handoff_chain", "route_map"}


def route_map(source, d, world110):
    """Route map: countries in the region with detailed (50m) borders, the rest of the world with coarse (110m) borders.
    The plan file stays small, yet the coastlines are still distinguishable when the camera approaches the strait."""
    points = [(p.get("lat"), p.get("lon")) for p in (d.get("route") or []) + (d.get("detour") or []) if isinstance(p, dict)]
    m = d.get("measure") if isinstance(d.get("measure"), dict) else {}
    points += [(m.get("lat1"), m.get("lon1")), (m.get("lat2"), m.get("lon2"))]
    points = [(a, b) for a, b in points if isinstance(a, (int, float)) and isinstance(b, (int, float))]
    accent = {find_country(a, world110) for a in d.get("countries") or []} - {None}
    if not points:
        return {"countries": world110, "accent": sorted(accent)}
    pad = 12
    la1, la2 = min(a for a, _ in points) - pad, max(a for a, _ in points) + pad
    lo1, lo2 = min(b for _, b in points) - pad, max(b for _, b in points) + pad
    try:
        thin = source.world("50m")
    except ArtError as e:
        log.info("Detailed map unavailable, using the coarse map: %s", e)
        return {"countries": world110, "accent": sorted(accent)}
    close = [u for u in thin if any(la1 <= lat <= la2 and lo1 <= lon <= lo2 for h in u["rings"] for lon, lat in h[::3])]
    names = {u["name"] for u in close}
    return {"countries": [u for u in world110 if u["name"] not in names] + close, "accent": sorted(accent)}


def _coord(p):
    if isinstance(p, dict) and isinstance(p.get("lat"), (int, float)) and isinstance(p.get("lon"), (int, float)):
        return (p["lat"], p["lon"])
    return None


def story_map(source, d, world110):
    """map_story: matches the country names in the steps to the names on the map ('match'); if the event happens in a small
    region (strait, exclave, border strip) the countries there get detailed (50m) borders. Small countries missing from
    the map (Singapore, Malta...) are added from the detailed map."""
    steps = [a for a in d.get("steps") or [] if isinstance(a, dict)]
    requested, points, dar = [], [], False
    for a in steps:
        requested += [h.get("country") for h in a.get("highlight") or [] if isinstance(h, dict) and h.get("country")]
        for o in a.get("arrows") or []:
            if isinstance(o, dict):
                points += [k for k in (_coord(o.get("from")), _coord(o.get("to"))) if k]
        points += [k for k in (_coord(p) for p in a.get("points") or []) if k]
        z, f = a.get("zone"), a.get("focus")
        if _coord(z):
            points.append(_coord(z))
        if _coord(f):
            points.append(_coord(f))
            dar = dar or (isinstance(f.get("span_km"), (int, float)) and f["span_km"] < 1500)
        if _coord(z) and isinstance(z.get("radius_km"), (int, float)) and z["radius_km"] < 250:
            dar = True
    match = {name: find_country(name, world110) for name in requested}
    missing = [name for name, found in match.items() if not found]
    if points:
        en = max(a for a, _ in points) - min(a for a, _ in points)
        size = max(b for _, b in points) - min(b for _, b in points)
        dar = dar or max(en, size) < 18
    if not (dar and points) and not missing:
        return {"countries": world110, "match": {k: v for k, v in match.items() if v}}
    try:
        thin = source.world("50m")
    except ArtError as e:
        log.info("Detailed map unavailable, using the coarse map: %s", e)
        return {"countries": world110, "match": {k: v for k, v in match.items() if v}}
    close = []
    if dar and points:
        pad = 10
        la1, la2 = min(a for a, _ in points) - pad, max(a for a, _ in points) + pad
        lo1, lo2 = min(b for _, b in points) - pad, max(b for _, b in points) + pad
        close = [u for u in thin if any(la1 <= lat <= la2 and lo1 <= lon <= lo2 for h in u["rings"] for lon, lat in h[::3])]
    for name in missing:                                   # small country missing from the 110m map
        found = find_country(name, thin)
        if found:
            match[name] = found
            close += [u for u in thin if u["name"] == found and u not in close]
    names = {u["name"] for u in close}
    return {"countries": [u for u in world110 if u["name"] not in names] + close, "match": {k: v for k, v in match.items() if v}}


def _drawing(source, value):
    """'Somniosus microcephalus|shark' → a PhyloPic silhouette first, otherwise a coloured Iconify drawing.
    'icon:rocket' → a coloured drawing directly."""
    value = (value or "").strip()
    if not value:
        return None
    if value.lower().startswith("icon:"):          # the best from all sets (coloured illustrations first)
        return source.icon(value[5:], colored=True)
    taxon, _, key = value.partition("|")
    asset = None
    # A silhouette is only searched with a real scientific name ("Acinonyx jubatus", "Felidae"). A non-living name like
    # "Strait of Malacca" could return a similarly named insect from PhyloPic (a moth drawing in the Strait of Malacca scene):
    # for values that don't look like a scientific name no silhouette is searched; the keyword's icon is used.
    first = taxon.split(">")[0].strip()
    if not re.fullmatch(r"[A-Z][a-z]+(?: [a-z][a-z\-]+)?", first):
        key = key.strip() or first
        taxon = ""
    if taxon.strip():
        try:
            asset = source.silhouette(taxon)
        except ArtError as e:
            log.info("Silhouette unavailable (%s): %s", taxon, e)
    if key.strip() and (not asset or asset.get("vertical")):
        # no silhouette, or only a vertical (top-down/standing) drawing: the best drawing from the other sources
        alternative = source.icon(key, colored=True)
        if alternative:
            asset = alternative
    return asset


def prepare_art(plan, source, report=None):
    """Adds assets to scenes that need drawings (scene["assets"]). An error doesn't break the scene; a fallback drawing is used.
    Returns: attribution lines."""
    credits = []
    if hasattr(source, "_style"):
        source._style = {}             # style consistency per video
    world = None

    def add_credit(v):
        if v and v.get("credit") and v["credit"] not in credits:
            credits.append(v["credit"])

    scenes = plan.get("scenes") or []
    # if the opening scene has no real photo, a drawing of the video's main subject is used (the first second must not be empty)
    main = next((d.get("art") or (d.get("subject") or {}).get("art") for d in (x.get("data") or {} for x in scenes)
                if isinstance(d, dict) and (d.get("art") or isinstance(d.get("subject"), dict) and d["subject"].get("art"))),
               None)
    if scenes and scenes[0].get("type") == "hook_title" and not scenes[0].get("media") and isinstance(main, str):
        try:
            v = _drawing(source, main)
            if v:
                scenes[0]["assets"] = {"art": v}
                add_credit(v)
        except ArtError as e:
            log.info("Opening drawing unavailable: %s", e)
    for i, s in enumerate(scenes, 1):
        if s.get("type") not in WITH_ART:
            continue
        d = s.get("data") or {}
        assets = {}
        try:
            if report:
                report(f"Preparing drawings (scene {i})")
            if s["type"] in ("illus_hero", "anatomy", "depth_scale", "mechanism") and d.get("art"):
                assets["art"] = _drawing(source, d["art"])
            if s["type"] == "size_compare" and isinstance(d.get("subject"), dict) and d["subject"].get("art"):
                assets["art"] = _drawing(source, d["subject"]["art"])
            if s["type"] in ("price_rise", "purchasing_power", "crowd_scene", "handoff_chain") and d.get("icon"):
                assets["art"] = source.icon(d["icon"], colored=True) or source.icon(d["icon"])
            if s["type"] == "speed_race":
                assets["arts"] = [(_drawing(source, x["art"]) if isinstance(x, dict) and x.get("art") else None)
                                     for x in d.get("items") or []]
            if s["type"] == "process_flow":
                assets["icons"] = [source.icon(x.get("icon", ""), colored=False) if isinstance(x, dict) else None
                                      for x in d.get("steps") or []]
            if s["type"] == "icon_stats":
                assets["icons"] = [source.icon(x.get("icon", ""), colored=False) if isinstance(x, dict) else None
                                      for x in d.get("items") or []]
            if s["type"] == "route_map":
                if world is None:
                    world = source.world()
                    add_credit({"credit": "Map: Natural Earth (public domain)"})
                assets["map"] = route_map(source, d, world)
            if s["type"] == "map_story":
                if world is None:
                    world = source.world()
                    add_credit({"credit": "Map: Natural Earth (public domain)"})
                assets["map"] = story_map(source, d, world)
            if s["type"] == "map_focus":
                if world is None:
                    world = source.world()
                    add_credit({"credit": "Map: Natural Earth (public domain)"})
                accent = {find_country(a, world) for a in d.get("countries") or []} - {None}
                assets["map"] = {"countries": world, "accent": sorted(accent)}
        except ArtError as e:
            log.warning("The drawing for scene %s will be missing: %s", i, e)
        for v in assets.values():
            if isinstance(v, list):
                for x in v:
                    add_credit(x)
            elif isinstance(v, dict):
                add_credit(v)
        s["assets"] = assets
    return credits
