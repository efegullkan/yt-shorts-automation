"""Renders short demo videos without any API key (no AI, no TTS, no network).

    python scripts/render_demo.py                # all designs -> data/demo/<design>.mp4
    python scripts/render_demo.py pop space      # only some designs

Useful to check that Chromium, FFmpeg and the scene engine work before configuring anything else.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from engine import render  # noqa: E402

DEMOS = {
    "pop": {
        "theme": {"brand": "ANIMAL EXTREMES", "accent": "#ff7a1a", "source": "", "bg": "pop", "style": "pop", "lang": "en"},
        "scenes": [
            {"type": "hook_title", "dur": 2.6, "say": "This bird is faster than a Formula 1 car.",
             "data": {"lines": ["THIS BIRD IS", "FASTER THAN", "AN F1 CAR"], "highlight": 2, "emoji": "🦅"}},
            {"type": "big_number", "dur": 3.2, "say": "Diving at its prey, a peregrine falcon can reach about 390 kilometres per hour.",
             "data": {"label": "Peregrine falcon dive", "value": 390, "decimals": 0, "suffix": " km/h",
                      "caption": "The fastest animal on Earth"}},
            {"type": "bar_compare", "dur": 3.6, "say": "That is faster than an F1 car and more than three times a car on the highway.",
             "data": {"title": "Top speed (km/h)", "items": [
                 {"label": "Peregrine (dive)", "value": 390, "highlight": True, "emoji": "🦅"},
                 {"label": "Formula 1 car", "value": 372, "emoji": "🏎️"},
                 {"label": "Car on the highway", "value": 120, "emoji": "🚗"}]}},
        ],
    },
    "paper": {
        "theme": {"brand": "GERMAN BITES", "accent": "#e63946", "source": "", "bg": "paper", "style": "paper", "lang": "en"},
        "scenes": [
            {"type": "hook_title", "dur": 2.6, "say": "Germans say this a hundred times a day.",
             "data": {"lines": ["GERMANS SAY THIS", "100 TIMES", "A DAY"], "highlight": 1, "emoji": "🇩🇪"}},
            {"type": "word_card", "dur": 5.4, "say": "Passt schon means it's fine, no worries.",
             "data": {"word": "Passt schon", "pronunciation": "pahst shohn", "meaning": "It's fine / no worries",
                      "example": "Ich bin spät dran. – Passt schon!", "example_translation": "I'm running late. – No worries!",
                      "language_tag": "GERMAN"}},
        ],
    },
    "neon": {
        "theme": {"brand": "CHIP DAILY", "accent": "#a855f7", "source": "Sources: company reports", "bg": "neon", "style": "neon", "lang": "en"},
        "scenes": [
            {"type": "hook_title", "dur": 2.6, "say": "Your next phone battery might last a whole week.",
             "data": {"lines": ["A PHONE BATTERY", "THAT LASTS", "A WHOLE WEEK?"], "highlight": 2, "emoji": "🔋"}},
            {"type": "big_number", "dur": 3.0, "say": "New silicon-carbon cells hold around twenty percent more energy.",
             "data": {"label": "Capacity gain vs. lithium-ion", "value": 20, "decimals": 0, "prefix": "+", "suffix": "%",
                      "caption": "Same size, more charge"}},
            {"type": "bar_compare", "dur": 3.4, "say": "In practice that is roughly one extra day between charges.",
             "data": {"title": "Days per charge (typical use)", "items": [
                 {"label": "Lithium-ion", "value": 1.5, "emoji": "📱"},
                 {"label": "Silicon-carbon", "value": 2.5, "highlight": True, "emoji": "⚡"}]}},
        ],
    },
    "space": {
        "theme": {"brand": "COSMIC SCALE", "accent": "#ffd24a", "source": "Source: NASA", "bg": "space", "style": "space", "lang": "en"},
        "scenes": [
            {"type": "hook_title", "dur": 2.6, "say": "How many Earths fit inside Jupiter?",
             "data": {"lines": ["HOW MANY EARTHS", "FIT INSIDE", "JUPITER?"], "highlight": 0, "emoji": "🪐"}},
            {"type": "scale_compare", "dur": 4.0, "say": "Side by side, Jupiter is about eleven times wider than Earth.",
             "data": {"title": "True proportions", "items": [
                 {"label": "Jupiter", "size": 11.2, "texture": "jupiter"},
                 {"label": "Earth", "size": 1, "texture": "earth"}], "note": "Diameter: 11.2 × Earth"}},
            {"type": "big_number", "dur": 3.0, "say": "By volume, more than thirteen hundred Earths would fit inside.",
             "data": {"label": "Earths that fit inside Jupiter", "value": 1321, "decimals": 0,
                      "caption": "By volume"}},
        ],
    },
}


def main(names):
    out_dir = os.path.join(ROOT, "data", "demo")
    os.makedirs(out_dir, exist_ok=True)
    for name in names or list(DEMOS):
        demo = DEMOS[name]
        path = os.path.join(out_dir, f"{name}.mp4")
        info = render.generate_video([dict(s) for s in demo["scenes"]], path, theme=demo["theme"])
        print(f"{name}: {path} ({info['duration_sec']} s, rendered in {info['render_sec']} s)")


if __name__ == "__main__":
    unknown = [n for n in sys.argv[1:] if n not in DEMOS]
    if unknown:
        sys.exit(f"Unknown design(s): {', '.join(unknown)}. Choose from: {', '.join(DEMOS)}")
    main(sys.argv[1:])
