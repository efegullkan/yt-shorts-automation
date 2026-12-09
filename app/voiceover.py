"""
Voiceover: Google Cloud TTS (Chirp 3 HD, default, cheap) or ElevenLabs (with word timings).

- The /v1/text-to-speech/{voice_id}/with-timestamps endpoint returns audio + character-level timings.
- Word timings are derived from the character timings; subtitles match the audio exactly with them.
- Cache: the same text + voice + settings are never charged twice (data/audio_cache).
- Scene durations are adjusted to the real length of the voiceover.
"""
import base64
import hashlib
import logging
import json
import os
import re
import subprocess
import time

import requests

API = "https://api.elevenlabs.io/v1/text-to-speech/{audio}/with-timestamps"
TEMP_CODES = {408, 429, 500, 502, 503, 504}
START_GAP = 0.08     # how many seconds after the scene starts the speech begins
LAST_GAP = 0.12            # how much longer the scene stays after the speech ends


log = logging.getLogger("voiceover")

class VoiceError(RuntimeError):
    def __init__(self, message, temp=False):
        super().__init__(message)
        self.temp = temp


def word_times(alignment):
    """Converts character timings into word timings: [{"w", "s", "e"}]."""
    words, existing, head, last = [], "", None, None
    chars = alignment.get("characters") or []
    starts = alignment.get("character_start_times_seconds") or []
    endings = alignment.get("character_end_times_seconds") or []
    for ch, s, e in zip(chars, starts, endings):
        if ch.isspace():
            if existing:
                words.append({"w": existing, "s": round(head, 3), "e": round(last, 3)})
            existing, head = "", None
            continue
        if head is None:
            head = s
        existing += ch
        last = e
    if existing:
        words.append({"w": existing, "s": round(head, 3), "e": round(last, 3)})
    return words


