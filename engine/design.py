"""
Per-video visual identity: colour palette, background motif and drawing style.

While writing the script the AI makes three short choices for the topic ("design": palette / motif / art_style); no extra API
call is needed. If the choice is invalid or missing, a deterministic choice is made from the topic text and the music mood.
The channel's fonts, card style and brand name stay the same (the channel is recognisable); colour, background and drawing
language are unique to the video.
"""
import hashlib

# Every palette: dark background gradient (top, middle, bottom), accent, second accent, shine (glow) and light-theme background
PALETTES = {
    "deep_ocean":  {"background": ["#063a52", "#03243a", "#010d18"], "accent": "#3fe0d0", "second": "#ffb347", "shine": "#7ff3ff",
                    "light": ["#e6f4f6", "#d3eaee"], "name": "Deep ocean"},
    "arctic_ice":  {"background": ["#1b3f5c", "#0f2740", "#06111e"], "accent": "#a6ecff", "second": "#ff8a5b", "shine": "#e8fbff",
                    "light": ["#eef6fa", "#dbe9f2"], "name": "Glacier"},
    "coral_reef":  {"background": ["#0b4a5c", "#062d40", "#03141f"], "accent": "#ff6f61", "second": "#3fe0d0", "shine": "#ffd6cf",
                    "light": ["#fdf0ec", "#f4e0da"], "name": "Coral"},
    "savanna":     {"background": ["#4a260c", "#2a1509", "#120904"], "accent": "#ffb02e", "second": "#e8602a", "shine": "#ffe2a8",
                    "light": ["#f8eedd", "#efdfc4"], "name": "Savanna"},
    "jungle":      {"background": ["#0f3b25", "#082516", "#030f09"], "accent": "#8be38a", "second": "#ffd166", "shine": "#d8ffc9",
                    "light": ["#eef6e9", "#dfeed6"], "name": "Forest"},
    "desert":      {"background": ["#4b3018", "#2c1c0c", "#130b04"], "accent": "#f4a259", "second": "#ffe0a3", "shine": "#ffe9c9",
                    "light": ["#faf1e2", "#f1e2c9"], "name": "Desert"},
    "volcanic":    {"background": ["#3a0e08", "#1f0705", "#0b0302"], "accent": "#ff5a1f", "second": "#ffd23f", "shine": "#ffb38a",
                    "light": ["#fbece6", "#f3dbd1"], "name": "Volcano"},
    "night_sky":   {"background": ["#141a4a", "#0a0e2a", "#03040e"], "accent": "#ffd24a", "second": "#8b9bff", "shine": "#fff2c2",
                    "light": ["#eef0fb", "#dde1f5"], "name": "Night sky"},
    "laboratory":  {"background": ["#0e2a40", "#09192a", "#040b14"], "accent": "#5ce1e6", "second": "#b388ff", "shine": "#d4fbff",
                    "light": ["#eef7f9", "#dceef2"], "name": "Laboratory"},
    "technology":  {"background": ["#16113c", "#0c0924", "#04030d"], "accent": "#8b6bff", "second": "#22d3ee", "shine": "#d9ccff",
                    "light": ["#f1effb", "#e2ddf6"], "name": "Technology"},
    "history":     {"background": ["#3b2610", "#22160a", "#0d0804"], "accent": "#d9ab52", "second": "#c2412f", "shine": "#ffe7b5",
                    "light": ["#f6eedc", "#ebdfc5"], "name": "History"},
    "cute":        {"background": ["#3c1442", "#230b28", "#0f0511"], "accent": "#ff86c0", "second": "#ffd166", "shine": "#ffd9ee",
                    "light": ["#fbeef5", "#f3dde9"], "name": "Cute"},
    "danger":      {"background": ["#2c0c0c", "#180606", "#090202"], "accent": "#ff4040", "second": "#ffd23f", "shine": "#ffb0a8",
                    "light": ["#fbeceb", "#f2d9d7"], "name": "Danger"},
    "finance":     {"background": ["#123a2c", "#0b231b", "#04100b"], "accent": "#f2c14e", "second": "#3ddc97", "shine": "#fff1c7",
                    "light": ["#f3f1e6", "#e6e2cf"], "name": "Money / economy"},
    "sky":         {"background": ["#174a7c", "#0e3058", "#06172e"], "accent": "#ffd166", "second": "#9ad1ff", "shine": "#ffffff",
                    "light": ["#edf5fd", "#d9e9f8"], "name": "Sky"},
    "stadium":     {"background": ["#0f3d22", "#0a2716", "#030f08"], "accent": "#f5f7fa", "second": "#ffd23f", "shine": "#e9fff0",
                    "light": ["#eef5ee", "#dbeadb"], "name": "Stadium / football"},
    "industrial":  {"background": ["#2b3036", "#1a1d21", "#0a0b0d"], "accent": "#ff9f1c", "second": "#7fb8e0", "shine": "#ffe2b8",
                    "light": ["#f1f1ee", "#e0e0db"], "name": "Steel / engineering"},
}

