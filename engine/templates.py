"""
Scene template catalog — the SINGLE SOURCE OF TRUTH.

This file does three jobs:
  1) Tells the AI which templates exist and what fields they have (catalog_text)
  2) Validates the plan produced by the AI field by field (validate_plan)
  3) Matches the template names in engine.js one to one

Field types:
  str(max)             text, at most max characters
  num                  number
  int(a,b)             integer between a and b
  bool                 true/false
  enum(a|b|c)          one of fixed options
  emoji                a single emoji (in optional fields)
  color                #rrggbb
  list(min,max) {...}  list of objects
  obj {...}            nested object
A trailing "?" on a field name marks it as optional.
"""
import re

TEMPLATES = {
    "hook_title": {
        "ne": "Opening hook. 1-3 short bold lines that create curiosity; one line is highlighted in the accent color.",
        "ne_time": "ALWAYS the first scene. Narration must be one punchy question or claim (max ~12 words).",
        "duration": (1.6, 4.0),
        "fields": {"lines": "list(1,3) str(26)", "highlight": "int(0,2)", "emoji?": "emoji"},
    },
    "big_number": {
        "ne": "One huge number counting up from zero, with a small label above and a caption below.",
        "ne_time": "A single striking statistic or measurement with a unit (never a count like 1, a rank or an index).",
        "duration": (2.2, 6.0),
        "fields": {"label": "str(30)", "value": "num", "decimals": "int(0,2)", "prefix?": "str(4)",
                    "suffix?": "str(12)", "caption?": "str(60)",
                    "estimate?": "bool"},
    },
    "bar_compare": {
        "ne": "Horizontal bars growing to their values, 2-6 items; one item can be highlighted.",
        "ne_time": "Comparing the same quantity across 2-6 things (countries, planets, products, years).",
        "duration": (2.8, 7.0),
        "fields": {"title": "str(40)", "unit?": "str(10)",
                    "items": "list(2,6) {label:str(22), value:num, highlight?:bool, emoji?:emoji}"},
    },
    "versus": {
        "ne": "Two cards side by side (A vs B) with an emoji, a label and a value each, then a verdict pill.",
        "ne_time": "Head-to-head comparison of exactly two things; both values must be the same kind (both numbers "
                    "with the same unit, or both short facts).",
        "duration": (2.6, 6.5),
        "fields": {"title?": "str(40)",
                    "left": "obj {label:str(16), value:str(14), emoji?:emoji}",
                    "right": "obj {label:str(16), value:str(14), emoji?:emoji}",
                    "verdict?": "str(46)"},
    },
    "ranking": {
        "ne": "Numbered list revealed one item at a time (3-5 items).",
        "ne_time": "Top-N lists, steps, reasons, 'X things you didn't know'.",
        "duration": (3.2, 9.0),
        "fields": {"title": "str(40)",
                    "items": "list(3,5) {label:str(26), detail?:str(30), emoji?:emoji}",
                    "countdown?": "bool"},
    },
    "fact_card": {
        "ne": "A glass card with a small tag, a bold title and 1-2 sentences of body text.",
        "ne_time": "Explaining a reason, a surprising fact, or context that needs a sentence.",
        "duration": (2.2, 6.5),
        "fields": {"kicker": "str(20)", "title": "str(48)", "body": "str(140)", "emoji?": "emoji"},
    },
    "timeline": {
        "ne": "Vertical timeline with 2-5 dated events appearing in order.",
        "ne_time": "History, evolution, sequence of events over time.",
        "duration": (3.2, 9.0),
        "fields": {"title": "str(40)", "events": "list(2,5) {when:str(12), label:str(34)}"},
    },
    "word_card": {
        "ne": "Language-learning card: a foreign word/phrase, pronunciation, meaning, and an example sentence.",
        "ne_time": "Teaching vocabulary or a phrase (language channels).",
        "duration": (2.6, 7.5),
        "fields": {"word": "str(28)", "pronunciation?": "str(32)", "meaning": "str(44)",
                    "example": "str(80)", "example_translation?": "str(80)", "language_tag?": "str(14)"},
    },
    "chat": {
        "ne": "Chat bubbles appearing one by one (left/right), like a messaging app.",
        "ne_time": "Dialogues, example conversations, Q&A, how people actually say something.",
        "duration": (3.0, 9.0),
        "fields": {"messages": "list(2,5) {side:enum(left|right), name?:str(14), text:str(70)}"},
    },
    "news_brief": {
        "ne": "News-style card: a colored tag, a headline, a date, and 2-4 bullet points.",
        "ne_time": "Tech/current-events updates, announcements, summaries.",
        "duration": (3.2, 9.0),
        "fields": {"tag": "str(16)", "headline": "str(70)", "date?": "str(20)", "points": "list(2,4) str(60)"},
    },
    "scale_compare": {
        "ne": "2-4 spheres drawn with true relative sizes side by side, labels under each.",
        "ne_time": "Size comparisons (planets, stars, objects). Sizes must be real proportional values.",
        "duration": (2.8, 7.0),
        "fields": {"title": "str(40)",
                    "items": "list(2,4) {label:str(16), size:num, color?:color, texture?:enum(jupiter|earth|saturn|none)}",
                    "note?": "str(50)"},
    },
    "percent_ring": {
        "ne": "A ring filling up to a percentage with the number in the middle.",
        "ne_time": "A share, ratio or probability (0-100%).",
        "duration": (2.2, 6.0),
        "fields": {"value": "num", "label": "str(40)", "caption?": "str(60)"},
    },
    "photo_hero": {
        "ne": "Full-screen REAL PHOTO or REAL VIDEO CLIP (broll \"video:...\") of the subject with slow cinematic camera movement; a short title animates in word by word "
              "over a soft gradient at the bottom, with an optional small tag above it.",
        "ne_time": "Introducing or showing a concrete real thing (an animal, place, object, food, person's situation) — "
                    "the viewer should SEE it. Needs a broll query. Great right after the hook.",
        "duration": (2.0, 6.0),
        "fields": {"title": "str(38)", "tag?": "str(24)"},
    },
    "photo_card": {
        "ne": "A REAL PHOTO in a large rounded frame in the upper half, with a big statement or number animating in below it.",
        "ne_time": "One concrete fact about something visible: the photo shows it, the text states the key point in few words.",
        "duration": (2.2, 6.5),
        "fields": {"title": "str(40)", "sub?": "str(60)", "badge?": "str(14)"},
    },
    "photo_split": {
        "ne": "Two REAL PHOTOS stacked top and bottom with a label (and optional value) on each and a VS badge between them.",
        "ne_time": "Comparing two concrete things the viewer should see (two animals, two places, before/after). "
                    "Needs exactly two broll queries: first = top, second = bottom.",
        "duration": (2.6, 6.5),
        "fields": {"top": "obj {label:str(20), value?:str(18)}", "bottom": "obj {label:str(20), value?:str(18)}"},
    },
    "illus_hero": {
        "ne": "Big custom VECTOR ILLUSTRATION of the subject (accurate silhouette for living things, colorful drawing for "
              "objects), styled in the video's palette, with a bold title and a small tag. It MOVES: motion=walk/run "
              "(steps, dust), swim (body wave, bubbles), fly (wing beat, wind), crawl, grow (grows from small), pulse "
              "(beats like a heart), idle (floats).",
        "ne_time": "Introduce or re-show the subject as a living, moving drawing — pick the motion the narration talks "
                    "about (a cheetah sprinting → run, a whale diving → swim, a seed becoming a tree → grow).",
        "duration": (2.4, 5.5),
        "fields": {"title": "str(34)", "tag?": "str(18)", "art": "str(80)",
                    "motion?": "enum(idle|walk|run|swim|fly|crawl|grow|pulse)"},
    },
    "anatomy": {
        "ne": "The subject's illustration with 2-4 labelled callouts pointing at body parts.",
        "ne_time": "Explaining HOW a body feature works (why it lives long, how it hunts, what is special). Animals only.",
        "duration": (3.5, 7.5),
        "fields": {"title": "str(34)", "art": "str(80)",
                    "callouts": "list(2,4) {part:enum(head|eye|mouth|gills|back|fin|belly|tail|body|skin), text:str(30)}"},
    },
    "size_compare": {
        "ne": "Exactly to-scale size comparison: the subject's drawing next to a reference silhouette on the ground, with "
              "a measuring arrow (horizontal for a length, vertical for a height) that counts up.",
        "ne_time": "When a LENGTH or HEIGHT of a living thing or an object is mentioned. Choose the reference of a SIMILAR "
                    "size (at most ~5x apart): coin 2.6 cm, phone 15 cm, human 1.75 m, car 4.5 m, bus 12 m, "
                    "building (10 storeys) 30 m, airliner 70 m. axis=height for things measured upright (giraffe, tree, "
                    "tower), length otherwise. Never for a distance between places (route_map), a volume, weight, area or count.",
        "duration": (3.0, 6.5),
        "fields": {"title?": "str(34)", "subject": "obj {label:str(22), size:num, art:str(80), axis?:enum(length|height)}",
                    "ref": "enum(coin|phone|human|car|bus|building|airliner)", "unit?": "enum(m|cm)"},
    },
    "map_focus": {
        "ne": "Animated world map that flies into a region: highlighted countries, a glowing zone and labelled markers.",
        "ne_time": "Where something lives / happens / was found. Use real coordinates. At least one of countries, "
                    "markers or zone.",
        "duration": (3.0, 6.5),
        "fields": {"title": "str(40)", "countries?": "list(0,6) str(40)",
                    "markers?": "list(0,3) {label:str(20), lat:num, lon:num}",
                    "zone?": "obj {label:str(22), lat:num, lon:num, radius_km:num}"},
    },
    "map_story": {
        "ne": "STORY MAP on a full-screen atlas (ocean depth, coastlines, textured land): the event told on the map in "
              "1-5 STEPS that play one after another. Each step: the camera flies to where it happens; countries are "
              "painted in the colour of their SIDE (a/b/c/d; a country that changes colour in a later step = a border, "
              "owner or alliance change); curved ARROWS draw themselves (kind: attack, move, migration, trade, flow — "
              "from/to as coordinates); POINTS (cities, battles, ports) pulse with labels; a ZONE glows (an area of "
              "effect); a lower-third shows the step's year ('when') and one short line ('text'). Earlier arrows stay "
              "dimmed so the chain of events stays visible. 'sides' is the colour legend. Country names in "
              "highlight.country are English map names; highlight.label is the name SHOWN on the map in the channel "
              "language. focus (lat, lon, span_km) sets the camera when the default framing would be wrong (a small "
              "exclave inside a huge country).",
        "ne_time": "Whenever the narration says WHERE something is, HOW places relate or WHAT CHANGED on the map: an "
                    "exclave or enclave cut off from its country, borders that moved, who controlled what before and "
                    "after, an invasion or a war front, alliances, a trade or migration route between countries, the "
                    "reach of a disaster. Use 2-4 steps that follow the narration chronologically; one map_story can "
                    "replace two or three static scenes. Prefer it over map_focus for any history or geopolitics story.",
        "duration": (5.0, 14.0),
        "fields": {"title?": "str(40)", "sides?": "list(0,3) {key:enum(a|b|c|d), label:str(18)}",
                    "steps": "list(1,5) {when?:str(12), text?:str(44), "
                             "highlight?:list(0,8) {country:str(40), side?:enum(a|b|c|d), label?:str(18)}, "
                             "arrows?:list(0,4) {from:obj {lat:num, lon:num}, to:obj {lat:num, lon:num}, "
                             "kind?:enum(attack|move|migration|trade|flow), side?:enum(a|b|c|d), label?:str(18)}, "
                             "points?:list(0,4) {lat:num, lon:num, label?:str(20), side?:enum(a|b|c|d)}, "
                             "zone?:obj {lat:num, lon:num, radius_km:num, label?:str(22), side?:enum(a|b|c|d)}, "
                             "focus?:obj {lat:num, lon:num, span_km:num}}"},
    },
    "route_map": {
        "ne": "Real map that flies into a region; a route (sea lane, trade route, migration, march) draws itself through "
              "2-6 waypoints with labelled ports/places, and 0-8 ships move along it facing their direction. Optional: a "
              "longer alternative route in grey (detour + detour_label) and a MEASURE between two shores — at the end the "
              "camera moves close to that narrow point and a measuring line opens with its label (e.g. '2,8 km').",
        "ne_time": "Anything about WHERE things travel: shipping lanes, straits and canals, chokepoints, trade routes, "
                    "why ships use a route (show the detour they avoid), how narrow a passage is (measure). Use real "
                    "coordinates in decimal degrees, the route in travel order through the water (not over land).",
        "duration": (4.0, 9.0),
        "fields": {"title?": "str(40)", "route": "list(2,6) {lat:num, lon:num, label?:str(18)}",
                    "ships?": "int(0,8)", "countries?": "list(0,4) str(40)",
                    "detour?": "list(2,6) {lat:num, lon:num}", "detour_label?": "str(24)",
                    "measure?": "obj {lat1:num, lon1:num, lat2:num, lon2:num, label:str(18)}"},
    },
    "depth_scale": {
        "ne": "Cinematic camera dive (down) or climb (up): the camera travels with the subject through the water column "
              "or the sky, light fades with depth, particles drift, a big counter runs; reference silhouettes "
              "(building, tower, mountain, person) to scale pass by with their marks; at the end the camera zooms out to "
              "show the whole scale, optionally next to a much bigger 'compare' object above the surface (e.g. Everest).",
        "ne_time": "Any depth, height or altitude — makes the viewer FEEL how deep/high it is. Best with 1-3 everyday "
                    "references in items and a compare object for the final reveal.",
        "duration": (3.5, 10.0),
        "fields": {"title": "str(34)", "direction": "enum(down|up)", "unit": "str(6)", "max": "num",
                    "items": "list(1,4) {label:str(20), value:num, shape?:enum(building|tower|mountain|person|none)}",
                    "compare?": "obj {label:str(20), value:num, shape?:enum(building|tower|mountain|person|none)}",
                    "art?": "str(80)"},
    },
    "mechanism": {
        "ne": "Animated explanation of HOW something works: the subject's drawing in its setting (water surface, ground or "
              "air) while 2-4 steps play one after another at the right spot of the body — force arrows (push_down, push_up, "
              "push_back, push_forward), impact rings (ripple), an air pocket (bubbles), a moving stream (flow), heat, "
              "spark, rotation. Each step shows a short numbered text.",
        "ne_time": "A physical or biological MECHANISM the narration explains (how a lizard runs on water, how a gecko "
                    "sticks, how a whale stores oxygen, how a volcano erupts). Use instead of process_flow whenever the "
                    "mechanism happens on a body or object that can be drawn.",
        "duration": (3.5, 9.0),
        "fields": {"title?": "str(34)", "art": "str(80)", "medium?": "enum(water|ground|air|none)",
                    "steps": "list(2,4) {text:str(34), effect:enum(push_down|push_up|push_back|push_forward|ripple|"
                             "bubbles|flow|heat|spark|rotate), at:enum(top|bottom|front|back|center)}"},
    },
    "speed_race": {
        "ne": "Animated race: 2-3 lanes, each runner (a drawing of the subject or an emoji) runs to the finish line at its "
              "real relative speed, the faster one wins visibly; speeds count up; a pill states how many times faster.",
        "ne_time": "Comparing SPEEDS of the same kind (e.g. a lizard running on water vs a human sprinting). Both values "
                    "in the same unit and measuring the same kind of speed.",
        "duration": (3.0, 7.0),
        "fields": {"title": "str(34)", "unit": "str(8)",
                    "items": "list(2,3) {label:str(22), value:num, art?:str(80), emoji?:emoji}", "note?": "str(40)"},
    },
    "icon_stats": {
        "ne": "Compact infographic: 2-3 cards, each with an icon, a big value and a short label.",
        "ne_time": "Several short facts about the subject at prev (temperature, speed, weight, age...).",
        "duration": (3.0, 6.5),
        "fields": {"title?": "str(34)", "items": "list(2,3) {icon:str(24), value:str(16), label:str(28)}"},
    },
    "type_punch": {
        "ne": "Full-screen typographic punch in the accent color: one huge number or 1-3 words slam onto the screen, "
              "with an optional small kicker above and a short line below.",
        "ne_time": "The single most shocking number or key word of the video (often right after the hook). Max 2 per video.",
        "duration": (1.5, 4.0),
        "fields": {"text": "str(24)", "kicker?": "str(32)", "sub?": "str(48)"},
    },
    "price_rise": {
        "ne": "The same item drawn big with a hanging price tag; the tag flips through the prices of each period and "
              "heats up from accent to red; a row of periods/years underneath.",
        "ne_time": "How the price of ONE everyday item changed over time (inflation, hyperinflation, history of prices).",
        "duration": (3.0, 8.0),
        "fields": {"title": "str(40)", "item": "str(22)", "icon": "str(24)",
                    "steps": "list(2,5) {label:str(12), price:str(16)}", "note?": "str(40)"},
    },
    "purchasing_power": {
        "ne": "The same amount of money (pill) = a grid of item drawings; period by period the items that can no longer "
              "be bought get crossed out and fade, a counter shows how many are left.",
        "ne_time": "Showing that the same money buys less and less (or more) over time.",
        "duration": (3.0, 8.0),
        "fields": {"title": "str(40)", "money": "str(18)", "icon": "str(24)", "unit?": "str(14)",
                    "steps": "list(2,4) {label:str(12), count:int(0,20)}"},
    },
    "line_chart": {
        "ne": "Animated line chart: the line draws itself through 3-8 points over time, the last value pops out; "
              "optional logarithmic axis for explosive growth; optional 'estimate' badge and note.",
        "ne_time": "Any value that changes over time (prices, population, debt, speed records). Use log for values that "
                    "grow by many orders of magnitude.",
        "duration": (3.0, 8.0),
        "fields": {"title": "str(40)", "unit?": "str(10)", "points": "list(3,8) {label:str(10), value:num}",
                    "log?": "bool", "estimate?": "bool", "note?": "str(60)"},
    },
    "process_flow": {
        "ne": "Cause → effect chain: 2-4 steps, each an icon in a circle plus a short statement, connected by arrows "
              "that draw in order; loop=true draws a red arrow from the last step back to the first (vicious circle).",
        "ne_time": "Explaining a mechanism step by step (how inflation happens, how a process works, why something "
                    "leads to something else).",
        "duration": (3.5, 9.0),
        "fields": {"title?": "str(40)", "steps": "list(2,4) {icon:str(24), text:str(42)}", "loop?": "bool"},
    },
    "crowd_scene": {
        "ne": "An animated SCENE with simple drawn people in front of a market stall (a sign on the stall, the traded "
              "item drawn on the counter, a hanging price tag). The crowd GROWS from 'from' to 'to' people who walk in, "
              "raise their arms and bid while the price tag climbs (frenzy), or the crowd SHRINKS as people run away while "
              "the price tag falls and turns red (panic). era=historic dresses people in period coats and hats.",
        "ne_time": "Showing BEHAVIOUR in economics/history stories: more and more people joining a craze, buyers competing "
                    "(frenzy), everyone trying to sell at prev (panic), a quiet market before it starts (calm). Use it "
                    "instead of a text card whenever the narration says that people did something.",
        "duration": (3.0, 8.0),
        "fields": {"title?": "str(40)", "sign?": "str(22)", "icon": "str(24)", "era?": "enum(historic|modern)",
                    "mood": "enum(calm|frenzy|panic)", "from": "int(0,40)", "to": "int(0,40)",
                    "price_from?": "str(16)", "price_to?": "str(16)", "emoji?": "emoji"},
    },
    "handoff_chain": {
        "ne": "Animated chain of 2-5 drawn people standing in a row: an object or a paper contract passes from hand to hand, "
              "and above each new holder a price pops up (higher and higher). broken=true: at the end the last holder "
              "reaches for the next buyer, but the place is empty (dashed silhouette, '?'), the object falls, a red X "
              "and broken_text appear, the last holder slumps.",
        "ne_time": "Explaining a MECHANISM of trading or passing something on: futures/contracts resold before delivery, "
                    "a speculation chain, a pyramid, a debt passed on, the 'greater fool' — and the moment the chain "
                    "breaks. The best way to make an abstract economic idea visible.",
        "duration": (3.5, 9.0),
        "fields": {"title?": "str(40)", "item": "str(16)", "icon?": "str(24)", "era?": "enum(historic|modern)",
                    "steps": "list(2,5) {who:str(14), price:str(16)}", "broken?": "bool", "broken_text?": "str(26)"},
    },
    "boom_bust": {
        "ne": "Dramatic boom and crash: a price line climbs faster and faster, flashes at the peak (peak_text), then "
              "collapses in red with a screen shake and falling pieces (crash_text); the current value rides on the line.",
        "ne_time": "The rise and fall of a price or value (a bubble, a market crash, a boom town) — the emotional climax "
                    "of the story. Needs 3-8 points with the peak before the last point. For a calm trend use line_chart.",
        "duration": (4.0, 9.0),
        "fields": {"title?": "str(40)", "unit?": "str(10)", "points": "list(3,8) {label:str(10), value:num}",
                    "peak_text?": "str(24)", "crash_text?": "str(24)", "estimate?": "bool"},
    },
    "flight_profile": {
        "ne": "FLIGHT ALTITUDE PROFILE on a full-screen sky: a side-view airliner flies along its own path through 3-8 "
              "points (altitude over the course of the flight), drawing a contrail behind it; an altitude badge follows "
              "the plane and counts the altitude live; up to 3 key moments (engine failure, start of the glide, the "
              "landing) pop up as coloured markers exactly when the plane reaches them; runways appear where the "
              "altitude is 0; sky = day, dusk or night.",
        "ne_time": "Aviation stories where WHAT HAPPENED IN THE AIR is the story: a climb, an engine failure at cruise "
                    "altitude, a glide with no power, an emergency descent, a diversion, a go-around, a record climb. "
                    "Points follow the real sequence (take-off 0, cruise 41000, failure, glide, landing 0); x = minutes "
                    "since take-off when known (keeps the timing honest). Not for routes between cities (route_map) and "
                    "never for invented altitudes: only values from the research.",
        "duration": (4.0, 12.0),
        "fields": {"title?": "str(40)", "unit?": "enum(ft|m)", "sky?": "enum(day|dusk|night)",
                    "points": "list(3,8) {alt:num, label?:str(12), x?:num}",
                    "events?": "list(0,3) {at:int(0,7), text:str(30), kind?:enum(failure|warning|success|info)}"},
    },
    "case_file": {
        "ne": "CASE FILE on a desk: a manila folder slides in, a typed sheet comes out, the case name and 2-5 fields are "
              "typed out one after another like a typewriter (date, place, loot / loss, charge, verdict), and at the "
              "end a big rubber STAMP slams onto the page (e.g. CONVICTED, UNSOLVED, BANKRUPT, ACQUITTED). If the scene "
              "has a broll photo it is clipped to the file with a paperclip.",
        "ne_time": "True-crime, fraud, tax-evasion, heist and gambling stories, court cases and corporate collapses: the "
                    "moment the facts of the case are laid out, or the final outcome (the verdict, the bankruptcy, the "
                    "fine). Use it PREV per video, for the facts that matter most; every field value must come from the "
                    "research (no invented file numbers, sentences or sums). Labels and values in the channel language.",
        "duration": (3.5, 10.0),
        "fields": {"case": "str(40)", "number?": "str(18)", "fields": "list(2,5) {label:str(16), value:str(34)}",
                    "stamp?": "str(16)", "stamp_color?": "enum(red|green|blue|black)"},
    },
    "period_art": {
        "ne": "A painting, engraving, old print or old map from the period, full screen; the camera slowly travels across "
              "it towards the focus side; a museum label at the bottom shows a short title, the year and the artist.",
        "ne_time": "History before photography: people, markets, cities, ships, events as painted at the time. broll "
                    "must be exactly one query starting with 'art:' that names the artwork or what it shows "
                    "('art:tulip mania satire', 'art:Dutch market 17th century painting', 'art:Amsterdam 1630 map').",
        "duration": (3.0, 7.0),
        "fields": {"title": "str(40)", "year?": "str(16)", "focus?": "enum(left|center|right|top|bottom)"},
    },
    # ---- football (engine/scene/football.js): animations that SHOW the match; club crests/logos are never used
    "scoreboard": {
        "ne": "Animated match scoreboard: the two team names on their club colours, the score ticking up live while a "
              "match clock runs along a 90/120-minute timeline; every goal pops out at its minute with the scorer's name "
              "(team a above the line, team b below). Optional note pill at the end ('4-1 on penalties').",
        "ne_time": "FOOTBALL: telling how a specific match went — the goals, the minutes, a late winner, a comeback, a "
                    "0-0 after 120 minutes. Use it instead of a text card whenever the narration talks about a score or "
                    "when the goals came. Every minute, scorer and score must come from the fact sheet.",
        "duration": (4.0, 9.0),
        "fields": {"title?": "str(40)", "team_a": "str(16)", "team_b": "str(16)", "color_a?": "color",
                    "color_b?": "color", "score_a": "int(0,15)", "score_b": "int(0,15)", "minutes?": "int(90,120)",
                    "goals?": "list(0,8) {minute:int(1,130), team:enum(a|b), scorer:str(18)}", "note?": "str(30)"},
    },
    "penalty_shootout": {
        "ne": "Animated penalty shoot-out: a goal with net and a diving goalkeeper; kick by kick (alternating, 'first' "
              "kicks first) the ball flies into the net, is saved by the keeper or goes wide; under the goal two rows of "
              "circles fill with ✓ / ✗ for each team and the shoot-out score counts up; winner_text pops at the end.",
        "ne_time": "FOOTBALL: a match decided on penalties — the exact sequence of scored, saved and missed kicks from "
                    "the fact sheet. The emotional climax of a cup-final story.",
        "duration": (5.0, 10.0),
        "fields": {"title?": "str(40)", "team_a": "str(16)", "team_b": "str(16)", "color_a?": "color",
                    "color_b?": "color", "kicks_a": "list(1,10) enum(goal|saved|miss)",
                    "kicks_b": "list(1,10) enum(goal|saved|miss)", "first?": "enum(a|b)", "winner_text?": "str(30)"},
    },
    "pitch_play": {
        "ne": "Top-down animated half pitch (the goal at the top): the attacking team's players as coloured dots "
              "(optional short labels such as shirt names), opponents as grey dots; the ball travels from player to "
              "player along drawn pass arrows in 'ball_path' order (indexes into players), and with shot=true the last "
              "player shoots into the net (net ripple + 'GOAL!'). Coordinates: x 0-100 left→right, y 0-100 from the "
              "goal line (0) to the halfway line (100).",
        "ne_time": "FOOTBALL: showing HOW a goal or a famous move happened (the passing combination, the run, the "
                    "shot), or a tactical idea (a pressing trap, a formation, a counter-attack). Use it whenever the "
                    "narration describes play on the pitch.",
        "duration": (4.0, 9.0),
        "fields": {"title?": "str(40)", "team_color?": "color",
                    "players": "list(1,11) {x:int(0,100), y:int(0,100), label?:str(10)}",
                    "opponents?": "list(0,11) {x:int(0,100), y:int(0,100)}",
                    "ball_path": "list(1,8) int(0,10)", "shot?": "bool", "caption?": "str(30)"},
    },
    "outro": {
        "ne": "Closing scene WITHOUT a question or button: one strong final sentence in big text (the most surprising "
              "result, the answer to the opening question, or a line that completes the story), optional small kicker; "
              "a real photo can sit behind it (broll).",
        "ne_time": "The last scene when a comment question would feel forced. Alternative to question_cta.",
        "duration": (2.0, 6.0),
        "fields": {"line": "str(70)", "kicker?": "str(28)", "emoji?": "emoji"},
    },
    "question_cta": {
        "ne": "Closing question in big text with a pulsing button that invites comments.",
        "ne_time": "Last scene (or outro) ONLY when a natural, topic-specific question exists that a viewer can answer "
                    "in one word or yes/no. Never a generic question.",
        "duration": (2.0, 5.0),
        "fields": {"lines": "list(1,2) str(28)", "button": "str(26)", "emoji?": "emoji"},
    },
}

