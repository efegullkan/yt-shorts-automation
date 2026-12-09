"""
Script pipeline: topic (idea gate) -> research -> STORY OUTLINE -> script draft -> (patch repair)
                 -> fixing editor -> (patch)

Story outline (narrative): before any scene is designed, the topic is turned into a single story that someone who knows
nothing about it can watch from start to finish and understand (curiosity → context → cause → mechanism + concrete example →
escalation → climax → turning point → result → ending). Concepts are explained in plain words with a small example; the script step
turns this outline into shots and cannot go beyond it.

The editor doesn't only score: it finds the problems and writes the FIXED final version of the script (no separate revision round).
The repair doesn't make the model rewrite the whole plan; it only asks for a small "patch" that changes the faulty scenes (cheap).

Input: the channel row, recent topics, (if any) information about the rejected video.
Output: a render-ready scene list + title/description + notes for the dashboard (facts, sources, scores).
"""
import json
import math
import os
import re

from engine import templates, design

from .claude import Claude, AiError

PIPELINE_VERSION = "pipeline_v4"
PROMPT_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts")
LANG_NAME = {"tr": "Turkish", "en": "English", "de": "German"}
SPEECH_SPEED = 2.4           # words per second (the real duration is measured by TTS; this is only a first estimate)
# realistic speech rate per language (Turkish words are long: fewer words fit in the same time)
# Edge TTS reads Turkish at ~2.5 words/s at natural speed; ~2.4 with natural pauses between sentences (multiplied by the channel speed setting).
# Measured real rate (Edge TTS single pass, November 2026 videos): Turkish ~1.95 words/s (numbers take longer to read).
# The old 2.4 estimate pushed videos 25% over the target (50 s target → 66 s video).
LANG_SPEED = {"tr": 2.0, "de": 2.1, "en": 2.4}


def min_scenes(k):
    """Minimum scene count: a new picture roughly every 8 seconds (60 s → 7-8 scenes). It used to ask for a scene every 6 seconds;
    that chopped the narration into disjointed 6-10 word fragments ("Strait of Malacca... trade route."). Now every
    scene says one or two full sentences. Extra time for explaining concepts doesn't increase the scene count."""
    if k.get("_min_scenes"):
        return k["_min_scenes"]
    return max(5, min(9, round((k.get("target_duration") or 40) / 8)))


def word_budget(k):
    speed = float(k.get("voice_speed") or 1.0)
    return int((k.get("target_duration") or 40) * LANG_SPEED.get(k.get("lang"), 2.6) * max(0.7, min(1.5, speed)))


