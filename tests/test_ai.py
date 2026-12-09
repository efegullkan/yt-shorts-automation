"""
AI pipeline tests — no real API is called; the HTTP layer is simulated with a fake session.
Run: python -m tests.test_ai
"""
import copy
import json
import sys

from tests.sample_plans import SPACE_TR
from app.ai import claude as cl
from app.ai import pipeline as zn

ERRORS = []


def check(condition, description):
    print(("  ✓ " if condition else "  ✗ ") + description)
    if not condition:
        ERRORS.append(description)


class Response:
    def __init__(self, code, body, titles=None):
        self.status_code, self._g, self.headers = code, body, titles or {}
        self.text = json.dumps(body)

    def json(self):
        return self._g


def message_response(object, model, input=3000, output=800, reading=0, write=0, search=0):
    usage = {"input_tokens": input, "output_tokens": output, "cache_read_input_tokens": reading,
             "cache_creation_input_tokens": write}
    if search:
        usage["server_tool_use"] = {"web_search_requests": search}
    content = []
    if search:
        content += [{"type": "text", "text": "Arıyorum..."}, {"type": "server_tool_use", "name": "web_search"},
                   {"type": "web_search_tool_result", "content": []}]
    content.append({"type": "text", "text": json.dumps(object, ensure_ascii=False)})
    return Response(200, {"content": content, "stop_reason": "end_turn", "usage": usage, "model": model})


# ---------------------------------------------------------------- fake responses
TOPIC = {"candidates": [
    {"topic": "Jüpiter'in içine kaç Dünya sığar", "angle": "hacim", "hook_idea": "x", "why_interesting": "x",
     "visual_idea": "x", "answer": "Yaklaşık bin üç yüz Dünya sığar", "curiosity": 9, "hook_strength": 9, "payoff": 9,
     "visual_potential": 9, "audience": 9, "originality": 4, "verifiability": 10},          # too similar to the last topic
    {"topic": "Güneş'in içine kaç Dünya sığar", "angle": "volume and mass comparison", "hook_idea": "Soru",
     "why_interesting": "Ölçek şaşırtıcı", "visual_idea": "küreler", "answer": "Yaklaşık bir virgül üç milyon Dünya sığar",
     "curiosity": 9, "hook_strength": 9, "payoff": 9, "visual_potential": 9, "audience": 8, "originality": 7, "verifiability": 9},
    {"topic": "Ay neden hep aynı yüzünü gösterir", "angle": "kütleçekim kilidi", "hook_idea": "x",
     "why_interesting": "x", "visual_idea": "x", "answer": "Dönüşü yörüngesine kilitlendi", "curiosity": 7, "hook_strength": 7,
     "payoff": 8, "visual_potential": 8, "audience": 8, "originality": 6, "verifiability": 9},
] + [{"topic": f"Backup topic {i}", "angle": "a", "hook_idea": "h", "why_interesting": "w", "visual_idea": "v",
      "answer": "a b c d", "curiosity": 3, "hook_strength": 3, "payoff": 3, "visual_potential": 3, "audience": 3,
      "originality": 3, "verifiability": 8} for i in range(9)]}

FACTS = {"summary": "Güneş ölçeği", "warnings": ["Kütle payı kaynaklara göre %99,8-99,86 arası"], "facts": [
    {"id": "F1", "claim": "Güneş'in çapı Dünya'nın yaklaşık 109 katı", "value": 109, "unit": "layer",
     "source_name": "NASA", "source_url": "https://science.nasa.gov/sun/facts/", "confidence": "high"},
    {"id": "F2", "claim": "Güneş'e hacimce yaklaşık 1,3 milyon Dünya sığar", "value": 1300000, "unit": "count",
     "source_name": "NASA", "source_url": "https://science.nasa.gov/sun/facts/", "confidence": "high"},
    {"id": "F3", "claim": "Güneş, Güneş Sistemi kütlesinin %99,86'sı", "value": 99.86, "unit": "%",
     "source_name": "NASA", "source_url": "https://science.nasa.gov/sun/", "confidence": "high"},
    {"id": "F4", "claim": "Jüpiter'in çapı Dünya'nın 11,2 katı", "value": 11.2, "unit": "layer",
     "source_name": "NASA NSSDC", "source_url": "https://nssdc.gsfc.nasa.gov/planetary/factsheet/", "confidence": "high"},
    {"id": "F5", "claim": "Güneş yaklaşık 4,6 milyar yıl önce oluştu", "value": 4.6, "unit": "milyar yıl",
     "source_name": "NASA", "source_url": "https://science.nasa.gov/sun/facts/", "confidence": "high"},
]}

FACT_MAP = {"scale_compare": ["F1", "F4"], "big_number": ["F2"], "bar_compare": ["F3"], "percent_ring": ["F3"],
            "timeline": ["F5"]}


def create_script(broken=False):
    scenes = []
    # no two card templates back to back (fact_card + timeline is now a rule error): timeline is moved forward
    queue = list(SPACE_TR["scenes"])
    tl = next(i for i, x in enumerate(queue) if x["type"] == "timeline")
    queue.insert(4, queue.pop(tl))
    for s in queue:
        d = copy.deepcopy(s["data"])
        if broken and s["type"] == "big_number":
            d["value"] = "1.300.000"                                # text instead of a number: validation must catch it
        scenes.append({"template": s["type"], "narration": s["say"], "data_json": json.dumps(d, ensure_ascii=False),
                         "fact_ids": FACT_MAP.get(s["type"], [])})
    if broken:
        scenes[0]["fact_ids"] = ["F99"]                          # non-existent fact
    return {"title": "Güneş'in İçine Kaç Dünya Sığar?", "description": "Güneş'in gerçek boyutu şaşırtıcı. Tahminini yaz!",
            "tags": ["space", "güneş", "bilim"], "scenes": scenes, "self_check": "all numbers come from the facts"}


