"""Planet textures: generated in code, built once on first use and written to the cache."""
import os

import numpy as np
from PIL import Image

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scene", "assets")


def wave_noise(h, w, n, fx, fy, seed):
    """Grid-free, horizontally seamless smooth noise: a sum of random waves (0..1)."""
    rng = np.random.default_rng(seed)
    y = np.linspace(-1, 1, h, dtype=np.float32)[:, None]
    th = np.linspace(0, 2 * np.pi, w, endpoint=False, dtype=np.float32)[None, :]
    out = np.zeros((h, w), np.float32)
    for _ in range(n):
        kx = int(rng.integers(fx[0], fx[1] + 1)) * (1 if rng.random() < 0.5 else -1)
        ky = float(rng.uniform(fy[0], fy[1]))
        ph = float(rng.uniform(0, 2 * np.pi))
        out += np.sin(kx * th + ky * y + ph).astype(np.float32)
    out /= np.sqrt(n) * 1.6
    return np.clip(out * 0.5 + 0.5, 0, 1)


def palette(lat, pal):
    ks = np.array([p[0] for p in pal])
    cs = np.array([p[1] for p in pal], np.float32)
    return np.stack([np.interp(lat, ks, cs[:, i]) for i in range(3)], -1)


JUP_PAL = [(-1.0, (200, 170, 140)), (-0.75, (222, 196, 160)), (-0.58, (176, 120, 82)), (-0.45, (236, 214, 178)),
           (-0.30, (196, 132, 86)), (-0.12, (240, 224, 196)), (0.05, (214, 160, 110)), (0.18, (188, 118, 76)),
           (0.33, (238, 218, 186)), (0.52, (202, 146, 100)), (0.68, (230, 206, 172)), (0.85, (180, 140, 110)),
           (1.0, (170, 140, 120))]
SAT_PAL = [(-1.0, (190, 175, 140)), (-0.6, (215, 195, 150)), (-0.35, (232, 214, 170)), (-0.1, (212, 186, 132)),
           (0.1, (240, 222, 178)), (0.35, (220, 196, 145)), (0.6, (236, 218, 174)), (1.0, (196, 180, 145))]


def tex_jupiter(Ht=2048):
    """High resolution (4096x2048) so it stays sharp in close-ups."""
    Wt = Ht * 2
    y = np.linspace(-1, 1, Ht, dtype=np.float32)[:, None]
    th = np.linspace(0, 2 * np.pi, Wt, endpoint=False, dtype=np.float32)[None, :]
    turb = wave_noise(Ht, Wt, 24, (2, 9), (3, 14), 1)
    lat = y + 0.020 * np.sin(3 * th + 9 * y) + 0.010 * np.sin(7 * th - 14 * y + 1) + 0.035 * (turb - 0.5)
    col = palette(lat, JUP_PAL)
    streak = wave_noise(Ht, Wt, 36, (1, 14), (60, 420), 2)       # thin fibres along the bands
    mottle = wave_noise(Ht, Wt, 30, (10, 40), (12, 70), 3)       # cloud clusters
    col *= (0.91 + 0.09 * streak)[..., None]
    col *= (0.95 + 0.05 * mottle)[..., None]
    # Great Red Spot: at x=30%, y=70% of the texture (lower right on the planet)
    xc, yc = 0.30 * Wt, 0.70 * Ht
    rx, ry = 0.10 * Ht, 0.0425 * Ht
    xx = np.arange(Wt, dtype=np.float32)[None, :]
    yy = np.arange(Ht, dtype=np.float32)[:, None]
    dx = (xx - xc + Wt / 2) % Wt - Wt / 2
    e = (dx / rx) ** 2 + ((yy - yc) / ry) ** 2
    ang = np.arctan2((yy - yc) / ry, dx / rx)
    swirl = 0.07 * np.sin(e * 9 + ang * 2) + 0.04 * np.sin(e * 22 - ang * 3)
    halo = (np.clip(1 - np.abs(e - 1.4) / 0.4, 0, 1) * 0.10)[..., None]
    col = col * (1 + halo)
    m = (np.clip((1.12 - e) * 4.0, 0, 1) * 0.93)[..., None]
    spot = np.array([200, 92, 64], np.float32) * (1 + swirl - 0.12 * np.clip(1 - e, 0, 1))[..., None]
    col = col * (1 - m) + spot * m
    return Image.fromarray(col.clip(0, 255).astype(np.uint8))


def tex_earth(Ht=1024):
    Wt = Ht * 2
    y = np.linspace(-1, 1, Ht, dtype=np.float32)[:, None]
    n = 0.7 * wave_noise(Ht, Wt, 40, (1, 7), (1, 8), 11) + 0.3 * wave_noise(Ht, Wt, 40, (6, 20), (6, 24), 12)
    land = np.clip((n - 0.55) * 14, 0, 1)[..., None]
    deep = wave_noise(Ht, Wt, 20, (2, 10), (2, 10), 13)[..., None]
    ocean = np.array([14, 62, 150], np.float32) * (1 - deep) + np.array([34, 104, 196], np.float32) * deep
    veg = wave_noise(Ht, Wt, 30, (3, 14), (3, 16), 14)[..., None]
    land_col = np.array([58, 132, 66], np.float32) * (1 - veg) + np.array([156, 138, 92], np.float32) * veg
    col = land_col * land + ocean * (1 - land)
    ice = np.clip((np.abs(y) - 0.80) * 10, 0, 1)[..., None]
    col = col * (1 - ice) + 238 * ice
    return Image.fromarray(col.clip(0, 255).astype(np.uint8))


def tex_clouds(Ht=1024):
    Wt = Ht * 2
    c = 0.6 * wave_noise(Ht, Wt, 40, (3, 16), (3, 20), 21) + 0.4 * wave_noise(Ht, Wt, 40, (8, 28), (8, 36), 22)
    a = np.clip((c - 0.56) * 4.5, 0, 1) * 0.85
    rgba = np.dstack([np.full((Ht, Wt), 250, np.float32)] * 3 + [a * 255])
    return Image.fromarray(rgba.astype(np.uint8), "RGBA")


def tex_saturn(Ht=512):
    Wt = Ht * 2
    y = np.linspace(-1, 1, Ht, dtype=np.float32)[:, None]
    th = np.linspace(0, 2 * np.pi, Wt, endpoint=False, dtype=np.float32)[None, :]
    lat = y + 0.008 * np.sin(4 * th + 10 * y)
    col = palette(lat, SAT_PAL) * (0.94 + 0.06 * wave_noise(Ht, Wt, 30, (1, 10), (40, 260), 31))[..., None]
    return Image.fromarray(col.clip(0, 255).astype(np.uint8))


def prepare_textures():
    os.makedirs(ASSETS, exist_ok=True)
    for name, fn in [("jupiter", tex_jupiter), ("earth", tex_earth), ("clouds", tex_clouds), ("saturn", tex_saturn)]:
        p = os.path.join(ASSETS, f"{name}.png")
        if not os.path.exists(p):
            fn().save(p)
