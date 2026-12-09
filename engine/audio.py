"""Mixing of music, sound effects and narration. Music and effects are synthesised in code (no licensing hassle)."""
import os
import subprocess
import wave

import numpy as np

PLAN = []          # render.py fills this before every video
MUSIC = None       # royalty-free music: a file path, or {"generate": mood, "seed": id} (our own composition); None: legacy synth
JUP_DAY_H = 9 + 56 / 60


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def prog(t, a, b):
    return clamp((t - a) / (b - a))


def out_cubic(x):
    return 1 - (1 - x) ** 3


def vol_value(t):
    return 1321 * out_cubic(prog(t, 0.5, 4.3))


def scene_starts():
    out, acc = [], 0.0
    for sc in PLAN:
        out.append(acc)
        acc += sc["dur"]
    return out, acc


SR = 44100


def _env(n, a, r):
    e = np.ones(n)
    na, nr = max(1, int(a * SR)), max(1, int(r * SR))
    e[:na] = np.linspace(0, 1, na)
    e[-nr:] = np.minimum(e[-nr:], np.linspace(1, 0, nr))
    return e


def _pad(freqs, dur):
    n = int(dur * SR)
    tt = np.arange(n) / SR
    s = np.zeros(n)
    for f in freqs:
        for det in (-0.7, 0.7):
            s += np.sin(2 * np.pi * (f + det) * tt)
        s += 0.25 * np.sin(2 * np.pi * 2 * f * tt)
    s *= 0.8 + 0.2 * np.sin(2 * np.pi * 0.3 * tt)
    return s / (len(freqs) * 2.25) * _env(n, 0.5, 0.7)


def _pulse(dur, bpm=100):
    """Light rhythm: a soft four-on-the-floor kick + hi-hat that adds tempo to the music."""
    n = int(dur * SR)
    out = np.zeros(n)
    beat = 60 / bpm
    kn = int(0.25 * SR)
    kf = np.linspace(95, 45, kn)
    kick = np.sin(2 * np.pi * np.cumsum(kf) / SR) * np.exp(-np.linspace(0, 9, kn))
    hn = int(0.04 * SR)
    hat = np.random.default_rng(5).standard_normal(hn) * np.exp(-np.linspace(0, 10, hn))
    hat = np.diff(hat, prepend=0)
    t = 0.0
    k = 0
    while t < dur:
        i = int(t * SR)
        seg = kick if k % 2 == 0 else hat * 0.6
        j = min(n, i + len(seg))
        out[i:j] += seg[: j - i]
        t += beat / 2
        k += 1
    return out


def _whoosh(dur=0.5, seed=1):
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    noise = rng.standard_normal(n)
    coef = np.linspace(0.02, 0.4, n) ** 1.2
    out, y = np.zeros(n), 0.0
    for i in range(n):
        y += coef[i] * (noise[i] - y)
        out[i] = y
    return out * np.sin(np.pi * np.linspace(0, 1, n)) ** 2 * 1.6


def _blip(freq, dur=0.09):
    n = int(dur * SR)
    f = np.linspace(freq * 1.6, freq, n)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-np.linspace(0, 6, n))


def _tick():
    n = int(0.025 * SR)
    return np.sin(2 * np.pi * 2100 * np.arange(n) / SR) * np.exp(-np.linspace(0, 8, n))


def _boom():
    n = int(1.0 * SR)
    f = np.linspace(62, 36, n)
    s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-np.linspace(0, 5, n))
    nz = np.random.default_rng(3).standard_normal(n) * np.exp(-np.linspace(0, 30, n)) * 0.35
    return s + nz


def _ding(base=1318.5, dur=1.3):
    n = int(dur * SR)
    tt = np.arange(n) / SR
    s = np.sin(2 * np.pi * base * tt) + 0.45 * np.sin(2 * np.pi * base * 2 * tt) + 0.25 * np.sin(2 * np.pi * base * 1.5 * tt)
    return s * np.exp(-tt * 3.2) * 0.5