OLD_KINDS = {"hook", "diameter", "volume", "mass", "redspot", "day", "cta"}   # Stage 1 Jupiter scenes


class TemplateError(ValueError):
    pass


# ---------------------------------------------------------------- type validation
_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿\U0001F1E6-\U0001F1FF‍️⃣#*0-9]+")


def _split_kind(definition):
    definition = definition.strip()
    if definition.startswith("list("):
        m = re.match(r"list\((\d+),(\d+)\)\s*(.*)$", definition)
        return ("list", int(m.group(1)), int(m.group(2)), m.group(3).strip())
    if definition.startswith("obj"):
        return ("obj", definition[3:].strip())
    return (definition,)


def _split_fields(body):
    """'{a:str(3), b?:num}' -> {'a': 'str(3)', 'b?': 'num'} (respecting commas inside parentheses)."""
    body = body.strip()[1:-1]
    parts, deep, head = [], 0, 0
    for i, ch in enumerate(body):
        if ch in "({":
            deep += 1
        elif ch in ")}":
            deep -= 1
        elif ch == "," and deep == 0:
            parts.append(body[head:i])
            head = i + 1
    parts.append(body[head:])
    out = {}
    for p in parts:
        name, _, t = p.partition(":")
        out[name.strip()] = t.strip()
    return out


