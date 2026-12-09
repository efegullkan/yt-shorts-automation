"""
Our own background music: a track composed and rendered per video from its mood, fully owned by us (no copyright,
no Content ID, no attribution needed). Uses only numpy; a 60 s track is generated in a few seconds.

How it works:
  - The mood (energetic, playful, mysterious, calm, epic, emotional) sets tempo, scale, chord progression and instruments.
  - The seed (video id) picks details such as key, tempo, progression and arpeggio figure → every video sounds different,
    but the same video always gets the same music.
  - The track is built to the video's length: short intro, main section, a contrasting second section, an ending that
    resolves in the last bars.
  - Instruments are kept soft so they don't crowd the speech band (1-4 kHz); the actual ducking happens in
    engine/audio.py.
"""
import hashlib
import math
import os
import subprocess

import numpy as np

SR = 44100
MOODS = ("energetic", "playful", "mysterious", "calm", "epic", "emotional")

SERIES = {
    "major": [0, 2, 4, 5, 7, 9, 11],
    "minor": [0, 2, 3, 5, 7, 8, 10],
    "dorian": [0, 2, 3, 5, 7, 9, 10],
    "phrygian": [0, 1, 3, 5, 7, 8, 10],
}

# scale-degree progressions (0 = first); a few options per mood
SETTINGS = {
    "energetic": dict(tempo=(118, 126), series=("minor", "major"), root=(57, 60, 62, 64), chord_measure=1,
                    walk=[[0, 5, 2, 6], [5, 3, 0, 4], [0, 3, 5, 4]], seven=False,
                    instrument=dict(pad=0.55, arp="pluck16", bass="eighths", drum="four_on_floor", bright=0.8, sidechain=0.35)),
    "playful": dict(tempo=(106, 116), series=("major",), root=(60, 62, 65, 67), chord_measure=1,
                      walk=[[0, 4, 5, 3], [0, 3, 4, 3], [0, 5, 3, 4]], seven=False,
                      instrument=dict(pad=0.30, arp="marimba", bass="bouncy", drum="light", bright=0.9, sidechain=0.0)),
    "mysterious": dict(tempo=(80, 92), series=("minor", "phrygian", "dorian"), root=(55, 57, 58, 60), chord_measure=2,
                    walk=[[0, 5, 0, 6], [0, 1, 0, 5], [0, 3, 5, 4]], seven=True,
                    instrument=dict(pad=0.75, arp="can", bass="long", drum="tick", bright=0.35, sidechain=0.0)),
    "calm": dict(tempo=(70, 80), series=("major", "dorian"), root=(60, 62, 63, 65), chord_measure=2,
                  walk=[[0, 5, 3, 4], [0, 3, 1, 4], [3, 4, 2, 5]], seven=True,
                  instrument=dict(pad=0.45, arp="ep", bass="long", drum="lofi", bright=0.5, sidechain=0.0)),
    "epic": dict(tempo=(86, 96), series=("minor",), root=(55, 57, 58, 62), chord_measure=2,
                 walk=[[0, 5, 2, 6], [0, 5, 6, 4], [0, 3, 5, 6]], seven=False,
                 instrument=dict(pad=0.8, arp="ostinato", bass="eighths", drum="taiko", bright=0.6, sidechain=0.2)),
    "emotional": dict(tempo=(64, 74), series=("major", "minor"), root=(60, 62, 64, 65), chord_measure=2,
                     walk=[[5, 3, 0, 4], [0, 4, 5, 3], [0, 5, 3, 4]], seven=True,
                     instrument=dict(pad=0.5, arp="piano", bass="long", drum="none", bright=0.45, sidechain=0.0)),
}


def _hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def _time(n):
    return np.arange(n) / SR


def _envelope(n, a, d, s, r_n):
    """ADSR (seconds; r_n: release length in samples). Returns: an envelope of length n + r_n."""
    ai, di = max(1, int(a * SR)), max(1, int(d * SR))
    z = np.full(n + r_n, s, dtype=np.float64)
    ai = min(ai, n)
    z[:ai] = np.linspace(0, 1, ai)
    di = min(di, max(1, n - ai))
    z[ai:ai + di] = np.linspace(1, s, di)
    z[n:] = s * np.linspace(1, 0, r_n) ** 2
    return z