def editor_response(score, prev=None, scenes=None):
    """Response of the fixing editor: draft score (before), all fixed scenes and the score after the fix."""
    prev = score if prev is None else prev
    return {"problems": [{"scene": 1, "problem": "Kanca daha sert olabilir", "fix": "Soruyu kısalt"}] if prev < 8 else [],
            "scores_before": {k: prev for k in zn.EDITOR_CRITERIA},
            "title": "Güneş'in İçine Kaç Dünya Sığar?",
            "scenes": scenes if scenes is not None else create_script()["scenes"],
            "scores_after": {k: score for k in zn.EDITOR_CRITERIA},
            "summary": "ok"}


def patch_response():
    """Fix for the faulty scenes: only the changed scenes (here the 1st and the big_number scene)."""
    good = create_script()["scenes"]
    return {"fixes": [dict(scene=i, action="replace", broll=[], **{a: x[a] for a in ("template", "narration", "data_json", "fact_ids")})
                      for i, x in enumerate(good, 1) if i == 1 or x["template"] == "big_number"]}


NARRATIVE = {"question": "Güneş'in içine kaç Dünya sığar?", "answer": "Yaklaşık 1,3 milyon Dünya sığar.",
          "world": "space, glowing sun, planets to scale", "concepts": [],
          "beats": [{"role": r, "says": t, "shows": "the sun and planets to scale", "visual": v, "learns": "x", "fact_ids": f}
                    for r, t, v, f in [("hook", "Güneş'in içine kaç Dünya sığar?", "drawing", []),
                                       ("context", "Güneş'in çapı Dünya'nın yüz dokuz katı.", "comparison", ["F1"]),
                                       ("escalation", "Hacmine yaklaşık 1,3 milyon Dünya sığar.", "typography", ["F2"]),
                                       ("consequence", "Güneş Sistemi kütlesinin neredeyse tamamı onda.", "chart", ["F3"]),
                                       ("ending", "Ve bu dev, aslında orta boy bir yıldız.", "drawing", ["F5"])]],
          "ending": "Ve bu dev, aslında orta boy bir yıldız."}


class FakeSession:
    """Looks at the system instruction of the incoming request and returns the response for that step; records the requests.
    Story outline requests are kept in a separate list (so the order of the other pipeline steps doesn't change)."""

    def __init__(self, scripts, narrative=None):
        self.requests, self.scripts, self.narratives = [], scripts, []
        self.narrative = NARRATIVE if narrative is None else narrative

    def post(self, url, headers=None, data=None, timeout=None):
        g = json.loads(data)
        system = g["system"][0]["text"]
        if system.startswith("You are the story editor"):
            self.narratives.append({"url": url, "headers": headers, "body": g})
            return message_response(self.narrative, g["model"], 2500, 900)
        self.requests.append({"url": url, "headers": headers, "body": g})
        if "head of content" in system:
            return message_response(TOPIC, g["model"], 1500, 1200)
        if "fact-checker" in system:
            return message_response(FACTS, g["model"], 4000, 1500, search=2 if g.get("tools") else 0)
        if "scriptwriter" in system and "VISUAL RE-PLAN" in g["messages"][0]["content"] and getattr(self, "visual", None):
            return self.visual(g)              # visual plan repair after the quality check (doesn't break the queue)
        if "scriptwriter" in system:          # the draft, the patch repair and the fixing editor share the same system prompt
            return self.scripts.pop(0)(g)
        raise AssertionError("unexpected request")


class Setting:
    anthropic_key, anthropic_version = "test-key", "2023-06-01"
    ai_cheap_model, ai_strong_model, ai_editor_threshold = "claude-haiku-5-5", "claude-sonnet-5-5", 7.5
    ai_script_model = ai_revision_model = "claude-haiku-5-5"
    ai_revision_threshold = 7.0
    ai_video_budget = 0.05          # this test also has a web search ($0.01): exercise the revision path
    ai_topic_threshold = 7.6


CHANNEL = {"id": 1, "name": "Cosmic Scale", "lang": "tr", "niche": "Space scales", "style_guide": "Kısa ve merak uyandırıcı",
         "target_duration": 40, "web_search": 1}