# ---------------------------------------------------------------- AI-free text repair
# The model's most common mistake is overshooting an on-screen text limit by a few letters. Instead of a second AI call
# for that, the text is shortened here without changing its meaning: "approximately 900 km/h" → "~900 km/h", lines
# are rebalanced, parenthetical remarks and unit names are shortened. Words are never cut in half; if that fails the error stays.
_APPROX = re.compile(r"^(?:yaklaşık|tahminen|ortalama|aşağı yukarı|about|approximately|approx\.?|around|roughly|etwa|rund|"
                       r"ungefähr|ca\.?)\s+", re.I)
_UNIT = [(r"\bkilometre(?:ye|de|den|lik)?\b", "km"), (r"\bsantimetre\b", "cm"), (r"\bmilimetre\b", "mm"),
          (r"\bkilogram\b", "kg"), (r"\bmetre\b", "m"), (r"\bsaniye\b", "sn"), (r"\bdakika\b", "dk"),
          (r"\bsaatte\s+(\d[\d.,]*)\s*km\b", r"\1 km/sa"), (r"\bkilometers?\b", "km"), (r"\bmeters?\b", "m"),
          (r"\bKilometer\b", "km"), (r"\bMeter\b", "m")]


def _shorten(text, limit):
    m = text.strip()
    if len(m) <= limit:
        return m
    m = _APPROX.sub("~", m)
    if len(m) > limit:
        m = re.sub(r"\s*\([^)]*\)", "", m)
    if len(m) > limit and re.search(r"\d", m):
        for figure, fresh in _UNIT:
            m = re.sub(figure, fresh, m, flags=re.I)
    m = re.sub(r"\s+", " ", m).strip().rstrip(",;:")
    return m