def _texts(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _texts(x)
    elif isinstance(v, list):
        for x in v:
            yield from _texts(x)


def matches_screen_text(narration, data):
    """If most of the narration is already written on screen, subtitles would be a needless repetition (the screen gets crowded)."""
    a = [w for w in re.findall(r"\w+", narration.replace("[[", "").replace("]]", "").casefold()) if len(w) > 2]
    screen = {w for t in _texts(data) for w in re.findall(r"\w+", t.casefold())}
    return bool(a) and sum(w in screen for w in a) / len(a) >= 0.55
MAX_REPAIR = 2


class PlanProductionError(AiError):
    pass


def prompt(name):
    with open(os.path.join(PROMPT_FOLDER, f"{name}.md"), encoding="utf-8") as fh:
        text = fh.read()
    m = re.search(r"<!--\s*version:\s*(\S+)\s*-->", text)
    return re.sub(r"<!--.*?-->\s*", "", text, count=1).strip(), (m.group(1) if m else name)


# ---------------------------------------------------------------- JSON schemas (structured output)
def _object(properties, required=None):
    return {"type": "object", "properties": properties, "required": required or list(properties),
            "additionalProperties": False}


_S, _I = {"type": "string"}, {"type": "integer"}
TOPIC_SCHEMA = _object({"candidates": {"type": "array", "items": _object({
    "topic": _S, "angle": _S, "why_watch": _S, "hook_idea": _S, "reveal": _S, "answer": _S, "visual_idea": _S,
    "curiosity": _I, "hook_strength": _I, "payoff": _I, "visual_potential": _I, "audience": _I,
    "originality": _I, "verifiability": _I})}})
RESEARCH_SCHEMA = _object({
    "summary": _S,
    "facts": {"type": "array", "items": _object({
        "id": _S, "claim": _S, "value": _S, "unit": _S, "source_name": _S,
        "source_url": _S, "confidence": {"type": "string", "enum": ["high", "medium", "low"]}})},
    "warnings": {"type": "array", "items": _S}})
NARRATIVE_ROLES = ["hook", "context", "setup", "mechanism", "example", "escalation", "climax", "turn", "consequence",
                  "ending"]
NARRATIVE_VISUAL = ["real_footage", "real_photo", "period_art", "people_scene", "handoff", "boom_bust", "map", "chart",
                 "match", "mechanism", "comparison", "drawing", "typography", "flight", "dossier"]
NARRATIVE_SCHEMA = _object({
    "question": _S, "answer": _S, "world": _S,
    "concepts": {"type": "array", "items": _object({"term": _S, "plain": _S, "example": _S})},
    "beats": {"type": "array", "items": _object({
        "role": {"type": "string", "enum": NARRATIVE_ROLES}, "says": _S, "shows": _S,
        "visual": {"type": "string", "enum": NARRATIVE_VISUAL}, "learns": _S,
        "fact_ids": {"type": "array", "items": _S}})},
    "ending": _S})
_SCENE = _object({
    "beat": _I,                     # which beat of the story outline it narrates (starts at 1)
    "shot": _S,                     # what the viewer SEES in this shot (visual direction; not written on screen)
    "point": _S,                    # the one thing the viewer learns in this scene (different in every scene)
    "template": {"type": "string", "enum": list(templates.TEMPLATES)}, "narration": _S, "data_json": _S,
    "fact_ids": {"type": "array", "items": _S},
    "broll": {"type": "array", "items": _S}})
SCENE_SCHEMA = {"type": "array", "items": _SCENE}
EDITOR_CRITERIA = ["hook", "accuracy", "language", "clarity", "visuals", "pacing", "ending"]
_SCORES = _object({k: _I for k in EDITOR_CRITERIA})
# ONE SCHEMA: the draft, the fixing editor and the patch repair use the same schema and the same system prompt. At Anthropic the JSON
# changing the schema invalidates the prompt cache; thanks to the shared schema the ~7k-token rules text is written to the cache on the first call
# is written once, later steps read it from the cache at a tenth of the price. Every step leaves the fields it doesn't use empty.
SCRIPT_SCHEMA = _object({
    # story plan first: question → context → steps of curiosity → climax (the most striking fact comes late) → meaning → new question
    "story": _object({"question": _S, "short_answer": _S, "why_how": _S, "everyday_example": _S,
                     "surprise": _S, "lesson": _S}),
    "problems": {"type": "array", "items": _object({"scene": _I, "problem": _S, "fix": _S})},
    "scores_before": _SCORES,
    "title": _S, "description": _S, "tags": {"type": "array", "items": _S},
    # pronunciation of foreign names in the channel language (the voice reads the pronunciation, subtitles and screen keep the original spelling)
    "pronunciations": {"type": "array", "items": _object({"written": _S, "spoken": _S})},
    "scenes": SCENE_SCHEMA,
    "fixes": {"type": "array", "items": _object({
        "scene": _I, "action": {"type": "string", "enum": ["replace", "insert_after", "delete"]}, "beat": _I,
        "shot": _S, "point": _S,
        "template": {"type": "string", "enum": list(templates.TEMPLATES)}, "narration": _S, "data_json": _S,
        "fact_ids": {"type": "array", "items": _S}, "broll": {"type": "array", "items": _S}})},
    "music_mood": {"type": "string", "enum": ["energetic", "playful", "mysterious", "calm", "epic", "emotional"]},
    "design": _object({"palette": {"type": "string", "enum": list(design.PALETTES)},
                      "motif": {"type": "string", "enum": list(design.MOTIFS)},
                      "art_style": {"type": "string", "enum": list(design.DRAWING_STYLES)}}),
    "scores_after": _SCORES,
    "summary": _S,
    "self_check": _S})
EDITOR_SCHEMA = PATCH_SCHEMA = SCRIPT_SCHEMA
MOD_DRAFT = ("\nMODE: DRAFT. Fill story, title, description, tags, pronunciations, scenes, music_mood, design and self_check. "
              "Leave problems and fixes empty, all scores 0 and summary empty.\n")


# ---------------------------------------------------------------- helpers
FOREIGN_LANG_NAME = {"de": "German", "en": "English", "fr": "French", "es": "Spanish", "it": "Italian", "tr": "Turkish",
                   "ar": "Arabic", "ru": "Russian", "ja": "Japanese", "pt": "Portuguese", "nl": "Dutch"}


def channel_context(k):
    text = (f"CHANNEL\n- Name: {k['name']}\n- Language: {LANG_NAME.get(k['lang'], k['lang'])} ({k['lang']})\n"
             f"- Niche: {k.get('niche') or '-'}\n- Style guide: {k.get('style_guide') or '-'}\n"
             f"- Target video length: about {k.get('target_duration') or 40} seconds — total narration of ALL scenes "
             f"together at most {word_budget(k)} words (hard limit)\n"
             f"- Scenes: at least {min_scenes(k)} shots (a new picture about every 4-5 seconds)\n")
    if k.get("_last_outros"):
        text += ("- Recent endings on this channel (never reuse their wording or pattern):\n"
                  + "\n".join(f"  - {x}" for x in k["_last_outros"][:12]) + "\n")
    if k.get("_last_structures"):
        text += ("- Recent videos on this channel (this video is its own short documentary: open with a different kind "
                  "of first picture and sentence, and build a different scene structure; never copy these):\n"
                  + "\n".join(f"  - {x}" for x in k["_last_structures"][:5]) + "\n")
    foreign = (k.get("foreign_voice") or "")[:2]
    if foreign and foreign != k.get("lang"):
        name = FOREIGN_LANG_NAME.get(foreign, foreign)
        text += (f"- {name} phrases in narration: the narration is read by a {LANG_NAME.get(k['lang'], k['lang'])} voice, but a "
                  f"native {name} voice reads every part you wrap in double square brackets. Wrap EVERY {name} word or phrase "
                  f"in the narration like this: \"After work, Germans say [[Schönen Feierabend]].\" Keep punctuation "
                  f"of the surrounding sentence outside the brackets. Never wrap words of the channel language. "
                  f"Do not use brackets in on-screen text (data_json).\n")
    return text


def _words(s):
    return {w for w in re.findall(r"\w+", (s or "").casefold()) if len(w) > 3}


def similarity(a, b):
    x, y = _words(a), _words(b)
    return len(x & y) / len(x | y) if x and y else 0.0


TOPIC_WEIGHT = {"curiosity": 0.24, "hook_strength": 0.20, "payoff": 0.20, "visual_potential": 0.14, "audience": 0.12,
                "originality": 0.10}


def topic_score(c):
    """Watchability of the idea (0-10). Old pool records missing the new fields score low (so they are re-evaluated)."""
    return round(sum(w * float(c.get(k, 0) or 0) for k, w in TOPIC_WEIGHT.items()), 2)


def topic_gate(c, threshold=7.6):
    """Idea filter: drops a weak idea BEFORE a script is written. Returns: (passed, reason)."""
    if any(k not in c for k in TOPIC_WEIGHT):
        return False, "old format (needs re-scoring)"
    if c.get("verifiability", 0) < 7:
        return False, "hard to verify"
    weak = [k for k in ("curiosity", "hook_strength", "payoff") if c.get(k, 0) < 7]
    if weak:
        return False, "weak: " + ", ".join(weak)
    if len((c.get("answer") or "").split()) < 4:
        return False, "no clear answer"
    if "reveal" in c and len((c.get("reveal") or "").split()) < 3:
        return False, "no striking climax"
    if len(c.get("topic") or "") > 140:
        return False, "too scattered"
    p = topic_score(c)
    if p < threshold:
        return False, f"low score ({p})"
    return True, ""


def pick_topic(candidates, previous_topics, threshold=0.7, gate=7.6):
    """Picks the strongest candidate that passes the gate and isn't similar to recent topics. Returns: (candidate, score) or (None, reasons)."""
    reasons = {}
    for c in sorted(candidates, key=topic_score, reverse=True):
        passed, reason = topic_gate(c, gate)
        if not passed:
            reasons[reason] = reasons.get(reason, 0) + 1
            continue
        if any(similarity(c["topic"], o) >= threshold for o in previous_topics):
            reasons["similar to recent topics"] = reasons.get("similar to recent topics", 0) + 1
            continue
        return c, topic_score(c)
    return None, reasons


def estimated_duration(template, narration):
    a, b = templates.TEMPLATES[template]["duration"]
    return round(min(15.0, max(a, len(narration.split()) / SPEECH_SPEED + 0.6)), 2)


GENERAL_OUTRO = re.compile(r"biliyor mu(?:ydun|ydunuz|sun)|ne düşünüyorsun|ne dersin|en çok ne(?:ye)? şaşırdın|"
                           r"en şaşırtıcı(?:sı)? hangisi|bekliyor mu(?:ydun|ydunuz)|tahmin eder mi(?:ydin|ydiniz)|"
                           r"şaşırdın mı|ilginç değil mi|did you know|what do you think|"
                           r"wusstest du|was denkst du|was meinst du|hättest du (?:das|gedacht)|schreib(?:t)? (?:es )?in die kommentare|"
                           r"krass,? oder|yorumlara yaz", re.I)


SLOW_OPENING = re.compile(r"^\W*(?:bir zamanlar|hiç düşündün(?:üz)? mü|bugün(?: size| sana)?|bu videoda|merhaba|"
                         r"tarihte|tarih boyunca|dünyada|hepimiz|biliyor musun(?:uz)?|bilmediğin|did you know|have you ever|"
                         r"in this video|today|once upon a time|throughout history|heute|in diesem video|wusstest du|"
                         r"es war einmal|hast du dich je)\b", re.I)


def hook_issue(first_scene):
    """Is the opening slow: a generic intro pattern or a very long first sentence. Returns: issue text|None (soft error)."""
    narr = " ".join((first_scene.get("narration") or first_scene.get("say") or "").replace("[[", "").replace("]]", "").split())
    if not narr:
        return None
    if SLOW_OPENING.search(narr):
        return (f"the hook opens slowly (\"{narr[:50]}...\"): start directly with the most surprising, concrete thing of "
                f"this story — no general intro, no 'once upon a time', no 'did you know'")
    if len(narr.split()) > 18:
        return (f"the hook has {len(narr.split())} words: one punchy sentence of at most 16 words that shows the most "
                f"surprising part at once")
    return None


def outro_issue(last_scene, banned=()):
    """Is the closing scene a generic pattern, or does it resemble a recent ending of the channel? Returns: issue text|None."""
    from difflib import SequenceMatcher
    try:
        data = json.loads(last_scene.get("data_json") or "{}") if "data_json" in last_scene else (last_scene.get("data") or {})
    except json.JSONDecodeError:
        data = {}
    screen = " ".join(str(x) for x in _texts(data))
    narration = last_scene.get("narration") or last_scene.get("say") or ""
    if GENERAL_OUTRO.search(screen) or GENERAL_OUTRO.search(narration):
        return ("the ending is a generic phrase (\"Bunu biliyor muydun?\" and similar are forbidden): end with something "
                "specific to THIS topic (outro with the most surprising result, the answer to the hook, or a topic question)")
    n = _narration_norm(narration)
    for y in banned or ():
        if n and SequenceMatcher(None, n, _narration_norm(y)).ratio() >= 0.6:
            return f"the ending repeats a recent ending of this channel (\"{y[:60]}\"): write a different, topic-specific ending"
    return None


_FILL = {"nasıl", "neden", "niçin", "için", "gibi", "daha", "çok", "olan", "ile", "kadar", "after", "önce", "peki", "nedir",
          "hangi", "bunu", "şimdi", "what", "with", "this", "that", "from", "into", "warum", "eine", "einer", "mit", "der",
          "die", "das", "und", "oder"}


def screen_narration_match(scenes):
    """Lists scenes whose on-screen title never appears in their narration (e.g. "HOW DOES A HUNTING DIVE WORK?" is shown while the voice
    talks about something else). scenes: model output or render plan. Returns: [(scene no, title)]."""
    result = []
    for i, x in enumerate(scenes, 1):
        kind = x.get("template") or x.get("type")
        if kind in ("hook_title", "question_cta", "outro"):
            continue
        d = x.get("data")
        if d is None:
            try:
                d = json.loads(x.get("data_json") or "{}")
            except (json.JSONDecodeError, TypeError):
                d = {}
        title = d.get("title") or d.get("label") or d.get("text") if isinstance(d, dict) else None
        if not isinstance(title, str):
            continue
        root = lambda w: w[:5]
        b_word = {root(w) for w in re.findall(r"\w+", title.casefold()) if len(w) >= 4 and w not in _FILL and not w.isdigit()}
        narration = (x.get("narration") or x.get("say") or "").casefold()
        a_word = {root(w) for w in re.findall(r"\w+", narration) if len(w) >= 3}
        if len(b_word) >= 2 and not (b_word & a_word):
            result.append((i, title))
    return result


def _root(w):
    """Reduces an inflected Turkish/German word to a rough stem (sözleşmeler → sözleş): for the concept-mentioned check."""
    return w[:max(4, min(6, len(w) - 1))] if len(w) > 4 else w


def concept_mentioned(term, text):
    """Does every meaningful word of the concept appear in the text (including inflected forms)."""
    tokens = re.findall(r"\w+", (text or "").casefold())
    parts = [w for w in re.findall(r"\w+", (term or "").casefold()) if len(w) >= 3]
    return bool(parts) and all(any(x.startswith(_root(p)) for x in tokens) for p in parts)


def narrative_issues(narrative):
    """Structural check of the story outline (free). Returns: list of issues (empty means the outline can be used)."""
    if not isinstance(narrative, dict):
        return ["no story"]
    beats = narrative.get("beats") or []
    issues = []
    if len(beats) < 5:
        issues.append(f"only {len(beats)} beats")
    if beats and beats[0].get("role") != "hook":
        issues.append("first beat is not the hook")
    if len(narrative.get("concepts") or []) > 3:
        issues.append("more than 3 concepts")
    all = " ".join(b.get("says") or "" for b in beats)
    for c in narrative.get("concepts") or []:
        if c.get("term") and not concept_mentioned(c["term"], all):
            issues.append(f"concept '{c['term']}' never appears in the beats")
    return issues


def narrative_text(narrative, budget=None):
    """Turns the story outline into a short text for the script step. budget: word limit (a warning if the story is long)."""
    line = [f"QUESTION: {narrative.get('question', '')}", f"ANSWER: {narrative.get('answer', '')}",
             f"VISUAL WORLD: {narrative.get('world', '')}"]
    if narrative.get("concepts"):
        line.append("CONCEPTS (explain each in plain words with its example in the narration, where it first appears):")
        line += [f"- {c.get('term')}: {c.get('plain')} Example: {c.get('example')}" for c in narrative["concepts"]]
    line.append("BEATS (in this order; each beat becomes 1-2 scenes; put the beat number in each scene's \"beat\"):")
    for i, b in enumerate(narrative.get("beats") or [], 1):
        line.append(f"{i}. [{b.get('role')}] says: {b.get('says')} | shows ({b.get('visual')}): {b.get('shows')} "
                     f"| viewer learns: {b.get('learns')} | facts: {', '.join(b.get('fact_ids') or []) or '-'}")
    line.append(f"ENDING LINE: {narrative.get('ending', '')}")
    length = sum(len((b.get("says") or "").split()) for b in narrative.get("beats") or [])
    if budget and length > budget * 1.05:
        line.append(f"LENGTH WARNING: the beats above total {length} words but the narration limit is {budget} words. "
                     f"Tighten every beat's sentences (keep each explanation, example and number) and drop the weakest "
                     f"detail so that the whole narration fits the limit; the video must not run longer than the target.")
    return "\n".join(line)


def story_issues(script):
    """Does the script follow the story outline: do the concepts appear in the narration, were important beats skipped."""
    narrative = script.get("_narrative") or {}
    beats = narrative.get("beats") or []
    if not beats:
        return []
    scenes = script.get("scenes") or []
    narration = " ".join(x.get("narration") or "" for x in scenes)
    errors = []
    for c in narrative.get("concepts") or []:
        if c.get("term") and not concept_mentioned(c["term"], narration):
            errors.append(f"the story's concept \"{c['term']}\" is never explained in the narration: explain it in plain "
                           f"words with its example ({(c.get('example') or '')[:90]}) where it first matters")
    covered = {int(x.get("beat") or 0) for x in scenes}
    for i, b in enumerate(beats, 1):
        if b.get("role") in ("mechanism", "example", "climax", "turn") and i not in covered:
            errors.append(f"story beat {i} ({b.get('role')}: {(b.get('says') or '')[:80]}) has no scene: it is a key "
                           f"moment of the story, give it its own scene (action insert_after) with beat={i}")
    return errors


# Quality rules (story, card ratio, scene count, word count, ending pattern) are "soft" errors: a fix is attempted first,
# if the budget runs out the video is NOT THROWN AWAY because of them (it continues with a warning; the quality check also lowers the score).
# Template/field errors that break the render are "hard": the plan can't be used with them.
SOFT_ERROR = re.compile(r"is never explained in the narration|has no scene: it is a key moment|scenes are text/card "
                          r"templates|two card templates in a row|^only \d+ scenes but at least|^total narration is|"
                          r"the ending repeats a recent ending|the ending is a generic phrase|narration has \d+ words, too long|"
                          r"the narration is fragmented|carry no information|a meaningless anchor|animated illustration scene|"
                          r"the hook opens slowly|the hook has \d+ words|map scenes|same template twice in a row")


def hard_errors(errors):
    return [h for h in errors or [] if not SOFT_ERROR.search(h)]


REF_MEASURE = {"coin": 0.026, "phone": 0.15, "human": 1.75, "car": 4.5, "bus": 12, "building": 30, "airliner": 70}
REF_PATTERN = {k: re.compile(v, re.I) for k, v in {
    "coin": r"madeni para|bozuk para|münze|coin", "phone": r"telefon|smartphone|phone|handy",
    "human": r"insan|kişi|adam|boyu|mensch|person|human", "car": r"otomobil|araba|auto|car\b",
    "bus": r"otobüs|bus", "building": r"building|apartman|layer|gebäude|stock|building|storey",
    "airliner": r"uçak|flugzeug|airliner|plane"}.items()}
# animated drawing scenes: every video needs at least two (whatever the channel, directly related to the topic)
LIVE_DRAWING = {"illus_hero", "anatomy", "size_compare", "map_focus", "route_map", "depth_scale", "mechanism",
               "speed_race", "crowd_scene", "handoff_chain", "boom_bust", "scoreboard", "penalty_shootout", "pitch_play", "map_story",
               "flight_profile", "case_file"}


def repair_free(script, fact_ids):
    """Common errors that can be fixed without asking the AI (no money spent):
    - non-existent fact ids are dropped,
    - if a generic ending phrase is in an optional field (such as the outro kicker) that field is removed,
    - a boom_bust whose peak is at the start/end (a one-way trend) becomes a line_chart."""
    scenes = script.get("scenes") or []
    # no two endings (outro + a "tell us in the comments" question): a question_cta after an outro is removed
    if len(scenes) >= 3 and scenes[-1].get("template") == "question_cta" and scenes[-2].get("template") == "outro":
        script["scenes"] = scenes = scenes[:-1]
    for i, s in enumerate(scenes):
        if s.get("fact_ids"):
            s["fact_ids"] = [x for x in s["fact_ids"] if x in fact_ids]
        try:
            d = json.loads(s.get("data_json") or "{}")
        except json.JSONDecodeError:
            continue
        if not isinstance(d, dict):
            continue
        changed = False
        if i == len(scenes) - 1 and s.get("template") in ("outro", "question_cta"):
            for field in ("kicker", "emoji"):
                if isinstance(d.get(field), str) and GENERAL_OUTRO.search(d[field]):
                    d.pop(field)
                    changed = True
        # size comparison: if the reference isn't of similar size to the subject (more than 9x off) and the narration doesn't mention that reference
        # switch to the closest reference (no 70 m airliner next to a 2.8 km strait, no plane next to a 60 cm lizard)
        if s.get("template") == "size_compare" and isinstance(d.get("subject"), dict) \
                and isinstance(d["subject"].get("size"), (int, float)) and d["subject"]["size"] > 0:
            size = d["subject"]["size"] * (0.01 if d.get("unit") == "cm" else 1)
            ref = d.get("ref") if d.get("ref") in REF_MEASURE else "human"
            if max(size / REF_MEASURE[ref], REF_MEASURE[ref] / size) > 9 \
                    and not REF_PATTERN[ref].search(s.get("narration") or ""):
                new_ref = min(REF_MEASURE, key=lambda a: abs(math.log(size / (REF_MEASURE[a] * 1.6))))
                if new_ref != d.get("ref"):
                    d["ref"], changed = new_ref, True
        # a single-item icon_stats (needs at least 2) → one big emphasis (type_punch)
        if s.get("template") == "icon_stats" and isinstance(d.get("items"), list) and len(d["items"]) == 1 \
                and isinstance(d["items"][0], dict):
            it = d["items"][0]
            fresh = {"text": str(it.get("value") or it.get("label") or "")[:24]}
            if it.get("label") and it.get("value"):
                fresh["kicker"] = str(it["label"])[:32]
            if fresh["text"]:
                s["template"], d, changed = "type_punch", fresh, True
        if s.get("template") == "boom_bust" and isinstance(d.get("points"), list) and len(d["points"]) >= 3:
            v = [x.get("value") for x in d["points"] if isinstance(x, dict)]
            if v and all(isinstance(x, (int, float)) for x in v) and v.index(max(v)) in (0, len(v) - 1):
                s["template"] = "line_chart"
                d = {a: d[a] for a in ("title", "unit", "points", "estimate") if a in d}
                d.setdefault("title", "")
                if not d["title"]:
                    d.pop("title")
                changed = True
        # speed_race is only for real speeds ("bursts per second" isn't a speed) → bar comparison
        if s.get("template") == "speed_race" and isinstance(d.get("items"), list) \
                and not SPEED_UNIT.search(str(d.get("unit") or "")):
            pen = [{"label": str(x.get("label") or "")[:22], "value": x["value"]} for x in d["items"]
                     if isinstance(x, dict) and isinstance(x.get("value"), (int, float))]
            if len(pen) >= 2:
                s["template"], changed = "bar_compare", True
                d = {"title": str(d.get("title") or "")[:40] or pen[0]["label"], "items": pen[:6],
                     **({"unit": str(d["unit"])[:10]} if d.get("unit") else {})}
        # line_chart is for change over time; if its labels aren't times (such as "Start / Middle / Mix"
        # invented stages) is converted into a bar comparison
        if s.get("template") == "line_chart" and isinstance(d.get("points"), list) and 2 <= len(d["points"]) <= 6:
            label = [str(x.get("label") or "") for x in d["points"] if isinstance(x, dict)]
            if label and sum(1 for e in label if TIME_LABEL.search(e)) < len(label) / 2:
                pen = [{"label": str(x.get("label") or "")[:22], "value": x["value"]} for x in d["points"]
                         if isinstance(x, dict) and isinstance(x.get("value"), (int, float))]
                if len(pen) >= 2:
                    s["template"], changed = "bar_compare", True
                    d = {"title": str(d.get("title") or "")[:40] or "—", "items": pen,
                         **({"unit": str(d["unit"])[:10]} if d.get("unit") else {})}
        if changed:
            s["data_json"] = json.dumps(d, ensure_ascii=False)


SPEED_UNIT = re.compile(r"km\s*/\s*(?:s|sa|hour|h|st)\b|\bkm/?h\b|\bkph\b|\bmph\b|\bm\s*/\s*(?:s|sn|sec)\b|"
                        r"\bcm\s*/\s*(?:s|sn)\b|\bknots?\b|\bknot\b|\bdeniz mili|\bkn\b|\bmach\b|km/sa", re.I)
# time label: a number (year, day, minute...), a month name or a relative time word
TIME_LABEL = re.compile(r"\d|ocak|şubat|mart|nisan|mayıs|haziran|temmuz|ağustos|eylül|ekim|kasım|aralık|"
                           r"jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|januar|februar|märz|juni|juli|"
                           r"oktober|dezember|bugün|today|heute|şimdi|now|jetzt|önce|sonra", re.I)


def _faulty_scenes(errors):
    """Scene numbers in hard errors (starting at 1)."""
    no = set()
    for h in hard_errors(errors):
        m = re.match(r"(?:scene|scene) (\d+)\b", h)
        if m:
            no.add(int(m.group(1)))
    return no


def _short_text(text, limit):
    m = re.sub(r"\s+", " ", (text or "").replace("[[", "").replace("]]", "")).strip()
    m = re.split(r"(?<=[.!?])\s", m)[0].rstrip(".!") if len(m) > limit else m
    if len(m) > limit:
        k = m[:limit + 1].rsplit(" ", 1)[0]
        m = k if len(k) >= limit * 0.5 else m[:limit]
    return m.strip(" ,;:")


def repair_last_care(script, errors):
    """The budget is exhausted and there is still a template error: the video isn't thrown away. AI-free last resort:
    - if the first scene isn't a hook it becomes a hook, if the last scene isn't an outro it becomes an outro,
    - a faulty middle scene becomes photo_hero with its photo if it has one, otherwise a single big emphasis (type_punch).
    The narration text is never deleted (the story stays intact). Returns: number of scenes changed."""
    scenes = script.get("scenes") or []
    if not scenes:
        return 0
    broken = _faulty_scenes(errors)
    if any(h.startswith("The first scene must be hook_title") for h in errors):
        broken.add(1)
    if any(h.startswith("The last scene must be") for h in errors):
        broken.add(len(scenes))
    n = 0
    for i in sorted(broken):
        if not 1 <= i <= len(scenes):
            continue
        s = scenes[i - 1]
        narr = s.get("narration") or ""
        if i == 1:
            lines = templates._with_line(_short_text(script.get("title") or narr, 70).split(), 26)[:3] or ["?"]
            s["template"], data = "hook_title", {"lines": lines, "highlight": len(lines) - 1}
        elif i == len(scenes):
            s["template"], data = "outro", {"line": _short_text(narr, 70)}
        elif [q for q in s.get("broll") or [] if isinstance(q, str) and not q.lower().startswith("art:")]:
            s["template"], data = "photo_hero", {"title": _short_text(s.get("point") or narr, 38)}
            s["broll"] = [q for q in s["broll"] if not q.lower().startswith("art:")][:1]
        else:
            s["template"], data = "type_punch", {"text": _short_text(s.get("point") or narr, 24)}
        s["data_json"] = json.dumps(data, ensure_ascii=False)
        n += 1
    return n


def convert_to_plan(script, facts, budget=None, at_least=None, banned_outro=None):
    """Converts the model output into a render plan. Returns: (scenes, errors).
    AI-free repair first: a scene repeating the same narration is removed, overflowing on-screen texts are shortened (the script
    object is updated too; later repair calls see the corrected version)."""
    errors, scenes = [], []
    delete_duplicates(script)
    fact_ids = {f["id"] for f in facts}
    repair_free(script, fact_ids)
    for i, s in enumerate(script.get("scenes") or [], 1):
        try:
            data = json.loads(s.get("data_json") or "{}")
            if isinstance(data, dict) and templates.repair_text_limits(s.get("template"), data):
                s["data_json"] = json.dumps(data, ensure_ascii=False)
        except json.JSONDecodeError as e:
            errors.append(f"scene {i}: data_json is not valid JSON ({e.msg})")
            data = {}
        unknown = [x for x in s.get("fact_ids") or [] if x not in fact_ids]
        if unknown:
            errors.append(f"scene {i}: fact_ids {unknown} do not exist in the fact sheet")
        if not (s.get("narration") or "").strip():
            errors.append(f"scene {i}: narration is empty")
        narr = s.get("narration") or ""
        if narr.count("[[") != narr.count("]]") or re.search(r"\[\[[^\]]*\[\[", narr):
            errors.append(f"scene {i}: unbalanced [[ ]] brackets in narration")
        broll = [q.strip()[:60] for q in (s.get("broll") or []) if isinstance(q, str) and q.strip()][:2]
        if s.get("template") in templates.PHOTOGRAPHIC and not broll:
            errors.append(f"scene {i}: template {s.get('template')} needs a broll photo search query")
        word = len(narr.replace("[[", "").replace("]]", "").split())
        if s.get("template") not in ("hook_title", "question_cta", "outro") and word > 45:
            errors.append(f"scene {i}: narration has {word} words, too long for one shot (max 40): split it at a "
                           f"sentence end into two scenes with two different visuals (action insert_after)")
        if s.get("template") == "photo_split" and len(broll) != 2:
            errors.append(f"scene {i}: photo_split needs exactly two broll queries (top, bottom)")
        scenes.append({"type": s.get("template"), "broll": broll, "beat": int(s.get("beat") or 0), "dur": estimated_duration(s["template"], s.get("narration", ""))
                         if s.get("template") in templates.TEMPLATES else 4.0,
                         "say": (s.get("narration") or "").strip(), "data": data, "fact_ids": s.get("fact_ids") or [],
                         "captions": s.get("template") not in ("hook_title", "question_cta", "outro")
                         and not matches_screen_text(s.get("narration") or "", data)})
    # the opening scene must SHOW the topic: if no query was written, the first photo query of the video is used
    if scenes and scenes[0]["type"] == "hook_title" and not scenes[0]["broll"]:
        first = next((x["broll"][0] for x in scenes[1:] if x["broll"]), None)
        if first:
            scenes[0]["broll"] = [first]
    errors += templates.validate_plan(scenes)
    if banned_outro is not None and script.get("scenes"):
        issue = outro_issue(script["scenes"][-1], banned_outro)
        if issue:
            errors.append(f"scene {len(script['scenes'])}: {issue}")
    errors += story_issues(script)
    if script.get("scenes"):
        ks = hook_issue(script["scenes"][0])
        if ks:
            errors.append(f"scene 1: {ks}")
    # not a slideshow: card templates at most one third and never back to back (target one quarter; the report goes to the editor)
    kinds = [x["type"] for x in scenes]
    cards = [i for i, t in enumerate(kinds, 1) if t in CARD_TEMPLATES]
    limit = max(2, round(len(kinds) / 3))
    if len(cards) > limit:
        errors.append(f"{len(cards)} of {len(kinds)} scenes are text/card templates (scenes {cards}): at most "
                       f"{limit}. Replace some with scenes that SHOW the event: people_scene (crowd_scene), handoff_chain, "
                       f"boom_bust, period art or real photos, a map, a drawing")
    for i in range(1, len(kinds)):
        if kinds[i] in CARD_TEMPLATES and kinds[i - 1] in CARD_TEMPLATES:
            errors.append(f"scenes {i} and {i + 1} are two card templates in a row ({kinds[i - 1]}, {kinds[i]}): "
                           f"make one of them a scene that shows people, a place, a painting or an animation")
    # disjointed narration: most scenes are fragments of 2-9 words ("Strait of Malacca," / "2.8 kilometres.")
    search = [x for x in scenes if x["type"] not in ("hook_title", "question_cta", "outro")]
    short = [i for i, x in enumerate(scenes, 1) if x in search and len(x["say"].split()) < 10]
    if search and len(short) > max(1, len(search) // 3):
        errors.append(f"the narration is fragmented: scenes {short} say fewer than 10 words. Each scene must say 1-2 "
                       f"complete, explaining sentences (usually 14-30 words) like a documentary narrator — merge "
                       f"fragments, explain what each fact means")
    for i, x in enumerate(scenes, 1):
        d = x.get("data") or {}
        if x["type"] == "icon_stats":
            empty = [str(it.get("value")) for it in d.get("items") or [] if isinstance(it, dict)
                   and not re.search(r"\d", str(it.get("value") or ""))]
            if empty:
                errors.append(f"scene {i}: icon_stats values {empty} carry no information (no number): show real data "
                               f"or use a scene that shows the thing itself (photo, route_map, drawing)")
        if x["type"] == "size_compare" and isinstance(d.get("subject"), dict):
            size = {"human": 1.75, "car": 4.5, "bus": 12, "airliner": 70}.get(d.get("ref"), 0)
            v = d["subject"].get("size")
            v = v * (0.01 if d.get("unit") == "cm" else 1) if isinstance(v, (int, float)) else v
            size = REF_MEASURE.get(d.get("ref"), size)
            if size and isinstance(v, (int, float)) and (v / size > 9 or size / max(v, 1e-6) > 9):
                errors.append(f"scene {i}: size_compare puts {v} m next to a {size} m reference — a meaningless anchor. "
                               f"A width of a strait/river/canal belongs on route_map (measure); otherwise compare with "
                               f"something of a similar size that the viewer knows")
    live = [i for i, x in enumerate(scenes, 1) if x["type"] in LIVE_DRAWING]
    if len(scenes) >= 6 and len(live) < 2:
        errors.append(f"only {len(live)} animated illustration scene(s): every video needs at least 2 moving drawings "
                       f"that show exactly what is being said — the subject moving (illus_hero with motion), how it works "
                       f"(mechanism), how big/fast (size_compare, speed_race), where (route_map, map_focus), what people "
                       f"did (crowd_scene, handoff_chain), how a value rose and fell (boom_bust)")
    if at_least and len(scenes) < at_least:
        errors.append(f"only {len(scenes)} scenes but at least {at_least} are required for a fast, watchable rhythm: "
                       f"split the longest scenes into two shots with different visuals (action insert_after)")
    total = sum(len(x["say"].split()) for x in scenes)
    if budget and total > budget * 1.08:
        errors.append(f"total narration is {total} words but the hard limit is {budget} words: "
                       f"shorten narrations (cut filler, merge or drop the weakest scene)")
    return scenes, errors


def _narration_norm(m):
    return " ".join(re.findall(r"\w+", (m or "").replace("[[", "").replace("]]", "").casefold()))


def delete_duplicates(script):
    """Removes a scene that repeats the same (or almost the same) narration: when splitting a scene the repair step sometimes
    writes the sentence into two scenes ("in level flight ... glides" was read twice). Returns: number of scenes removed."""
    from difflib import SequenceMatcher
    scenes = script.get("scenes") or []
    hold, seen, deleted = [], [], 0
    for x in scenes:
        n = _narration_norm(x.get("narration"))
        repeat = len(n) > 12 and any(SequenceMatcher(None, n, g).ratio() >= 0.85 or (len(n) > 25 and n in g)
                                     for g in seen)
        if repeat and x.get("template") not in ("hook_title",):
            deleted += 1
            continue
        hold.append(x)
        seen.append(n)
    if deleted:
        script["scenes"] = hold
    return deleted


def shorten_title(title, limit=70):
    """If the title exceeds 70 characters it is shortened at a clause boundary (", " / " and " / " but " / ":"); otherwise at a word
    boundary. So it isn't truncated on YouTube and no extra API call is needed."""
    title = re.sub(r"\s+", " ", (title or "").strip())
    if len(title) <= limit:
        return title
    question = title.endswith("?")
    limits = [m.start() for m in re.finditer(r",\s|\s(?:ve|ama|ile|and|but|und|aber)\s|:\s|\s[–-]\s", title)
                if 25 <= m.start() <= limit - (1 if question else 0)]
    if limits:
        part = title[:limits[-1]]
    else:
        part = title[:limit - (1 if question else 0)].rsplit(" ", 1)[0]
    part = part.rstrip(" ,;:–-")
    return part + ("?" if question and not part.endswith("?") else "")


def total_word(script):
    return sum(len((x.get("narration") or "").replace("[[", "").replace("]]", "").split())
               for x in script.get("scenes") or [])


CARD_TEMPLATES = {"fact_card", "icon_stats", "process_flow", "ranking", "timeline", "news_brief", "word_card",
                   "chat", "versus"}
VISUAL_TEMPLATES = {"photo_hero", "photo_card", "photo_split", "illus_hero", "anatomy", "size_compare", "map_focus", "map_story",
                    "flight_profile", "case_file",
                    "depth_scale", "line_chart", "bar_compare", "price_rise", "purchasing_power"}


def visual_rhythm(scenes):
    """Visual rhythm report of the scene plan (free, AI-free): finds repetitions that create a slideshow feel.
    scenes: model output (template/data_json/broll) or render plan (type/data/broll). Returns: list of issues."""
    issues = []
    kind = [x.get("template") or x.get("type") for x in scenes]
    n = len(kind)
    if not n:
        return issues
    card = [i for i, t in enumerate(kind, 1) if t in CARD_TEMPLATES]
    if len(card) > max(2, round(n * 0.25)):
        issues.append(f"{len(card)} of {n} scenes are text/card templates (scenes {card}): this looks like a slideshow. "
                        f"Keep at most {max(2, round(n * 0.25))}; SHOW the rest: people doing it (crowd_scene), the "
                        f"mechanism (handoff_chain, mechanism), the rise and fall (boom_bust), period art, real photos, "
                        f"a map or a to-scale comparison.")
    for i in range(1, n):
        if kind[i] in CARD_TEMPLATES and kind[i - 1] in CARD_TEMPLATES:
            issues.append(f"scenes {i} and {i + 1} are two card templates in a row ({kind[i - 1]}, {kind[i]}): "
                            f"put a real visual between them")
    for i in range(1, n):
        if kind[i] == kind[i - 1] and kind[i] not in ("photo_hero",):
            issues.append(f"scenes {i} and {i + 1} use the same template twice in a row ({kind[i]}): the picture must "
                            f"change with the story")
    maps = [i for i, t in enumerate(kind, 1) if t in ("map_story", "map_focus", "route_map")]
    if len(maps) > 2:
        issues.append(f"{len(maps)} map scenes (scenes {maps}): use at most 2 — merge them into ONE "
                        f"map_story whose steps follow the narration (each step = one change on the map)")
    counter = {}
    for t in kind:
        counter[t] = counter.get(t, 0) + 1
    for t, c in counter.items():
        if c > 2 or (t == "fact_card" and c > 1):
            issues.append(f"template {t} is used {c} times: max {'1' if t == 'fact_card' else '2'}")
    photo = sum(1 for x in scenes if (x.get("template") or x.get("type")) in ("photo_hero", "photo_card", "photo_split")
               or x.get("broll"))
    if n >= 6 and photo < 2:
        issues.append(f"only {photo} scene(s) show a real photo: show the real subject in at least 3 scenes "
                        f"(photo_hero/photo_card, or a broll query on a data scene)")
    queries = {}
    for i, x in enumerate(scenes, 1):
        for q in x.get("broll") or []:
            queries.setdefault(str(q).lower().replace("video:", "").strip(), []).append(i)
    for q, place in queries.items():
        if len(place) > 1:
            issues.append(f"the broll query \"{q}\" is used in scenes {place}: the same picture would repeat — give each "
                            f"scene a different view (whole animal, habitat, the action as video:, a detail)")
    if n >= 6 and not any(str(q).lower().startswith("video:") for x in scenes for q in x.get("broll") or []):
        issues.append("no video: query: if the subject moves or acts, show the action with real footage (video:...)")
    for i, b in screen_narration_match(scenes):
        issues.append(f"scene {i} shows \"{b}\" on screen but its narration never mentions it: the voice of that "
                        f"scene must introduce what the screen shows (or change the on-screen text)")
    last = outro_issue(scenes[-1]) if scenes else None
    if last:
        issues.append(f"scene {len(scenes)}: {last}")
    first = scenes[0]
    if not first.get("broll"):
        issues.append("scene 1 (hook) has no real photo of the subject: the first second needs the strongest picture")
    # the same number on screen in several scenes (e.g. 2992 in three separate scenes)
    seen = {}
    for i, x in enumerate(scenes, 1):
        d = x.get("data")
        if d is None:
            try:
                d = json.loads(x.get("data_json") or "{}")
            except (json.JSONDecodeError, TypeError):
                d = {}
        numbers = set(re.findall(r"\d[\d.,]{2,}", json.dumps(d, ensure_ascii=False)))
        for v in numbers:
            seen.setdefault(v.replace(".", "").replace(",", ""), []).append(i)
    for v, place in seen.items():
        if len(set(place)) >= 3:
            issues.append(f"the number {v} is shown on screen in {len(set(place))} scenes {sorted(set(place))}: show it "
                            f"once at the right moment, then move on to new information")
    return issues


def editor_average(e, key="scores_after"):
    scores = e.get(key) or e.get("scores") or {}
    p = [int(scores.get(k, 0) or 0) for k in EDITOR_CRITERIA]
    return round(sum(p) / len(p), 2), min(p)


_SCENE_FIELDS = ("beat", "shot", "point", "template", "narration", "data_json", "fact_ids", "broll")


def apply_patch(scenes, patches):
    """Applies a patch repair to the scene list. Scene numbers start at 1 and refer to the ORIGINAL list;
    insert_after 0 inserts at the very beginning. Returns: the new list."""
    change, delete, add = {}, set(), {}
    for y in patches or []:
        n = int(y.get("scene") or 0)
        scene = {a: y.get(a) for a in _SCENE_FIELDS}
        if y.get("action") == "delete" and 1 <= n <= len(scenes):
            delete.add(n)
        elif y.get("action") == "insert_after" and 0 <= n <= len(scenes):
            add.setdefault(n, []).append(scene)
        elif 1 <= n <= len(scenes):
            change[n] = scene
    fresh = list(add.get(0, []))
    for n, old in enumerate(scenes, 1):
        if n not in delete:
            fresh.append(change.get(n, old))
        fresh += add.get(n, [])
    return fresh


def create_description(script, facts, scenes):
    used = {x for s in scenes for x in s.get("fact_ids", [])}
    sources, seen = [], set()
    for f in facts:
        if f["id"] in used and (f["source_name"], f["source_url"]) not in seen:
            seen.add((f["source_name"], f["source_url"]))
            sources.append(f"- {f['source_name']}" + (f": {f['source_url']}" if f["source_url"].startswith("http") else ""))
    labels = ["shorts"] + [re.sub(r"[^\w]", "", t) for t in script.get("tags", [])]
    labels = list(dict.fromkeys(t for t in labels if t))[:7]
    text = script["description"].strip()
    if sources:
        text += "\n\n" + "\n".join(sources)
    return (text + "\n\n" + " ".join("#" + t for t in labels))[:4900]


def pronunciation_list(script, scenes):
    """Takes the pronunciations given by the scriptwriter that actually occur in the narration (the voiceover uses them)."""
    narration = " " + " ".join(re.sub(r"[^\w\s]", " ", (x.get("say") or "").casefold()) for x in scenes) + " "
    out = []
    for o in script.get("pronunciations") or []:
        if not isinstance(o, dict):
            continue
        write, read = str(o.get("written") or "").strip(), str(o.get("spoken") or "").strip()
        key = " ".join(re.sub(r"[^\w\s]", " ", write.casefold()).split())
        if write and read and write != read and len(write) <= 60 and len(read) <= 80 and f" {key}" in narration:
            out.append({"written": write, "spoken": read})
    return out[:40]


# ---------------------------------------------------------------- pipeline
class Pipeline:
    def __init__(self, setting, record=None, client=None, report=None, pool=None):
        """pool: the topic pool (take(previous, is_suitable) -> topic|None, add([(topic, score)])). Good candidates from one topic
        request are kept; later videos take a topic from there without an API call."""
        self.setting = setting
        self.pool = pool
        self._dis_record = record
        self.spent = 0.0                      # AI cost spent on this video so far (USD)
        self.record = self._save
        self.report = report or (lambda message, event=False: None)
        self.ai = client or Claude(setting.anthropic_key, version=setting.anthropic_version)

    def _save(self, line):
        self.spent += float(line.get("cost_usd") or 0)
        if self._dis_record:
            self._dis_record(line)

    def _call(self, step, model, system, message, schema, **kw):
        try:
            return self.ai.call(step, model, system, message, schema=schema, record=self.record, **kw)["json"]
        except AiError as e:
            # If the response was cut off at the token limit (the model thought/wrote too long), retry once with a larger limit and short thinking
            # retried. You only pay for tokens actually generated; raising the limit alone doesn't add cost.
            if not e.dashed:
                raise
            self.report(f"{step}: the response was cut off, retrying in short mode", event=True)
            kw2 = dict(kw, max_tokens=int(kw.get("max_tokens", 4000) * 2), effort="low")
            return self.ai.call(step, model, system, message + "\nIMPORTANT: keep the output compact.", schema=schema,
                                 record=self.record, **kw2)["json"]

    def topic(self, k, previous_topics, red=None):
        system, _ = prompt("topic")
        last = "\n".join(f"- {t}" for t in previous_topics[:60]) or "- (none yet)"
        message = (channel_context(k) + f"\nRECENT TOPICS (do not repeat these or close variations):\n{last}\n")
        if red and red.get("topic"):
            message += f"\nThe previous topic \"{red['topic']}\" was rejected as weak. Propose clearly different topics.\n"
        obstacle = previous_topics + ([red["topic"]] if red and red.get("topic") else [])
        request = getattr(self, "request", "")
        if request:
            message += (f"\nTHE CHANNEL OWNER'S REQUEST FOR THIS VIDEO (highest priority — every candidate must fulfil it; "
                      f"if it names a specific topic, all candidates are angles on that topic):\n{request}\n")
        gate = getattr(self.setting, "ai_topic_threshold", 7.6)
        if self.pool and not request:
            c = self.pool.take(lambda candidate: topic_gate(candidate, gate)[0]
                              and all(similarity(candidate["topic"], o) < 0.7 for o in obstacle))
            if c:
                self.report(f"Topic taken from the pool: {c['topic']} (score {c.get('score')}, no API call)", event=True)
                return c
        # Idea filter: request at most 2 rounds of candidates until an idea passes the gate (before spending money on a script)
        every, selected, score = [], None, None
        for kind in range(2 if not request else 1):
            self.report(f"Requesting topic candidates ({self.setting.ai_cheap_model})" + (" — second round" if kind else ""))
            ek_not = ("" if not kind else "\nTHE PREVIOUS CANDIDATES WERE TOO WEAK (vague, no clear answer or no strong hook). "
                      "Propose clearly stronger, more specific, more surprising ideas.\n")
            j = self._call("topic", self.setting.ai_cheap_model, system, message + ek_not, TOPIC_SCHEMA, max_tokens=4000,
                            effort="low", cache=False, thinking=False)
            every += j["candidates"]
            if request:      # the user chose the topic deliberately: the gate and similarity checks don't apply
                selected = max(j["candidates"], key=topic_score)
                score = topic_score(selected)
                break
            selected, score = pick_topic(every, obstacle, gate=gate)
            if selected:
                break
            self.report(f"Fikirler elendi ({', '.join(f'{k}: {v}' for k, v in score.items())})", event=True)
        if not selected:
            raise PlanProductionError("No strong enough idea was found for this channel; no script was written "
                                   "(no money spent). New ideas will be requested on the next attempt.", temp=True)
        if self.pool and not request:               # keep the other strong candidates that passed the gate for later videos
            selected_items = [selected["topic"]]
            remaining = []
            for c in sorted(every, key=topic_score, reverse=True):
                if c is selected or not topic_gate(c, gate)[0]:
                    continue
                if all(similarity(c["topic"], o) < 0.7 for o in obstacle + selected_items):
                    selected_items.append(c["topic"])
                    remaining.append(({**c, "score": topic_score(c), "candidate_count": len(every)}, topic_score(c)))
            self.pool.add(remaining)
        self.report(f"Topic selected: {selected['topic']} (score {score}, out of {len(every)} candidates)", event=True)
        return {**selected, "score": score, "candidate_count": len(every)}

    def research(self, k, topic):
        system, _ = prompt("research")
        message = (channel_context(k) + f"\nTOPIC: {topic['topic']}\nANGLE: {topic['angle']}\n"
                 f"ANSWER THE VIDEO WILL DELIVER: {topic.get('answer', '')}\n"
                 f"VISUAL IDEA: {topic['visual_idea']}\n"
                 + (f"REVEAL (the most surprising point; confirm it exactly): {topic['reveal']}\n" if topic.get("reveal") else "")
                 + (f"OWNER'S REQUEST: {self.request}\n" if getattr(self, "request", "") else "")
                 + "\nBuild the fact sheet for this video.")
        self.report("Researching" + (" (web search on)" if k.get("web_search") else ""))
        # cost: research runs on the cheap model, at most 1 web search (search results are billed as input tokens)
        j = self._call("research", self.setting.ai_cheap_model, system, message, RESEARCH_SCHEMA, max_tokens=8000,
                        effort="low", web_search=1 if k.get("web_search") else 0, cache=False, thinking=False)
        self.report(f"Research done: {len(j['facts'])} sourced facts", event=True)
        reliable = [f for f in j["facts"] if f.get("confidence") in ("high", "medium")]
        if len(reliable) < 4:
            # the topic changes instead of filling gaps with invented facts (a topic taken from the pool counts as consumed)
            raise PlanProductionError(f"Research found too few reliable facts for this topic ({len(reliable)} "
                                   f"reliable facts); no script was written, a different topic will be chosen on the next attempt.",
                                   temp=True)
        return j

    def narrative(self, k, topic, research):
        """Story outline: before scenes are written, turns the topic into a single, understandable, connected story (~$0.001).
        Returns: the outline or None (if it fails/is incomplete the script is written the old way)."""
        system, _ = prompt("narrative")
        message = (channel_context(k) + f"\nTOPIC: {topic['topic']}\nANGLE: {topic.get('angle', '')}\n"
                 f"HOOK IDEA: {topic.get('hook_idea', '')}\nANSWER TO DELIVER: {topic.get('answer', '')}\n"
                 + (f"REVEAL: {topic['reveal']}\n" if topic.get("reveal") else "")
                 + f"\nFACT SHEET (the only facts you may use):\n{json.dumps(research['facts'], ensure_ascii=False)}\n"
                 + (f"\nWARNINGS FROM FACT-CHECKER:\n" + "\n".join(f"- {w}" for w in research["warnings"]) + "\n"
                    if research.get("warnings") else "")
                 + (f"\nTHE CHANNEL OWNER'S REQUEST FOR THIS VIDEO:\n{self.request}\n" if getattr(self, "request", "") else "")
                 + "\nWrite the story.")
        self.report("Building the story outline")
        try:
            j = self._call("narrative", self.setting.ai_cheap_model, system, message, NARRATIVE_SCHEMA, max_tokens=5000,
                            effort="low", cache=False, thinking=False)
        except AiError as e:
            self.report(f"Story outline could not be built ({str(e)[:120]}); writing the script directly", event=True)
            return None
        fact = {f["id"] for f in research["facts"]}
        for b in j.get("beats") or []:
            b["fact_ids"] = [x for x in b.get("fact_ids") or [] if x in fact]
        issue = narrative_issues(j)
        if any(x.startswith("only") or x.startswith("first") for x in issue):
            self.report(f"Story outline incomplete ({'; '.join(issue)}); writing the script directly", event=True)
            return None
        j["concepts"] = [c for c in j.get("concepts") or [] if c.get("term")][:3]
        roller = " → ".join(b.get("role", "?") for b in j["beats"])
        self.report(f"Story: {j.get('question', '')[:90]} ({len(j['beats'])} beats: {roller}"
                    + (f"; concept: {', '.join(c['term'] for c in j['concepts'])}" if j["concepts"] else "") + ")", event=True)
        return j

    def _script_system(self):
        system, _ = prompt("script")
        return system.replace("{{CATALOG}}", templates.catalog_text())

    def script(self, k, topic, research, ek="", model=None):
        message = (channel_context(k) + f"\nTOPIC: {topic['topic']}\nANGLE: {topic['angle']}\nHOOK IDEA: {topic['hook_idea']}\n"
                 f"ANSWER TO DELIVER: {topic.get('answer', '')}\n"
                 + (f"WHY PEOPLE WATCH: {topic['why_watch']}\nREVEAL (save it for the second half): {topic['reveal']}\n"
                    if topic.get("reveal") else "")
                 + f"\nFACT SHEET (the only facts you may use):\n{json.dumps(research['facts'], ensure_ascii=False, indent=1)}\n"
                 + (f"\nWARNINGS FROM FACT-CHECKER:\n" + "\n".join(f"- {w}" for w in research["warnings"]) + "\n"
                    if research.get("warnings") else "")
                 + (f"\nTHE CHANNEL OWNER'S REQUEST FOR THIS VIDEO (follow it closely):\n{self.request}\n"
                    if getattr(self, "request", "") else "")
                 + (f"\nTHE STORY (written by the story editor — follow it beat by beat. Each beat's 'says' IS the "
                    f"narration: use it almost word for word, split only at sentence ends across that beat's 1-3 scenes, "
                    f"each scene a complete sentence with a picture of exactly what that sentence says. Never shorten it "
                    f"into fragments; never add, skip or swap beats. Leave the 'story' object's strings empty — the "
                    f"story is already written):\n"
                    f"{narrative_text(self._narrative, word_budget(k))}\n" if getattr(self, "_narrative", None) else "")
                 + ek + MOD_DRAFT + "\nWrite the script and scene plan.")
        model = model or self.setting.ai_script_model
        try:
            # effort=low: long "thinking" made up most of the script cost (target of $0.01 per video);
            # the quality rules are spelled out in the prompt and the model does a silent self-check inside the response
            j = self.ai.call("script", model, self._script_system(), message, schema=SCRIPT_SCHEMA,
                              record=self.record, max_tokens=12000, effort="low", thinking=False)["json"]
        except AiError as e:
            if not e.dashed:
                raise
            # the model thought or wrote too long: retry once with short thinking and a strict length warning
            self.report("The script response was cut off, retrying in short mode", event=True)
            j = self._call("script", model, self._script_system(),
                            message + "\nIMPORTANT: keep the output compact. No repetition, no extra scenes, "
                                    "every string as short as the rules allow.",
                            SCRIPT_SCHEMA, max_tokens=16000, effort="low", thinking=False)
        if getattr(self, "_narrative", None):
            j["_narrative"] = self._narrative
        return j

    def patch(self, k, research, script, errors, model=None):
        """Cheaply repairs a plan that breaks the rules: instead of rewriting the whole plan only the faulty scenes are
        asked to be fixed (the system prompt is the same as the script step's → read from the cache)."""
        numbered = [dict(scene=i, **{a: x.get(a) for a in _SCENE_FIELDS}) for i, x in enumerate(script["scenes"], 1)]
        message = (channel_context(k)
                 + f"\nFACT SHEET:\n{json.dumps(research['facts'], ensure_ascii=False)}\n"
                 + f"\nCURRENT SCENES (numbered from 1):\n{json.dumps(numbered, ensure_ascii=False)}\n"
                 + (f"\nTHE STORY (keep following it):\n{narrative_text(script['_narrative'], word_budget(k))}\n"
                    if script.get("_narrative") else "")
                 + "\nTHIS PLAN FAILED VALIDATION. Errors:\n" + "\n".join(f"- {h}" for h in errors[:25])
                 + "\n\nReturn ONLY the fixes, nothing else: for each scene you change give its number and "
                   "action=replace with the complete corrected scene; to split a long scene, replace it with its first "
                   "half and add the second half with action=insert_after (same number); action=delete removes a scene. "
                   "Scene numbers always refer to the CURRENT list above. Keep every rule of the system prompt "
                   "(field limits, never the same template twice in a row, first hook_title, last outro or question_cta). "
                   "When a text is too long, rewrite it shorter with the same meaning; do not just cut words off.\n"
                   "MODE: FIX. Fill ONLY fixes. Leave story strings, title, description, summary and self_check empty, "
                   "tags, pronunciations, scenes and problems empty lists, all scores 0; copy any valid music_mood and design.")
        j = self._call("repair", model or self.setting.ai_script_model, self._script_system(), message, PATCH_SCHEMA,
                        max_tokens=4000, effort="low", thinking=False)
        return {**script, "scenes": apply_patch(script["scenes"], j.get("fixes"))}

    def _make_valid(self, k, research, script, model=None, label="Plan", soft_stop=True):
        """Validates the plan; if there are errors asks for a patch at most MAX_REPAIR times. Returns: (script, scenes, repair, errors)."""
        yk = getattr(self, "last_outros", None)
        scenes, errors = convert_to_plan(script, research["facts"], word_budget(k), min_scenes(k), yk)
        repair = 0
        budget = getattr(self.setting, "ai_video_budget", 0.01)
        while errors and repair < MAX_REPAIR:
            if not hard_errors(errors) and soft_stop:
                break                    # only quality rules remain: the editor fixes them (no separate repair cost)
            if self.spent + 0.0009 > budget:
                self.report(f"{label}: repair skipped because it would exceed the budget (${self.spent:.4f})", event=True)
                break
            repair += 1
            self.report(f"{label} did not follow the rules ({len(errors)} errors: {'; '.join(errors[:3])[:240]}), "
                        f"fixing faulty scenes ({repair}/{MAX_REPAIR})", event=True)
            script = self.patch(k, research, script, errors, model=model)
            scenes, errors = convert_to_plan(script, research["facts"], word_budget(k), min_scenes(k), yk)
        return script, scenes, repair, errors

    def editor(self, k, research, script, errors=()):
        """Fixing editor: finds the problems and writes the corrected final version of the script (a single call)."""
        instruction, _ = prompt("editor")
        rhythm = visual_rhythm(script.get("scenes") or [])
        message = (channel_context(k)
                 + f"\nFACT SHEET:\n{json.dumps(research['facts'], ensure_ascii=False)}\n"
                 + (f"\nTHE STORY THE VIDEO MUST TELL (the draft follows it; keep its order, explanations and examples):\n"
                    f"{narrative_text(script['_narrative'], word_budget(k))}\n" if script.get("_narrative") else "")
                 + f"\nDRAFT TO EDIT (scenes numbered from 1):\n{json.dumps({'story': script.get('story'), 'title': script.get('title'), 'scenes': [dict(scene=i, **{a: x.get(a) for a in _SCENE_FIELDS}) for i, x in enumerate(script.get('scenes') or [], 1)]}, ensure_ascii=False)}\n"
                 + f"\nDRAFT STATS: {total_word(script)} spoken words (hard limit {word_budget(k)}, "
                   f"≈{round(total_word(script) / LANG_SPEED.get(k.get('lang'), 2.2))} seconds), "
                   f"{len(script.get('scenes') or [])} scenes.\n"
                 + ("\nAUTOMATIC VISUAL RHYTHM CHECK of the draft (fix every point):\n"
                    + "\n".join(f"- {x}" for x in rhythm) + "\n" if rhythm else "")
                 + ("\nTHE DRAFT STILL BREAKS THESE TEMPLATE RULES (your version must fix them):\n"
                    + "\n".join(f"- {h}" for h in errors[:20]) + "\n" if errors else "")
                 + "\n" + instruction)
        # the system prompt is the same as the script step's (rules + template catalog): the editor knows the rules, it's read from the cache
        return self._call("editor", self.setting.ai_script_model, self._script_system(), message, EDITOR_SCHEMA,
                           max_tokens=9000, effort="low", thinking=False)

    def visual_again(self, k, plan, facts, issues):
        """Rebuilds ONLY the visual plan of a video that failed the quality check for visual reasons. The narration text,
        the number and order of scenes are preserved exactly → voiceover files and audio-video sync stay the same.
        Returns: the new plan (with the scenes' audio fields carried over) or None (could not be fixed)."""
        old = plan.get("scenes") or []
        draft = {"scenes": [{"shot": "", "template": x.get("type"), "narration": x.get("say") or "",
                              "data_json": json.dumps(x.get("data") or {}, ensure_ascii=False),
                              "fact_ids": x.get("fact_ids") or [], "broll": x.get("broll") or []} for x in old]}
        numbered = [dict(scene=i, **x) for i, x in enumerate(draft["scenes"], 1)]
        message = (channel_context(k)
                 + f"\nFACT SHEET:\n{json.dumps(facts, ensure_ascii=False)}\n"
                 + f"\nFINISHED VIDEO'S SCENES (numbered from 1):\n{json.dumps(numbered, ensure_ascii=False)}\n"
                 + "\nTHE RENDERED VIDEO FAILED THE AUTOMATIC QUALITY CHECK FOR ITS VISUALS:\n"
                 + "\n".join(f"- {x}" for x in issues[:12])
                 + "\nAUTOMATIC VISUAL RHYTHM CHECK:\n" + "\n".join(f"- {x}" for x in visual_rhythm(old)[:10])
                 + "\n\nVISUAL RE-PLAN: the voice-over is already recorded, so every narration must stay EXACTLY the same "
                   "(same text, same scenes, same order). Change only shot, template, data_json, broll and fact_ids so that "
                   "each scene SHOWS what its narration says: real photos or video: footage of the subject where possible "
                   "(whole subject first, never the same query twice), animated comparisons (speed_race, size_compare, "
                   "depth_scale, map_focus) instead of text cards, no two card templates in a row, never the same template "
                   "twice in a row.\n"
                   "MODE: FIX. Fill ONLY fixes, each with action=replace and the scene number; copy the narration "
                   "unchanged. Leave story strings, title, description, summary and self_check empty, tags, pronunciations, scenes "
                   "and problems empty lists, all scores 0; copy any valid music_mood and design.")
        self.report("Quality check: rebuilding the visual plan (narration and audio kept unchanged)", event=True)
        j = self._call("visual_plan", self.setting.ai_script_model, self._script_system(), message, SCRIPT_SCHEMA,
                        max_tokens=6000, effort="low", thinking=False)
        for f in j.get("fixes") or []:
            i = int(f.get("scene") or 0)
            if f.get("action") == "replace" and 1 <= i <= len(draft["scenes"]):
                draft["scenes"][i - 1] = {**{a: f.get(a) for a in _SCENE_FIELDS},
                                           "narration": draft["scenes"][i - 1]["narration"]}
        draft, fresh, _, errors = self._make_valid(k, {"facts": facts}, draft, label="New visual plan")
        if hard_errors(errors) or len(fresh) != len(old) or any(a.get("say") != b.get("say") for a, b in zip(fresh, old)):
            self.report("A new visual plan could not be built without changing the narration; the first version is kept", event=True)
            return None
        scenes = []
        for e, y in zip(old, fresh):            # audio fields (voice, words, dur) are carried over from the old scene unchanged
            x = {a: b for a, b in e.items() if a not in ("media", "assets")}
            x.update({"type": y["type"], "data": y["data"], "broll": y["broll"], "fact_ids": y["fact_ids"],
                      "captions": y["captions"]})
            scenes.append(x)
        meta = dict(plan.get("meta") or {}, media_ready=False, visual_again=True)
        return {**plan, "meta": meta, "scenes": scenes}

    def _valid_script(self, k, topic, research, ek="", model=None):
        model = model or self.setting.ai_script_model
        self.report(f"Writing the script and scene plan ({model})")
        script = self.script(k, topic, research, ek, model=model)
        return self._make_valid(k, research, script, model)

    def generate(self, k, previous_topics, previous=None, request=None, last_outros=None, last_structures=None):
        """previous: {"reason", "not", "topic", "notes"} from the rejected video (when regenerating).
        request: the guidance the channel owner wrote for this video (topic idea, tone, emphasis)."""
        self.request = (request or "").strip()
        self.last_outros = [x for x in (last_outros or []) if x][:15]
        k = {**k, "_last_outros": self.last_outros, "_last_structures": [x for x in (last_structures or []) if x][:5]}
        reason = (previous or {}).get("reason")
        old = (previous or {}).get("notes") or {}
        # Decide what to redo based on the reject reason (avoid unnecessary cost)
        if previous and reason not in ("topic", "info") and old.get("topic") and old.get("facts"):
            topic, research = old["topic"], {"facts": old["facts"], "warnings": old.get("warnings", []),
                                             "summary": old.get("summary", "")}
        else:
            if previous and reason == "info" and old.get("topic"):
                topic = old["topic"]
            else:
                topic = self.topic(k, previous_topics, red={"topic": previous.get("topic")} if reason == "topic" else None)
            research = self.research(k, topic)
        # story outline: reused as is when regenerating for visual reasons, rebuilt otherwise
        # (if rejected because of the topic, the facts or the script/narration, a new outline is built)
        self._narrative = (old.get("narrative") if (previous and reason not in ("topic", "info", "script") and old.get("narrative"))
                        else None)
        if not self._narrative:
            self._narrative = self.narrative(k, topic, research)
        # No extra time is given for concepts: the channel's target length is a promise (it used to give +10% per concept;
        # videos targeting 70 s came out at 1 min 43 s). A concept is made to fit by dropping a weak detail of the story.
        ek = ""
        if previous:
            ek = (f"\nA PREVIOUS VERSION OF THIS VIDEO WAS REJECTED by the channel owner. Reason: {reason}"
                  + (f" — note: {previous.get('not')}" if previous.get("not") else "") + ". Make sure the new version fixes this.\n")
        script, scenes, repair, errors = self._valid_script(k, topic, research, ek)
        # Fixing editor: doesn't just score the draft, it fixes the problems and writes the final version. Budget guard: estimated
        # cost; if it would exceed the video budget the editor is skipped (the draft already follows the rules).
        budget = getattr(self.setting, "ai_video_budget", 0.01)
        estimated = 0.0019 + 0.0008             # patch-style editor + a possible repair allowance
        ed, fixed, first = None, False, None
        if self.spent + estimated > budget:
            self.report(f"Editor step skipped because it would exceed the budget (${self.spent:.4f} + ~${estimated} > ${budget})",
                        event=True)
        else:
            self.report(f"Script draft ready ({len(scenes)} scenes), the editor is fixing it")
            try:
                ed = self.editor(k, research, script, errors)
            except AiError as e:            # if the editor fails the video must not be lost: continue with the rule-compliant draft
                self.report(f"Editor step failed ({str(e)[:160]}); continuing with the draft", event=True)
                ed = None
        if ed:
            first = editor_average(ed, "scores_before")
            # the editor doesn't rewrite the whole plan, it returns only the scenes it changed as a patch (output roughly halves;
            # so the editor fits the budget on every video). A full list is also accepted if given.
            scene_new = ed.get("scenes") if len(ed.get("scenes") or []) >= 4 else apply_patch(script["scenes"], ed.get("fixes"))
            fresh = {**script, "title": (ed.get("title") or script["title"]).strip(), "scenes": scene_new}
            for field in ("description", "tags", "music_mood", "design", "story", "pronunciations"):    # the ones the editor left filled in
                if ed.get(field) and (not isinstance(ed[field], dict) or any(ed[field].values())):
                    fresh[field] = ed[field]
            if len(fresh["scenes"]) >= 4:
                fresh, sh2, o2, errors2 = self._make_valid(k, research, fresh, label="Editor fix")
                if not hard_errors(errors2) and len(errors2) <= len(errors):
                    script, scenes, repair, fixed = fresh, sh2, repair + o2, True
                    errors = errors2
            if not fixed and not hard_errors(errors) and ed.get("fixes") and len(ed.get("scenes") or []) < 4:
                # If all of the editor's fixes together broke a rule (and there's no money left for a repair), instead of throwing
                # them all away, the fixes are tried one by one; the ones that follow the rules are applied (AI-free, free).
                base = {**fresh, "scenes": script["scenes"]}
                accept = []
                for f in ed["fixes"]:
                    candidate = json.loads(json.dumps({**base, "scenes": apply_patch(script["scenes"], accept + [f])}))
                    sh_a, h_a = convert_to_plan(candidate, research["facts"], word_budget(k), min_scenes(k),
                                            getattr(self, "last_outros", None))
                    if not hard_errors(h_a) and len(h_a) <= len(last[2] if accept else errors):
                        accept.append(f)
                        last = (candidate, sh_a, h_a)
                if accept:
                    script, scenes, errors = last
                    fixed = True
                    self.report(f"Of the editor's {len(ed['fixes'])} fixes, {len(accept)} were applied because they follow the rules "
                                f"(no extra cost)", event=True)
            if not fixed and not hard_errors(errors):
                self.report("The editor's fix could not be made to follow the rules; using the rule-compliant draft", event=True)
        if hard_errors(errors):
            # budget exhausted, a template error remains: faulty scenes are converted to safe templates without AI (the narration stays)
            n = repair_last_care(script, errors)
            if n:
                scenes, errors = convert_to_plan(script, research["facts"], word_budget(k), min_scenes(k),
                                                getattr(self, "last_outros", None))
                self.report(f"{n} scene(s) that broke the rules were converted to a safe visual for free "
                            f"(narration kept unchanged)", event=True)
        if hard_errors(errors):
            raise PlanProductionError("The plan could not be made to follow the template rules: " + "; ".join(hard_errors(errors)[:5]),
                                   temp=True)
        if errors:          # only quality rules remain: the video isn't thrown away, it continues with a warning
            self.report(f"The plan doesn't fully meet {len(errors)} quality rule(s), continuing with a warning: "
                        f"{'; '.join(errors[:3])[:300]}", event=True)
        if ed and fixed:
            ort, lowest = editor_average(ed, "scores_after")
            scores = ed["scores_after"]
            self.report(f"Editor fixed {len(ed.get('problems') or [])} issues: score {first[0]} → {ort}/10", event=True)
        elif ed:
            ort, lowest = first
            scores = ed["scores_before"]
        else:
            ort, lowest, scores = 0.0, 0, {}
        title = shorten_title(script["title"])
        notes = {
            "pipeline": PIPELINE_VERSION, "topic": topic, "facts": research["facts"], "warnings": research.get("warnings", []),
            "summary": research.get("summary", ""),
            "editor": {"scores": scores, "average": ort, "lowest": lowest,
                       "first_average": first[0] if first else None,
                       "first_scores": (ed or {}).get("scores_before") or {},
                       "issues": (ed or {}).get("problems") or [], "summary": (ed or {}).get("summary") or "",
                       "fixed": fixed, "threshold": self.setting.ai_editor_threshold,
                       "passed": bool(ed) and ort >= self.setting.ai_editor_threshold and lowest >= 5},
            "revision": fixed, "repair": repair, "self_check": script.get("self_check", ""),
            "narrative": self._narrative, "rule_warnings": errors[:10],
        }
        plan = {"meta": {"topic": topic["topic"], "title": title, "music_mood": script.get("music_mood") or "energetic",
                         "design": design.resolve_design(script.get("design"), topic["topic"], script.get("music_mood") or ""),
                         "description": create_description(script, research["facts"], scenes),
                         "labels": [t.strip()[:40] for t in script.get("tags") or [] if t and t.strip()][:12],
                         "pronunciation": pronunciation_list(script, scenes),
                         "generator": PIPELINE_VERSION}, "scenes": scenes}
        return plan, notes
