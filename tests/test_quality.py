"""
Automatic quality check tests (AI-free). Run: python -m tests.test_quality
"""
import os
import subprocess
import sys
import tempfile

from app.quality import evaluate

ERRORS = []


def check(condition, description):
    print(("  ✓ " if condition else "  ✗ ") + description)
    if not condition:
        ERRORS.append(description)


def _video(path, colors, duration=2.0):
    """Small test video where every scene is a single color (with an optional pattern)."""
    inputs, filter = [], []
    for i, r in enumerate(colors):
        inputs += ["-f", "lavfi", "-i", f"{r}=s=270x480:d={duration}:r=10" if r.startswith("testsrc") else
                     f"color=c={r}:s=270x480:d={duration}:r=10"]
        filter.append(f"[{i}:v]")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *inputs, "-filter_complex",
                    "".join(filter) + f"concat=n={len(colors)}:v=1:a=0", "-pix_fmt", "yuv420p", path], check=True)


def main():
    d = tempfile.mkdtemp()
    ED = {"editor": {"scores": {k: 8 for k in ("hook", "accuracy", "language", "clarity", "visuals", "pacing", "ending")}},
          "topic": {"score": 8.4}}
    print("Slideshow-like video:")
    single = os.path.join(d, "single.mp4")
    _video(single, ["0x0b2a3a"] * 8)
    kind = ["hook_title", "big_number", "icon_stats", "fact_card", "icon_stats", "process_flow", "fact_card", "question_cta"]
    bad = evaluate({"scenes": [{"type": t, "dur": 2.0} for t in kind]}, ED, single, target_duration=12)
    check(not bad["passed"] and bad["criteria"]["slide_not"] < 4 and bad["criteria"]["variety"] < 4,
            f"monotonous, card-heavy video did not pass ({bad['score']}/10)")
    check(any("card" in s for s in bad["issues"]) and any("No real image of the topic" in s for s in bad["issues"])
            and any("look too similar to each other" in s for s in bad["issues"]), "issues written out clearly")

    print("\nVaried video with photos:")
    good_v = os.path.join(d, "good.mp4")
    _video(good_v, ["0x1a5d8a", "testsrc", "0xe8d9b0", "0x0b0b0b", "testsrc2", "0x7a2e1a", "0xffffff", "0x2f6b2f"])
    kind = ["hook_title", "photo_hero", "depth_scale", "map_focus", "photo_card", "line_chart", "size_compare", "question_cta"]
    sah = [{"type": t, "dur": 2.0, "media": [{"f": 1}] if i in (0, 1, 4, 5) else []} for i, t in enumerate(kind)]
    good = evaluate({"scenes": sah}, ED, good_v, target_duration=16)
    check(good["passed"] and good["score"] > bad["score"] + 2, f"varied video passed ({good['score']}/10)")
    check(evaluate({"scenes": sah}, ED, None)["score"] > 0, "works without a video file too (from the plan only)")
    print("\nContent and layout checks:")
    sah2 = [dict(x) for x in sah]
    sah2[2] = dict(sah2[2], say="In level flight it glides at about a hundred kilometres per hour.", dur=3.0)
    sah2[3] = dict(sah2[3], say="In level flight it glides at about a hundred kilometres per hour.", dur=3.0)
    sah2[5] = dict(sah2[5], type="process_flow", data={"title": "Av dalışı nasıl işler?"}, say="That way the falcon speeds up even more and glides.")
    sah2[-1] = dict(sah2[-1], say="Did you know this?", data={"lines": ["Did you know this?"], "button": "Comment"})
    q = evaluate({"scenes": sah2}, ED, None, audit=[{"kind": "overflow", "text": "Very long label", "scene": 4}])
    text = " | ".join(q["issues"])
    check("The same narration is read in two scenes" in text and "The ending is a generic pattern" in text and "Av dalışı nasıl işler?" in text
            and "Text overflowing the screen (scene 4)" in text and q["criteria"]["layout"] < 8,
            "repeated sentence, generic ending, title missing from the voiceover and overflowing text reported")
    print("\n" + ("ALL TESTS PASSED [quality]" if not ERRORS else f"{len(ERRORS)} TESTS FAILED [quality]"))
    return 0 if not ERRORS else 1


if __name__ == "__main__":
    sys.exit(main())