def _with_line(words, limit):
    lines, cur = [], ""
    for w in words:
        candidate = (cur + " " + w).strip()
        if len(candidate) <= limit:
            cur = candidate
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def repair_text_limits(kind, data):
    """Repairs overflowing texts in place according to the template definition. Returns: number of fixes made."""
    if kind not in TEMPLATES or not isinstance(data, dict):
        return 0
    counter = [0]

    def object(d, fields):
        for name, definition in fields.items():
            key = name.rstrip("?")
            if key in d:
                d[key] = value(key, d[key], definition, d, fields)

    def value(name, v, definition, parent, fields):
        t = _split_kind(definition)
        if t[0] == "list" and isinstance(v, list):
            _, a, b, ic = t
            if len(v) > b:                                   # too many items: keep the first b (free repair)
                v = v[:b]
                counter[0] += 1
            if ic.startswith("{"):
                for x in v:
                    if isinstance(x, dict):
                        object(x, _split_fields(ic))
                return v
            m = re.match(r"str\((\d+)\)", ic)
            if m and all(isinstance(x, str) for x in v) and any(len(x) > int(m.group(1)) for x in v):
                limit = int(m.group(1))
                fresh = [_shorten(x, limit) for x in v]
                if any(len(x) > limit for x in fresh):       # redistribute lines (hook / outro lines)
                    dag = _with_line(" ".join(fresh).split(), limit)
                    if len(dag) <= b and all(len(x) <= limit for x in dag):
                        if parent.get("highlight") is not None and isinstance(parent.get("highlight"), int):
                            parent["highlight"] = min(parent["highlight"], len(dag) - 1)
                        fresh = dag
                counter[0] += 1
                return fresh
            return v
        if t[0] == "obj" and isinstance(v, dict):
            object(v, _split_fields(t[1]))
            return v
        m = re.match(r"str\((\d+)\)$", definition.strip())
        if m and isinstance(v, str) and len(v.strip()) > int(m.group(1)):
            limit = int(m.group(1))
            # if a big_number prefix/suffix is "approximately": the estimated-value badge already says that
            if name in ("prefix", "suffix") and _APPROX.match(v.strip() + " ") and "estimate?" in fields:
                parent["estimate"] = True
                remaining = _APPROX.sub("", v.strip() + " ").strip()
                counter[0] += 1
                return remaining if remaining else v[:0]
            fresh = _shorten(v, limit)
            if len(fresh) > limit and name == "art":            # drawing name: "name>team|key" → the part that fits
                name_, _, key_ = fresh.partition("|")
                name_ = name_.split(">")[0].strip()
                candidate = name_ + ("|" + key_.strip() if key_.strip() else "")
                if len(candidate) <= limit:
                    fresh = candidate
                elif key_.strip():                       # long description: the drawing of the keyword
                    fresh = ("icon:" + key_.strip())[:limit]
                else:
                    fresh = " ".join(name_.split()[:3])[:limit]
            if fresh != v:
                counter[0] += 1
            return fresh
        return v

    object(data, TEMPLATES[kind]["fields"])
    for key in [k for k, x in data.items() if x == "" and f"{k}?" in TEMPLATES[kind]["fields"]]:
        data.pop(key)                                   # an optional field that became empty counts as never written
    return counter[0]