# Background motifs (drawn in code inside engine.js)
MOTIFS = {
    "waves": "Waves", "contours": "Topographic lines", "grid": "Technical grid", "stars": "Stars",
    "bubbles": "Bubbles", "dots": "Dot matrix", "rays": "Light beams", "hexagons": "Hexagons",
    "particles": "Dust particles",
}

# Drawing styles (applied to vector drawings)
DRAWING_STYLES = {
    "flat": "Flat colour, soft gradient", "line": "Thin line + light fill", "glow": "Glowing outline",
    "duotone": "Two-tone, patterned texture",
}

# Hint words → palette / motif (when the AI doesn't choose)
_HINT = [
    (("futbol", " maç", " goal", "derbi", "stadyum", "transfer", "süper lig", "football", "soccer", "fußball", "stadion",
      "bundesliga"), "stadium", "dots"),
    (("köpekbalı", "balina", "okyanus", "sea", "balık", "ahtapot", "shark", "whale", "ocean", "sea", "fish", "meer", "hai"),
     "deep_ocean", "rays"),
    (("buz", "kutup", "arktik", "antarktika", "penguen", "ice", "arctic", "polar", "eis"), "arctic_ice", "particles"),
    (("mercan", "resif", "coral", "reef"), "coral_reef", "bubbles"),
    (("aslan", "zürafa", "fil", "savan", "çita", "lion", "savanna", "elephant", "cheetah"), "savanna", "contours"),
    (("orman", "yağmur ormanı", "jungle", "forest", "wald", "maymun", "kurbağa"), "jungle", "particles"),
    (("çöl", "deve", "kum", "desert", "wüste"), "desert", "contours"),
    (("volkan", "lav", "ateş", "volcano", "lava", "fire"), "volcanic", "particles"),
    (("space", "gezegen", "yıldız", "galaksi", " ay ", "space", "planet", "star", "weltraum"), "night_sky", "stars"),
    (("zehir", "tehlike", "yılan", "akrep", "venom", "danger", "snake", "giftig"), "danger", "hexagons"),
    (("kuş", "kartal", "şahin", "uç", "bird", "eagle", "falcon", "vogel"), "sky", "contours"),
    (("beyin", "hücre", "dna", "bilim", "vücut", "brain", "cell", "science"), "laboratory", "hexagons"),
    (("yapay zeka", "robot", "bilgisayar", "telefon", "tech", "computer"), "technology", "grid"),
    (("date", "osmanlı", "roma", "antik", "savaş", "history", "empire", "geschichte"), "history", "dots"),
    (("kedi", "köpek", "yavru", "cat", "dog", "puppy", "katze", "hund"), "cute", "dots"),
    (("para", "ekonomi", "altın", "banka", "rich", "price", "enflasyon", "borç", "maaş", "vergi", "şirket", "ticaret",
      "money", "economy", "gold", "bank", "price", "geld", "wirtschaft"), "finance", "grid"),
    (("köprü", "tünel", " baraj", "gökdelen", "mühendis", "inşaat", "şebeke", "liman", "fabrika", "boru hattı",
      "bridge", "tunnel", " dam ", "engineering", "brücke"), "industrial", "grid"),
]
_MOOD_PALETTE = {"energetic": "technology", "playful": "cute", "mysterious": "night_sky", "calm": "laboratory",
              "epic": "volcanic", "emotional": "sky"}


def _seed(*parts):
    return int(hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:8], 16)


def resolve_design(choice, topic="", mood="", seed=0):
    """Validates the AI's choice and fills in what's missing from the topic.
    Returns: {"palette", "motif", "art_style"} (always valid names)."""
    choice = choice if isinstance(choice, dict) else {}
    text = f" {topic.lower()} "
    hint_palette = hint_motif = None
    for words, p, m in _HINT:
        if any(k in text for k in words):
            hint_palette, hint_motif = p, m
            break
    palette = choice.get("palette") if choice.get("palette") in PALETTES else (hint_palette or _MOOD_PALETTE.get(mood) or
                                                                         list(PALETTES)[_seed(topic, seed) % len(PALETTES)])
    motif = choice.get("motif") if choice.get("motif") in MOTIFS else (hint_motif or
                                                                     list(MOTIFS)[_seed(topic, "m", seed) % len(MOTIFS)])
    style = choice.get("art_style") if choice.get("art_style") in DRAWING_STYLES else \
        list(DRAWING_STYLES)[_seed(topic, "s", seed) % len(DRAWING_STYLES)]
    return {"palette": palette, "motif": motif, "art_style": style}


def apply_to_theme(theme, design):
    """Adds the video's design to the channel theme: the accent colour comes from the palette, the background becomes 'topic'."""
    if not design or design.get("palette") not in PALETTES:
        return theme
    p = PALETTES[design["palette"]]
    t = dict(theme)
    t["accent"] = p["accent"]
    t["design"] = {"palette": design["palette"], "background": p["background"], "light_background": p["light"], "accent": p["accent"],
                    "second": p["second"], "shine": p["shine"], "motif": design.get("motif") or "particles",
                    "style": design.get("art_style") or "flat"}
    return t