class ElevenLabs:
    provider = "elevenlabs"

    def __init__(self, key, model="eleven_multilingual_v2", cache=None, session=None, usd_1k=0.10,
                 time_out=120, max_attempt=5, sleep=time.sleep):
        if not key:
            raise VoiceError("ELEVENLABS_API_KEY is not set (.env).")
        self.key, self.model, self.usd_1k = key, model, usd_1k
        self.cache = cache
        self.session = session or requests.Session()
        self.time_out, self.max_attempt, self.sleep = time_out, max_attempt, sleep
        if cache:
            os.makedirs(cache, exist_ok=True)

    def _body(self, text, speed, previous, next, lang):
        g = {"text": text, "model_id": self.model, "apply_text_normalization": "auto",
             "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True,
                                "speed": max(0.7, min(1.2, float(speed or 1.0)))}}
        if previous:
            g["previous_text"] = previous
        if next:
            g["next_text"] = next
        if lang and not self.model.startswith("eleven_multilingual_v2"):   # v2 doesn't support this field
            g["language_code"] = lang
        return g

    def voice(self, text, voice_id, speed=1.0, previous=None, next=None, lang=None, record=None, step="audio"):
        """Returns: {"file": mp3 path, "words": [...], "duration": s, "from_cache": bool}."""
        if not voice_id:
            raise VoiceError("No voice id (voice_id) selected for the channel.")
        body = self._body(text, speed, previous, next, lang)
        key = hashlib.sha256(json.dumps([voice_id, body], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]
        mp3 = os.path.join(self.cache or ".", f"{key}.mp3")
        meta = os.path.join(self.cache or ".", f"{key}.json")
        if self.cache and os.path.exists(mp3) and os.path.exists(meta):
            with open(meta, encoding="utf-8") as fh:
                m = json.load(fh)
            return {"file": mp3, "words": m["words"], "duration": m["duration"], "from_cache": True}
        t0 = time.perf_counter()
        response = self._request(voice_id, body, record, step, t0)
        audio = base64.b64decode(response["audio_base64"])
        alignment = response.get("alignment") or response.get("normalized_alignment") or {}
        words = word_times(alignment)
        with open(mp3, "wb") as fh:
            fh.write(audio)
        duration = audio_duration(mp3) or (words[-1]["e"] if words else 0.0)
        with open(meta, "w", encoding="utf-8") as fh:
            json.dump({"text": text, "words": words, "duration": duration}, fh, ensure_ascii=False)
        if record:
            record({"provider": "elevenlabs", "step": step, "model": self.model, "chars": len(text),
                   "cost_usd": round(len(text) * self.usd_1k / 1000, 6), "duration_sec": round(time.perf_counter() - t0, 2)})
        return {"file": mp3, "words": words, "duration": duration, "from_cache": False}

    def _request(self, voice_id, body, record, step, t0):
        url = API.format(audio=voice_id) + "?output_format=mp3_44100_128"
        titles = {"xi-api-key": self.key, "content-type": "application/json", "accept": "application/json"}
        last = None
        for attempt in range(1, self.max_attempt + 1):
            try:
                r = self.session.post(url, headers=titles, data=json.dumps(body), timeout=self.time_out)
            except requests.RequestException as e:
                last = VoiceError(f"ElevenLabs connection error: {e}", temp=True)
            else:
                if r.status_code == 200:
                    return r.json()
                detail = r.text[:300]
                if r.status_code not in TEMP_CODES:
                    error = VoiceError(f"ElevenLabs {r.status_code}: {detail}", temp=False)
                    if record:
                        record({"provider": "elevenlabs", "step": step, "model": self.model, "success": 0,
                               "error": str(error)[:1000], "duration_sec": round(time.perf_counter() - t0, 2)})
                    raise error
                last = VoiceError(f"ElevenLabs {r.status_code}: {detail}", temp=True)
            if attempt < self.max_attempt:
                self.sleep(min(30.0, 2 ** attempt))
        if record:
            record({"provider": "elevenlabs", "step": step, "model": self.model, "success": 0, "error": str(last)[:1000]})
        raise last


# ================================================================ Google Cloud TTS (Chirp 3 HD)
GOOGLE_API = "https://texttospeech.googleapis.com/v1/text:synthesize"
GOOGLE_LANG = {"tr": "tr-TR", "de": "de-DE", "en": "en-US"}
GOOGLE_DEFAULT_VOICE = "Charon"


def is_google_voice(voice_id):
    return bool(re.fullmatch(r"[a-z]{2,3}-[A-Z]{2}-(Chirp|Wavenet|Neural2|Standard|Studio|Polyglot)[A-Za-z0-9-]*",
                             voice_id or ""))


def is_edge_voice(voice_id):
    return bool(re.fullmatch(r"[a-z]{2,3}-[A-Z]{2}-[A-Za-z]+Neural", voice_id or ""))


def google_voice_name(voice_id, lang):
    """Returns the channel's voice_id if it's a Google voice name, otherwise the default Chirp 3 HD voice of the channel language."""
    if is_google_voice(voice_id):
        return voice_id
    return f"{GOOGLE_LANG.get(lang or 'en', 'en-US')}-Chirp3-HD-{GOOGLE_DEFAULT_VOICE}"


def estimated_word_times(text, path):
    """For providers that give no word timings: finds the speech regions and pauses in the audio and distributes
    the words over them by letter count. If the number of punctuation marks matches the number of pauses the sentence
    parts are placed exactly on the pauses (subtitle drift is largely avoided)."""
    import numpy as np
    from engine.audio import SR, _read_mp3
    words = text.split()
    if not words:
        return []
    x = _read_mp3(path)
    pen = int(SR * 0.01)
    n = len(x) // pen
    if n < 5:
        return []
    rms = np.sqrt((x[:n * pen].reshape(n, pen) ** 2).mean(axis=1))
    threshold = max(0.012, float(np.percentile(rms, 95)) * 0.08)
    voiced = rms > threshold
    # speech parts: regions separated by silences longer than 180 ms
    parts, head, silent = [], None, 0
    for i, v in enumerate(voiced):
        if v:
            if head is None:
                head = i
            silent, last = 0, i
        elif head is not None:
            silent += 1
            if silent >= 18:
                parts.append((head, last + 1))
                head, silent = None, 0
    if head is not None:
        parts.append((head, last + 1))
    if not parts:
        return []
    # split the text into chunks by punctuation
    clusters, existing = [], []
    for w in words:
        existing.append(w)
        if re.search(r"[,.;:!?…—]$", w):
            clusters.append(existing)
            existing = []
    if existing:
        clusters.append(existing)
    weight = lambda w: len(re.sub(r"\W", "", w)) + 2
    if len(clusters) != len(parts):        # if it doesn't match, a single part: the whole speech region
        clusters, parts = [words], [(parts[0][0], parts[-1][1])]
    result = []
    for cluster, (a, b) in zip(clusters, parts):
        total = sum(weight(w) for w in cluster)
        t = a / 100
        duration = (b - a) / 100
        for w in cluster:
            d = duration * weight(w) / total
            result.append({"w": w, "s": round(t, 3), "e": round(t + d * 0.92, 3)})
            t += d
    return result


class GoogleTTS:
    """Google Cloud Text-to-Speech, Chirp 3 HD voices. Gives no word timings: they are estimated."""
    provider = "google"

    def __init__(self, key, cache=None, session=None, usd_1m=30.0, free_remaining=None,
                 time_out=120, max_attempt=5, sleep=time.sleep):
        if not key:
            raise VoiceError("GOOGLE_TTS_API_KEY is not set (.env).")
        self.key, self.usd_1m, self.cache = key, usd_1m, cache
        self.free_remaining = free_remaining       # free characters left this month (None = unknown)
        self.session = session or requests.Session()
        self.time_out, self.max_attempt, self.sleep = time_out, max_attempt, sleep
        self.model = "chirp3-hd"
        if cache:
            os.makedirs(cache, exist_ok=True)

    def _cost(self, n):
        if self.free_remaining is not None:
            free = min(n, max(0, self.free_remaining))
            self.free_remaining -= n
            n -= free
        return round(n * self.usd_1m / 1_000_000, 6)

    def voice(self, text, voice_id, speed=1.0, previous=None, next=None, lang=None, record=None, step="audio"):
        name = google_voice_name(voice_id, lang)
        body = {"input": {"text": text},
                 "voice": {"languageCode": "-".join(name.split("-")[:2]), "name": name},
                 "audioConfig": {"audioEncoding": "MP3", "sampleRateHertz": 44100,
                                 "speakingRate": max(0.75, min(1.25, float(speed or 1.0)))}}
        key = hashlib.sha256(json.dumps(["google", body], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]
        mp3 = os.path.join(self.cache or ".", f"{key}.mp3")
        meta = os.path.join(self.cache or ".", f"{key}.json")
        if self.cache and os.path.exists(mp3) and os.path.exists(meta):
            with open(meta, encoding="utf-8") as fh:
                m = json.load(fh)
            return {"file": mp3, "words": m["words"], "duration": m["duration"], "from_cache": True}
        t0 = time.perf_counter()
        response = self._request(body, record, step, t0)
        with open(mp3, "wb") as fh:
            fh.write(base64.b64decode(response["audioContent"]))
        duration = audio_duration(mp3) or 0.0
        try:
            words = estimated_word_times(text, mp3)
        except Exception:
            words = []
        with open(meta, "w", encoding="utf-8") as fh:
            json.dump({"text": text, "words": words, "duration": duration, "audio": name, "requested_audio": requested}, fh,
                      ensure_ascii=False)
        if record:
            record({"provider": "google", "step": step, "model": name, "chars": len(text),
                   "cost_usd": self._cost(len(text)), "duration_sec": round(time.perf_counter() - t0, 2)})
        return {"file": mp3, "words": words, "duration": duration, "from_cache": False}

    def _request(self, body, record, step, t0):
        titles = {"X-Goog-Api-Key": self.key, "Content-Type": "application/json; charset=utf-8"}
        last = None
        for attempt in range(1, self.max_attempt + 1):
            try:
                r = self.session.post(GOOGLE_API, headers=titles, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                     timeout=self.time_out)
            except requests.RequestException as e:
                last = VoiceError(f"Google TTS connection error: {e}", temp=True)
            else:
                if r.status_code == 200:
                    return r.json()
                error = VoiceError(f"Google TTS {r.status_code}: {r.text[:400]}", temp=r.status_code in TEMP_CODES)
                if not error.temp:
                    if record:
                        record({"provider": "google", "step": step, "model": body["voice"]["name"], "success": 0,
                               "error": str(error)[:1000], "duration_sec": round(time.perf_counter() - t0, 2)})
                    raise error
                last = error
            if attempt < self.max_attempt:
                self.sleep(min(30.0, 2 ** attempt))
        raise last


# ================================================================ Microsoft Edge read-aloud (free, no key)
EDGE_BASE_SPEED = 1.0          # natural speed: speeding up was swallowing short words (and, this, too...)
# New-generation "Multilingual" voices (more natural than Ahmet/Emel; they can read Turkish and German)
EDGE_DEFAULT = {"tr": "en-US-BrianMultilingualNeural", "de": "en-US-AndrewMultilingualNeural",
                   "en": "en-US-AndrewNeural"}
# fallbacks tried in order if a voice is removed from Edge or can't read that language ("No audio was received")
EDGE_FALLBACK = {
    ("tr", "e"): ["en-US-BrianMultilingualNeural", "en-AU-WilliamMultilingualNeural", "tr-TR-AhmetNeural"],
    ("tr", "k"): ["en-US-AvaMultilingualNeural", "en-US-EmmaMultilingualNeural", "tr-TR-EmelNeural"],
    ("de", "e"): ["en-US-AndrewMultilingualNeural", "de-DE-ConradNeural", "de-DE-KillianNeural",
                  "en-US-BrianMultilingualNeural"],
    ("de", "k"): ["en-US-AvaMultilingualNeural", "de-DE-KatjaNeural", "de-DE-SeraphinaMultilingualNeural"],
    ("en", "e"): ["en-US-AndrewNeural", "en-US-BrianMultilingualNeural"],
    ("en", "k"): ["en-US-AvaNeural", "en-US-EmmaMultilingualNeural"],
}
EDGE_FEMALE_NAMES = {"Emel", "Ava", "Emma", "Seraphina", "Vivienne", "Katja", "Amala", "Tanja", "Jenny", "Aria",
                    "Michelle", "Ana", "Libby", "Sonia", "Natasha", "Thalita", "Xiaoxiao", "Denise", "Elsa", "Isabella"}


def is_edge_female(name):
    m = re.fullmatch(r"[a-z]{2,3}-[A-Z]{2}-([A-Za-z]+?)(?:Multilingual)?Neural", name or "")
    return bool(m) and m.group(1) in EDGE_FEMALE_NAMES


def edge_fallbacks(name, lang):
    """Voices to try if this one is unavailable (same gender, same language; excluding the original voice)."""
    list = EDGE_FALLBACK.get(((lang or "en")[:2], "k" if is_edge_female(name) else "e"), EDGE_FALLBACK[("en", "e")])
    return [x for x in list if x != name]


EDGE_FEMALE = {"tr": "en-US-AvaMultilingualNeural", "de": "en-US-AvaMultilingualNeural", "en": "en-US-AvaNeural"}
# Chirp 3 HD female voices: if the channel has a Google voice selected but Google is unavailable (no key, quota used up)
# Edge also continues with a female voice
GOOGLE_FEMALE = {"Achernar", "Aoede", "Autonoe", "Callirrhoe", "Despina", "Erinome", "Gacrux", "Kore", "Laomedeia",
                "Leda", "Pulcherrima", "Sulafat", "Vindemiatrix", "Zephyr"}


def edge_voice_name(voice_id, lang):
    if is_edge_voice(voice_id):
        return voice_id
    if is_google_voice(voice_id) and voice_id.rsplit("-", 1)[-1] in GOOGLE_FEMALE:
        return EDGE_FEMALE.get(lang or "en", "en-US-AvaNeural")
    return EDGE_DEFAULT.get(lang or "en", "en-US-AndrewNeural")


def edge_installed():
    try:
        import edge_tts  # noqa: F401
        return True
    except ImportError:
        return False


class EdgeTTS:
    """The read-aloud service of the Edge browser (edge-tts package). No key or card needed, provides word timings.
    It is not an official/paid API: Microsoft may restrict it at any time; in that case another provider is used."""
    provider = "edge"

    def __init__(self, cache=None, modul=None, max_attempt=4, sleep=time.sleep):
        if modul is None:
            try:
                import edge_tts as modul
            except ImportError:
                raise VoiceError("edge-tts is not installed: python -m pip install edge-tts", temp=False)
        self.et, self.cache, self.max_attempt, self.sleep = modul, cache, max_attempt, sleep
        self.model = "edge"
        if cache:
            os.makedirs(cache, exist_ok=True)

    def voice(self, text, voice_id, speed=1.0, previous=None, next=None, lang=None, record=None, step="audio"):
        name = edge_voice_name(voice_id, lang)
        # the channel's speed setting is applied on top of the natural speed (1.0 = natural)
        ratio = f"{round((max(0.7, min(1.5, float(speed or 1.0) * EDGE_BASE_SPEED)) - 1) * 100):+d}%"
        key = hashlib.sha256(json.dumps(["edge", name, ratio, text], ensure_ascii=False).encode()).hexdigest()[:24]
        mp3 = os.path.join(self.cache or ".", f"{key}.mp3")
        meta = os.path.join(self.cache or ".", f"{key}.json")
        if self.cache and os.path.exists(mp3) and os.path.exists(meta):
            with open(meta, encoding="utf-8") as fh:
                m = json.load(fh)
            return {"file": mp3, "words": m["words"], "duration": m["duration"], "from_cache": True}
        t0 = time.perf_counter()
        last, requested = None, name
        candidates = [name] + edge_fallbacks(name, lang)
        silent = 0                           # consecutive "no audio" count for this voice
        attempt = 0
        while True:
            attempt += 1
            try:
                audio, limits = bytearray(), []
                contact = self.et.Communicate(text, name, rate=ratio, boundary="WordBoundary")
                for part in contact.stream_sync():
                    if part["type"] == "audio":
                        audio += part["data"]
                    elif part["type"] == "WordBoundary":
                        limits.append(part)
                if not audio:
                    raise VoiceError("Edge voice returned nothing", temp=True)
                break
            except VoiceError as e:
                last = e
                silent += 1
            except Exception as e:          # network / service error
                last = VoiceError(f"Edge TTS error ({name}): {type(e).__name__}: {e}", temp=True)
                silent = silent + 1 if type(e).__name__ in ("NoAudioReceived", "UnknownResponse") else 0
            # if no audio comes at all (voice removed or doesn't read this language) switch to the next fallback voice without waiting
            if silent >= 2 and len(candidates) > 1:
                candidates.pop(0)
                log.warning("Edge voice '%s' returned no audio → trying '%s'", name, candidates[0])
                name, silent, attempt = candidates[0], 0, 0
                continue
            if attempt >= self.max_attempt:
                if record:
                    record({"provider": "edge", "step": step, "model": name, "success": 0, "error": str(last)[:1000]})
                raise last
            self.sleep(min(20.0, 2 ** attempt))
        with open(mp3, "wb") as fh:
            fh.write(bytes(audio))
        duration = audio_duration(mp3) or 0.0
        words = _match_limits(text.split(), [
            {"w": b["text"], "s": b["offset"] / 1e7, "e": (b["offset"] + b["duration"]) / 1e7} for b in limits])
        if not words:
            try:
                words = estimated_word_times(text, mp3)
            except Exception:
                words = []
        with open(meta, "w", encoding="utf-8") as fh:
            json.dump({"text": text, "words": words, "duration": duration, "audio": name, "requested_audio": requested}, fh,
                      ensure_ascii=False)
        if record:
            record({"provider": "edge", "step": step, "model": name, "chars": len(text), "cost_usd": 0.0,
                   "duration_sec": round(time.perf_counter() - t0, 2)})
        return {"file": mp3, "words": words, "duration": duration, "from_cache": False}


def _match_limits(words, limits):
    """Maps the service's word boundaries (without punctuation) to the words in the text (with punctuation)."""
    if not limits:
        return []
    clean = lambda w: re.sub(r"[^\w]", "", w.casefold())
    result, j = [], 0
    for w in words:
        target = clean(w)
        if not target:
            continue
        k = j
        while k < len(limits) and clean(limits[k]["w"]) != target and k < j + 3:
            k += 1
        if k < len(limits) and clean(limits[k]["w"]) == target:
            j = k
        if j >= len(limits):
            break
        b = limits[j]
        result.append({"w": w, "s": round(b["s"], 3), "e": round(b["e"], 3)})
        j += 1
    return result if len(result) >= len(words) * 0.8 else [
        {"w": b["w"], "s": round(b["s"], 3), "e": round(b["e"], 3)} for b in limits]


def audio_duration(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                            "default=nw=1:nk=1", path], capture_output=True, text=True, timeout=30)
        return round(float(r.stdout.strip()), 3)
    except (ValueError, OSError, subprocess.SubprocessError):
        return None


# ================================================================ two-voice narration: [[foreign word]] markers
FOREIGN = re.compile(r"\[\[(.+?)\]\]")


def unmarked(text):
    """Removes the [[ ]] markers (subtitles, single-voice reading)."""
    return re.sub(r"\s+", " ", FOREIGN.sub(r"\1", text or "").replace("[[", "").replace("]]", "")).strip()


def split(text):
    """"Almanlar [[Passt schon]] der." -> [("Almanlar", False), ("Passt schon", True), ("der.", False)]"""
    parts, last = [], 0
    for m in FOREIGN.finditer(text or ""):
        prev = text[last:m.start()].strip()
        if prev:
            parts.append((prev, False))
        if m.group(1).strip():
            parts.append((m.group(1).strip(), True))
        last = m.end()
    remaining = (text or "")[last:].strip()
    if remaining:
        parts.append((remaining, False))
    # parts made only of punctuation (", ") are appended to the previous one: no empty/meaningless request goes to TTS
    clean = []
    for t, y in parts:
        if clean and not re.search(r"\w", t):
            clean[-1] = (clean[-1][0] + t, clean[-1][1])
        else:
            clean.append((t, y))
    return clean


def _crop(x, sr, threshold=0.012, pad=0.035):
    """Trims leading and trailing silence. Returns: (trimmed audio, seconds cut from the start)."""
    import numpy as np
    idx = np.where(np.abs(x) > threshold)[0]
    if not len(idx):
        return x, 0.0
    a = max(0, idx[0] - int(pad * sr))
    b = min(len(x), idx[-1] + int(pad * sr))
    return x[a:b], a / sr


def cropped(result, cache):
    """Removes the silence at the start and end of the TTS output (the main source of dead gaps between scenes).
    Writes the trimmed audio to the cache as WAV and shifts the word timings."""
    import wave
    import numpy as np
    from engine.audio import SR, _read_mp3
    source = result["file"]
    target = os.path.splitext(source)[0] + "_k.wav"
    if cache:
        target = os.path.join(cache, os.path.basename(target))
    meta = target + ".json"
    if os.path.exists(target) and os.path.exists(meta):
        with open(meta, encoding="utf-8") as fh:
            m = json.load(fh)
        return {**result, "file": target, "words": m["words"], "duration": m["duration"]}
    x, dashed = _crop(_read_mp3(source), SR, pad=0.03)
    with wave.open(target, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    duration = round(len(x) / SR, 3)
    words = [{"w": k["w"], "s": float(round(max(0.0, k["s"] - dashed), 3)), "e": float(round(max(0.0, k["e"] - dashed), 3))}
                 for k in result["words"]]
    with open(meta, "w", encoding="utf-8") as fh:
        json.dump({"words": words, "duration": duration}, fh, ensure_ascii=False)
    return {**result, "file": target, "words": words, "duration": duration}


def voice_dual(text, tts, voice_id, foreign_tts, foreign_voice, cache, speed=1.0, lang=None, record=None,
                        step="audio"):
    """Splits the narration into parts; reads the [[ ]] parts with the foreign-language voice and the rest with the channel voice, then joins them."""
    import wave
    import numpy as np
    from engine.audio import SR, _read_mp3
    parts = split(text)
    foreign_lang = (foreign_voice or "en")[:2]
    key = hashlib.sha256(json.dumps(["two", voice_id, foreign_voice, speed, parts], ensure_ascii=False).encode()).hexdigest()[:24]
    wav = os.path.join(cache, f"{key}.wav")
    meta = os.path.join(cache, f"{key}.json")
    if os.path.exists(wav) and os.path.exists(meta):
        with open(meta, encoding="utf-8") as fh:
            m = json.load(fh)
        return {"file": wav, "words": m["words"], "duration": m["duration"], "from_cache": True}
    audio, words, t = [], [], 0.0
    gap = np.zeros(int(0.07 * SR))
    for n, (part, foreign) in enumerate(parts):
        r = (foreign_tts if foreign else tts).voice(part, foreign_voice if foreign else voice_id, speed=speed,
                                                        lang=foreign_lang if foreign else lang, record=record,
                                                        step=f"{step}{'_foreign' if foreign else ''}")
        x, dashed = _crop(_read_mp3(r["file"]), SR)
        if n:
            audio.append(gap)
            t += len(gap) / SR
        words += [{"w": k["w"], "s": float(round(max(0.0, k["s"] - dashed) + t, 3)),
                       "e": float(round(max(0.0, k["e"] - dashed) + t, 3))}
                      for k in r["words"]]
        audio.append(x)
        t += len(x) / SR
    y = np.concatenate(audio) if audio else np.zeros(1)
    with wave.open(wav, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())
    duration = round(len(y) / SR, 3)
    with open(meta, "w", encoding="utf-8") as fh:
        json.dump({"text": text, "words": words, "duration": duration}, fh, ensure_ascii=False)
    return {"file": wav, "words": words, "duration": duration, "from_cache": False}


# ================================================================ pronunciation: foreign names spelled with the channel language's letters
# A Turkish voice reads text with Turkish rules: "Akashi" → "Akasi", "Washington" → "Wa-şington". The scriptwriter gives
# the pronunciation for every foreign name ({"written": "Akashi", "spoken": "Akaşi"}); the voice reads it that way, the subtitle shows the original spelling.
_TR_SMALL = str.maketrans({"İ": "i", "I": "ı"})
_TR_LARGE = {"i": "İ", "ı": "I"}
# letters that don't exist in Turkish: a word containing them is certainly foreign
_FOREIGN_LETTER = re.compile(r"[wxqāēīōūéèêëáàäåæíìïóòøœúùñßÿ]", re.I)
_TR_MAPPING = [("sh", "ş"), ("ph", "f"), ("th", "t"), ("w", "v"), ("q", "k"), ("x", "ks"), ("ā", "a"), ("ē", "e"),
               ("ī", "i"), ("ō", "o"), ("ū", "u"), ("é", "e"), ("è", "e"), ("ê", "e"), ("ë", "e"), ("á", "a"),
               ("à", "a"), ("ä", "e"), ("å", "o"), ("æ", "e"), ("í", "i"), ("ì", "i"), ("ï", "i"), ("ó", "o"),
               ("ò", "o"), ("ø", "ö"), ("œ", "ö"), ("ú", "u"), ("ù", "u"), ("ñ", "ny"), ("ß", "s"), ("ÿ", "y")]
# sh / th / ph across a syllable boundary in Turkish proper nouns (İs-hak, Et-hem): not converted
_TR_EXCEPTION = {"ishak", "eshab", "ethem", "mushaf", "teshil", "isha", "eshref", "mithat", "ithaki"}


def _small(s):
    return (s or "").translate(_TR_SMALL).casefold()


def _norm(w):
    return re.sub(r"[^\w]", "", _small(w))


def _lettered(t):
    return bool(re.search(r"\w", t))


def _split(tok):
    """'"Akashi'nin,' → ('"', 'Akashi', "'nin", ',')"""
    m = re.match(r"^(\W*)(.*?)(\W*)$", tok, re.S)
    head, body, last = m.groups()
    k = re.search(r"['’]", body)
    if k and k.start() > 0:
        return head, body[:k.start()], body[k.start():], last
    return head, body, "", last


def _tr_pronunciation(body, custom_name):
    """Rule-based Turkish pronunciation (only for foreign names missing from the scriptwriter's list)."""
    if not body or re.search(r"\d", body) or (body.isupper() and len(body) > 1):
        return body                                   # numbers, abbreviations (NASA, WWF)
    small = _small(body)
    # sh / ph / th are only foreign in names starting with a capital letter and without Turkish letters ("Şüphe", "İshak",
    # "ithalat" is Turkish; "Shanghai", "Thames", "Phuket" are not)
    foreign = bool(_FOREIGN_LETTER.search(body)) or (
        custom_name and not re.search(r"[çğıöşüÇĞİÖŞÜ]", body) and small not in _TR_EXCEPTION
        and bool(re.search(r"sh|ph|th", small)))
    if not foreign:
        return body
    for a, b in _TR_MAPPING:
        small = small.replace(a, b)
    if body[0].isupper():
        small = _TR_LARGE.get(small[0], small[0].upper()) + small[1:]
    return small


def pronunciation_dictionary(list):
    """Cleans the pronunciation list from the script. Returns: [(written words (lower case), spoken words)] (longest first)."""
    out = []
    for x in list or []:
        if not isinstance(x, dict):
            continue
        write = [_norm(w) for w in str(x.get("written") or "").split() if _norm(w)]
        read = [w for w in str(x.get("spoken") or "").split() if _lettered(w)]
        if write and read and len(write) <= 6 and len(read) <= 8 and write != [_norm(w) for w in read]:
            out.append((write, read))
    return sorted(out, key=lambda t: -len(t[0]))[:60]


def prepare_pronunciation(text, dictionary=None, lang="tr"):
    """Turns the on-screen narration into the text to be spoken.
    Returns: (words to speak, groups). Group: (on-screen words, number of spoken words); the timings of the spoken words are
    distributed back to the groups so the subtitles show the original spelling at the right time."""
    screen = (text or "").split()
    spoken, groups, i = [], [], 0
    while i < len(screen):
        matched = False
        for write, read in dictionary or []:
            n = len(write)
            part = screen[i:i + n]
            if len(part) == n and [_norm(_split(t)[1]) for t in part] == write:
                head = _split(part[0])[0]
                _, _, ek, last = _split(part[-1])
                fresh = list(read)
                fresh[0] = head + fresh[0]
                fresh[-1] = fresh[-1] + ek + last
                spoken += fresh
                groups.append((part, len(fresh)))
                i += n
                matched = True
                break
        if matched:
            continue
        t = screen[i]
        if lang == "tr":
            head, body, ek, last = _split(t)
            fresh = _tr_pronunciation(body, bool(body) and body[0].isupper())
            if fresh != body:
                t = head + fresh + ek + last
        spoken.append(t)
        groups.append(([screen[i]], 1))
        i += 1
    return spoken, groups


def align(tokens, words, total=None):
    """Maps the spoken words (with letters) to the service's word timings. Works even when the service splits numbers, apostrophe
    suffixes or dashes differently: the timing of unmatched words is interpolated from their neighbours.
    Returns: [(s, e)] (per word) or None (if fewer than 60% of the words matched)."""
    from difflib import SequenceMatcher
    if not tokens or not words:
        return None
    a = [_norm(w) for w in tokens]
    b = [_norm(k["w"]) for k in words]
    z = [None] * len(a)
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            for d in range(i2 - i1):
                z[i1 + d] = (float(words[j1 + d]["s"]), float(words[j1 + d]["e"]))
        elif tag == "replace" and SequenceMatcher(None, "".join(a[i1:i2]), "".join(b[j1:j2])).ratio() >= 0.6:
            s0, e0 = float(words[j1]["s"]), float(words[j2 - 1]["e"])
            uz = [max(1, len(x)) for x in a[i1:i2]]
            t = s0
            for d, u in enumerate(uz):
                t2 = s0 + (e0 - s0) * sum(uz[:d + 1]) / sum(uz)
                z[i1 + d] = (t, t2)
                t = t2
    matched = sum(1 for x in z if x)
    if matched < max(1, 0.6 * len(a)):
        return None
    last = float(total) if total else float(words[-1]["e"])
    i = 0
    while i < len(z):                       # unmatched ones: spread between neighbouring times by letter length
        if z[i]:
            i += 1
            continue
        j = i
        while j < len(z) and not z[j]:
            j += 1
        head = z[i - 1][1] if i else max(0.0, (z[j][0] if j < len(z) else last) - 0.3 * (j - i))
        bit = z[j][0] if j < len(z) else min(last, head + 0.35 * (j - i))
        uz = [max(1, len(x)) for x in a[i:j]]
        t = head
        for d, u in enumerate(uz):
            t2 = head + (max(head, bit) - head) * sum(uz[:d + 1]) / sum(uz)
            z[i + d] = (t, t2)
            t = t2
        i = j
    plain, previous = [], 0.0
    for s, e in z:                          # time must not go backwards
        s = max(s, previous)
        e = max(e, s)
        plain.append((round(s, 3), round(e, 3)))
        previous = s
    return plain


def screen_words(groups, times):
    """Distributes the timings of the spoken words to the on-screen (original) words. times: as many (s, e) as there are spoken words
    with letters in the groups. Returns: [{"w", "s", "e"}]."""
    out, p = [], 0
    for screen, read_n in groups:
        n = read_n
        part = times[p:p + n]
        p += n
        lettered = [w for w in screen if _lettered(w)]
        if not part or not lettered:
            continue
        if len(lettered) == len(part):
            out += [{"w": w, "s": s, "e": e} for w, (s, e) in zip(lettered, part)]
            continue
        s0, e0 = part[0][0], part[-1][1]
        uz = [max(1, len(w)) for w in lettered]
        t = s0
        for d, w in enumerate(lettered):
            t2 = round(s0 + (e0 - s0) * sum(uz[:d + 1]) / sum(uz), 3)
            out.append({"w": w, "s": round(t, 3), "e": t2})
            t = t2
    return out


def _pronunciation_groups(text, dictionary, lang):
    """prepare_pronunciation + corrects the number of spoken words in the groups based on words WITH LETTERS."""
    spoken, groups = prepare_pronunciation(text, dictionary, lang)
    plain, p = [], 0
    for screen, n in groups:
        plain.append((screen, sum(1 for w in spoken[p:p + n] if _lettered(w))))
        p += n
    return " ".join(spoken), [w for w in spoken if _lettered(w)], plain


# ================================================================ pause shortening
PAUSE_SENTENCE = 0.34          # the longest silence kept at the end of a sentence (s)
PAUSE_COMMA = 0.2          # comma, colon, dash
PAUSE_SEARCH = 0.14            # within a sentence


def shorten_gaps(x, sr, tokens, times):
    """Shortens long silences in the voiceover (Edge waits 0.6-1 s at the end of sentences; between scenes this felt
    like "the narration is idling"). Only truly silent stretches are cut.
    Returns: (new audio, new timings, total seconds cut)."""
    import numpy as np
    cuts = []
    for i in range(len(times) - 1):
        e, s = times[i][1], times[i + 1][0]
        last = re.sub(r"['\"”’»)\]]+$", "", tokens[i])[-1:]
        target = PAUSE_SENTENCE if last in ".!?…" else PAUSE_COMMA if last in ",;:—–-" else PAUSE_SEARCH
        if s - e <= target + 0.06:
            continue
        a, b = e + target / 2, s - target / 2
        part = x[int(a * sr):int(b * sr)]
        if len(part) and float(np.sqrt(np.mean(part ** 2))) < 0.02 and float(np.max(np.abs(part))) < 0.12:
            cuts.append((a, b))
    if not cuts:
        return x, times, 0.0
    parts, previous = [], 0.0
    smooth = int(0.004 * sr)
    for a, b in cuts + [(len(x) / sr, None)]:
        p = x[int(previous * sr):int(a * sr)].copy()
        if len(p) > 2 * smooth:                     # no click at the joint
            p[:smooth] *= np.linspace(0, 1, smooth) if previous else 1
            if b is not None:
                p[-smooth:] *= np.linspace(1, 0, smooth)
        parts.append(p)
        previous = b if b is not None else previous

    def shift(t):
        return t - sum(min(b, t) - a for a, b in cuts if t > a)
    fresh = [(round(shift(s), 3), round(shift(e), 3)) for s, e in times]
    return np.concatenate(parts), fresh, round(sum(b - a for a, b in cuts), 3)


def _write_wav(path, x, sr):
    import wave
    import numpy as np
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def _voice_single_part(texts, tts, voice_id, speed, lang, record, cache, pronunciation=None):
    """Reads the whole narration in ONE pass, shortens long silences, then cuts at the scene boundaries (in the middle of the
    pause between two sentences). This way the voice doesn't restart scene by scene: intonation and emphasis sound like a person's
    continuous narration. If the word timings don't match the text well enough it returns None (scene-by-scene method).
    Returns: a list as long as texts (None for a scene with empty narration)."""
    from engine.audio import SR, _read_mp3
    full = [i for i, m in enumerate(texts) if m]
    if len(full) < 2:
        return None
    dictionary = pronunciation_dictionary(pronunciation)
    ready = [_pronunciation_groups(unmarked(texts[i]).strip(), dictionary, lang) for i in full]
    if any(not h[1] for h in ready):
        return None
    # the text is joined as is: a sentence may be split across two scenes (the first scene ends with a comma),
    # adding a full stop would break the intonation
    whole = " ".join(h[0] for h in ready)
    result = tts.voice(whole, voice_id, speed=speed, lang=lang, record=record, step="audio_all")
    tokens = [w for h in ready for w in h[1]]
    try:
        x = _read_mp3(result["file"])
    except Exception:
        return None
    time = align(tokens, result.get("words") or [], len(x) / SR)
    if not time:
        return None                                   # word boundaries didn't match the text
    x, time, _ = shorten_gaps(x, SR, tokens, time)
    total = len(x) / SR
    numbers = [len(h[1]) for h in ready]
    start = [sum(numbers[:j]) for j in range(len(ready))]
    cuts = [max(0.0, time[0][0] - 0.06)]
    for j in range(1, len(ready)):
        last, first = time[start[j] - 1][1], time[start[j]][0]
        cuts.append((last + max(last, first)) / 2)
    cuts.append(min(total, time[-1][1] + 0.3))
    key = os.path.splitext(os.path.basename(result["file"]))[0] + "_d"
    target_folder = cache or os.path.dirname(result["file"]) or "."
    out = [None] * len(texts)
    for j, i in enumerate(full):
        a, b = cuts[j], cuts[j + 1]
        path = os.path.join(target_folder, f"{key}_p{j}.wav")
        part = x[int(a * SR):int(b * SR)]
        if not (os.path.exists(path) and os.path.getsize(path) > 100):
            _write_wav(path, part, SR)
        z = [(round(s - a, 3), round(e - a, 3)) for s, e in time[start[j]:start[j] + numbers[j]]]
        out[i] = {"file": path, "words": screen_words(ready[j][2], z), "duration": round(len(part) / SR, 3),
                  "from_cache": result.get("from_cache", False), "single_part": True}
    return out


def voice_scenes(scenes, tts, voice_id, speed=1.0, lang=None, record=None, progress=None,
                        foreign_tts=None, foreign_voice=None, cache=None, pronunciation=None):
    """Voices the narration of every scene; updates word timings and scene durations (in place).
    If foreign_tts is given, words inside [[ ]] are read with that voice (e.g. German).
    pronunciation: how foreign names are spoken in the channel language ([{"written", "spoken"}]); subtitles show the original spelling.
    With single-voice narration (and providers that give real word timings) the whole text is read in one pass."""
    texts = [(s.get("say") or "").strip() for s in scenes]
    single = None
    dual_voice = foreign_tts and any(FOREIGN.search(m) for m in texts)
    if not dual_voice and getattr(tts, "provider", "") in ("edge", "elevenlabs"):
        try:
            single = _voice_single_part(texts, tts, voice_id, speed, lang, record,
                                       cache or getattr(tts, "cache", None), pronunciation=pronunciation)
        except VoiceError:
            raise
        except Exception:
            single = None
    if single:
        for i, s in enumerate(scenes):
            result = single[i]
            if not result:
                continue
            if progress:
                progress(i + 1, len(scenes), result["from_cache"])
            # the part already contains half of the pause between sentences: no extra gap is added
            s["voice"] = {"file": result["file"], "offset": 0.0, "duration": result["duration"]}
            s["words"] = [{"w": k["w"], "s": k["s"], "e": k["e"]} for k in result["words"]]
            # duration = the voice's own part (not stretched to the template's minimum: that would insert silence)
            s["dur"] = round(max(1.0, result["duration"]), 2)
        return scenes
    dictionary = pronunciation_dictionary(pronunciation)
    for i, s in enumerate(scenes):
        if not texts[i]:
            continue
        if foreign_tts and FOREIGN.search(texts[i]):
            result = voice_dual(texts[i], tts, voice_id, foreign_tts, foreign_voice,
                                        cache or getattr(tts, "cache", None) or ".", speed=speed, lang=lang, record=record,
                                        step=f"audio_{i + 1}")
        else:
            ready = [_pronunciation_groups(unmarked(m), dictionary, lang) for m in texts]
            result = tts.voice(ready[i][0], voice_id, speed=speed, lang=lang, record=record, step=f"audio_{i + 1}",
                                  previous=" ".join(h[0] for h in ready[max(0, i - 2):i]) or None,
                                  next=ready[i + 1][0] if i + 1 < len(ready) else None)
            try:
                result = cropped(result, cache or getattr(tts, "cache", None))
            except Exception:                   # if it can't be trimmed (ffmpeg problem etc.) use it as is
                pass
            z = align(ready[i][1], result.get("words") or [], result.get("duration"))
            if z:                               # subtitles use the original spelling (not the pronunciation)
                result = {**result, "words": screen_words(ready[i][2], z)}
        if progress:
            progress(i + 1, len(scenes), result["from_cache"])
        s["voice"] = {"file": result["file"], "offset": START_GAP, "duration": result["duration"]}
        s["words"] = [{"w": k["w"], "s": round(k["s"] + START_GAP, 3), "e": round(k["e"] + START_GAP, 3)}
                      for k in result["words"]]
        # not stretched to the template's minimum: after a short narration the scene would wait in silence
        s["dur"] = round(max(1.0, START_GAP + result["duration"] + LAST_GAP), 2)
    return scenes


# ================================================================ voice catalog (selection and preview in the dashboard)
SAMPLE_TEXT = {
    "tr": "Almanya'da iş çıkışında herkes aynı şeyi söyler: Schönen Feierabend! Peki bu tam olarak ne demek?",
    "de": "Wusstest du, dass in den Jupiter mehr als tausend Erden passen? Schauen wir uns das genauer an.",
    "en": "Did you know that more than a thousand Earths could fit inside Jupiter? Let's take a closer look.",
    "fr": "Bonjour ! Savais-tu que Jupiter pourrait contenir plus de mille Terres ?",
    "es": "¡Hola! ¿Sabías que dentro de Júpiter cabrían más de mil Tierras?",
    "it": "Ciao! Lo sapevi che dentro Giove ci starebbero più di mille Terre?",
}
# known voices used if Edge's voice list can't be fetched: (id, display name, gender)
EDGE_KNOWN = {
    "tr": [("tr-TR-AhmetNeural", "Ahmet", "Male"), ("tr-TR-EmelNeural", "Emel", "Female")],
    "de": [("de-DE-ConradNeural", "Conrad", "Male"), ("de-DE-KillianNeural", "Killian", "Male"),
           ("de-DE-KatjaNeural", "Katja", "Female"), ("de-DE-AmalaNeural", "Amala", "Female")],
    "en": [("en-US-AndrewNeural", "Andrew", "Male"), ("en-US-BrianNeural", "Brian", "Male"),
           ("en-US-ChristopherNeural", "Christopher", "Male"), ("en-US-AvaNeural", "Ava", "Female"),
           ("en-US-EmmaNeural", "Emma", "Female"), ("en-US-JennyNeural", "Jenny", "Female")],
}
EDGE_MULTI_LINGUAL = [("de-DE-FlorianMultilingualNeural", "Florian", "Male"),
                  ("de-DE-SeraphinaMultilingualNeural", "Seraphina", "Female"),
                  ("en-US-AndrewMultilingualNeural", "Andrew", "Male"), ("en-US-BrianMultilingualNeural", "Brian", "Male"),
                  ("en-AU-WilliamMultilingualNeural", "William", "Male"),
                  ("it-IT-GiuseppeMultilingualNeural", "Giuseppe", "Male"),
                  ("en-US-AvaMultilingualNeural", "Ava", "Female"), ("en-US-EmmaMultilingualNeural", "Emma", "Female")]
GOOGLE_VOICES = [("Charon", "Male"), ("Puck", "Male"), ("Fenrir", "Male"), ("Orus", "Male"), ("Algieba", "Male"),
                 ("Kore", "Female"), ("Aoede", "Female"), ("Leda", "Female"), ("Zephyr", "Female"), ("Achernar", "Female")]
_edge_list = None


def _edge_all_voices():
    """Fetches Edge's current voice list once (needs internet); otherwise None."""
    global _edge_list
    if _edge_list is None:
        try:
            import asyncio
            import edge_tts
            _edge_list = asyncio.run(edge_tts.list_voices())
        except Exception:
            _edge_list = []
    return _edge_list or None


FOREIGN_LANGS = {"de": "German", "en": "English", "fr": "French", "es": "Spanish", "it": "Italian", "tr": "Turkish"}


def foreign_voice_catalog(provider, lang):
    """Voices that read foreign words in the narration: native voices of languages other than the channel language, grouped by language."""
    langs = [d for d in FOREIGN_LANGS if d != lang]
    if provider == "google":
        local = {"de": "de-DE", "en": "en-US", "fr": "fr-FR", "es": "es-ES", "it": "it-IT", "tr": "tr-TR"}
        return [{"id": f"{local[d]}-Chirp3-HD-{name}", "name": f"{name} ({c})", "group": FOREIGN_LANGS[d]}
                for d in langs for name, c in GOOGLE_VOICES[:4] + GOOGLE_VOICES[5:8]]
    every = _edge_all_voices()
    if every:
        kind = {"Male": "Male", "Female": "Female"}
        preference = {"de": ("de-DE",), "en": ("en-US", "en-GB"), "fr": ("fr-FR",), "es": ("es-ES",), "it": ("it-IT",), "tr": ("tr-TR",)}
        return [{"id": v["ShortName"], "name": f"{v['ShortName'].split('-')[-1].replace('Neural', '')} ({kind.get(v.get('Gender'), '')}, {v['Locale']})",
                 "group": FOREIGN_LANGS[d]}
                for d in langs for v in every if v["Locale"] in preference[d] and "Multilingual" not in v["ShortName"]]
    return [{"id": i, "name": f"{a} ({c})", "group": FOREIGN_LANGS[d]} for d in langs if d in EDGE_KNOWN
            for i, a, c in EDGE_KNOWN[d]]


def voice_catalog(provider, lang, elevenlabs_key=""):
    """Voices to show in the dashboard: [{"id", "name", "group"}]. Voices of the channel language first, multilingual voices after."""
    lang = lang if lang in SAMPLE_TEXT else "en"
    local = {"tr": "tr-", "de": "de-", "en": "en-"}[lang]
    if provider == "google":
        loc = GOOGLE_LANG.get(lang, "en-US")
        return [{"id": f"{loc}-Chirp3-HD-{name}", "name": f"{name} ({c})", "group": "Google Chirp 3 HD"} for name, c in GOOGLE_VOICES]
    if provider == "elevenlabs":
        try:
            r = requests.get("https://api.elevenlabs.io/v1/voices", headers={"xi-api-key": elevenlabs_key}, timeout=20)
            r.raise_for_status()
            return [{"id": v["voice_id"], "name": v.get("name", v["voice_id"]), "group": "Voices in the ElevenLabs account"}
                    for v in r.json().get("voices", [])]
        except Exception:
            return []
    every = _edge_all_voices()
    if every:
        kind = {"Male": "Male", "Female": "Female"}
        name_ = lambda v: v["ShortName"].split("-")[-1].replace("MultilingualNeural", "").replace("Neural", "")
        local_voice = [{"id": v["ShortName"], "name": f"{name_(v)} ({kind.get(v.get('Gender'), '')}, {v['Locale']})",
                      "group": "Voices in the channel language"}
                     for v in every if v["Locale"].startswith(local) and "Multilingual" not in v["ShortName"]]
        multi = [{"id": v["ShortName"], "name": f"{name_(v)} ({kind.get(v.get('Gender'), '')}, {v['Locale'][:2]})",
                "group": "New-generation multilingual voices (more natural, recommended)"}
               for v in every if "Multilingual" in v["ShortName"] and v["Locale"][:2] in ("de", "en", "fr", "it", "es")]
        return multi + local_voice
    return ([{"id": i, "name": f"{a} ({c}, {i[:2]})", "group": "New-generation multilingual voices (more natural, recommended)"}
             for i, a, c in EDGE_MULTI_LINGUAL] +
            [{"id": i, "name": f"{a} ({c})", "group": "Voices in the channel language"} for i, a, c in EDGE_KNOWN[lang]])