def _validate_value(path, value, definition, errors):
    t = _split_kind(definition)
    kind = t[0]
    if kind == "list":
        _, a, b, ic = t
        if not isinstance(value, list):
            errors.append(f"{path}: must be a list")
            return
        if not a <= len(value) <= b:
            errors.append(f"{path}: must have {a}-{b} items (got {len(value)})")
        for i, d in enumerate(value[:b]):
            if ic.startswith("{"):
                _validate_object(f"{path}[{i}]", d, _split_fields(ic), errors)
            else:
                _validate_value(f"{path}[{i}]", d, ic, errors)
        return
    if kind == "obj":
        _validate_object(path, value, _split_fields(t[1]), errors)
        return
    m = re.match(r"(\w+)(?:\((.*)\))?$", kind)
    name, arg = m.group(1), m.group(2)
    if name == "str":
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{path}: must be non-empty text")
        elif len(value) > int(arg):
            errors.append(f"{path}: at most {arg} chars (got {len(value)}: '{value[:40]}…')")
    elif name == "num":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            errors.append(f"{path}: must be a number (no quotes)")
    elif name == "int":
        a, b = map(int, arg.split(","))
        if isinstance(value, bool) or not isinstance(value, int) or not a <= value <= b:
            errors.append(f"{path}: must be an integer between {a} and {b}")
    elif name == "bool":
        if not isinstance(value, bool):
            errors.append(f"{path}: must be true/false")
    elif name == "enum":
        option = arg.split("|")
        if value not in option:
            errors.append(f"{path}: must be one of: {', '.join(option)}")
    elif name == "emoji":
        if (not isinstance(value, str) or not value or len(value) > 12 or not _EMOJI.fullmatch(value)
                or not re.search("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF]", value)):
            errors.append(f"{path}: must be a single emoji")
    elif name == "color":
        if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            errors.append(f"{path}: must be a #rrggbb color")


