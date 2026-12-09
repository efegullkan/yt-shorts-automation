"""
Voiceover tests — ElevenLabs is simulated (synthetic "speech" + character timings).
Run: python -m tests.test_voice [--render]   (--render: also produces a full video with audio)
"""
import base64
import copy
import json
import re
import os
import subprocess
import sys
import tempfile

import numpy as np

from tests.sample_plans import SPACE_TR
from app import voiceover as sl

ERRORS = []
SPEED = 0.075   # fake speech: seconds per character


def check(condition, description):
    print(("  ✓ " if condition else "  ✗ ") + description)
    if not condition:
        ERRORS.append(description)


def fake_speech(text):
    """Produces a signal with sound on words and silence on spaces + character timings."""
    sr = 44100
    t_say = len(text) * SPEED
    n = int(t_say * sr)
    t = np.arange(n) / sr
    sig = np.zeros(n)
    head, last = [], []
    for i, ch in enumerate(text):
        s0, s1 = i * SPEED, (i + 1) * SPEED
        head.append(round(s0, 3))
        last.append(round(s1, 3))
        if not ch.isspace():
            a, b = int(s0 * sr), int(s1 * sr)
            f = 140 + 40 * np.sin(i)
            sig[a:b] = 0.5 * np.sin(2 * np.pi * f * t[a:b]) + 0.2 * np.sin(2 * np.pi * 3 * f * t[a:b])
    d = tempfile.mkdtemp()
    raw = os.path.join(d, "x.raw")
    (sig * 32767).astype(np.int16).tofile(raw)
    mp3 = os.path.join(d, "x.mp3")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(sr), "-ac", "1", "-i", raw,
                    "-c:a", "libmp3lame", "-b:a", "128k", mp3], check=True)
    with open(mp3, "rb") as fh:
        audio = base64.b64encode(fh.read()).decode()
    return {"audio_base64": audio, "alignment": {"characters": list(text), "character_start_times_seconds": head,
                                               "character_end_times_seconds": last}}


class Response:
    def __init__(self, code, g):
        self.status_code, self._g, self.text = code, g, json.dumps(g)[:300]

    def json(self):
        return self._g


class FakeEl:
    def __init__(self, prev_error=0):
        self.requests, self.prev_error = [], prev_error

    def post(self, url, headers=None, data=None, timeout=None):
        g = json.loads(data)
        self.requests.append({"url": url, "headers": headers, "body": g})
        if self.prev_error:
            self.prev_error -= 1
            return Response(429, {"detail": "too many requests"})
        return Response(200, fake_speech(g["text"]))