class Musician:
    def __init__(self, seed, mood, duration):
        self.r = np.random.default_rng(int(hashlib.sha1(f"{seed}|{mood}".encode()).hexdigest()[:12], 16))
        self.mood = mood
        a = SETTINGS[mood]
        self.a = a
        self.c = a["instrument"]
        self.tempo = float(self.r.uniform(*a["tempo"]))
        self.series = SERIES[a["series"][self.r.integers(len(a["series"]))]]
        self.root = int(a["root"][self.r.integers(len(a["root"]))])
        self.walk = a["walk"][self.r.integers(len(a["walk"]))]
        self.duration = max(12.0, float(duration))
        # tempo is nudged so the bar count is a whole number → the final chord lands on the end of the video
        n_measure = max(6, int(round(self.duration * self.tempo / 240)))
        configured = 240 * n_measure / self.duration
        if abs(configured / self.tempo - 1) > 0.09:
            n_measure = max(6, int(math.ceil(self.duration * self.tempo / 240)))
            configured = self.tempo
        self.tempo = configured
        self.hit = 60.0 / self.tempo
        self.measure = 4 * self.hit
        self.n_measure = n_measure
        self.n = int((n_measure * self.measure + 3.0) * SR)
        self.channels = {k: np.zeros(self.n) for k in ("pad", "arp", "bass", "drum", "bright")}
        # sections (bars): intro, A, B, ... last 2 bars are the ending
        intro = 1 if mood in ("energetic", "playful") else 2
        self.intro = min(intro, n_measure // 4)
        self.ending_start = n_measure - 2
        remaining = self.ending_start - self.intro
        self.b_start = self.intro + max(2, (remaining // 2) // 2 * 2)
        self.arp_figure = int(self.r.integers(3))

    # ---------------------------------------------------------------- harmony
    def chord(self, measure_i):
        if self.section(measure_i) == "ending":
            degree = 0                                    # the ending always resolves on the tonic chord
        else:
            degree = self.walk[(measure_i // self.a["chord_measure"]) % len(self.walk)]
        d = self.series
        notes = []
        for k in ((0, 2, 4, 6) if self.a["seven"] else (0, 2, 4)):
            i = degree + k
            notes.append(self.root + d[i % 7] + 12 * (i // 7))
        return notes

    def section(self, measure_i):
        if measure_i < self.intro:
            return "intro"
        if measure_i >= self.ending_start:
            return "ending"
        return "B" if measure_i >= self.b_start else "A"

    # ---------------------------------------------------------------- instruments (return a mono signal)
    def _add(self, channel, signal, t0, earnings=1.0):
        i = int(t0 * SR)
        if i >= self.n:
            return
        j = min(self.n, i + len(signal))
        self.channels[channel][i:j] += signal[: j - i] * earnings

    def sound_pad(self, f, duration, brightness):
        n = int(duration * SR)
        r = int(1.4 * SR)
        t = _time(n + r)
        x = np.zeros(n + r)
        for detune in (-0.0045, 0.0, 0.0052):
            ff = f * (1 + detune)
            for k in range(1, 9):
                if ff * k > 9000:
                    break
                x += np.sin(2 * np.pi * ff * k * t + self.r.uniform(0, 6.28)) * (1 / k) * math.exp(-k / (1.2 + 3 * brightness))
        x *= 0.85 + 0.15 * np.sin(2 * np.pi * 0.23 * t + self.r.uniform(0, 6.28))   # slow breath
        return x * _envelope(n, 0.5, 0.6, 0.85, r) / 3

    def sound_pluck(self, f, duration, brightness=0.7):
        n = int(min(duration, 0.9) * SR)
        t = _time(n)
        x = np.zeros(n)
        for k in range(1, 10):
            if f * k > 8000:
                break
            x += np.sin(2 * np.pi * f * k * t) * (0.9 ** k) * np.exp(-t * (5 + 2.2 * k / (0.4 + brightness)))
        x[: int(0.003 * SR)] *= np.linspace(0, 1, int(0.003 * SR))
        return x

    def sound_marimba(self, f, duration):
        n = int(min(duration, 0.7) * SR)
        t = _time(n)
        x = (np.sin(2 * np.pi * f * t) * np.exp(-t * 7) + 0.35 * np.sin(2 * np.pi * f * 3.98 * t) * np.exp(-t * 22)
             + 0.12 * np.sin(2 * np.pi * f * 9.9 * t) * np.exp(-t * 45))
        x[: int(0.002 * SR)] *= np.linspace(0, 1, int(0.002 * SR))
        return x

    def sound_epiano(self, f, duration):
        """FM electric piano (Rhodes-like)."""
        n = int(duration * SR)
        r = int(0.6 * SR)
        t = _time(n + r)
        index = 1.6 * np.exp(-t * 3.5) + 0.25
        x = np.sin(2 * np.pi * f * t + index * np.sin(2 * np.pi * f * t))
        x += 0.08 * np.sin(2 * np.pi * f * 7.0 * t) * np.exp(-t * 18)
        return x * _envelope(n, 0.004, 1.2, 0.35, r) * np.exp(-t * 0.6)

    def sound_bell(self, f, duration):
        """FM bell (mysterious)."""
        n = int(max(duration, 2.5) * SR)
        t = _time(n)
        x = np.sin(2 * np.pi * f * t + 2.2 * np.exp(-t * 2.0) * np.sin(2 * np.pi * f * 3.5 * t))
        return x * np.exp(-t * 1.1) * np.minimum(1, t / 0.004)

    def sound_piano(self, f, duration):
        n = int(max(duration, 1.8) * SR)
        t = _time(n)
        x = np.zeros(n)
        for k in range(1, 8):
            fk = f * k * math.sqrt(1 + 0.0004 * k * k)       # slight tension (inharmonic)
            if fk > 9000:
                break
            x += np.sin(2 * np.pi * fk * t) * (0.75 ** (k - 1)) * np.exp(-t * (1.1 + 0.9 * k))
        return x * np.minimum(1, t / 0.003)

    def sound_strings(self, f, duration):
        """Short string ostinato note (epic)."""
        n = int(duration * SR)
        r = int(0.15 * SR)
        t = _time(n + r)
        x = np.zeros(n + r)
        for detune in (-0.003, 0.003):
            for k in range(1, 12):
                if f * k > 7000:
                    break
                x += np.sin(2 * np.pi * f * (1 + detune) * k * t) / k * math.exp(-k / 4.5)
        return x * _envelope(n, 0.02, 0.1, 0.7, r) / 2

    def sound_bass(self, f, duration):
        n = int(duration * SR)
        r = int(0.08 * SR)
        t = _time(n + r)
        x = np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * 2 * f * t) + 0.08 * np.sin(2 * np.pi * 3 * f * t)
        return np.tanh(1.4 * x) * _envelope(n, 0.006, 0.15, 0.8, r)

    # drums
    def kick(self, power=1.0):
        t = _time(int(0.45 * SR))
        f = 44 + 120 * np.exp(-t * 30)
        x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7.5)
        x[: int(0.004 * SR)] += self.r.normal(0, 0.25, int(0.004 * SR))
        return x * power

    def noise(self, duration, decay, bright=2):
        t = _time(int(duration * SR))
        x = self.r.normal(0, 1, len(t))
        for _ in range(bright):
            x = np.diff(x, prepend=0)                      # derivative = emphasises the highs
        return x / (np.abs(x).max() + 1e-9) * np.exp(-t * decay)

    def snare(self, power=1.0):
        t = _time(int(0.25 * SR))
        tone = np.sin(2 * np.pi * 185 * t) * np.exp(-t * 28)
        return (0.7 * self.noise(0.25, 20, 1) + 0.5 * tone) * power

    def clap(self, power=1.0):
        x = np.zeros(int(0.3 * SR))
        for i, g in enumerate((0.6, 0.8, 1.0)):
            b = self.noise(0.3 - i * 0.011, 45 if i < 2 else 14, 1)
            x[int(i * 0.011 * SR):int(i * 0.011 * SR) + len(b)] += b * g
        return x * power * 0.6

    def hat(self, light=False, power=1.0):
        return self.noise(0.3 if light else 0.06, 11 if light else 70, 2) * power

    def tom(self, f0=110, power=1.0):
        t = _time(int(0.9 * SR))
        f = f0 * (0.55 + 0.45 * np.exp(-t * 9))
        x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 4.5)
        return (x + 0.25 * self.noise(0.9, 30, 0)) * power

    # ---------------------------------------------------------------- compose
    def run(self):
        c, V, O = self.c, self.hit, self.measure
        previous = None
        kicks = []
        for oi in range(self.n_measure):
            t0 = oi * O
            b = self.section(oi)
            chord = self.chord(oi)
            # voice leading: the inversion closest to the previous chord
            if previous:
                ort = np.mean(previous)
                chord = [m + 12 * round((ort - m) / 12) if abs(m - ort) > 6 else m for m in chord]
            previous = chord
            bass_note = self.root - 24 + (self.chord(oi)[0] - self.root) % 12
            while bass_note > 47:
                bass_note -= 12
            # PAD: once per chord
            if oi % self.a["chord_measure"] == 0 or b == "ending" and oi == self.ending_start:
                uz = O * (self.a["chord_measure"] if b != "ending" else 2) + 0.05
                for m in chord:
                    self._add("pad", self.sound_pad(_hz(m), uz, c["bright"]), t0, c["pad"] / len(chord))
            if b == "ending":
                if oi == self.ending_start:                       # ending: root chord + bass + final hit
                    self._add("bass", self.sound_bass(_hz(self.root - 24), 2 * O), t0, 0.5)
                    if c["drum"] not in ("none", "tick"):
                        self._add("drum", self.kick(1.0), t0)
                        self._add("drum", self.hat(True, 0.25), t0)
                    if c["arp"] in ("piano", "ep", "can", "marimba", "pluck16"):
                        for i, m in enumerate(sorted(chord) + [sorted(chord)[0] + 12]):
                            self._add("arp", self._arp_sound(_hz(m + 12), 2.5), t0 + i * 0.09, 0.22)
                continue
            # BASS
            dense = b != "intro"
            if dense:
                if c["bass"] == "eighths":
                    for k in range(8):
                        octave = 12 if (k % 2 == 1 and self.mood == "energetic") else 0
                        self._add("bass", self.sound_bass(_hz(bass_note + octave), V * 0.42), t0 + k * V / 2, 0.42)
                elif c["bass"] == "bouncy":
                    for k, (hit, interval) in enumerate(((0, 0), (1.5, 7), (2, 0), (3, 12 if b == "B" else 7))):
                        self._add("bass", self.sound_bass(_hz(bass_note + interval), V * 0.35), t0 + hit * V, 0.5)
                else:  # long
                    self._add("bass", self.sound_bass(_hz(bass_note), O * 0.95), t0, 0.42)
            # ARP / melodic layer
            self._arp(oi, t0, chord, b)
            # DRUMS
            if dense:
                self._drum(oi, t0, b, kicks)
        self._sidechain(kicks)
        return self._shuffle()

    def _arp_sound(self, f, duration):
        kind = self.c["arp"]
        if kind == "marimba":
            return self.sound_marimba(f, duration)
        if kind == "ep":
            return self.sound_epiano(f, duration)
        if kind == "can":
            return self.sound_bell(f, duration)
        if kind == "piano":
            return self.sound_piano(f, duration)
        if kind == "ostinato":
            return self.sound_strings(f, duration)
        return self.sound_pluck(f, duration, self.c["bright"])

    def _arp(self, oi, t0, chord, b):
        V = self.hit
        kind = self.c["arp"]
        ordered = sorted(chord)
        tones = ordered + [m + 12 for m in ordered]
        if kind == "pluck16":
            step, earnings = V / 4, 0.16 if b != "intro" else 0.11
            figure = [[0, 1, 2, 3], [0, 2, 1, 3], [0, 1, 2, 1]][self.arp_figure]
            for k in range(16):
                i = figure[k % 4] + (len(ordered) if (b == "B" and k % 8 >= 4) else 0)
                accent = 1.0 if k % 4 == 0 else 0.7
                self._add("arp", self.sound_pluck(_hz(tones[i % len(tones)] + 12), step * 1.6, self.c["bright"]),
                           t0 + k * step, earnings * accent)
        elif kind == "marimba":
            rhythm = [0, 0.75, 1.5, 2, 2.5, 3.25] if b == "B" else [0, 1, 1.5, 2.5, 3]
            for k, hit in enumerate(rhythm):
                m = tones[(k * 2 + self.arp_figure) % len(tones)] + 12
                self._add("arp", self.sound_marimba(_hz(m), V), t0 + hit * V, 0.24)
        elif kind == "ep":
            rhythm = [0, 1.5, 2.5] if b == "A" else ([0, 2] if b == "intro" else [0, 0.75, 1.5, 2.5, 3.5])
            for hit in rhythm:
                for j, m in enumerate(ordered):
                    self._add("arp", self.sound_epiano(_hz(m), V * 1.4), t0 + hit * V + j * 0.012, 0.13)
            if b == "B":
                for k in range(0, 8, 2 + self.arp_figure % 2):
                    self._add("bright", self.sound_pluck(_hz(tones[(k + 1) % len(tones)] + 24), V, 0.3),
                               t0 + k * V / 2, 0.06)
        elif kind == "can":
            for hit in ([0, 2.5] if b != "B" else [0, 1, 2.5, 3.5]):
                m = tones[int(self.r.integers(len(tones)))] + 12
                self._add("bright", self.sound_bell(_hz(m), 3), t0 + hit * V, 0.10)
            for k in range(16):                                   # soft, pulse-like arpeggio
                m = tones[k % 3] + (12 if b == "B" else 0)
                self._add("arp", self.sound_pluck(_hz(m), V / 4, 0.2), t0 + k * V / 4, 0.045 if b != "intro" else 0.03)
        elif kind == "piano":
            queue = [0, 2, 1, 3, 2, 4, 3, 1] if self.arp_figure else [0, 1, 2, 3, 4, 3, 2, 1]
            for k in range(8):
                m = tones[queue[k] % len(tones)] + (12 if b == "B" and k % 2 else 0)
                self._add("arp", self.sound_piano(_hz(m), V * 2), t0 + k * V / 2, 0.15 if b != "intro" else 0.11)
            if b == "B":                                          # right hand: slow melody notes
                for hit in (0, 2):
                    m = tones[(oi + hit) % len(tones)] + 12
                    self._add("bright", self.sound_piano(_hz(m), V * 3), t0 + hit * V, 0.10)
        elif kind == "ostinato":
            alt = ordered[0]
            pattern = [alt, alt, alt + 12, alt, alt + 7, alt, alt + 12, alt + 7]
            for k in range(8):
                self._add("arp", self.sound_strings(_hz(pattern[k]), V * 0.45), t0 + k * V / 2,
                           (0.22 if b != "intro" else 0.12) * (1.0 if k % 2 == 0 else 0.75))
            if b == "B":
                for m in ordered:
                    self._add("bright", self.sound_pad(_hz(m + 12), self.measure, 0.7), t0, 0.07)

    def _drum(self, oi, t0, b, kicks):
        V, kind = self.hit, self.c["drum"]
        if kind == "none":
            if b == "B" and oi % 2 == 0:
                self._add("drum", self.kick(0.45), t0)
            return
        if kind == "four_on_floor":
            for k in range(4):
                self._add("drum", self.kick(0.9), t0 + k * V)
                kicks.append(t0 + k * V)
            for k in (1, 3):
                self._add("drum", self.clap(0.55), t0 + k * V)
            for k in range(8):
                self._add("drum", self.hat(k % 2 == 1 and b == "B", 0.22 if k % 2 else 0.1), t0 + k * V / 2)
        elif kind == "light":
            for hit in (0, 2.5) if oi % 2 else (0, 2):
                self._add("drum", self.kick(0.7), t0 + hit * V)
            for k in (1, 3):
                self._add("drum", self.snare(0.35), t0 + k * V)
            for k in range(16):
                self._add("drum", self.hat(False, 0.07 if k % 2 else 0.1), t0 + k * V / 4)
        elif kind == "tick":
            for k in range(16 if b == "B" else 8):
                step = V / 4 if b == "B" else V / 2
                self._add("drum", self.hat(False, 0.06 if k % 4 else 0.1), t0 + k * step)
            if oi % 2 == 0:
                self._add("drum", self.kick(0.5), t0)
        elif kind == "lofi":
            sway = V / 2 * 0.16
            for hit in (0, 2.5):
                self._add("drum", self.kick(0.6), t0 + hit * V)
            for k in (1, 3):
                self._add("drum", self.snare(0.22), t0 + k * V)
            for k in range(8):
                self._add("drum", self.hat(False, 0.08), t0 + k * V / 2 + (sway if k % 2 else 0))
        elif kind == "taiko":
            for hit, f in ((0, 95), (1.5, 120), (2, 95), (3, 140)) if b == "B" else ((0, 95), (2, 110)):
                self._add("drum", self.tom(f, 0.6), t0 + hit * V)
            self._add("drum", self.kick(0.8), t0)
            kicks.append(t0)
            if b == "B":
                self._add("drum", self.snare(0.4), t0 + 2 * V)
                kicks.append(t0 + 2 * V)

    def _sidechain(self, kicks):
        g = self.c["sidechain"]
        if not g or not kicks:
            return
        z = np.ones(self.n)
        t = _time(int(0.35 * SR))
        pump = 1 - g * np.exp(-t * 9)
        for k in kicks:
            i = int(k * SR)
            j = min(self.n, i + len(pump))
            z[i:j] = np.minimum(z[i:j], pump[: j - i])
        for name in ("pad", "bass", "arp"):
            self.channels[name] *= z

    def _shuffle(self):
        k = self.channels
        dry = k["pad"] * 0.9 + k["arp"] * 1.3 + k["bass"] * 0.24 + k["drum"] * 0.4 + k["bright"] * 1.4
        wet = _echo(k["pad"] * 0.5 + k["arp"] * 0.6 + k["bright"] * 0.9 + k["drum"] * 0.15,
                       2.4 if self.mood in ("mysterious", "epic", "emotional") else 1.5, self.r)
        x = dry + wet * (0.45 if self.mood in ("mysterious", "epic", "emotional", "calm") else 0.3)
        x = _eq(x, 11000 if self.c["bright"] > 0.6 else 8000)
        x -= np.mean(x)
        x /= (np.sqrt(np.mean(x ** 2)) + 1e-9)
        x = np.tanh(x * 0.18) / 0.18 * 0.12                       # soft limiter, RMS ~ -19 dBFS
        x[: int(0.02 * SR)] *= np.linspace(0, 1, int(0.02 * SR))
        last = int(min(2.5, self.duration * 0.1) * SR)
        x[-last:] *= np.linspace(1, 0, last) ** 1.5
        apex = np.abs(x).max()
        if apex > 0.89:
            x *= 0.89 / apex
        return x


def _fft_conv(x, h):
    n = 1 << int(math.ceil(math.log2(len(x) + len(h))))
    return np.fft.irfft(np.fft.rfft(x, n) * np.fft.rfft(h, n), n)[: len(x)]


def _echo(x, duration, r):
    """Synthetic room reverb: exponentially decaying noise impulse response whose highs fade over time."""
    t = _time(int(duration * SR))
    h = r.normal(0, 1, len(t)) * np.exp(-t * 6.9 / duration)
    h = _low_pass(h, 5000)
    h[: int(0.012 * SR)] = 0                                       # pre-delay
    h /= np.sqrt(np.sum(h ** 2)) + 1e-9
    return _fft_conv(x, h)


def _low_pass(x, fc):
    n = 1 << int(math.ceil(math.log2(len(x))))
    X = np.fft.rfft(x, n)
    f = np.fft.rfftfreq(n, 1 / SR)
    X *= 1 / np.sqrt(1 + (f / fc) ** 4)
    return np.fft.irfft(X, n)[: len(x)]


def _eq(x, fc):
    """Final EQ: cut below 35 Hz, gently reduce below 140 Hz (no mud on phone speakers),
    lift 350 Hz-2 kHz slightly (music stays audible on small speakers), softly roll off above fc."""
    n = 1 << int(math.ceil(math.log2(len(x))))
    X = np.fft.rfft(x, n)
    f = np.fft.rfftfreq(n, 1 / SR) + 1e-6
    hp = 1 / np.sqrt(1 + (35 / f) ** 4)
    raf = 0.55 + 0.45 / np.sqrt(1 + (140 / f) ** -4)        # <140 Hz ≈ -5 dB
    middle = 1 + 0.4 * np.exp(-(np.log2(f / 900)) ** 2 / 2)
    lp = 1 / np.sqrt(1 + (f / fc) ** 4)
    X *= hp * raf * middle * lp
    return np.fft.irfft(X, n)[: len(x)]


def generate_music(mood, seed, duration):
    """Returns a mono float64 array (44.1 kHz) for the mood and seed; length ≈ duration + a few seconds of tail."""
    if mood not in SETTINGS:
        mood = "energetic"
    return Musician(seed, mood, duration).run()


def music_file(mood, seed, duration, folder):
    """Generates the track and writes it as MP3 (cached). Returns: file path."""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{mood}_{seed}_{int(round(duration))}.mp3")
    if os.path.exists(path) and os.path.getsize(path) > 10_000:
        return path
    x = generate_music(mood, seed, duration)
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
    temp = path + ".part.mp3"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "-",
                    "-c:a", "libmp3lame", "-b:a", "128k", temp], input=pcm, check=True)
    os.replace(temp, path)
    return path


def clean_old(folder, day=21):
    """Deletes old files from the generated-music cache (keeps the disk from filling up)."""
    import time
    if not os.path.isdir(folder):
        return
    limit = time.time() - day * 86400
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        try:
            if name.endswith(".mp3") and os.path.getmtime(path) < limit:
                os.remove(path)
        except OSError:
            pass