def _validate_object(path, object, fields, errors):
    if not isinstance(object, dict):
        errors.append(f"{path}: must be an object")
        return
    known = set()
    for name, definition in fields.items():
        on_request = name.endswith("?")
        name = name.rstrip("?")
        known.add(name)
        if name not in object or object[name] is None:
            if not on_request:
                errors.append(f"{path}.{name}: required field missing")
            continue
        _validate_value(f"{path}.{name}", object[name], definition, errors)
    for extra in set(object) - known:
        errors.append(f"{path}.{extra}: this template has no such field")


def validate_scene(i, s):
    """Validates a single scene. Returns: list of errors (empty means valid)."""
    h = []
    path = f"scene {i}"
    if not isinstance(s, dict):
        return [f"{path}: must be an object"]
    kind = s.get("type")
    d = s.get("dur")
    if kind in OLD_KINDS:
        if not isinstance(d, (int, float)) or not 1.0 <= d <= 30.0:
            h.append(f"{path}: duration must be 1-30 s")
        return h
    if kind not in TEMPLATES:
        return [f"{path}: unknown template '{kind}'. Valid: {', '.join(TEMPLATES)}"]
    if not isinstance(d, (int, float)) or not 1.0 <= d <= 30.0:
        h.append(f"{path}: duration must be 1-30 s")
    if not isinstance(s.get("say", ""), str):
        h.append(f"{path}.say: must be text")
    _validate_object(f"{path} ({kind}).data", s.get("data"), TEMPLATES[kind]["fields"], h)
    data = s.get("data") or {}
    if kind == "hook_title" and isinstance(data.get("lines"), list) and isinstance(data.get("highlight"), int):
        if data["highlight"] >= len(data["lines"]):
            h.append(f"{path}.data.highlight: must be smaller than the number of rows")
    if kind == "percent_ring" and isinstance(data.get("value"), (int, float)) and not 0 <= data["value"] <= 100:
        h.append(f"{path}.data.value: must be between 0 and 100")
    if kind == "line_chart" and data.get("log") and isinstance(data.get("points"), list):
        if any(isinstance(x, dict) and isinstance(x.get("value"), (int, float)) and x["value"] <= 0 for x in data["points"]):
            h.append(f"{path}.data.points: values must be positive on a logarithmic axis")
    if kind == "map_focus":
        if not (data.get("countries") or data.get("markers") or data.get("zone")):
            h.append(f"{path}.data: needs at least one of countries, markers or zone")
        points = list(data.get("markers") or []) + ([data["zone"]] if isinstance(data.get("zone"), dict) else [])
        for n in points:
            if isinstance(n, dict) and isinstance(n.get("lat"), (int, float)) and isinstance(n.get("lon"), (int, float)):
                if not (-85 <= n["lat"] <= 85 and -180 <= n["lon"] <= 180):
                    h.append(f"{path}.data: latitude must be -85..85, longitude -180..180")
        z = data.get("zone")
        if isinstance(z, dict) and isinstance(z.get("radius_km"), (int, float)) and not 50 <= z["radius_km"] <= 4000:
            h.append(f"{path}.data.zone.radius_km: must be between 50 and 4000")
    if kind in ("size_compare",) and isinstance(data.get("subject"), dict):
        if isinstance(data["subject"].get("size"), (int, float)) and data["subject"]["size"] <= 0:
            h.append(f"{path}.data.subject.size: must be positive")
    if kind == "depth_scale" and isinstance(data.get("max"), (int, float)) and isinstance(data.get("items"), list):
        if data["max"] <= 0 or any(isinstance(x, dict) and isinstance(x.get("value"), (int, float))
                                   and not 0 <= x["value"] <= data["max"] for x in data["items"]):
            h.append(f"{path}.data: values must be between 0 and max")
    if kind == "route_map":
        for n in list(data.get("route") or []) + list(data.get("detour") or []):
            if isinstance(n, dict) and isinstance(n.get("lat"), (int, float)) and isinstance(n.get("lon"), (int, float)):
                if not (-85 <= n["lat"] <= 85 and -180 <= n["lon"] <= 180):
                    h.append(f"{path}.data: latitude -85..85, longitude -180..180")
    if kind == "crowd_scene" and isinstance(data.get("from"), int) and isinstance(data.get("to"), int):
        if data.get("mood") == "panic" and data["to"] >= data["from"]:
            h.append(f"{path}.data: panic means the crowd leaves: 'from' must be bigger than 'to'")
        if data.get("mood") == "frenzy" and data["to"] <= data["from"]:
            h.append(f"{path}.data: frenzy means people keep joining: 'to' must be bigger than 'from'")
    if kind == "boom_bust" and isinstance(data.get("points"), list) and len(data["points"]) >= 3:
        v = [x.get("value") for x in data["points"] if isinstance(x, dict)]
        if all(isinstance(x, (int, float)) for x in v) and v:
            if any(x < 0 for x in v):
                h.append(f"{path}.data.points: values cannot be negative")
            elif v.index(max(v)) in (0, len(v) - 1):
                h.append(f"{path}.data.points: the peak must be in the middle (a rise, then a fall); for a one-way trend "
                         f"use line_chart")
    if kind == "map_story" and isinstance(data.get("steps"), list):
        for j, a in enumerate(data["steps"], 1):
            if isinstance(a, dict) and not any(a.get(k) for k in ("highlight", "arrows", "points", "zone", "focus")):
                h.append(f"{path}.data.steps[{j}]: a step must show something on the map (highlight, arrows, points, zone or focus)")
            for o in (a.get("arrows") or []) if isinstance(a, dict) else []:
                if isinstance(o, dict):
                    for three in ("from", "to"):
                        q = o.get(three) or {}
                        if isinstance(q, dict) and not (-90 <= (q.get("lat") or 0) <= 90 and -180 <= (q.get("lon") or 0) <= 180):
                            h.append(f"{path}.data.steps[{j}].arrows.{three}: lat/lon out of range")
    if kind == "scoreboard" and isinstance(data.get("goals"), list):
        for team in ("a", "b"):
            n = sum(1 for g in data["goals"] if isinstance(g, dict) and g.get("team") == team)
            if isinstance(data.get(f"score_{team}"), int) and n > data[f"score_{team}"]:
                h.append(f"{path}.data.goals: team {team} has {n} goals listed but score_{team} is {data[f'score_{team}']}")
        last = data.get("minutes") or 90
        if any(isinstance(g, dict) and isinstance(g.get("minute"), int) and g["minute"] > last + 10 for g in data["goals"]):
            h.append(f"{path}.data.goals: a goal minute is after the end of the match (set minutes=120 for extra time)")
    if kind == "penalty_shootout" and isinstance(data.get("kicks_a"), list) and isinstance(data.get("kicks_b"), list):
        if abs(len(data["kicks_a"]) - len(data["kicks_b"])) > 1:
            h.append(f"{path}.data: the two teams' kick counts can differ by at most one")
    if kind == "pitch_play" and isinstance(data.get("players"), list) and isinstance(data.get("ball_path"), list):
        if any(isinstance(i, int) and not 0 <= i < len(data["players"]) for i in data["ball_path"]):
            h.append(f"{path}.data.ball_path: every index must point to a player (0-{len(data['players']) - 1})")
    if kind == "flight_profile" and isinstance(data.get("points"), list):
        pts = [x for x in data["points"] if isinstance(x, dict)]
        if any(isinstance(x.get("alt"), (int, float)) and x["alt"] < 0 for x in pts):
            h.append(f"{path}.data.points: altitude cannot be negative")
        xs = [x.get("x") for x in pts]
        if all(isinstance(x, (int, float)) for x in xs) and any(b <= a for a, b in zip(xs, xs[1:])):
            h.append(f"{path}.data.points: x (minutes) must increase from point to point")
        for o in data.get("events") or []:
            if isinstance(o, dict) and isinstance(o.get("at"), int) and not 0 <= o["at"] < len(pts):
                h.append(f"{path}.data.events.at: must be a point index 0-{len(pts) - 1}")
    if kind == "period_art":
        b = [q for q in s.get("broll") or [] if isinstance(q, str)]
        if b and not b[0].lower().startswith("art:"):
            h.append(f"{path}: period_art needs one broll query starting with 'art:' (e.g. 'art:tulip mania satire')")
    if kind in ("bar_compare", "scale_compare") and isinstance(data.get("items"), list):
        key = "value" if kind == "bar_compare" else "size"
        if any(isinstance(x, dict) and isinstance(x.get(key), (int, float)) and x[key] < 0
               for x in data["items"]):
            h.append(f"{path}.data.items: values cannot be negative")
    return h


