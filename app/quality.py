"""
Automatic quality check — makes no AI call (free).

After rendering it measures both the scene plan and the rendered video itself:
  - topic strength (idea gate score), opening (is there a real image in the first scene), story/narration (editor scores),
  - visual repetition and "slideshow" feel: share of card templates, repeated templates/numbers, and how similar the small
    frames taken from the middle of each scene are (same dark background + same card = low variety),
  - pacing: scene lengths and total length.
A low-scoring video isn't considered ready to publish: it waits in the dashboard with a warning (optionally regenerated automatically).
Calibration (November 2026 videos, average frame difference between scenes): monotonous dark-card videos 0.13-0.16,
varied videos with real photos 0.27.
"""
import logging
import re
import subprocess

log = logging.getLogger(__name__)

CARD = {"fact_card", "icon_stats", "process_flow", "ranking", "timeline", "news_brief", "word_card", "chat", "versus"}
PHOTO = {"photo_hero", "photo_card", "photo_split"}
WEIGHT = {"topic": 0.10, "opening": 0.12, "story": 0.14, "visual_relation": 0.12, "variety": 0.14, "tempo": 0.09,
           "slide_not": 0.12, "real": 0.11, "layout": 0.06}
# which criterion belongs to which production stage (on a low score only that stage is rerun)
VISUAL_CRITERIA = {"opening", "visual_relation", "variety", "slide_not", "real", "layout"}
SCRIPT_CRITERIA = {"topic", "story", "tempo"}
NAMES = {"topic": "Topic strength", "opening": "First seconds", "story": "Story flow", "visual_relation": "Visual-narration fit",
         "variety": "Visual variety", "tempo": "Tempo", "slide_not": "Not a slideshow",
         "real": "Real footage", "layout": "Text layout"}


def _frame(path, t):
    import numpy as np
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{max(0.0, t):.2f}", "-i", path, "-frames:v", "1",
                        "-vf", "scale=36:64", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=60)
    a = np.frombuffer(r.stdout, np.uint8)
    return a.reshape(64, 36, 3).astype("float32") if a.size == 64 * 36 * 3 else None


