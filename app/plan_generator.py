"""
Video plan generator.

STAGE 1: returned a fixed, hand-written sample plan (the Jupiter video).
Since STAGE 2: the same function signature is wired to the LLM pipeline
(topic selection -> research -> script -> editor -> scene plan).
The dashboard and the worker don't know what's inside this file; they only call generate_plan(channel).
"""
import copy

SAMPLE_PLAN = {
    "meta": {
        "topic": "Jupiter vs Earth",
        "title": "How Many Earths Fit Inside Jupiter? #shorts",
        "description": ("Jupiter is about 11 times wider than Earth, and 1,321 Earths fit inside it. "
                     "So how many Earths would fit inside Saturn? Write your guess in the comments!\n\n"
                     "Source: NASA Jupiter and Earth fact sheets"),
        "sources": ["https://science.nasa.gov/jupiter/jupiter-facts/",
                      "https://nssdc.gsfc.nasa.gov/planetary/factsheet/"],
        "generator": "sample_plan_v1",
    },
    "scenes": [
        {"type": "hook", "dur": 3.0, "say": "Jüpiter'in içine kaç Dünya sığar?", "captions": False},
        {"type": "diameter", "dur": 6.0, "say": "First, let's line them up: Jupiter is about 11 times wider than Earth."},
        {"type": "volume", "dur": 6.5, "say": "But the real shock is the volume: exactly 1,321 Earths fit inside."},
        {"type": "mass", "dur": 6.0, "say": "Yet its mass is only about 318 Earths, because it is almost entirely gas."},
        {"type": "redspot", "dur": 6.5, "say": "And the red spot on top is a storm wider than Earth itself."},
        {"type": "day", "dur": 6.0, "say": "And a day there lasts only about 10 hours."},
        {"type": "cta", "dur": 4.5, "say": "How many Earths do you think fit inside Saturn? Tell us in the comments!", "captions": False},
    ],
}


def generate_plan(channel, previous=None, red=None):
    """Returns a video plan for the channel. previous/reject: the rejected video and its reason (used by the AI pipeline)."""
    plan = copy.deepcopy(SAMPLE_PLAN)
    plan["meta"]["channel_lang"] = channel["lang"]
    if red:
        plan["meta"]["previous_red"] = {"reason": red.get("reason"), "not": red.get("not") or ""}
    return plan