def validate_plan(scenes, new_templates=True):
    """Validates the whole plan. Returns: list of errors."""
    if not isinstance(scenes, list) or not scenes:
        return ["Plan is empty or not a list."]
    h = []
    for i, s in enumerate(scenes, 1):
        h += validate_scene(i, s)
    if new_templates and all(isinstance(s, dict) and s.get("type") in TEMPLATES for s in scenes):
        if scenes[0].get("type") != "hook_title":
            h.append("The first scene must be hook_title.")
        if scenes[-1].get("type") not in ("question_cta", "outro"):
            h.append("The last scene must be question_cta or outro.")
        if not 4 <= len(scenes) <= 16:
            h.append(f"Scene count must be 4-16 (got {len(scenes)}).")
    total = sum(s.get("dur", 0) for s in scenes if isinstance(s, dict) and isinstance(s.get("dur"), (int, float)))
    if total > 180:
        h.append(f"Video too long ({total:.0f} s).")
    return h


PHOTOGRAPHIC = {"photo_hero", "photo_card", "photo_split", "period_art"}     # templates that require a real image
DRAWN = {"illus_hero", "anatomy", "size_compare", "map_focus", "depth_scale", "icon_stats", "speed_race", "mechanism",
           "type_punch", "price_rise", "purchasing_power", "line_chart", "process_flow",
           "crowd_scene", "handoff_chain", "boom_bust", "route_map",
           "scoreboard", "penalty_shootout", "pitch_play", "map_story", "flight_profile", "case_file"}   # vector drawing / infographic