def _signature(k):
    import numpy as np
    g = k.mean(axis=2) / 255.0
    q = (k // 64).astype(int)
    h = np.bincount((q[..., 0] * 16 + q[..., 1] * 4 + q[..., 2]).ravel(), minlength=64) / (64 * 36)
    return g, h


def _distance(a, b):
    import numpy as np
    return float(np.abs(a[0] - b[0]).mean()) + float(np.abs(a[1] - b[1]).sum()) / 4


def visual_variety(video_path, times):
    """Average distance between the frames at the given moments and the most similar consecutive pairs.
    Returns: {"average", "brightness_std", "similar_pairs": [(i, j)]} or None (without ffmpeg/numpy)."""
    try:
        import numpy as np
        signatures = []
        for t in times:
            k = _frame(video_path, t)
            signatures.append(_signature(k) if k is not None else None)
    except Exception as e:                       # the quality check never brings production down
        log.info("Frame measurement failed: %s", e)
        return None
    valid = [(i, x) for i, x in enumerate(signatures) if x is not None]
    if len(valid) < 3:
        return None
    d = [_distance(a[1], b[1]) for k, a in enumerate(valid) for b in valid[k + 1:]]
    similar = [(a[0] + 1, b[0] + 1) for a, b in zip(valid, valid[1:]) if _distance(a[1], b[1]) < 0.05]
    return {"average": round(sum(d) / len(d), 3),
            "brightness_std": round(float(np.std([x[1][0].mean() for x in valid])), 3),
            "similar_pairs": similar}


def _limit(x):
    return round(max(0.0, min(10.0, x)), 1)


def evaluate(plan, notes=None, video_path=None, target_duration=None, threshold=6.5, audit=None, last_outros=None):
    """audit: layout problems the browser found during render (overflowing / small / clipped text).
    last_outros: closing sentences of the channel's previous videos (the same pattern must not repeat)."""
    from .ai.pipeline import screen_narration_match, outro_issue, _narration_norm
    """Returns: {"score", "criteria": {name: score}, "issues": [text], "passed": bool, "measurement": {...}}"""
    notes = notes or {}
    scenes = plan.get("scenes") or []
    n = max(1, len(scenes))
    kind = [s.get("type") for s in scenes]
    ed = (notes.get("editor") or {}).get("scores") or {}
    issues, k = [], {}

    # topic: idea gate score (neutral if missing for older topics from the pool)
    kp = (notes.get("topic") or {}).get("score")
    k["topic"] = _limit(float(kp) * 1.15 - 1.0) if kp else 6.5
    if kp and kp < 7.6:
        issues.append(f"Low topic score ({kp}).")

    # opening: a real photo or drawing of the topic in the first scene, hook score
    first = scenes[0] if scenes else {}
    has_visual = bool(first.get("media")) or bool((first.get("assets") or {}).get("art")) or first.get("type") in PHOTO
    k["opening"] = _limit((7.5 if has_visual else 3.5) * 0.5 + float(ed.get("hook", 6)) * 0.5)
    if not has_visual:
        issues.append("No real image of the topic at the opening (the first second is an empty background + text).")

    # story: the editor's clarity / pacing / ending scores (if the editor didn't run, the story counts as unchecked)
    if not ed:
        issues.append("The script did not go through the editor (story flow unchecked).")
    k["story"] = _limit((float(ed.get("clarity", 5)) + float(ed.get("pacing", 5)) + float(ed.get("ending", 5))) / 3)
    # the same sentence read in two scenes and a generic / repeated ending
    from difflib import SequenceMatcher
    norm = [_narration_norm(s.get("say")) for s in scenes]
    repeat_sentence = [(i + 1, j + 1) for i in range(len(norm)) for j in range(i + 1, len(norm))
                    if len(norm[i]) > 12 and SequenceMatcher(None, norm[i], norm[j]).ratio() >= 0.85]
    if repeat_sentence:
        k["story"] = _limit(k["story"] - 2.5)
        issues.append(f"The same narration is read in two scenes: scene {repeat_sentence[:3]}.")
    # disjointed narration: most scenes are fragments of a few words ("Strait of Malacca," / "2.8 kilometres.") → no story
    search = [x for x in scenes if x.get("type") not in ("hook_title", "question_cta", "outro")]
    part = [i for i, x in enumerate(scenes, 1) if x in search and len((x.get("say") or "").split()) < 10]
    if search and len(part) > len(search) // 3:
        k["story"] = _limit(k["story"] - 3.0 * len(part) / len(search))
        issues.append(f"Disjointed narration: {len(part)}/{len(search)} scenes are shorter than 10 words (no explanation, like titles).")
    # do the concepts in the story outline actually appear in the narration (an unexplained concept = a video nobody understands)
    from .ai.pipeline import concept_mentioned
    narration = " ".join(s.get("say") or "" for s in scenes)
    missing = [c.get("term") for c in ((notes or {}).get("narrative") or {}).get("concepts") or []
             if c.get("term") and not concept_mentioned(c["term"], narration)]
    if missing:
        k["story"] = _limit(k["story"] - 2.0 * len(missing))
        issues.append(f"A concept from the story is not explained in the narration: {', '.join(missing)}.")
    if scenes:
        ks = outro_issue(scenes[-1], last_outros or ())
        if ks:
            k["story"] = _limit(k["story"] - 1.5)
            issues.append("The ending is a generic pattern or repeats an earlier ending of the channel.")

    # visual-narration fit: the editor's visual score + the share of scenes backed by a real image
    supported = sum(1 for s in scenes if s.get("media") or s.get("type") not in CARD | {"hook_title", "question_cta", "outro"})
    k["visual_relation"] = _limit(float(ed.get("visuals", 6)) * 0.6 + 10 * supported / n * 0.4)
    mismatched = screen_narration_match(scenes)
    if mismatched:
        k["visual_relation"] = _limit(k["visual_relation"] - 1.5 * len(mismatched))
        issues.append("The on-screen title never appears in the voiceover: "
                        + "; ".join(f"scene {i} \"{b}\"" for i, b in mismatched[:3]) + ".")

    # real footage: coverage of photos and (more valuable) video clips
    video = sum(1 for s in scenes if any((m or {}).get("video") for m in s.get("media") or []))
    photo_s = sum(1 for s in scenes if s.get("media"))
    k["real"] = _limit(10 * min(1.0, (photo_s + video) / max(2.0, n * 0.45)))
    if photo_s + video < max(2, round(n * 0.3)):
        issues.append(f"Too little real footage: {photo_s} scenes have a photo/video ({video} live video).")
    # the same photo or the same search in different scenes (like the same skin texture twice)
    identity, query = {}, {}
    for i, s in enumerate(scenes, 1):
        for m in s.get("media") or []:
            if m.get("id"):
                identity.setdefault(m["id"], []).append(i)
        for q in s.get("broll") or []:
            query.setdefault(str(q).lower().replace("video:", "").strip(), []).append(i)
    same = [v for v in identity.values() if len(v) > 1] + [v for v in query.values() if len(v) > 1]
    if same:
        issues.append(f"The same image/search appears in more than one scene: {same[:3]}.")
    # a photo of the same symbol (tulip, coin...) behind most scenes: the symbol is shown, not the story
    symbol = {}
    for i, s in enumerate(scenes, 1):
        for w in {w for q in s.get("broll") or [] for w in re.findall(r"[a-z]{4,}", str(q).lower().split(":")[-1])}:
            if w not in ("photo", "painting", "close", "field", "flower", "with", "from", "century"):
                symbol.setdefault(w, set()).add(i)
    excessive = sorted(((w, sorted(v)) for w, v in symbol.items() if len(v) > 3), key=lambda x: -len(x[1]))
    if excessive:
        same.append(excessive[0][1])
        issues.append(f"An image of the same symbol appears in {len(excessive[0][1])} scenes ('{excessive[0][0]}'): the symbol is shown instead of the event.")
    # does a single drawing or card stay on screen for too long
    static = [i for i, s in enumerate(scenes, 1)
               if s.get("type") in CARD | {"illus_hero", "anatomy", "type_punch"} and float(s.get("dur") or 0) > 6.5]
    if static:
        issues.append(f"The same drawing/card stays on screen too long: scene {static} (over 6.5 s).")

    # repetition and slideshow feel
    card = sum(1 for t in kind if t in CARD)
    consecutive = sum(1 for a, b in zip(kind, kind[1:]) if a in CARD and b in CARD)
    photo = sum(1 for s in scenes if s.get("media"))
    counter = {}
    for t in kind:
        counter[t] = counter.get(t, 0) + 1
    repeat = sum(c - 2 for c in counter.values() if c > 2) + max(0, counter.get("fact_card", 0) - 1)
    k["slide_not"] = _limit(10 - 12 * max(0.0, card / n - 0.25) - 2.5 * consecutive - 1.5 * repeat
                                + (1 if photo >= 3 else -1.5 if photo <= 1 else 0) - 1.5 * len(same) - 1.0 * len(static))
    if card / n > 0.25:
        issues.append(f"{card}/{n} of the scenes are text/card templates (slideshow feel).")
    if consecutive:
        issues.append(f"Two card templates back to back in {consecutive} places.")
    if photo <= 1:
        issues.append(f"Only {photo} scenes in the video have a real photo.")

    # visual variety: from the rendered video itself (the frame in the middle of each scene)
    measurement = None
    if video_path and scenes:
        time, head = [], 0.0
        for s in scenes:
            dur = float(s.get("dur") or 0)
            time.append(head + dur * 0.6)
            head += dur
        measurement = visual_variety(video_path, time)
    if measurement:
        k["variety"] = _limit((measurement["average"] - 0.11) / 0.15 * 8 + 1 + min(1.0, measurement["brightness_std"] * 12))
        if measurement["average"] < 0.17:
            issues.append(f"The scenes look too similar to each other (variety {measurement['average']}; good videos 0.22+).")
        if len(measurement["similar_pairs"]) >= 2:
            issues.append(f"Consecutive scenes that look almost identical: {measurement['similar_pairs'][:4]}.")
    else:
        k["variety"] = _limit(10 - 1.5 * repeat - 8 * max(0.0, card / n - 0.25))

    # pacing: scene lengths and total length
    durations = [float(s.get("dur") or 0) for s in scenes]
    total = sum(durations)
    long = [i + 1 for i, d in enumerate(durations) if d > 8.5]
    ort = total / n
    k["tempo"] = _limit(10 - 1.2 * len(long) - 2.5 * max(0.0, ort - 5.5)
                          - (2 if target_duration and total > target_duration * 1.15 else 0))
    if long:
        issues.append(f"Scenes that stay too long: {long} (over 8.5 s).")
    # voiceover-picture timing: far too few or too many words for the scene length (the picture drifts away from the audio)
    detached = [i + 1 for i, s in enumerate(scenes)
             if s.get("type") not in ("hook_title", "question_cta", "outro") and float(s.get("dur") or 0) > 2.5
             and not 0.9 <= len((s.get("say") or "").split()) / float(s["dur"]) <= 3.8]
    if detached:
        k["tempo"] = _limit(k["tempo"] - 1.0 * len(detached))
        issues.append(f"Voiceover and scene length don't match (the picture idles or rushes by): scene {detached[:5]}.")

    # text layout: overflowing / too small / clipped text measured during render
    den = audit or []
    k["layout"] = _limit(10 - 2.5 * sum(1 for x in den if x.get("kind") in ("overflow", "dashed"))
                             - 1.0 * sum(1 for x in den if x.get("kind") == "small"))
    for x in den[:4]:
        issues.append({"overflow": "Text overflowing the screen", "dashed": "Clipped text", "small": "Text too small to read"}
                        .get(x.get("kind"), "Layout issue") + f" (scene {x.get('scene')}): \"{x.get('text', '')}\"")
    if target_duration and total > target_duration * 1.15:
        issues.append(f"The video is much longer than the target ({total:.0f} s, target {target_duration} s).")

    score = round(sum(k[a] * w for a, w in WEIGHT.items()), 2)
    passed = score >= threshold and min(k.values()) >= 4.0
    return {"score": score, "criteria": k, "issues": issues, "passed": passed, "threshold": threshold, "measurement": measurement or {},
            "weak_stage": None if passed else weak_stage(k)}


def weak_stage(criteria, target=7.0):
    """Which stage the problem mostly comes from: "visual" (visual plan / scene choice) or "script" (topic, story, pacing)."""
    light = lambda group: sum(max(0.0, target - criteria.get(a, target)) * WEIGHT[a] for a in group)
    return "visual" if light(VISUAL_CRITERIA) >= light(SCRIPT_CRITERIA) else "script"