def tests(render=False):
    print("Word timings:")
    k = sl.word_times({"characters": list("Merhaba  dünya!"), "character_start_times_seconds": [i * .1 for i in range(15)],
                             "character_end_times_seconds": [i * .1 + .1 for i in range(15)]})
    check([x["w"] for x in k] == ["Merhaba", "dünya!"] and k[1]["s"] == 0.9 and k[1]["e"] == 1.5,
            f"words from characters: {k}")

    print("\nElevenLabs client:")
    cache = tempfile.mkdtemp()
    o = FakeEl(prev_error=1)
    records = []
    tts = sl.ElevenLabs("key", cache=cache, session=o, sleep=lambda s: None, usd_1k=0.10)
    r = tts.voice("Güneş'in içine kaç Dünya sığar?", "audio123", speed=1.05, next="Önce boyutlara bakalım.", record=records.append)
    check(len(o.requests) == 2, "retried after 429")
    g = o.requests[-1]
    check("/audio123/with-timestamps" in g["url"] and "output_format=mp3_44100_128" in g["url"]
            and g["headers"]["xi-api-key"] == "key", "correct endpoint, format and identity")
    check(g["body"]["voice_settings"]["speed"] == 1.05 and g["body"]["next_text"] == "Önce boyutlara bakalım."
            and "language_code" not in g["body"], "speed, context text; no language code sent on v2")
    check(os.path.exists(r["file"]) and len(r["words"]) == 5 and abs(r["duration"] - 31 * SPEED) < 0.1,
            f"mp3 saved, 5 words, duration {r['duration']} s")
    check(records[0]["chars"] == 31 and abs(records[0]["cost_usd"] - 0.0031) < 1e-9, "character and cost record")
    r2 = tts.voice("Güneş'in içine kaç Dünya sığar?", "audio123", speed=1.05, next="Önce boyutlara bakalım.",
                       record=records.append)
    check(r2["from_cache"] and len(o.requests) == 2 and len(records) == 1, "same text came from the cache (free)")
    try:
        sl.ElevenLabs("a", cache=cache, session=FakeEl()).voice("x", "")
        check(False, "an error is expected without a voice ID")
    except sl.VoiceError as e:
        check("voice_id" in str(e), "clear error when there's no voice ID")

    print("\nVoicing the scenes:")
    scenes = copy.deepcopy(SPACE_TR["scenes"])
    old = [s["dur"] for s in scenes]
    sl.voice_scenes(scenes, sl.ElevenLabs("a", cache=cache, session=FakeEl(), sleep=lambda s: None), "audio123")
    check(all("voice" in s and s["words"] for s in scenes), "audio and word timings added to every scene")
    s6 = scenes[5]
    check(abs(s6["dur"] - len(s6["say"]) * SPEED) < 0.6, f"with a long narration the scene duration grew to match the audio: {old[5]} → {s6['dur']} s")
    check(all(s["voice"]["file"].endswith(f"_p{j}.wav") for j, s in enumerate(scenes)),
            "narration read in one pass, cut at scene boundaries")
    check(all(0 <= w["s"] <= w["e"] <= s["voice"]["duration"] + 0.01 for s in scenes for w in s["words"]),
            "word timings inside their own part")
    check(all(s["voice"]["offset"] == 0.0 for s in scenes), "no artificial gap added between parts")
    from engine.audio import _read_mp3
    every = sum(len(_read_mp3(s["voice"]["file"])) for s in scenes) / 44100
    check(abs(every - sum(s["voice"]["duration"] for s in scenes)) < 0.05, f"parts are seamless ({every:.2f} s)")

    class Mismatched:
        provider = "edge"

        def voice(self, text, *a, **k):
            return {"file": "none.mp3", "words": [{"w": "different", "s": 0, "e": 1}], "duration": 1, "from_cache": False}
    check(sl._voice_single_part(["Bir iki.", "Üç dört."], Mismatched(), "x", 1.0, "tr", None, cache) is None,
            "falls back to scene-by-scene if word boundaries don't match")

    print("\nPronunciation and fluency (Edge-like fake voice):")

    class FakeEdge:
        """Edge-like voice that leaves 1 s of silence at sentence ends and counts '1,3' as two words."""
        provider = "edge"

        def __init__(self):
            self.texts = []

        def voice(self, text, *a, **k):
            self.texts.append(text)
            sr, parts, limit, t = 44100, [], [], 0.0
            for tok in text.split():
                for alt in (tok.split(",") if re.fullmatch(r"\d+,\d+\W*", tok) else [tok]):
                    n = int(0.3 * sr)
                    parts.append(0.4 * np.sin(2 * np.pi * 180 * np.arange(n) / sr))
                    limit.append({"w": re.sub(r"[^\w']", "", alt), "s": round(t, 3), "e": round(t + 0.3, 3)})
                    t += 0.3
                search = 1.0 if tok[-1] in ".!?" else 0.08
                parts.append(np.zeros(int(search * sr)))
                t += search
            d = tempfile.mkdtemp()
            raw, mp3 = os.path.join(d, "e.raw"), os.path.join(d, "e.mp3")
            (np.concatenate(parts) * 32767).astype(np.int16).tofile(raw)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(sr), "-ac", "1", "-i", raw,
                            "-c:a", "libmp3lame", "-b:a", "128k", mp3], check=True)
            self.duration = t
            return {"file": mp3, "words": limit, "duration": t, "from_cache": False}

    ed = FakeEdge()
    sh = [{"type": "photo_hero", "say": "Japonya'daki Akashi Kaikyō Köprüsü, 1998'de açıldı."},
          {"type": "mechanism", "say": "Ana açıklığı 1,9 kilometre. Akashi'nin kuleleri rüzgârla birlikte sallanıyor."},
          {"type": "outro", "say": "Bu köprü, Washington'daki mühendisleri bile şaşırttı."}]
    sl.voice_scenes(sh, ed, "tr-TR-AhmetNeural", lang="tr", cache=tempfile.mkdtemp(),
                           pronunciation=[{"written": "Akashi Kaikyō", "spoken": "Akaşi Kaykyo"},
                                   {"written": "Akashi", "spoken": "Akaşi"}])
    check(len(ed.texts) == 1 and "Akaşi Kaykyo" in ed.texts[0] and "Akaşi'nin" in ed.texts[0]
            and "Vaşington'daki" in ed.texts[0], f"audio was read with the pronunciation: {ed.texts[0][:90]}")
    texts = [w["w"] for x in sh for w in x["words"]]
    check("Akashi" in texts and "Kaikyō" in texts and "Akashi'nin" in texts and "Washington'daki" in texts
            and "1,9" in texts and not any("ş" in w and "Akaş" in w for w in texts),
            "subtitles show the original spelling, '1,9' is one word")
    check(all(x["voice"]["file"].endswith(".wav") and "_d_p" in x["voice"]["file"] for x in sh),
            "single-pass reading used despite words split differently")
    total = sum(x["dur"] for x in sh)
    check(total < ed.duration - 1.8, f"end-of-sentence silences shortened: {ed.duration:.2f} s → {total:.2f} s")
    from engine.audio import _read_mp3
    empty = []
    for x in sh:
        y = _read_mp3(x["voice"]["file"])
        silent = (np.abs(y) < 0.02).astype(int)
        longest, n = 0, 0
        for v in silent:
            n = n + 1 if v else 0
            longest = max(longest, n)
        empty.append(longest / 44100)
    check(max(empty) < 0.45, f"no long silence in any part (longest {max(empty):.2f} s)")
    check(all(0 <= w["s"] <= w["e"] <= x["voice"]["duration"] + 0.01 for x in sh for w in x["words"]),
            "word timings inside the shortened audio")

    single = [{"type": "hook_title", "say": "Kısa."}]
    sl.voice_scenes(single, sl.ElevenLabs("a", cache=cache, session=FakeEl(), sleep=lambda s: None), "audio123")
    check(single[0]["dur"] < 1.5, f"scene-by-scene reading didn't add silence up to the template minimum ({single[0]['dur']} s)")

    if render:
        print("\nFull video with audio:")
        from engine.render import generate_video
        output = os.path.join(tempfile.mkdtemp(), "voiced.mp4")
        result = generate_video(scenes, output, theme=SPACE_TR["theme"], worker=2)
        check(os.path.exists(output) and abs(result["duration_sec"] - sum(s["dur"] for s in scenes)) < 0.05,
                f"video generated: {result}")
        r = subprocess.run(["ffmpeg", "-i", output, "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True)
        print("   ", [l.split("] ")[-1] for l in r.stderr.splitlines() if "volume:" in l])
        print("    video:", output)


if __name__ == "__main__":
    tests(render="--render" in sys.argv)
    print(f"\n{'ALL TESTS PASSED' if not ERRORS else str(len(ERRORS)) + ' TESTS FAILED'} [voice]")
    sys.exit(1 if ERRORS else 0)