def _shorten_by_word(text, limit):
    """Shortens without cutting a word in half."""
    m = _shorten(str(text or ""), limit)
    if len(m) <= limit:
        return m
    out = ""
    for w in m.split():
        if len((out + " " + w).strip()) > limit:
            break
        out = (out + " " + w).strip()
    return out or m[:limit]


UNMERGEABLE = {"hook_title", "outro", "question_cta"}


def _voices(s, drift):
    """All audio parts of the scene (main voice + extra voices), shifted by 'drift' seconds relative to the scene start."""
    out = []
    if s.get("voice") and s["voice"].get("file"):
        out.append({"file": s["voice"]["file"], "offset": round(float(s["voice"].get("offset", 0.25)) + drift, 3)})
    for e in s.get("voice_ek") or []:
        out.append({"file": e["file"], "offset": round(float(e.get("offset", 0)) + drift, 3)})
    return out


def _merge(first, second, visual):
    """Merges two consecutive scenes into a single shot: narration, audio parts and word timings are joined end to end;
    the picture (kind, data, media) comes from the 'visual' scene. Returns: the new scene."""
    d1 = float(first.get("dur") or 0)
    voices = _voices(first, 0.0) + _voices(second, d1)
    fresh = {k: v for k, v in visual.items() if k not in ("voice", "voice_ek", "words", "say", "dur", "fact_ids")}
    if voices:
        main = dict((first.get("voice") or second.get("voice") or {}))
        main.update(voices[0])
        fresh["voice"] = main
        if len(voices) > 1:
            fresh["voice_ek"] = voices[1:]
    fresh["words"] = list(first.get("words") or []) + [{**w, "s": round(w["s"] + d1, 3), "e": round(w["e"] + d1, 3)}
                                                    for w in second.get("words") or []]
    fresh["say"] = " ".join(x for x in ((first.get("say") or "").strip(), (second.get("say") or "").strip()) if x)
    fresh["dur"] = round(d1 + float(second.get("dur") or 0), 2)
    fresh["fact_ids"] = list(dict.fromkeys((first.get("fact_ids") or []) + (second.get("fact_ids") or [])))
    fresh["captions"] = bool(first.get("captions") or second.get("captions"))
    return fresh


def merge_empty_scenes(scenes, longest=13.5):
    """A photo scene without a suitable image neither repeats another image nor gets filled with something unrelated:
    its sentence is appended to the shot of a neighbouring scene (previous first, otherwise the next; never the hook
    or the outro; a merged shot lasts at most 'longest' seconds). Audio and subtitle timings are preserved. Modifies the
    list in place. Returns: the (original) numbers of the merged scenes."""
    merged, i, no = [], 0, list(range(1, len(scenes) + 1))
    while i < len(scenes):
        s = scenes[i]
        if s.get("type") not in PHOTOGRAPHIC or (s.get("media") or []):
            i += 1
            continue
        dur = float(s.get("dur") or 0)
        previous = scenes[i - 1] if i > 0 else None
        next = scenes[i + 1] if i + 1 < len(scenes) else None

        def suitable(x):
            return (x is not None and x.get("type") not in UNMERGEABLE
                    and (x.get("type") not in PHOTOGRAPHIC or x.get("media"))
                    and float(x.get("dur") or 0) + dur <= longest)
        if suitable(previous):
            scenes[i - 1:i + 1] = [_merge(previous, s, previous)]
            merged.append(no.pop(i))
            continue
        if suitable(next):
            scenes[i:i + 2] = [_merge(s, next, next)]
            merged.append(no.pop(i))
            continue
        i += 1
    return merged


def convert_photoless(s):
    """Turns a photo scene whose image could not be found into a drawn template (instead of an empty grey screen).
    Returns: True (changed) / False."""
    if s.get("type") not in PHOTOGRAPHIC or (s.get("media") or []):
        return False
    d = s.get("data") or {}
    fresh = None
    if s["type"] == "photo_split":
        a, b = d.get("top") or {}, d.get("bottom") or {}
        if a.get("value") and b.get("value"):
            fresh = ("versus", {"left": {"label": _shorten_by_word(a.get("label"), 16), "value": _shorten_by_word(a["value"], 14)},
                               "right": {"label": _shorten_by_word(b.get("label"), 16), "value": _shorten_by_word(b["value"], 14)}})
        else:
            fresh = ("type_punch", {"text": _shorten_by_word(f"{a.get('label', '')} / {b.get('label', '')}", 24)})
    else:
        text = d.get("title") or d.get("badge") or ""
        data = {"text": _shorten_by_word(text, 24)}
        if d.get("tag") or d.get("badge"):
            data["kicker"] = _shorten_by_word(d.get("tag") or d.get("badge"), 32)
        alt = d.get("sub") or d.get("year")
        if alt:
            data["sub"] = _shorten_by_word(alt, 48)
        elif len(_shorten(text, 99)) > 24:
            data["sub"] = _shorten_by_word(text, 48)
        fresh = ("type_punch", data)
    kind, data = fresh
    if not data.get("text") and kind == "type_punch":
        return False
    errors = []
    _validate_object("x", data, TEMPLATES[kind]["fields"], errors)
    if errors:
        return False
    s["type"], s["data"] = kind, data
    s.pop("broll", None)
    return True


def catalog_text():
    """Template catalog given to the AI (English instructions; content is written in the channel language)."""
    lines = []
    for name, s in TEMPLATES.items():
        fields = ", ".join(f"{k}: {v}" for k, v in s["fields"].items())
        lines.append(f"- {name}\n    what: {s['ne']}\n    use when: {s['ne_time']}\n    data: {{{fields}}}")
    return "\n".join(lines)