def tests():
    print("Maliyet hesabı:")
    m = cl.compute_cost("claude-sonnet-5-5", {"input_tokens": 1_000_000, "output_tokens": 100_000,
                                                 "cache_read_input_tokens": 1_000_000, "server_tool_use": {"web_search_requests": 3}})
    check(abs(m["cost_usd"] - (2.0 + 1.0 + 0.10 + 0.03)) < 1e-9, f"Sonnet 5.5 price is correct: {m['cost_usd']} $")
    m = cl.compute_cost("claude-haiku-5-5", {"input_tokens": 150_000, "output_tokens": 1000})
    check(abs(m["cost_usd"] - (150_000 * 0.5 + 1000 * 2.5) / 1e6) < 1e-12, "Haiku 100k üstü fiyat kademesi")

    print("\nHTTP layer:")
    wait = []
    queue = [Response(529, {"error": {"message": "Overloaded"}}), message_response({"a": 1}, "claude-haiku-5-5")]
    o = type("O", (), {"post": lambda self, *a, **k: queue.pop(0)})()
    c = cl.Claude("k", session=o, sleep=wait.append)
    r = c.call("t", "claude-haiku-5-5", "s", "m", schema={"type": "object"})
    check(r["json"] == {"a": 1} and wait == [2], f"retried after waiting on 529 (wait: {wait})")
    queue2 = [Response(400, {"error": {"message": "bad schema"}})]
    o2 = type("O", (), {"post": lambda self, *a, **k: queue2.pop(0)})()
    records = []
    try:
        cl.Claude("k", session=o2, sleep=lambda s: None).call("t", "m", "s", "m", record=records.append)
        check(False, "a 400 error should have been raised")
    except cl.AiError as e:
        check(not e.temp and "bad schema" in str(e) and records[0]["success"] == 0,
                "400 was not retried, the error was recorded")
    dashed = Response(200, {"content": [{"type": "text", "text": "{\"a\":"}], "stop_reason": "max_tokens", "usage": {}})
    o3 = type("O", (), {"post": lambda self, *a, **k: dashed})()
    try:
        cl.Claude("k", session=o3).call("t", "m", "s", "m", schema={})
        check(False, "the cut-off response should have been caught")
    except cl.AiError as e:
        check("token limit" in str(e), "response cut off at the token limit caught")
    check(cl.extract_json('```json\n{"x": 2}\n```') == {"x": 2}, "JSON inside a code block extracted")

    print("\nPipeline (patch repair + fixing editor):")
    session = FakeSession([
        lambda g: message_response(create_script(broken=True), g["model"], 3000, 2500, write=6500),   # broken draft
        lambda g: message_response(patch_response(), g["model"], 3000, 300, reading=6500),                 # only the faulty scenes
        lambda g: message_response(editor_response(9, prev=6), g["model"], 3500, 2600, reading=6500),     # fixed final version
    ])
    records = []
    z = zn.Pipeline(Setting(), record=records.append, client=cl.Claude("k", session=session, sleep=lambda s: None))
    plan, notes = z.generate(CHANNEL, ["Jüpiter'in içine kaç Dünya sığar?"])
    check(notes["topic"]["topic"].startswith("Güneş"), f"same topic dropped, a new topic chosen with the same pattern: {notes['topic']['topic']}")
    check(zn.similarity("Jüpiter'in içine kaç Dünya sığar", "Jüpiter'in içine kaç Dünya sığar?") >= 0.7
            and zn.similarity("Güneş'in içine kaç Dünya sığar", "Jüpiter'in içine kaç Dünya sığar") < 0.7,
            "similarity measure: repetition is caught, a series format is allowed")
    check(notes["repair"] == 1, "broken plan repaired once (with a patch)")
    check(notes["editor"]["fixed"] and notes["editor"]["first_average"] == 6.0
            and notes["editor"]["average"] == 9.0 and notes["editor"]["passed"],
            "the editor didn't just score the draft, it wrote the fixed final version (6 → 9)")
    check(len(plan["scenes"]) == 8 and plan["scenes"][0]["type"] == "hook_title"
            and plan["scenes"][2]["data"]["value"] == 1300000, "plan converted to the render format")
    check(not plan["scenes"][0]["captions"] and plan["scenes"][1]["captions"], "subtitles off on hook/ending")
    check("science.nasa.gov" in plan["meta"]["description"] and "#shorts" in plan["meta"]["description"],
            "sources and tags added to the description")
    steps = [k["step"] for k in records]
    check(steps == ["topic", "research", "narrative", "script", "repair", "editor"], f"call order: {steps}")
    check(notes.get("narrative") and "STORY (written by the story editor" in session.requests[2]["body"]["messages"][0]["content"]
            and "Güneş'in çapı" in session.requests[2]["body"]["messages"][0]["content"],
            "the story outline was given to the scriptwriter and saved to the notes")
    total = sum(k["cost_usd"] for k in records)
    search = 0.02                                   # 2 web searches in the test ($0.01 each); off on real channels
    check(total - search < 0.01, f"AI cost excluding web search is under $0.01: {total - search:.4f} $")
    check(len(json.loads(session.requests[3]["body"]["messages"][0]["content"].split("CURRENT SCENES (numbered from 1):\n")[1].split("\n")[0])) == 8
            and "fixes" in json.dumps(session.requests[3]["body"]["output_config"]["format"]["schema"]),
            "the repair doesn't rewrite the whole plan, it only asks for a fix (patch)")
    check("EDITOR PASS" in session.requests[4]["body"]["messages"][0]["content"]
            and session.requests[4]["body"]["system"][0]["text"] == session.requests[2]["body"]["system"][0]["text"],
            "the editor sees the script rules and the catalog (same cached system prompt)")
    schema = [json.dumps(session.requests[i]["body"]["output_config"]["format"]["schema"], sort_keys=True) for i in (2, 3, 4)]
    check(schema[0] == schema[1] == schema[2],
            "draft, repair and editor use the same JSON schema (changing the schema invalidates the prompt cache)")
    rhythm = zn.visual_rhythm([{"template": "hook_title", "data_json": "{}", "broll": []},
                             {"template": "big_number", "data_json": '{"value": 2992}', "broll": []},
                             {"template": "icon_stats", "data_json": '{"items": [{"value": "2992 M"}]}', "broll": []},
                             {"template": "fact_card", "data_json": '{"t": "2992"}', "broll": []},
                             {"template": "fact_card", "data_json": "{}", "broll": []},
                             {"template": "question_cta", "data_json": "{}", "broll": []}])
    text = " | ".join(rhythm)
    check("two card templates in a row" in text and "fact_card is used 2" in text and "2992" in text
            and "hook" in text and "real photo" in text,
            "visual rhythm report: consecutive cards, repeated number, photo-less hook caught")
    check(all(i["body"].get("thinking") == {"type": "disabled"} for i in session.requests
                if i["body"]["output_config"]["format"]["schema"] is not zn.RESEARCH_SCHEMA and "tools" not in i["body"]),
            "hidden thinking off for topic, script and editor (cost)")

    print("\nBudget guard:")
    session_b = FakeSession([
        lambda g: message_response(create_script(), g["model"], 9000, 2500),
        lambda g: message_response(editor_response(9, prev=6), g["model"], 6000, 600),
    ])
    record_b = []

    class SettingSiki(Setting):
        ai_video_budget = 0.003
    zb = zn.Pipeline(SettingSiki(), record=record_b.append, client=cl.Claude("k", session=session_b, sleep=lambda s: None))
    plan_b, notes_b = zb.generate(CHANNEL, [], previous={"reason": "visual", "notes": notes})
    check(not notes_b["editor"]["fixed"] and [k["step"] for k in record_b] == ["script"],
            "editor step skipped when it would exceed the budget (rule-compliant draft used)")

    print("\nIf the editor's fix breaks the rules:")
    broken_scenes = create_script(broken=True)["scenes"]
    session_e = FakeSession([
        lambda g: message_response(create_script(), g["model"], 3000, 2500),
        lambda g: message_response(editor_response(9, prev=6, scenes=broken_scenes), g["model"], 3000, 2500),
        lambda g: message_response({"fixes": []}, g["model"], 3000, 50),
        lambda g: message_response({"fixes": []}, g["model"], 3000, 50),
    ])
    ze = zn.Pipeline(Setting(), record=lambda x: None, client=cl.Claude("k", session=session_e, sleep=lambda s: None))
    plan_e, notes_e = ze.generate(CHANNEL, [], previous={"reason": "visual", "notes": notes})
    check(not notes_e["editor"]["fixed"] and plan_e["scenes"][2]["data"]["value"] == 1300000,
            "rule-compliant draft used instead of the unrepairable editor output (video not lost)")

    print("\nIf the editor fixes in patch form:")
    draft = create_script()
    new_hook = dict(draft["scenes"][0], narration="Güneşin içine tam olarak kaç Dünya sığar, hiç düşündün mü?")
    session_p = FakeSession([
        lambda g: message_response(draft, g["model"], 3000, 2500),
        lambda g: message_response(dict(editor_response(9, prev=6, scenes=[]),
                                    fixes=[dict(new_hook, scene=1, action="replace", shot="sun close-up", broll=[])]),
                               g["model"], 3000, 700),
    ])
    record_p = []
    zp = zn.Pipeline(Setting(), record=record_p.append, client=cl.Claude("k", session=session_p, sleep=lambda s: None))
    plan_p, notes_p = zp.generate(CHANNEL, [], previous={"reason": "visual", "notes": notes})
    check(notes_p["editor"]["fixed"] and plan_p["scenes"][0]["say"].startswith("Güneşin içine tam olarak")
            and len(plan_p["scenes"]) == len(draft["scenes"]),
            "the editor returned only the scene it changed, the others were kept (cheap patch)")
    check('"scene": 1' in session_p.requests[1]["body"]["messages"][0]["content"], "scenes were sent to the editor numbered")

    print("\nIf some of the editor's fixes break the rules:")
    draft = create_script()
    good = dict(draft["scenes"][0], scene=1, action="replace", shot="x", narration="Güneşin içine kaç Dünya sığar, hiç düşündün mü?", broll=[])
    bad = dict(draft["scenes"][2], scene=3, action="replace", shot="x", data_json='{"value": "broken"}', broll=[])
    session_g = FakeSession([
        lambda g: message_response(draft, g["model"], 3000, 2500),
        lambda g: message_response(dict(editor_response(9, prev=6, scenes=[]), fixes=[good, bad]), g["model"], 3000, 700),
        lambda g: message_response({"fixes": []}, g["model"], 3000, 50),
        lambda g: message_response({"fixes": []}, g["model"], 3000, 50),
    ])
    zg = zn.Pipeline(Setting(), record=lambda x: None, client=cl.Claude("k", session=session_g, sleep=lambda s: None))
    plan_g, notes_g = zg.generate(CHANNEL, [], previous={"reason": "visual", "notes": notes})
    check(notes_g["editor"]["fixed"] and plan_g["scenes"][0]["say"].startswith("Güneşin içine kaç")
            and plan_g["scenes"][2]["data"]["value"] == 1300000,
            "rule-compliant fix applied, the broken one skipped (not all of the editor's work was thrown away)")

    print("\nAI-free repair:")
    repeat = create_script()
    copy = dict(repeat["scenes"][3])
    repeat["scenes"].insert(4, dict(copy, template="photo_card", data_json='{"title": "Güneş"}', broll=["Sun"]))
    n_prev = len(repeat["scenes"])
    zn.convert_to_plan(repeat, FACTS["facts"], 200)
    check(len(repeat["scenes"]) == n_prev - 1, "scene repeating the same narration removed")
    overflowing = create_script()
    last = overflowing["scenes"][-1]
    last["data_json"] = json.dumps({"lines": ["Sence Güneş bir gün tamamen söner mi acaba?"], "button": "Yorumda yaz"}, ensure_ascii=False)
    sh_t, h_t = zn.convert_to_plan(overflowing, FACTS["facts"], 200)
    check(not [h for h in h_t if "chars" in h] and len(sh_t[-1]["data"]["lines"]) == 2,
            f"overflowing closing line split in two, no AI repair call needed: {sh_t[-1]['data']['lines']}")

    print("\nHook, map count and channel variety:")
    check(zn.hook_issue({"narration": "Bir zamanlar Avrupa'da küçük bir şehir vardı."})
            and zn.hook_issue({"narration": "Hiç düşündün mü, bir ülke neden ikiye bölünür?"})
            and zn.hook_issue({"narration": " ".join(["word"] * 20)})
            and not zn.hook_issue({"narration": "Rusya'nın bir parçası, Rusya'ya hiç değmiyor."}),
            "slow opening and long hook caught, a direct hook is allowed")
    check(zn.hard_errors(["scene 1: the hook opens slowly (x)", "3 map scenes (scenes [2, 4, 6]): use at most 2"]) == [],
            "hook and map warnings are soft errors (the video isn't thrown away)")
    r = zn.visual_rhythm([{"template": t, "data_json": "{}", "broll": ["a"] if t == "hook_title" else []}
                         for t in ("hook_title", "map_story", "photo_hero", "map_focus", "crowd_scene", "route_map", "outro")])
    check(any("3 map scenes" in x for x in r), f"more than two map scenes reported: {r}")
    r = zn.visual_rhythm([{"template": t, "data_json": "{}", "broll": []} for t in ("hook_title", "mechanism", "mechanism", "outro")])
    check(any("same template twice in a row" in x for x in r), "repeated template back to back reported")
    bag = zn.channel_context({"name": "K", "lang": "tr", "_last_structures": ['opening: "Rusya\'nın bir parçası" | scenes: hook_title > map_story']})
    check("Recent videos on this channel" in bag and "map_story" in bag, "the structure of the channel's recent videos is with the scriptwriter")

    print("\nEnding variety and screen-narration match:")
    check(zn.outro_issue({"template": "question_cta", "narration": "Did you know this?", "data_json": "{}"})
            and zn.outro_issue({"template": "outro", "narration": "Ve bu yöntem hâlâ mühendislere ilham veriyor.", "data_json": "{}"},
                                  ["Bu yöntem hâlâ mühendislere ilham veriyor."])
            and not zn.outro_issue({"template": "outro", "narration": "Peki bu hızda avını nasıl gözden kaçırmıyor?", "data_json": "{}"},
                                      ["Bu yöntem hâlâ mühendislere ilham veriyor."]),
            "generic ending pattern and a repeat of the channel's recent endings caught, a topic-specific ending is allowed")
    check(zn.screen_narration_match([{"type": "process_flow", "data": {"title": "Av dalışı nasıl işler?"}, "say": "Böylece şahin daha da hızlanır."}])
            and not zn.screen_narration_match([{"type": "process_flow", "data": {"title": "Av dalışı nasıl işler?"}, "say": "Peki bu av dalışı nasıl işliyor?"}]),
            "title shown on screen but never spoken in the voiceover was caught")
    k_message = zn.channel_context({**CHANNEL, "_last_outros": ["Doğa bu yöntemi milyonlarca yılda geliştirdi."]})
    check("Recent endings" in k_message and "milyonlarca yılda" in k_message, "the channel's recent endings were passed to the scriptwriter")

    print("\nPatch merging:")
    a = [{"narration": n} for n in "ABCD"]
    y = zn.apply_patch(a, [{"scene": 2, "action": "replace", "narration": "B2"},
                           {"scene": 2, "action": "insert_after", "narration": "B3"},
                           {"scene": 4, "action": "delete"}, {"scene": 0, "action": "insert_after", "narration": "Z"}])
    check([x["narration"] for x in y] == ["Z", "A", "B2", "B3", "C"], f"replace/insert/delete applied correctly: {[x['narration'] for x in y]}")
    long = create_script()
    long["scenes"][1]["narration"] = " ".join(["word"] * 48)
    _, errors_u = zn.convert_to_plan(long, FACTS["facts"], 200, 9)
    check(any("too long for one shot" in h for h in errors_u) and any("at least 9 are required" in h for h in errors_u),
            "pacing: long scene and low scene count caught")

    print("\nIdea filter:")
    weak = {"topic": "Afrika'da enflasyon", "answer": "Fiyatlar arttı", "curiosity": 6, "hook_strength": 5, "payoff": 6,
             "visual_potential": 7, "audience": 6, "originality": 5, "verifiability": 9}
    strong = {"topic": "100 trilyonluk banknot neden ekmeğe yetmedi", "answer": "Devlet sürekli para bastı, fiyatlar günde ikiye katlandı",
             "curiosity": 9, "hook_strength": 9, "payoff": 8, "visual_potential": 9, "audience": 8, "originality": 7, "verifiability": 9}
    check(not zn.topic_gate(weak)[0] and zn.topic_gate(strong)[0], "weak idea dropped, strong idea passed")
    check(not zn.topic_gate({"topic": "x", "curiosity": 9, "originality": 9, "verifiability": 9})[0],
            "old-format pool record is re-evaluated")
    class WeakSession(FakeSession):
        def post(self, url, headers=None, data=None, timeout=None):
            self.requests.append({"body": json.loads(data)})
            return message_response({"candidates": [weak] * 12}, "claude-haiku-5-5", 3000, 1500)
    session_k = WeakSession([])
    zk = zn.Pipeline(Setting(), record=lambda x: None, client=cl.Claude("k", session=session_k, sleep=lambda s: None))
    try:
        zk.topic(CHANNEL, [])
        check(False, "without a strong idea, no script should be written")
    except zn.PlanProductionError as e:
        check(len(session_k.requests) == 2 and "no script was written" in str(e)
                and "exactly 8 candidates" in session_k.requests[0]["body"]["system"][0]["text"],
                "stopped after two rounds of weak ideas, no money spent on a script")

    g0 = session.requests[0]["body"]
    check(g0["model"] == "claude-haiku-5-5" and "cache_control" not in g0["system"][0]
            and g0["output_config"]["format"]["type"] == "json_schema", "topic: cheap model, no needless cache, JSON schema")
    g1 = session.requests[1]["body"]
    check(g1["model"] == "claude-haiku-5-5" and g1["tools"][0]["type"] == cl.WEB_SEARCH_TOOL
            and g1["tools"][0]["max_uses"] == 1, "research: cheap model + at most 1 web search")
    g2 = session.requests[2]["body"]
    check(g2["model"] == "claude-haiku-5-5" and g2["system"][0]["cache_control"]["type"] == "ephemeral"
            and session.requests[3]["body"]["model"] == "claude-haiku-5-5",
            "script draft and repair on the cheap model (cached)")
    check(all(i["body"]["model"] == "claude-haiku-5-5" for i in session.requests),
            "the whole pipeline on the cheap model (including the editor)")
    check("hook_title" in g2["system"][0]["text"] and "{{CATALOG}}" not in g2["system"][0]["text"],
            "template catalog added to the script instruction")
    m3 = session.requests[3]["body"]["messages"][0]["content"].split("THIS PLAN FAILED VALIDATION")[1]
    check("value" in m3 and "F99" not in m3,
            "errors were reported to the model in the repair request; the non-existent fact id (F99) was dropped for free, not asked")
    h = session.requests[0]["headers"]
    check(h["x-api-key"] == "k" and h["anthropic-version"] == "2023-06-01", "identity and version headers")

    print("\nRegeneration after rejection:")
    session2 = FakeSession([lambda g: message_response(create_script(), g["model"]),
                           lambda g: message_response(editor_response(9), g["model"], 3000, 2500)])
    record2 = []
    z2 = zn.Pipeline(Setting(), record=record2.append, client=cl.Claude("k", session=session2, sleep=lambda s: None))
    plan2, notes2 = z2.generate(CHANNEL, [], previous={"reason": "audio", "not": "müzik yüksek", "topic": notes["topic"]["topic"],
                                                "notes": notes})
    check([k["step"] for k in record2] == ["script", "editor"], "voice rejection: topic and research were not redone (no money spent)")
    check("müzik yüksek" in session2.requests[0]["body"]["messages"][0]["content"], "the reject note was passed to the scriptwriter")
    check(plan2["meta"]["topic"] == notes["topic"]["topic"], "same topic kept")

    print("\nTopic pool:")
    class Pool:
        def __init__(self): self.list = []
        def take(self, is_suitable):
            while self.list:
                c = self.list.pop(0)[0]
                if is_suitable(c):
                    return c
        def add(self, candidates): self.list += candidates
    hv = Pool()
    session4 = FakeSession([])
    z4 = zn.Pipeline(Setting(), record=lambda c: None, client=cl.Claude("k", session=session4, sleep=lambda s: None), pool=hv)
    k1 = z4.topic(CHANNEL, [])
    check(len(session4.requests) == 1 and len(hv.list) >= 1 and all(c[0]["topic"] != k1["topic"] for c in hv.list),
            f"first topic from the API, the remaining {len(hv.list)} good candidates went into the pool")
    k2 = z4.topic(CHANNEL, [k1["topic"]])
    check(len(session4.requests) == 1 and k2["topic"] != k1["topic"] and k2.get("angle"),
            "second topic came from the pool (no API call)")

    print("\nScript cut off at the token limit:")
    def dashed(g):
        y = message_response({"a": 1}, g["model"], 3000, 12000)
        y._g["stop_reason"] = "max_tokens"
        y._g["content"] = [{"type": "thinking", "thinking": "..."}, {"type": "text", "text": "{\"title\": \"ya"}]
        return y
    session3 = FakeSession([dashed, lambda g: message_response(create_script(), g["model"]),
                           lambda g: message_response(editor_response(9), g["model"])])
    z3 = zn.Pipeline(Setting(), record=lambda c: None, client=cl.Claude("k", session=session3, sleep=lambda s: None))
    plan3, _ = z3.generate(CHANNEL, [])
    g_first, g_repeat = session3.requests[2]["body"], session3.requests[3]["body"]
    check(g_first["max_tokens"] == 12000 and g_repeat["max_tokens"] == 16000
            and g_repeat["output_config"]["effort"] == "low" and plan3["scenes"],
            "the cut-off script was retried once in short mode and the video was saved")