def build_audio(path):
    starts, total = scene_starts()
    buf = np.zeros(int((total + 1) * SR))

    def add(t, sig, g):
        i = int(max(0, t) * SR)
        j = min(len(buf), i + len(sig))
        buf[i:j] += sig[: j - i] * g

    chords = {"mass": [87.31, 130.81, 174.61, 220.0], "redspot": [73.42, 110.0, 146.83, 174.61],
              "day": [98.0, 146.83, 196.0, 246.94]}
    default = [110.0, 164.81, 220.0, 261.63, 329.63]
    # rotating chord progression for the new templates (Am - F - C - G), advancing scene by scene
    series = [[110.0, 164.81, 220.0, 261.63], [87.31, 130.81, 174.61, 220.0],
            [130.81, 196.0, 261.63, 329.63], [98.0, 146.83, 196.0, 246.94]]
    music = np.zeros_like(buf)

    def add_m(t, sig, g):
        i = int(max(0, t) * SR)
        j = min(len(music), i + len(sig))
        music[i:j] += sig[: j - i] * g

    for n, (sc, st) in enumerate(zip(PLAN, starts)):
        chord = chords.get(sc["type"]) or (series[n % len(series)] if sc["type"] not in _OLD else default)
        add_m(st, _pad(chord, sc["dur"] + 0.6), 0.15)
        if sc["type"] not in ("hook", "cta", "hook_title"):
            add_m(st, _pulse(sc["dur"]), 0.10)
        if st > 0:
            add(st - 0.22, _whoosh(seed=n), 0.24 if MUSIC else 0.35)
        typ = sc["type"]
        if typ == "hook":
            add(st, _boom(), 0.9)
            for k, t0 in enumerate((0.05, 0.30, 0.55)):
                add(st + t0, _blip(520 * 1.19 ** k), 0.45)
        elif typ == "diameter":
            add(st, _blip(600), 0.4)
            add(st + 1.15, _whoosh(0.6, 9), 0.25)
            for i in range(1, 11):
                add(st + 2.5 + 0.2 * (i - 1), _blip(420 * 1.06 ** i, 0.07), 0.35)
            add(st + 4.55, _ding(1046.5), 0.5)
        elif typ == "volume":
            last = 0
            for step in range(int(4.5 * 600)):
                tt = step / 600
                b = int(vol_value(tt) // 40)
                if b > last:
                    add(st + tt, _tick(), 0.35)
                    last = b
            add(st + 4.3, _ding(), 0.6)
            add(st + 4.4, _blip(700), 0.35)
        elif typ == "mass":
            add(st, _blip(500), 0.4)
            add(st + 0.2, _blip(400), 0.45)
            add(st + 0.6, _whoosh(0.7, 11), 0.22)
            add(st + 1.6, _whoosh(0.7, 12), 0.22)
            add(st + 3.0, _blip(660), 0.4)
        elif typ == "redspot":
            add(st, _boom(), 0.7)
            add(st + 0.35, _blip(480), 0.4)
            add(st + 0.55, _blip(560), 0.4)
            add(st + 1.4, _whoosh(0.6, 13), 0.25)
            add(st + 2.4, _whoosh(0.7, 14), 0.3)
            add(st + 2.9, _ding(1174.7), 0.5)
        elif typ == "day":
            add(st, _blip(560), 0.4)
            add(st + 0.2, _blip(660), 0.4)
            add(st + 0.6 + 4 * JUP_DAY_H / 24, _ding(1318.5), 0.6)
            add(st + 4.6, _ding(880.0), 0.45)
        elif typ == "hook_title":
            add(st, _boom(), 0.75)
            add(st + 0.05, _blip(620), 0.35)
        elif typ in ("question_cta", "outro"):
            add(st, _blip(560), 0.35)
            add(st + 0.6, _ding(1568.0, 1.0), 0.4)
        elif typ not in _OLD:
            add(st + 0.02, _blip(520 + 60 * (n % 4), 0.08), 0.28)
        elif typ == "cta":
            add(st, _blip(560), 0.4)
            add(st + 0.15, _blip(660), 0.4)
            add(st + 0.35, _whoosh(0.5, 15), 0.25)
            add(st + 1.2, _ding(1568.0, 1.0), 0.5)
        # a light "tick" on camera beats (same moment as the punch-in in the picture)
        for b in sc.get("beats") or []:
            add(st + b, _tick(), 0.07)
        for p in sc.get("pops") or []:                 # emphasis sticker: a short, bright "pop"
            add(st + p["t"], _blip(880, 0.09), 0.26)

    # narration: each scene's voiceover is placed at its own start
    narration = np.zeros_like(buf)
    for sc, st in zip(PLAN, starts):
        # main voice + extra voices (if a sentence without an image was merged into a neighbouring shot, its audio is here too)
        for v in [sc.get("voice")] + list(sc.get("voice_ek") or []):
            if v and v.get("file"):
                sig = _read_mp3(v["file"])
                i = int((st + float(v.get("offset", 0.25))) * SR)
                j = min(len(narration), i + len(sig))
                if j > i:
                    narration[i:j] += sig[: j - i]
    part = _music_track(MUSIC, int(total * SR)) if MUSIC else None
    if part is not None:
        part = np.pad(part, (0, len(buf) - len(part)))          # the fade-out must finish at the end of the video
    if part is not None:
        # real music: its level follows the voice. ~-29 dB during speech, ~-19 dB in long gaps (relative to the voice RMS):
        # the music always stays under the speech, a bed that only fills the gaps.
        # Music doesn't swell during short breaths (0.7 s hold). While speaking, the music above 700 Hz (the speech
        # intelligibility band) is additionally reduced. MUSIC_LEVEL (.env, percent) sets the overall level.
        try:
            level = max(0.0, min(2.0, float(os.environ.get("MUSIC_LEVEL", "100")) / 100))
        except ValueError:
            level = 1.0
        if np.abs(narration).max() > 0:
            narration = narration / (np.abs(narration).max() + 1e-9) * 0.95
            voiced = np.abs(narration) > 0.02
            v_rms = float(np.sqrt(np.mean(narration[voiced] ** 2))) if voiced.any() else 0.2
            envelope = _moving_average(np.abs(narration), int(0.12 * SR))
            envelope = np.clip(envelope / (envelope.max() + 1e-9) * 5, 0, 1)
            envelope = _moving_max(envelope, int(0.7 * SR))                # hold: the music must not jump up during pauses within a sentence
            envelope = _moving_average(envelope, int(0.4 * SR))
            envelope = np.clip(envelope, 0, 1)
            earnings = v_rms * (0.11 - 0.075 * envelope) * level
            low, high = _split_band(part, 700)
            part = low + high * (1 - 0.6 * envelope)
        else:
            earnings = 0.12 * level
        buf = buf * 0.5 + part * earnings + narration
    elif np.abs(narration).max() > 0:
        # ducking: music is lowered by 70% while someone speaks, with smooth transitions
        # moving average via a cumulative sum (np.convolve took minutes on a long window)
        envelope = _moving_average(np.abs(narration), int(0.12 * SR))
        envelope = np.clip(envelope / (envelope.max() + 1e-9) * 4, 0, 1)
        envelope = _moving_average(envelope, int(0.25 * SR))
        music *= 1 - 0.7 * np.clip(envelope, 0, 1)
        narration = narration / (np.abs(narration).max() + 1e-9) * 0.95
        buf = buf * 0.55 + music * 0.6 + narration
    else:
        buf = buf + music
    buf = buf[: int(total * SR)]
    buf *= np.minimum(1, np.linspace(total, 0, len(buf)) / 0.6)
    buf = buf / (np.abs(buf).max() + 1e-9) * 0.9
    pcm = (np.repeat(buf[:, None], 2, axis=1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


_OLD = {"hook", "diameter", "volume", "mass", "redspot", "day", "cta"}


def _moving_max(x, n):
    """Sliding-window maximum (approximate, block based; O(N))."""
    if n <= 1:
        return x.copy()
    pad = (-len(x)) % n
    b = np.pad(x, (0, pad)).reshape(-1, n).max(axis=1)
    b = np.maximum(b, np.concatenate(([0.0], b[:-1])))          # merge with the previous block → at least n hold
    b = np.maximum(b, np.concatenate((b[1:], [0.0])))            # next block → also dips before the speech starts
    return np.repeat(b, n)[: len(x)]


def _split_band(x, fc):
    """Splits the signal into below / above fc (FFT, zero phase shift)."""
    n = 1 << int(np.ceil(np.log2(max(2, len(x)))))
    X = np.fft.rfft(x, n)
    f = np.fft.rfftfreq(n, 1 / SR)
    k = 1 / np.sqrt(1 + (f / fc) ** 4)
    low = np.fft.irfft(X * k, n)[: len(x)]
    return low, x - low


def _moving_average(x, n):
    """Same result as np.convolve(x, ones(n)/n, mode="same"), in O(N)."""
    if n <= 1:
        return x.copy()
    c = np.concatenate(([0.0], np.cumsum(x, dtype=np.float64)))
    head = np.arange(len(x)) - n // 2
    i0 = np.clip(head, 0, len(x))
    i1 = np.clip(head + n, 0, len(x))
    return (c[i1] - c[i0]) / n


def _music_track(path, n):
    """Reads a music file: trims leading silence, normalises loudness (RMS=1), loops with a smooth crossfade if needed,
    adds a short fade-in at the start and a fade-out at the end. Returns None if unreadable (falls back to synth music)."""
    try:
        if isinstance(path, dict):                        # our own composition: fits the video length exactly
            from .generate_music import generate_music
            x = generate_music(path.get("generate") or "energetic", path.get("seed", 0), n / SR)
        else:
            x = _read_mp3(path)
    except Exception:
        import logging
        logging.getLogger("audio").warning("music could not be prepared (%s), falling back to synth music", path, exc_info=True)
        return None
    idx = np.where(np.abs(x) > 0.01)[0]
    if not len(idx):
        return None
    x = x[idx[0]:idx[-1] + 1]
    x = x / (np.sqrt(np.mean(x ** 2)) + 1e-9)
    xf = int(1.5 * SR)
    if len(x) < n and len(x) > 3 * xf:                 # loop: crossfade back to the start when the track ends
        out = x.copy()
        while len(out) < n:
            k = np.linspace(0, 1, xf)
            out = np.concatenate([out[:-xf], out[-xf:] * (1 - k) + x[:xf] * k, x[xf:]])
        x = out
    x = np.pad(x, (0, max(0, n - len(x))))[:n]
    x[: int(0.4 * SR)] *= np.linspace(0, 1, int(0.4 * SR))
    last = int(1.2 * SR)
    x[-last:] *= np.linspace(1, 0, last)
    return x


def _read_mp3(path):
    """Decodes an MP3 with FFmpeg into a 44.1 kHz mono float array."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, dtype=np.int16).astype(np.float64) / 32768.0
