"""Topic-specific drawing sources (PhyloPic, Iconify, world map) and design system tests — no network, fake session."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine import templates, design  # noqa: E402
from app import art  # noqa: E402

ERRORS = []


def check(k, a):
    print(("  ✓ " if k else "  ✗ ") + a)
    if not k:
        ERRORS.append(a)


SILHOUETTE = ('<?xml version="1.0" standalone="no"?>\n<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 20010904//EN" '
          '"http://www.w3.org/TR/2001/REC-SVG-20010904/DTD/svg10.dtd">\n'
          '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="160"><metadata>Created by potrace</metadata><script>alert(1)</script>'
          '<g fill="#000" onclick="x()"><path d="M0 80 L400 60 L380 120 Z"/><image href="http://bad/x.png"/></g></svg>')
ICON = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill="currentColor" d="M12 2 L22 22 L2 22 Z"/></svg>'


class Response:
    def __init__(self, code, j=None, text=""):
        self.status_code, self._j, self.text = code, j, text

    def json(self):
        return self._j


class Session:
    def __init__(self):
        self.requests = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.requests.append((url, params))
        if url == art.PHYLOPIC + "/":
            return Response(200, {"build": 564})
        if url == art.PHYLOPIC + "/nodes":
            if params["filter_name"] == "somniosus":
                return Response(200, {"_embedded": {"items": [{"uuid": "n1", "_embedded": {"primaryImage": {
                    "attribution": "NC Person", "_links": {"license": {"href": "https://creativecommons.org/licenses/by-nc/3.0/"},
                                                         "vectorFile": {"href": "https://images.phylopic.org/a/vector.svg"}}}}}]}})
            return Response(404)
        if url == art.PHYLOPIC + "/autocomplete":
            return Response(200, {"matches": []})
        if url == art.PHYLOPIC + "/images":
            if params.get("filter_clade") == "n1":
                return Response(200, {"_embedded": {"items": [
                    {"attribution": "Ayşe Bilim", "_links": {"license": {"href": "https://creativecommons.org/licenses/by/3.0/"},
                                                             "vectorFile": {"href": "/b/vector.svg"}}}]}})
            return Response(404)
        if url.startswith("https://images.phylopic.org/"):
            return Response(200, text=SILHOUETTE)
        if url == art.ICONIFY + "/search":
            return Response(200, {"icons": ["mdi:snowflake", "ph:snowflake"]} if "snowflake" in params["query"] else
                         {"icons": ["fluent-emoji-flat:rocket"]} if "rocket" in params["query"] else {"icons": []})
        if url == art.ICONIFY + "/collections":
            return Response(200, {params["prefixes"]: {"license": {"spdx": "MIT"}}})
        if url.startswith(art.ICONIFY + "/"):
            return Response(200, text=ICON)
        if url == art.WORLD_URL:
            return Response(200, TOPO)
        return Response(404)


def _topo():
    p = {"Greenland": [(-73, 78), (-30, 83), (-20, 72), (-42, 60), (-73, 78)],
         "Iceland": [(-24, 65.5), (-16, 66.5), (-15, 64.2), (-24, 65.5)],
         "United States of America": [(-125, 48), (-70, 45), (-80, 25), (-117, 32), (-125, 48)]}
    sx, sy, tx, ty = 360 / 9999, 180 / 9999, -180, -90
    arcs, geoms = [], []
    for i, (name, pts) in enumerate(p.items()):
        q = [(round((x - tx) / sx), round((y - ty) / sy)) for x, y in pts]
        arcs.append([list(q[0])] + [[q[k][0] - q[k - 1][0], q[k][1] - q[k - 1][1]] for k in range(1, len(q))])
        geoms.append({"type": "Polygon", "arcs": [[i]], "properties": {"name": name}})
    return {"type": "Topology", "transform": {"scale": [sx, sy], "translate": [tx, ty]},
            "objects": {"countries": {"type": "GeometryCollection", "geometries": geoms}}, "arcs": arcs}


TOPO = _topo()


def tests():
    d = tempfile.mkdtemp()
    print("SVG safety:")
    svg, size = art.clean_svg(SILHOUETTE)
    check("script" not in svg and "onclick" not in svg and "image" not in svg and "http://bad" not in svg,
            "script, event attribute and external image removed")
    check(size == (400, 160) and 'viewBox="0 0 400 160"' in svg, "potrace DOCTYPE dropped, size and viewBox kept")
    check("metadata" not in svg, "metadata removed")
    try:
        art.clean_svg('<!DOCTYPE x [<!ELEMENT a ANY>]><svg/>')
        check(False, "DOCTYPE/ENTITY is rejected")
    except art.ArtError:
        check(True, "DOCTYPE/ENTITY is rejected")

    print("\nPhyloPic silhouettes:")
    o = Session()
    s = art.Art(os.path.join(d, "cache"), session=o)
    v = s.silhouette("Somniosus microcephalus")
    check(v and v["kind"] == "silhouette" and v["en"] == 400, "the genus silhouette was taken when the species wasn't found")
    check(v["credit"] == "Silhouette: Ayşe Bilim / PhyloPic (CC BY 3.0)", f"NC-licensed skipped, CC BY attribution written: {v['credit']}")
    search = [p for u, p in o.requests if u == art.PHYLOPIC + "/images"]
    check(search and all(p["filter_license_nc"] == "false" and p["filter_license_sa"] == "false" and p["build"] == 564
                        and p["filter_clade"] == "n1" for p in search),
            "clade images were requested with license filters and the build number")
    check(any(u.startswith("https://images.phylopic.org/b/") for u, _ in o.requests), "relative SVG URL completed")
    t = []
    v2 = s.silhouette("Somniosus microcephalus>Squaliformes", diagnosis=t)
    check(v2 and any("/nodes" in x for x in t) and any("licence not suitable" in x for x in t), f"diagnosis steps written: {t[:3]}")
    n = len(o.requests)
    s.silhouette("Somniosus microcephalus")
    check(len(o.requests) == n, "second request came from the cache")

    print("\nMechanism and race scenes:")
    from engine import templates as sb
    mek = {"type": "mechanism", "dur": 6, "say": "x", "data": {"title": "How does it run?", "art": "Basiliscus plumifrons>Corytophanidae|lizard",
           "medium": "water", "steps": [{"text": "Slaps its feet on the water", "effect": "push_down", "at": "bottom"},
                                        {"text": "An air pocket opens", "effect": "bubbles", "at": "bottom"}]}}
    race = {"type": "speed_race", "dur": 5, "say": "x", "data": {"title": "Who is faster?", "unit": "km/sa",
             "items": [{"label": "Basilisk", "value": 5.4}, {"label": "Human", "value": 4.5, "emoji": "🚶"}]}}
    check(sb.validate_scene(1, mek) == [] and sb.validate_scene(2, race) == []
            and "mechanism" in sb.catalog_text() and "speed_race" in sb.catalog_text(),
            "mechanism and speed race templates added to the catalog, sample data valid")
    check(sb.validate_scene(1, {**mek, "data": {**mek["data"], "steps": [{"text": "x", "effect": "fly", "at": "bottom"}] * 2}}) != [],
            "unknown effect type rejected")

    print("\nIconify icons:")
    ik = s.icon("snowflake")
    check(ik and ik["kind"] == "icon" and ik["id"] == "mdi:snowflake", f"single-color sets, chosen by set priority ({ik and ik['id']})")
    rk = s.icon("rocket", colored=True)
    check(rk and rk["kind"] == "colored", "colored drawing set used")
    check(s.icon("qwxyz") is None, "an icon that isn't found returns None")
    from app.art import icon_quality
    line = '<svg viewBox="0 0 24 24"><path fill="none" stroke="currentColor" stroke-width="2" d="M3 12h18M12 3v18"/></svg>'
    full_simple = '<svg viewBox="0 0 24 24"><path fill="currentColor" d="M2 2h20v20H2z"/></svg>'
    full_detail = '<svg viewBox="0 0 24 24"><path fill="currentColor" d="' + "M1 1 L2 3 Q4 5 6 7 " * 60 + 'Z"/></svg>'
    colored_multi = '<svg viewBox="0 0 32 32">' + "".join(f'<path fill="#{c}" d="M1 1L5 5L1 9Z"/>' for c in ("ff0000", "00ff00", "0000ff", "ffcc00")) + "</svg>"
    check(icon_quality(line, "icon") is None and icon_quality(line, "colored") is not None,
            "a line (outline) icon isn't used as a single-color silhouette (filling it produced a blob)")
    check(icon_quality(full_detail, "icon") > icon_quality(full_simple, "icon"), "a detailed drawing scores higher than a simple square")
    check(icon_quality(colored_multi, "colored") > icon_quality(full_simple, "colored"), "multi-color illustration ranked ahead of single-color")

    class SetSession(Session):
        def get(self, url, params=None, headers=None, timeout=None):
            if url == art.ICONIFY + "/search":
                self.requests.append((url, params))
                q = params["query"]
                return Response(200, {"icons": {"ship": ["tabler:ship", "game-icons:cargo-ship", "mdi:ferry"],
                                             "cargo ship": ["tabler:ship", "game-icons:cargo-ship"],
                                             "anchor": ["mdi:anchor", "game-icons:anchor"]}.get(q, [])})
            if url == art.ICONIFY + "/tabler.json":
                return Response(200, {"icons": {"ship": {"body": '<path fill="none" stroke="currentColor" d="M2 20h20M4 18l2-8h12l2 8"/>'}},
                                   "width": 24, "height": 24})
            if url == art.ICONIFY + "/game-icons.json":
                return Response(200, {"icons": {n: {"body": '<path fill="currentColor" d="' + "M10 10 L40 60 Q80 90 120 140 " * 20 + 'Z"/>'}
                                             for n in ("cargo-ship", "anchor")}, "width": 512, "height": 512})
            if url == art.ICONIFY + "/mdi.json":
                return Response(200, {"icons": {n: {"body": '<path fill="currentColor" d="M2 2h20v20H2z"/>'} for n in ("ferry", "anchor")},
                                   "width": 24, "height": 24})
            return super().get(url, params, headers, timeout)

    s2 = art.Art(os.path.join(d, "icon2"), session=SetSession())
    ship = s2.icon("cargo ship")
    check(ship and ship["id"] == "game-icons:cargo-ship" and ship["credit"],
            f"several sets searched and the best drawing chosen; line icon dropped, attribution added ({ship and ship['id']})")
    capa = s2.icon("anchor")
    check(capa and capa["id"] == "game-icons:anchor", f"style unity: continues with the same set within a video ({capa and capa['id']})")
    from app.art import icon_suitable, ICON_SYNONYM
    check(ICON_SYNONYM["pool"] == "swimming pool" and not icon_suitable("swimming pool", "pool-8-ball")
            and icon_suitable("swimming pool", "pool") and icon_suitable("swimming pool", "swimming-pool"),
            "no billiard ball chosen for \"pool\" (swimming pool)")
    check(not icon_suitable("gold bar", "bar-chart") and icon_suitable("gold bar", "gold-bar")
            and icon_suitable("brain", "brain-bold") and not icon_suitable("swimming pool", "person-swimming"),
            "the icon name must show the same thing as the query (an unrelated extra word is dropped)")

    print("\nWorld map:")
    countries = s.world()
    check(len(countries) == 3 and countries[0]["name"] == "Greenland" and abs(countries[0]["rings"][0][0][0] + 73) < 0.1,
            "TopoJSON decoded (quantization + delta encoding)")
    check(art.find_country("USA", countries) == "United States of America" and art.find_country("greenland", countries) == "Greenland"
            and art.find_country("Atlantis", countries) is None, "country names matched via aliases")

    print("\nApplying to the plan:")
    plan = {"scenes": [
        {"type": "illus_hero", "data": {"title": "x", "art": "Somniosus microcephalus|shark"}},
        {"type": "anatomy", "data": {"title": "x", "art": "Zzz none|qwxyz", "callouts": []}},
        {"type": "icon_stats", "data": {"items": [{"icon": "snowflake", "value": "1", "label": "a"}, {"icon": "qwxyz", "value": "2", "label": "b"}]}},
        {"type": "map_focus", "data": {"title": "x", "countries": ["Greenland", "Iceland", "Mars"]}},
        {"type": "size_compare", "data": {"subject": {"label": "x", "size": 6.4, "art": "icon:rocket"}, "ref": "human"}},
        {"type": "big_number", "data": {}}]}
    credits = art.prepare_art(plan, s)
    sc = plan["scenes"]
    check(sc[0]["assets"]["art"]["kind"] == "silhouette", "illus_hero got a silhouette")
    check(sc[1]["assets"]["art"] is None, "a drawing that isn't found stays empty (the scene uses a fallback drawing)")
    check(sc[2]["assets"]["icons"][0] is not None and sc[2]["assets"]["icons"][1] is None, "icon list matched in order")
    check(sc[3]["assets"]["map"]["accent"] == ["Greenland", "Iceland"], "countries to highlight on the map matched")
    check(sc[4]["assets"]["art"]["kind"] == "colored", "icon: prefixed drawing came from the colored set")
    check("assets" not in sc[5], "template without a drawing left untouched")
    check("Silhouette: Ayşe Bilim / PhyloPic (CC BY 3.0)" in credits and "Map: Natural Earth (public domain)" in credits,
            f"attributions collected: {credits}")

    print("\nStory map (map_story):")

    class MapSource:
        def __init__(self):
            self.requested = []

        def world(self, resolve="110m"):
            self.requested.append(resolve)
            frame = lambda lo, la, r=1: [[[lo - r, la - r], [lo + r, la - r], [lo + r, la + r], [lo - r, la + r]]]
            if resolve == "50m":
                return [{"name": "Russia", "rings": frame(21, 54.7, 0.6) + frame(60, 60, 20)},
                        {"name": "Lithuania", "rings": frame(24, 55.3)}, {"name": "Singapore", "rings": frame(103.8, 1.35, 0.2)}]
            return [{"name": "Russia", "rings": frame(60, 60, 20)}, {"name": "Lithuania", "rings": frame(24, 55.3, 1.2)},
                    {"name": "United States of America", "rings": frame(-100, 40, 15)}]
    hk = MapSource()
    plan = {"scenes": [{"type": "map_story", "data": {"steps": [
        {"when": "1945", "highlight": [{"country": "Russian Federation", "side": "a"}]},
        {"when": "1991", "highlight": [{"country": "Lithuania", "side": "b"}], "focus": {"lat": 55, "lon": 22.5, "span_km": 900}},
        {"points": [{"lat": 1.35, "lon": 103.8}], "highlight": [{"country": "Singapore"}, {"country": "Atlantis"}]}]}}]}
    credits = art.prepare_art(plan, hk)
    m = plan["scenes"][0]["assets"]["map"]
    names = [u["name"] for u in m["countries"]]
    check(m["match"] == {"Russian Federation": "Russia", "Lithuania": "Lithuania", "Singapore": "Singapore"},
            f"country names in the steps matched to the map names (unknown ones skipped): {m['match']}")
    check(hk.requested == ["110m", "50m"] and "Singapore" in names and names.count("Lithuania") == 1
            and "United States of America" in names,
            f"detailed borders added for a small focus and a small country missing from the map, distant countries stayed coarse: {names}")
    check("Map: Natural Earth (public domain)" in credits, "map attribution added")
    hk2 = MapSource()
    p2 = {"scenes": [{"type": "map_story", "data": {"steps": [{"highlight": [{"country": "USA"}],
          "arrows": [{"from": {"lat": 40, "lon": -100}, "to": {"lat": 55, "lon": 37}}]}]}}]}
    art.prepare_art(p2, hk2)
    check(hk2.requested == ["110m"] and p2["scenes"][0]["assets"]["map"]["match"] == {"USA": "United States of America"},
            "no detailed map is downloaded for an intercontinental story")

    print("\nTemplate validation:")
    h = templates.validate_scene(1, {"type": "map_focus", "dur": 4, "say": "x", "data": {"title": "x"}})
    check(any("at least one" in x for x in h), "empty map is rejected")
    h = templates.validate_scene(1, {"type": "map_focus", "dur": 4, "say": "x",
                                    "data": {"title": "x", "markers": [{"label": "a", "lat": 95, "lon": 10}]}})
    check(any("latitude" in x for x in h), "invalid coordinate rejected")
    h = templates.validate_scene(1, {"type": "depth_scale", "dur": 4, "say": "x", "data": {
        "title": "x", "direction": "down", "unit": "m", "max": 100, "items": [{"label": "a", "value": 150}, {"label": "b", "value": 10}]}})
    check(any("max" in x for x in h), "depth beyond max is rejected")
    flight = {"type": "flight_profile", "dur": 8, "say": "x", "data": {"title": "x", "points": [
        {"alt": 0, "x": 0}, {"alt": 41000, "x": 40}, {"alt": 0, "x": 77}], "events": [{"at": 1, "text": "Engines stop", "kind": "failure"}]}}
    check(templates.validate_scene(1, flight) == [], "a valid flight profile is accepted")
    flight["data"]["points"][2]["x"] = 30
    flight["data"]["events"][0]["at"] = 5
    h = templates.validate_scene(1, flight)
    check(any("x (minutes)" in x for x in h) and any("events" in x for x in h),
            f"minutes going backwards and events at non-existent points are rejected: {h}")
    file = {"type": "case_file", "dur": 6, "say": "x", "data": {"case": "The Great Train Robbery",
             "fields": [{"label": "Date", "value": "8 August 1963"}, {"label": "Stolen", "value": "£2.6 million"}], "stamp": "CONVICTED"}}
    check(templates.validate_scene(1, file) == [] and "case_file" in templates.DRAWN and "flight_profile" in templates.DRAWN,
            "a valid file scene is accepted, the two new templates count as drawn")
    file["data"]["fields"] = [{"label": "Date", "value": "x"}]
    check(any("2-5" in x for x in templates.validate_scene(1, file)), "a single-field file is rejected")

    print("\nVideo-specific design:")
    t = design.resolve_design({}, "The longest-living shark", "mysterious", 3)
    check(t["palette"] == "deep_ocean", f"palette chosen from the topic ({t['palette']})")
    t2 = design.resolve_design({"palette": "desert", "motif": "contours", "art_style": "line"}, "x")
    check(t2 == {"palette": "desert", "motif": "contours", "art_style": "line"}, "the AI's valid choice is kept")
    t3 = design.resolve_design({"palette": "fabricated"}, "Planet Mars", "", 1)
    check(t3["palette"] == "night_sky", "invalid palette fixed from the topic")
    theme = design.apply_to_theme({"brand": "X", "accent": "#ff7a1a", "bg": "pop", "style": "pop"}, t)
    check(theme["accent"] == design.PALETTES["deep_ocean"]["accent"] and theme["design"]["motif"] == t["motif"]
            and theme["style"] == "pop", "the channel style is kept, color and background become video-specific")
    json.dumps(theme)


if __name__ == "__main__":
    tests()
    print(f"\n{'ALL TESTS PASSED' if not ERRORS else str(len(ERRORS)) + ' TESTS FAILED'} [art]")
    sys.exit(1 if ERRORS else 0)