def story_tests():
    print("\nStory outline and documentary rules:")
    from engine import templates
    an = {"question": "q", "answer": "a", "world": "w",
          "concepts": [{"term": "vadeli sözleşme", "plain": "p", "example": "Jan baharda alacağı soğan için bugün öder"}],
          "beats": [{"role": r, "says": t, "shows": "x", "visual": "people_scene", "learns": "x", "fact_ids": []}
                    for r, t in [("hook", "Bir soğan bir ev kadar mı?"), ("context", "1630'lar Hollanda."),
                                 ("mechanism", "Vadeli sözleşmeler, yani baharda teslim için bugün anlaşmak."),
                                 ("climax", "Şubatta zirve."), ("turn", "Sonra alıcı kalmadı."), ("ending", "Last.")]],
          "ending": "Last."}
    check(zn.narrative_issues(an) == [], "valid story outline accepted")
    check(any("never appears" in x for x in zn.narrative_issues({**an, "concepts": [{"term": "balon", "plain": "", "example": ""}]})),
            "concept missing from the outline caught")
    check(zn.concept_mentioned("vadeli sözleşme", "Bu vadeli sözleşmeler sayesinde") and not zn.concept_mentioned("spekülasyon", "fiyat arttı"),
            "the concept is recognized in its inflected form too")
    scene = lambda b, t, n: {"beat": b, "template": t, "narration": n, "data_json": "{}", "fact_ids": [], "broll": []}
    sen = {"_narrative": an, "scenes": [scene(1, "hook_title", "Bir soğan bir ev kadar mı?"), scene(2, "map_focus", "1630'lar Hollanda."),
                                     scene(4, "boom_bust", "Şubatta zirve."), scene(6, "outro", "Last.")]}
    h = zn.story_issues(sen)
    check(any("vadeli sözleşme" in x for x in h) and any("beat 3" in x for x in h) and any("beat 5" in x for x in h),
            f"concept not explained in the narration and skipped key beats (mechanism, turning point) are errors: {len(h)}")
    md = zn.narrative_text(an)
    check("CONCEPTS" in md and "3. [mechanism]" in md and "ENDING LINE" in md, "the outline goes to the scriptwriter as readable text")
    carded = {"scenes": [scene(0, t, f"sahne {i} için ayrı bir anlatım cümlesi {t}") for i, t in
                         enumerate(["hook_title", "fact_card", "timeline", "versus", "icon_stats", "photo_hero", "outro"])]}
    for x in carded["scenes"]:
        x["data_json"] = "{}"
    _, h = zn.convert_to_plan(carded, [], None, None, None)
    check(any("text/card templates" in x for x in h) and any("two card templates in a row" in x for x in h),
            "card-heavy (slideshow) plan produces an error")
    d = lambda kind, data, broll=None: templates.validate_scene(1, {"type": kind, "dur": 4.0, "say": "x", "data": data,
                                                                  "broll": broll or []})
    check(d("crowd_scene", {"icon": "tulip", "mood": "panic", "from": 30, "to": 3}) == []
            and any("from" in x for x in d("crowd_scene", {"icon": "tulip", "mood": "panic", "from": 3, "to": 30})),
            "crowd_scene: the crowd should shrink in a panic")
    check(any("peak" in x for x in d("boom_bust", {"points": [{"label": "a", "value": 1}, {"label": "b", "value": 2},
                                                                {"label": "c", "value": 3}]})),
            "boom_bust: the peak must be in the middle (a one-way trend is a line_chart)")
    check(d("handoff_chain", {"item": "Sözleşme", "steps": [{"who": "Jan", "price": "100"}, {"who": "Pieter", "price": "150"}],
                                "broken": True, "broken_text": "Alıcı kalmadı"}) == [], "handoff_chain valid")
    sen2 = {"scenes": [
        {"template": "boom_bust", "narration": "fiyatlar hep arttı", "fact_ids": ["F1", "NONE"],
         "data_json": json.dumps({"title": "Fiyat", "points": [{"label": "1634", "value": 1}, {"label": "1635", "value": 5},
                                                              {"label": "1636", "value": 90}], "peak_text": "x"})},
        {"template": "speed_race", "narration": "saniyede yüzlerce patlama",
         "data_json": json.dumps({"title": "Patlama hızı", "unit": "patl/sn", "items": [{"label": "Tek", "value": 100},
                                                                                       {"label": "Seri", "value": 300}]})},
        {"template": "line_chart", "narration": "ısı yükseliyor",
         "data_json": json.dumps({"title": "Sıcaklık", "unit": "°C", "points": [{"label": "Başlangıç", "value": 20},
                                  {"label": "Search", "value": 60}, {"label": "Karışım", "value": 100}]})},
        {"template": "outro", "narration": "Finished.", "data_json": json.dumps({"line": "Para kâğıttan ibaretti.",
                                                                              "kicker": "Did you know this?"})}]}
    zn.repair_free(sen2, {"F1"})
    check(sen2["scenes"][0]["template"] == "line_chart" and "peak_text" not in sen2["scenes"][0]["data_json"]
            and sen2["scenes"][0]["fact_ids"] == ["F1"] and "kicker" not in sen2["scenes"][3]["data_json"],
            "free repair: one-way boom_bust → line_chart, generic ending pattern removed, non-existent fact dropped")
    check(sen2["scenes"][1]["template"] == "bar_compare" and sen2["scenes"][2]["template"] == "bar_compare",
            "speed_race without a speed and line_chart without times (invented stages) converted to bar comparisons")
    check(zn.hard_errors(["only 9 scenes but at least 11 are required", "scene 9: the ending is a generic phrase (x)",
                             "total narration is 173 words but", "the story's concept \"Enflasyon\" is never explained in the narration",
                             "sahne 4 (icon_stats).data.items: 2-3 öğe olmalı"]) == ["sahne 4 (icon_stats).data.items: 2-3 öğe olmalı"],
            "quality rules are soft errors: the video isn't thrown away when the budget runs out; template errors stay hard")
    check(zn.min_scenes({"target_duration": 65, "_min_scenes": 8}) == 8, "extra time for concepts doesn't raise the minimum scene count")
    ok = zn.pronunciation_list({"pronunciations": [{"written": "Akashi Kaikyō", "spoken": "Akaşi Kaykyo"},
                                               {"written": "Hoover", "spoken": "Huvır"},
                                               {"written": "Galatasaray", "spoken": "Galatasaray"}]},
                           [{"say": "Akashi Kaikyō Köprüsü, 1998'de açıldı."}, {"say": "Kuleler yükseldi."}])
    check(ok == [{"written": "Akashi Kaikyō", "spoken": "Akaşi Kaykyo"}],
            f"the pronunciation list keeps only names that occur in the narration and are read differently: {ok}")
    long = {**NARRATIVE, "beats": [{**b, "says": " ".join(["word"] * 30)} for b in NARRATIVE["beats"]]}
    check("LENGTH WARNING" in zn.narrative_text(long, 100) and "LENGTH WARNING" not in zn.narrative_text(NARRATIVE, 100),
            "a story exceeding the word limit is reported to the scriptwriter as too long")
    check("pronunciations" in zn.SCRIPT_SCHEMA["properties"] and "pronunciations" in zn.MOD_DRAFT,
            "the script schema asks for pronunciations of foreign names")
    detached = {"scenes": [{"template": t, "narration": n, "data_json": dj, "fact_ids": [], "broll": b} for t, n, dj, b in [
        ("hook_title", "Dünya ticaretinin üçte biri dar bir boğazdan geçiyor, peki neden?", json.dumps({"lines": ["Dar bir boğaz"], "highlight": 0}), ["container ship"]),
        ("size_compare", "En dar noktası yaklaşık 2,8 kilometre.", json.dumps({"subject": {"label": "Boğaz", "size": 2800, "art": "icon:ship"}, "ref": "airliner"}), []),
        ("icon_stats", "Singapur dünyanın en yoğun limanları arasında.", json.dumps({"items": [{"icon": "ship", "value": "Üst sıralar", "label": "Liman"},
                                                                                              {"icon": "clock", "value": "Uzun yıllardır", "label": "Trafik"}]}), []),
        ("photo_hero", "Gemiler yakıt için durur.", json.dumps({"title": "Mola"}), ["Port of Singapore"]),
        ("outro", "Dünya ticaretinin yolu bazen bir boğazın genişliğine sığar.", json.dumps({"line": "Bir boğaz, dünya ticareti"}), []),
        ("question_cta", "Bunu bekliyor muydun?", json.dumps({"lines": ["Bekliyor muydun?"], "button": "Yorumlara yaz"}), [])]]}
    _, h = zn.convert_to_plan(detached, [], None, None, [])
    check(detached["scenes"][-1]["template"] == "outro", "second ending after the outro (comment question) removed for free")
    check(any("fragmented" in x for x in h) and any("carry no information" in x for x in h)
            and any("meaningless anchor" in x for x in h) and not zn.hard_errors([x for x in h if "fragmented" in x or "anchor" in x or "information" in x]),
            "disjointed narration, uninformative card values and a meaningless scale comparison caught (soft error)")
    check(zn.GENERAL_OUTRO.search("Boğazın önemini bekliyor muydun?") is not None, "'bekliyor muydun' genel final kalıbı")
    sen3 = {"title": "Safran neden dünyanın en pahalı baharatı?", "scenes": [
        {"template": "photo_hero", "narration": "Bir gram safran için yüzlerce çiçek gerekiyor, peki bu neden bu kadar pahalı?",
         "data_json": json.dumps({"title": "Safran"}), "broll": ["saffron crocus"], "point": "safran pahalı"},
        {"template": "icon_stats", "narration": "Bir kilo safran için yaklaşık yüz elli bin çiçek tek tek elle toplanıyor.",
         "data_json": json.dumps({"items": [{"icon": "flower", "value": "150 bin", "label": "çiçek"}]}), "broll": [], "point": "x"},
        {"template": "timeline", "narration": "Safran binlerce yıldır İran'dan İspanya'ya kadar elle hasat ediliyor ve kurutuluyor.",
         "data_json": json.dumps({"title": "Tarih", "events": [{"when": "M.Ö.", "label": "İran"}]}), "broll": ["saffron harvest"], "point": "old"},
        {"template": "fact_card", "narration": "Sonuçta fiyatı belirleyen şey emek, çünkü her tepecik elle ayrılıyor ve kurutuluyor.",
         "data_json": json.dumps({"title": "x" * 90}), "broll": [], "point": "emek"}]}
    _, h3 = zn.convert_to_plan(sen3, [], None, None, [])
    narration_prev = [x["narration"] for x in sen3["scenes"]]
    check(sen3["scenes"][1]["template"] == "type_punch", "single-item icon_stats converted to type_punch for free")
    check(zn.repair_last_care(sen3, h3) == 3 and not zn.hard_errors(zn.convert_to_plan(sen3, [], None, None, [])[1])
            and [x["narration"] for x in sen3["scenes"]] == narration_prev
            and [x["template"] for x in sen3["scenes"]] == ["hook_title", "type_punch", "photo_hero", "outro"],
            "last resort: when the budget ran out faulty scenes were converted to safe templates, the narration didn't change, the video was saved")
    sen4 = {"scenes": [{"template": "size_compare", "narration": "Bu kertenkele altmış santimetreye kadar uzayabiliyor.",
                        "fact_ids": [], "broll": [], "data_json": json.dumps({"subject": {"label": "Kertenkele", "size": 60,
                                                                                        "art": "x"}, "ref": "airliner", "unit": "cm"})},
                       {"template": "size_compare", "narration": "Bir otobüs kadar uzun olan bu balina gerçekten dev.",
                        "fact_ids": [], "broll": [], "data_json": json.dumps({"subject": {"label": "Balina", "size": 300, "art": "x"},
                                                                             "ref": "bus"})}]}
    zn.repair_free(sen4, set())
    check([json.loads(x["data_json"])["ref"] for x in sen4["scenes"]] == ["phone", "bus"],
            "size comparison: 60 cm lizard next to a plane → phone reference; the bus mentioned in the narration was not changed")
    sentences = ["Çita karada yaşayan en hızlı hayvan olarak bilinir ve avını kısa bir koşuyla yakalar.",
                "Saatte yüz kilometreyi aşan hızına yalnızca birkaç saniyede ulaşabiliyor.",
                "Esnek omurgası her adımda bir yay gibi gerilip bırakılıyor ve adımlarını uzatıyor.",
                "Ama bu hız pahalı: koşu sonunda vücudu ısınıyor ve dinlenmek zorunda kalıyor.",
                "Bu yüzden avların çoğu yirmi saniyeden kısa süren ani atılışlarla bitiyor.",
                "Hız onun en büyük silahı, ama aynı zamanda en büyük sınırı."]
    _, h4 = zn.convert_to_plan({"scenes": [{"template": t, "narration": c, "data_json": "{}", "fact_ids": [], "broll": []}
                                       for t, c in zip(["hook_title", "photo_hero", "photo_card", "type_punch", "photo_hero", "outro"], sentences)]},
                           [], None, None, [])
    check(any("animated illustration" in x for x in h4) and not zn.hard_errors([x for x in h4 if "animated illustration" in x]),
            "at least 2 animated drawing scenes are requested per video (soft rule)")
    d_art = {"art": "Giraffe neck skeleton beside human neck skeleton showing seven vertebrae each, labelled clearly|giraffe"}
    templates.repair_text_limits("illus_hero", d_art)
    check(d_art["art"] == "icon:giraffe", f"long drawing description reduced to a keyword: {d_art['art']}")
    from app import art as sn

    class FakeArt:
        def __init__(self):
            self.call = []

        def silhouette(self, t):
            self.call.append(("silhouette", t))
            return {"svg": "<svg/>", "name": t}

        def icon(self, k, colored=True):
            self.call.append(("icon", k))
            return {"svg": "<svg/>", "name": k}
    ss = FakeArt()
    sn._drawing(ss, "Strait of Malacca|strait")
    sn._drawing(ss, "Acinonyx jubatus>Felidae|cheetah")
    check(ss.call[0] == ("icon", "strait") and ss.call[1] == ("silhouette", "Acinonyx jubatus>Felidae"),
            f"no silhouette lookup for a non-living name (Strait of Malacca → moth bug), lookup for a scientific name: {ss.call}")
    check(any("art:" in x for x in d("period_art", {"title": "Lale pazarı"}, ["tulip market"]))
            and d("period_art", {"title": "Lale pazarı"}, ["art:tulip mania satire"]) == [],
            "period_art: the painting query must start with 'art:'")

if __name__ == "__main__":
    tests()
    story_tests()
    print(f"\n{'ALL TESTS PASSED' if not ERRORS else str(len(ERRORS)) + ' TESTS FAILED'} [ai]")
    sys.exit(1 if ERRORS else 0)
