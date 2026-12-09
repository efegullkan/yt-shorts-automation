/* =====================================================================
   YT SHORTS AUTOMATION — browser-based scene engine
   Every frame is drawn deterministically from time via window.renderFrame(t).
   The wall clock is never used: the same t always yields the same frame.
   ===================================================================== */
(function () {
  "use strict";
  const W = 1080, H = 1920;
  const PLAN = window.PLAN.scenes;
  const THEME = Object.assign({ brand: "COSMIC SCALE", accent: "#ffd24a", source: "Source: NASA", bg: "space", lang: "en" },
                              window.THEME || {});
  const LOCALE = { tr: "tr-TR", en: "en-US", de: "de-DE" }[THEME.lang] || "tr-TR";
  // ---- design theme (themes.js). Legacy channels: the theme is chosen from the background name.
  const THEMES = window.THEMES || {};
  const THEME_NAME = THEMES[THEME.style] ? THEME.style : ({ space: "space", dark: "night", gradient: "gradient" }[THEME.bg] || "night");
  const T = Object.assign({}, THEMES[THEME_NAME] || THEMES.night || {});
  if (THEME.bg && THEME.style && THEME.bgOverride) T.backPlan = THEME.bg;
  // per-video design (engine/design.py): palette + motif + drawing style; the channel's font and card style are kept
  if (THEME.design) { T.backPlan = "topic"; T.second = THEME.design.second || T.second; }
  // to use the channel accent with transparency: accentA(0.35) -> "rgba(r,g,b,0.35)"
  const ACC = (() => { const h = THEME.accent.replace("#", ""); const f = h.length === 3 ? h.split("").map(c => c + c).join("") : h;
    return [0, 2, 4].map(i => parseInt(f.slice(i, i + 2), 16)); })();
  const accentA = a => `rgba(${ACC[0]},${ACC[1]},${ACC[2]},${a})`;
  const brightness = c => (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) / 255;
  const hsl = c => { const [r, g, b] = c.map(v => v / 255), mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
    let h = 0; if (d) h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return [(h * 60 + 360) % 360, d ? d / (1 - Math.abs(mx + mn - 1)) : 0, (mx + mn) / 2]; };
  const darken = (c, k) => `rgb(${c.map(v => Math.round(v * (1 - k))).join(",")})`;
  // on a light theme a light accent (yellow etc.) is unreadable as text: a darkened version is used for text
  const ACC_TEXT = T.light && brightness(ACC) > 0.55 ? darken(ACC, 0.5) : THEME.accent;
  const ACC_OVER = brightness(ACC) > 0.6 ? "#14121e" : "#ffffff";   // text colour inside an accent-background box
  const COLORS = { white: "var(--text)", yellow: THEME.accent, accText: ACC_TEXT, onAccent: ACC_OVER, orange: "#ec9854",
                   blue: "var(--second)", gray: "var(--text2)", dark: "rgba(10,14,32,0.88)" };
  const BRAND = THEME.brand, SOURCE = THEME.source;
  const TRANSITION = 0.3;          // scene transition (s)
  const LAYOUT_Y = 56;            // the content block is shifted towards the middle of the screen (so the bottom half isn't empty)
  (function applyTheme() {
    const v = x => String(x).replace(/ACCENT_A(\d\d)/g, (_, n) => accentA(+n / 100)).replace(/ACCENT/g, THEME.accent);
    const st = document.getElementById("stage").style;
    const setting = {
      "--text": T.text, "--text2": T.text2, "--accent": THEME.accent, "--accent-text": ACC_TEXT, "--accent-over": ACC_OVER,
      "--second": T.second, "--card": v(T.card), "--card-edge": v(T.cardEdge), "--card-shadow": v(T.cardShadow),
      "--card-blurry": T.cardBlurry, "--corner": T.corner + "px", "--thin": T.thin, "--thin2": T.thin2,
      "--text-shadow": T.textShadow, "--vignette": T.vignette, "--f-title": T.fTitle, "--f-body": T.fBody,
      "--title-weight": T.titleWeight, "--title-interval": T.titleInterval, "--title-letter": T.largeLetter ? "uppercase" : "none",
      "--subtitle-background": T.light ? "#fffdf8" : "rgba(8,10,20,.82)", "--subtitle-edge": T.light ? "4px solid #1d1b16" : "2px solid rgba(255,255,255,.14)",
      "--subtitle-shadow": T.light ? "8px 8px 0 #1d1b16" : "0 16px 40px rgba(0,0,0,.45)", "--subtitle-text": T.light ? "#1d1b16" : "#ffffff",
    };
    for (const k in setting) st.setProperty(k, setting[k]);
    document.documentElement.lang = THEME.lang || "en";      // so that i→İ is correct in upper case
    document.getElementById("stage").style.background = THEME.design
      ? (T.light ? THEME.design.light_background[1] : THEME.design.background[2]) : (T.light ? "#f3ede2" : "#090c1c");
  })();
  // seed derived from the channel name: channels sharing a theme get differently placed motifs
  const SEED = [...(BRAND || "x")].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);

  // ---------------------------------------------------------------- helpers
  const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
  const prog = (t, a, b) => clamp((t - a) / (b - a));
  const outCubic = x => 1 - Math.pow(1 - x, 3);
  const inOut = x => x * x * (3 - 2 * x);
  const outBack = (x, s = 1.7) => { x -= 1; return 1 + (s + 1) * x * x * x + s * x * x; };
  const lerp = (a, b, x) => a + (b - a) * x;
  const pop = (t, t0, dur = 0.35) => [Math.max(0, outBack(prog(t, t0, t0 + dur))), prog(t, t0, t0 + 0.08)];
  const el = (parent, cls, css) => { const e = document.createElement("div"); if (cls) e.className = cls;
    if (css) Object.assign(e.style, css); parent.appendChild(e); return e; };
  const SVGNS = "http://www.w3.org/2000/svg";
  const sv = (parent, tag, attrs) => { const e = document.createElementNS(SVGNS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]); parent.appendChild(e); return e; };
  function rng(seed) { let s = seed >>> 0; return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; }
  const fmt = n => Math.floor(n).toLocaleString("tr-TR");
  const fmtNum = (n, dec = 0) => Number(n).toLocaleString(LOCALE, { minimumFractionDigits: dec, maximumFractionDigits: dec });
  // Picks decimals by value: 0.045 -> "0.045", 99.86 -> "99.86", 1300000 -> "1,300,000" (separators follow the channel language)
  const fmtSmart = (n, ref) => {
    const r = Math.abs(ref === undefined ? n : ref);
    if (Number.isInteger(ref === undefined ? n : ref)) return Number(Math.round(n)).toLocaleString(LOCALE);
    if (r < 1) return Number(n).toLocaleString(LOCALE, { maximumSignificantDigits: 2 });
    return Number(n).toLocaleString(LOCALE, { maximumFractionDigits: r < 100 ? 2 : 1 });
  };
  // Percent by language: tr "%99,86", de "99,86 %", en "99.86%"
  const fmtPct = (v, ref) => {
    const r = Math.abs(ref === undefined ? v : ref);
    const o = Number.isInteger(ref === undefined ? v : ref) ? { maximumFractionDigits: 0 }
      : r < 1 ? { maximumSignificantDigits: 2 } : { maximumFractionDigits: 2 };
    return new Intl.NumberFormat(LOCALE, { style: "percent", ...o }).format(v / 100);
  };
  // Fits text into its box: wraps lines first, shrinks the font if it still doesn't fit (essential for AI-written text)
  function fitText(e, maxW, maxH, minSize = 22) {
    let size = parseFloat(e.style.fontSize) || 60;
    e.style.maxWidth = maxW + "px";
    for (let i = 0; i < 40; i++) {
      const tooWide = e.scrollWidth > maxW + 1;
      const tooTall = maxH && e.scrollHeight > maxH + 1;
      if ((!tooWide && !tooTall) || size <= minSize) break;
      size *= 0.94; e.style.fontSize = size + "px";
    }
    return size;
  }

  // ---------------------------------------------------------------- text
  function Txt(parent, text, o = {}) {
    const e = el(parent, "abs txt");
    e.textContent = text;
    e.style.fontSize = (o.size || 80) + "px";
    e.style.fontWeight = o.w || 900;
    e.style.color = o.color || COLORS.white;
    if ((o.w || 900) >= 800) e.classList.add("head"); else e.classList.add("body");
    e.style.textShadow = o.glow && T.glow ? `0 0 40px ${o.glow}, var(--text-shadow)` : "var(--text-shadow)";
    if (o.stroke) { e.style.webkitTextStroke = o.stroke + "px #000"; e.style.paintOrder = "stroke fill"; }
    const a = o.anchor || "mm";
    const tr = a === "lm" ? "translate(0,-50%)" : a === "rm" ? "translate(-100%,-50%)" : "translate(-50%,-50%)";
    e.style.transformOrigin = a === "lm" ? "0 50%" : a === "rm" ? "100% 50%" : "50% 50%";
    let shown = true;
    return {
      el: e,
      set(x, y, s = 1, op = 1) {
        if (op <= 0.01 || s <= 0.03) { if (shown) { e.style.display = "none"; shown = false; } return; }
        if (!shown) { e.style.display = "block"; shown = true; }
        e.style.opacity = op;
        e.style.transform = `translate(${x}px,${y}px) ${tr} scale(${s})`;
      },
      text(v) { if (e.textContent !== v) e.textContent = v; },
      color(c) { e.style.color = c; },
    };
  }

  function Pill(parent, text, o = {}) {
    const e = el(parent, "pill head");
    e.textContent = text;
    Object.assign(e.style, { fontSize: (o.size || 48) + "px", fontWeight: o.w || 900, color: o.color || COLORS.white,
      background: o.bg || COLORS.dark, padding: `0 ${o.padX || 44}px`, height: (o.h || 110) + "px",
      border: o.border || "none", boxShadow: o.shadow || "0 18px 50px rgba(0,0,0,.45)",
      backdropFilter: o.blur ? "blur(14px)" : "none" });
    return {
      set(x, y, s = 1, op = 1) {
        if (op <= 0.01 || s <= 0.03) { e.style.display = "none"; return; }
        e.style.display = "flex"; e.style.opacity = op;
        e.style.transform = `translate(${x}px,${y}px) translate(-50%,-50%) scale(${s})`;
      },
    };
  }

  // ---------------------------------------------------------------- planets
  const TEX = { jupiter: "assets/jupiter.png", earth: "assets/earth.png", saturn: "assets/saturn.png",
                clouds: "assets/clouds.png" };
  const GLOW = { jupiter: "236,160,90", earth: "90,160,255", saturn: "230,205,150" };
  const SHADE =
    "radial-gradient(circle at 34% 28%, rgba(255,255,255,.28) 0%, rgba(255,255,255,0) 32%)," +
    "radial-gradient(circle at 38% 34%, rgba(0,0,0,0) 46%, rgba(0,0,0,.42) 72%, rgba(0,0,0,.88) 100%)";

  const hexRgb = h => { const f = h.replace("#", ""); return [0, 2, 4].map(i => parseInt(f.slice(i, i + 2), 16)).join(","); };
  function Planet(parent, kind, opts = {}) {
    const glow = opts.glow !== false;
    const isColor = !TEX[kind];                       // a plain coloured sphere if there is no texture
    const gc = isColor ? hexRgb(opts.color || "#8fb4ff") : GLOW[kind];
    const halo = glow ? el(parent, "abs", { borderRadius: "50%",
      background: `radial-gradient(circle closest-side, rgba(${gc},.42) 60%, rgba(${gc},.14) 76%, rgba(${gc},0) 100%)` }) : null;
    const p = el(parent, "planet");
    const tex = el(p, "tex", isColor
      ? { background: `radial-gradient(circle at 38% 32%, rgba(255,255,255,.55), rgba(${gc},1) 38%, rgba(${gc},1) 62%, rgba(0,0,0,.35) 100%)` }
      : { backgroundImage: `url(${TEX[kind]})` });
    let cl = null;
    if (kind === "earth") cl = el(p, "cl", { backgroundImage: `url(${TEX.clouds})`, opacity: 0.9 });
    const sh = el(p, "sh", { background: SHADE });
    if (kind === "earth") sh.style.boxShadow = "inset 0 0 0 0 transparent";
    let shown = true;
    return {
      set(x, y, size, op = 1, rot = 0) {
        if (size < 2 || op <= 0.01) {
          if (shown) { p.style.display = "none"; if (halo) halo.style.display = "none"; shown = false; }
          return;
        }
        if (!shown) { p.style.display = "block"; if (halo) halo.style.display = "block"; shown = true; }
        p.style.width = p.style.height = size + "px";
        p.style.opacity = op;
        p.style.transform = `translate(${x - size / 2}px,${y - size / 2}px)`;
        if (!isColor) tex.style.backgroundPositionX = (-rot * size * 2) + "px";
        if (cl) cl.style.backgroundPositionX = (-rot * 1.35 * size * 2) + "px";
        if (halo) {
          const g = size * 1.32;
          halo.style.width = halo.style.height = g + "px";
          halo.style.opacity = op;
          halo.style.transform = `translate(${x - g / 2}px,${y - g / 2}px)`;
        }
        if (kind === "earth") sh.style.boxShadow = `inset 0 0 ${size * 0.08}px ${size * 0.015}px rgba(140,200,255,.8)`;
      },
    };
  }

  function Saturn(parent) {
    const P = 400;                                  // design size
    const wrap = el(parent, "abs", { width: P * 2.4 + "px", height: P * 2.4 + "px", transformOrigin: "50% 50%" });
    const mkRings = (front) => {
      const s = sv(wrap, "svg", { width: P * 2.4, height: P * 2.4, viewBox: `${-P * 1.2} ${-P * 1.2} ${P * 2.4} ${P * 2.4}`,
                                  style: "position:absolute;left:0;top:0" });
      if (front) {
        const d = sv(s, "defs", {});
        const cp = sv(d, "clipPath", { id: "ringfront" });
        sv(cp, "rect", { x: -P * 1.3, y: 0, width: P * 2.6, height: P * 1.3 });
      }
      const g = sv(s, "g", front ? { "clip-path": "url(#ringfront)" } : {});
      const g2 = sv(g, "g", { transform: "scale(1,0.30)" });
      const bands = [[1.22, 1.32, "rgba(172,152,122,.55)"], [1.32, 1.52, "rgba(206,186,150,.82)"],
                     [1.52, 1.81, "rgba(236,218,178,.96)"], [1.86, 2.05, "rgba(226,206,166,.92)"],
                     [2.05, 2.20, "rgba(196,178,140,.75)"]];
      for (const [a, b, c] of bands) {
        const r = (a + b) / 2 * P / 2, w = (b - a) * P / 2;
        sv(g2, "circle", { cx: 0, cy: 0, r, fill: "none", stroke: c, "stroke-width": w });
      }
      return s;
    };
    mkRings(false);
    const pl = el(wrap, "abs", { left: P * 0.7 + "px", top: P * 0.7 + "px", width: P + "px", height: P + "px" });
    const planet = Planet(pl, "saturn");
    planet.set(P / 2, P / 2, P, 1, 0.1);
    mkRings(true);
    return {
      set(x, y, size, op = 1, rot = 0) {
        if (size < 2 || op <= 0.01) { wrap.style.display = "none"; return; }
        wrap.style.display = "block"; wrap.style.opacity = op;
        const k = size / P;
        wrap.style.transform = `translate(${x - P * 1.2}px,${y - P * 1.2}px) scale(${k}) rotate(-14deg)`;
        planet.set(P / 2, P / 2, P, 1, 0.1 + rot);
      },
    };
  }

  // ---------------------------------------------------------------- background
  function buildBackground() {
    const ap = T.backPlan || "dark";
    if (ap === "topic" && window.ENGINE && window.ENGINE.topicBackground) return window.ENGINE.topicBackground();
    const constructive = { dark: buildFlatBackground, gradient: buildFlatBackground, paper: buildPaper, neon: buildNeon,
                     pop: buildPop, news: buildNews, lux: buildLux }[ap];
    if (constructive) return constructive(ap);
    const c = document.getElementById("bgcanvas"), g = c.getContext("2d");
    g.fillStyle = "#090c1c"; g.fillRect(0, 0, c.width, c.height);
    const r = rng(7);
    for (let i = 0; i < 1400; i++) {
      const x = r() * c.width, y = r() * c.height, b = r();
      const v = Math.floor(80 + 175 * b * b);
      g.fillStyle = `rgb(${v},${v},${Math.min(255, v + 25)})`;
      g.beginPath(); g.arc(x, y, b > 0.97 ? 1.8 : 0.9, 0, Math.PI * 2); g.fill();
    }
    const tw = document.getElementById("twinkle"), r2 = rng(99), stars = [];
    for (let i = 0; i < 55; i++) {
      const s = 3 + r2() * 5;
      const d = el(tw, "abs", { width: s + "px", height: s + "px", borderRadius: "50%",
        background: "radial-gradient(circle, #fff 0%, rgba(200,220,255,.6) 35%, rgba(200,220,255,0) 70%)",
        transform: `translate(${r2() * W}px,${r2() * H}px)` });
      stars.push([d, 0.6 + r2() * 1.8, r2() * 6.28]);
    }
    return gt => {
      c.style.transform = `translateY(${-(300 - gt * 6)}px)`;
      for (const [d, f, ph] of stars) d.style.opacity = 0.25 + 0.75 * Math.abs(Math.sin(gt * f + ph));
    };
  }

  // For non-space channels: soft colour blobs drifting slowly over a dark background + a thin grid
  function buildFlatBackground(kind) {
    document.getElementById("nebula").style.display = "none";
    document.getElementById("twinkle").style.display = "none";
    const c = document.getElementById("bgcanvas");
    c.style.display = "none";
    const bg = document.getElementById("bg");
    const base = kind === "gradient"
      ? `linear-gradient(160deg, ${accentA(.38)} 0%, #121633 45%, #07080f 100%)`
      : "linear-gradient(180deg, #0d1020 0%, #080a12 100%)";
    bg.style.background = base;
    const grid = el(bg, "layer", { opacity: kind === "dark" ? 0.5 : 0.25,
      backgroundImage: "linear-gradient(rgba(255,255,255,.035) 2px, transparent 2px), linear-gradient(90deg, rgba(255,255,255,.035) 2px, transparent 2px)",
      backgroundSize: "90px 90px" });
    const blobs = [[accentA(kind === "gradient" ? .45 : .28), 760, 0.25, 0.22], ["rgba(90,169,255,.22)", 680, 0.8, 0.7],
                   ["rgba(167,139,250,.18)", 600, 0.2, 0.85]].map(([col, s, x, y]) => {
      const b = el(bg, "abs", { width: s + "px", height: s + "px", borderRadius: "50%",
        background: `radial-gradient(circle, ${col} 0%, rgba(0,0,0,0) 70%)` });
      return [b, s, x, y];
    });
    return gt => {
      grid.style.transform = `translateY(${(gt * 12) % 90}px)`;
      blobs.forEach(([b, s, x, y], i) => {
        const px = x * W + Math.sin(gt * 0.25 + i * 2) * 120 - s / 2;
        const py = y * H + Math.cos(gt * 0.2 + i * 1.3) * 140 - s / 2;
        b.style.transform = `translate(${px}px,${py}px)`;
      });
    };
  }

  function plainBackground() {
    for (const id of ["nebula", "twinkle", "bgcanvas"]) document.getElementById(id).style.display = "none";
    return document.getElementById("bg");
  }
  function noise(bg, alfa, dark) {           // thin film/paper texture (fixed pattern, played frame by frame)
    const c = document.createElement("canvas"); c.width = 540; c.height = 960;
    const g = c.getContext("2d"), r = rng(SEED + 3), im = g.createImageData(540, 960);
    for (let i = 0; i < im.data.length; i += 4) {
      const v = r() * 255; im.data[i] = im.data[i + 1] = im.data[i + 2] = dark ? 0 : v; im.data[i + 3] = r() * 255 * alfa;
    }
    g.putImageData(im, 0, 0);
    const d = el(bg, "layer", { backgroundImage: `url(${c.toDataURL()})`, backgroundSize: "540px 960px", opacity: 1 });
    return d;
  }
  const svgEl = (parent, html, css) => { const d = el(parent, "abs", css); d.innerHTML = html; return d; };

  // Paper: cream background, dot grid, slowly drifting hand-drawn motifs
  function buildPaper() {
    const bg = plainBackground();
    bg.style.background = "radial-gradient(ellipse 90% 70% at 50% 40%, #f8f3ea 0%, #efe7d9 100%)";
    el(bg, "layer", { backgroundImage: "radial-gradient(rgba(29,27,22,.16) 2.2px, transparent 2.6px)", backgroundSize: "44px 44px",
                      backgroundPosition: "22px 22px" });
    noise(bg, 0.07, true);
    const r = rng(SEED), ink = "#1d1b16", acc = THEME.accent, two = T.second;
    const shapes = [
      c => `<svg width="150" height="150" viewBox="0 0 150 150"><circle cx="75" cy="75" r="58" fill="none" stroke="${c}" stroke-width="9" stroke-dasharray="300 70" stroke-linecap="round"/></svg>`,
      c => `<svg width="170" height="70" viewBox="0 0 170 70"><path d="M8 40 Q 36 8 64 38 T 120 38 T 162 30" fill="none" stroke="${c}" stroke-width="10" stroke-linecap="round"/></svg>`,
      c => `<svg width="110" height="110" viewBox="0 0 110 110"><path d="M55 8 L64 44 L102 55 L64 66 L55 102 L46 66 L8 55 L46 44 Z" fill="${c}"/></svg>`,
      c => `<svg width="96" height="96" viewBox="0 0 96 96"><path d="M48 10 V86 M10 48 H86" stroke="${c}" stroke-width="12" stroke-linecap="round"/></svg>`,
      c => `<svg width="140" height="120" viewBox="0 0 140 120"><path d="M14 100 L70 14 L126 100 Z" fill="none" stroke="${c}" stroke-width="9" stroke-linejoin="round"/></svg>`,
    ];
    // motifs at the edges (not over the content): left/right strips and the bottom area
    const places = [[60, 300], [1030, 470], [40, 1080], [1040, 1250], [140, 1560], [930, 1640], [520, 1790], [1045, 860], [35, 700]];
    const items = places.map(([x, y], i) => {
      const color = [acc, ink, two][Math.floor(r() * 3)];
      const d = svgEl(bg, shapes[Math.floor(r() * shapes.length)](color), { opacity: 0.28 + r() * 0.22 });
      return [d, x + (r() - 0.5) * 60, y + (r() - 0.5) * 80, r() * 6.28, 0.6 + r() * 0.5, (r() - 0.5) * 40];
    });
    return gt => items.forEach(([d, x, y, ph, sp, rot0]) => {
      d.style.transform = `translate(${x - 70}px,${y - 60 + 14 * Math.sin(gt * sp + ph)}px) rotate(${rot0 + 8 * Math.sin(gt * 0.4 + ph)}deg)`;
    });
  }

  // Neon: pitch-black background, perspective grid flowing towards the horizon, glowing horizon, floating particles
  function buildNeon() {
    const bg = plainBackground();
    bg.style.background = `radial-gradient(ellipse 80% 40% at 50% 100%, ${accentA(.30)} 0%, rgba(0,0,0,0) 70%), linear-gradient(180deg, #07030f 0%, #0b0518 60%, #120726 100%)`;
    const ZH = 540;                                    // ground height: starts below the subtitles
    const c = document.createElement("canvas"); c.width = W; c.height = ZH;
    Object.assign(c.style, { position: "absolute", left: 0, top: (H - ZH) + "px" });
    bg.appendChild(c);
    const g = c.getContext("2d");
    const upper = el(bg, "layer", { backgroundImage: `linear-gradient(${accentA(.06)} 2px, transparent 2px), linear-gradient(90deg, ${accentA(.06)} 2px, transparent 2px)`,
      backgroundSize: "120px 120px", maskImage: "linear-gradient(180deg, #000 0%, transparent 55%)", webkitMaskImage: "linear-gradient(180deg, #000 0%, transparent 55%)" });
    const r = rng(SEED), part = [];
    for (let i = 0; i < 46; i++) {
      const s = 3 + r() * 6, color = r() < 0.5 ? THEME.accent : T.second;
      const d = el(bg, "abs", { width: s + "px", height: s + "px", borderRadius: "50%", background: color, boxShadow: `0 0 ${s * 3}px ${color}` });
      part.push([d, r() * W, r() * H, 10 + r() * 40, r() * 6.28]);
    }
    return gt => {
      g.clearRect(0, 0, W, ZH);
      g.lineWidth = 3;
      const horizon = 40, cx = W / 2;
      for (let i = -14; i <= 14; i++) {                        // vertical lines running to the horizon
        g.strokeStyle = accentA(0.55); g.beginPath(); g.moveTo(cx + i * 22, horizon); g.lineTo(cx + i * 260, ZH); g.stroke();
      }
      const rec = (gt * 0.55) % 1;
      for (let k = 0; k < 14; k++) {                            // horizontal lines flowing forwards
        const z = (k + rec) / 14, y = horizon + (ZH - horizon) * z * z;
        g.strokeStyle = accentA(0.15 + 0.6 * z); g.beginPath(); g.moveTo(0, y); g.lineTo(W, y); g.stroke();
      }
      const grd = g.createLinearGradient(0, 0, 0, 120); grd.addColorStop(0, accentA(.0)); grd.addColorStop(0.35, accentA(.85)); grd.addColorStop(1, accentA(0));
      g.fillStyle = grd; g.fillRect(0, horizon - 30, W, 70);
      upper.style.transform = `translateY(${(gt * 20) % 120}px)`;
      for (const [d, x, y, v, ph] of part) {
        const yy = ((y - gt * v) % H + H) % H;
        d.style.transform = `translate(${x + 20 * Math.sin(gt * 0.7 + ph)}px,${yy}px)`;
        d.style.opacity = 0.35 + 0.65 * Math.abs(Math.sin(gt * 1.3 + ph));
      }
    };
  }

  // Pop: deep shade of the accent colour, sliding diagonal stripes, big colour blobs, halftone dots
  function buildPop() {
    const bg = plainBackground();
    // background: deep shade of the accent's COMPLEMENTARY colour → the accent (yellow etc.) pops on top instead of turning muddy
    const [hh] = hsl(ACC), tone = (hh + 180) % 360;
    bg.style.background = `linear-gradient(165deg, hsl(${tone},78%,38%) 0%, hsl(${(tone + 18) % 360},80%,24%) 55%, hsl(${(tone + 30) % 360},85%,13%) 100%)`;
    const strip = el(bg, "abs", { left: "-600px", top: "-600px", width: (W + 1200) + "px", height: (H + 1200) + "px",
      backgroundImage: "repeating-linear-gradient(135deg, rgba(255,255,255,.055) 0 60px, transparent 60px 150px)" });
    const point = el(bg, "layer", { backgroundImage: "radial-gradient(rgba(0,0,0,.28) 3px, transparent 3.5px)", backgroundSize: "26px 26px",
      maskImage: "linear-gradient(200deg, transparent 40%, #000 100%)", webkitMaskImage: "linear-gradient(200deg, transparent 40%, #000 100%)" });
    void point;
    const r = rng(SEED);
    const blotches = [[accentA(.55), 700], ["rgba(255,255,255,.16)", 520], ["rgba(0,0,0,.35)", 640]].map(([col, sz]) => {
      const b = el(bg, "abs", { width: sz + "px", height: sz + "px", borderRadius: "50%", background: `radial-gradient(circle, ${col} 0%, rgba(0,0,0,0) 68%)` });
      return [b, sz, r() * W, r() * H, r() * 6.28];
    });
    return gt => {
      strip.style.transform = `translate(${(gt * 40) % 212}px,0)`;
      blotches.forEach(([b, sz, x, y, ph]) => {
        b.style.transform = `translate(${x - sz / 2 + 160 * Math.sin(gt * 0.3 + ph)}px,${y - sz / 2 + 180 * Math.cos(gt * 0.25 + ph)}px)`;
      });
    };
  }

  // News: navy studio, light sweep, dotted map texture, red stripe and a scrolling lower third
  function buildNews() {
    const bg = plainBackground();
    bg.style.background = "linear-gradient(180deg, #0c1430 0%, #070b1c 60%, #05070f 100%)";
    el(bg, "layer", { backgroundImage: "radial-gradient(rgba(140,170,255,.12) 2px, transparent 2.5px)", backgroundSize: "30px 30px",
      maskImage: "radial-gradient(ellipse 70% 40% at 50% 45%, #000 0%, transparent 100%)", webkitMaskImage: "radial-gradient(ellipse 70% 40% at 50% 45%, #000 0%, transparent 100%)" });
    const sweep = el(bg, "abs", { width: "500px", height: (H * 1.6) + "px", top: (-H * 0.3) + "px",
      background: "linear-gradient(90deg, rgba(255,255,255,0), rgba(140,170,255,.10), rgba(255,255,255,0))" });
    el(bg, "abs", { width: W + "px", height: "8px", top: "250px", background: `linear-gradient(90deg, ${T.second} 0 35%, rgba(255,255,255,.25) 35% 100%)` });
    const band = el(bg, "abs", { top: (H - 210) + "px", height: "74px", width: "4000px", background: T.second, color: "#fff",
      display: "flex", alignItems: "center", whiteSpace: "nowrap", fontSize: "34px", fontWeight: 800, letterSpacing: "0.06em" });
    band.className = "abs head";
    band.textContent = Array(16).fill(`${BRAND}  •  `).join("");
    return gt => {
      sweep.style.transform = `translateX(${-600 + ((gt * 160) % (W + 1200))}px) rotate(14deg)`;
      band.style.transform = `translateX(${-((gt * 90) % 900)}px)`;
    };
  }

  // Luxury: black background, film grain, slow golden light, thin frame lines
  function buildLux() {
    const bg = plainBackground();
    bg.style.background = "radial-gradient(ellipse 80% 60% at 50% 35%, #1a1712 0%, #0b0a08 70%)";
    const shine = el(bg, "abs", { width: "1100px", height: "1100px", borderRadius: "50%",
      background: `radial-gradient(circle, ${T.second}33 0%, rgba(0,0,0,0) 65%)` });
    el(bg, "abs", { left: "44px", top: "44px", width: (W - 88) + "px", height: (H - 88) + "px", border: "1.5px solid rgba(200,169,106,.28)" });
    el(bg, "abs", { left: "60px", top: "60px", width: (W - 120) + "px", height: (H - 120) + "px", border: "1px solid rgba(200,169,106,.12)" });
    const grain = noise(bg, 0.10, false);
    return gt => {
      shine.style.transform = `translate(${-10 + 180 * Math.sin(gt * 0.18)}px,${120 + 160 * Math.cos(gt * 0.14)}px)`;
      grain.style.backgroundPosition = `${Math.floor(gt * 24) * 97 % 540}px ${Math.floor(gt * 24) * 61 % 960}px`;
    };
  }

  // ---------------------------------------------------------------- real photos (stock images)
  const PHOTOGRAPHIC = new Set(["photo_hero", "photo_card", "photo_split", "period_art"]);
  const UPLOADED = [];
  const DRAWN = new Set(["illus_hero", "anatomy", "size_compare", "map_focus", "depth_scale", "icon_stats", "speed_race", "mechanism",
                           "type_punch", "price_rise", "purchasing_power", "line_chart", "process_flow",
                           "crowd_scene", "handoff_chain", "boom_bust", "route_map",
                           "scoreboard", "penalty_shootout", "pitch_play", "map_story", "flight_profile", "case_file"]);    // all of them are decoded before init finishes (no empty image on the first frame)
  const OWN_WORLD = new Set(["illus_hero", "anatomy", "size_compare", "map_focus", "depth_scale", "mechanism", "speed_race",
                                 "crowd_scene", "handoff_chain", "boom_bust", "route_map",
                                 "scoreboard", "penalty_shootout", "pitch_play", "map_story", "flight_profile", "case_file"]);
  // Real video footage: the Python side splits the clip into JPEG frames by scene duration (media.video_frames);
  // here the right frame file is loaded on every frame and renderFrame waits until it is decoded (no image drift).
  const VIDEOS = {};
  for (const sc of PLAN) for (const m of sc.media || []) if (m && m.url && m.video && m.video.pattern) VIDEOS[m.url] = m.video;
  const PENDING = [];
  function Photo(parent, url, css = {}, filter = "") {
    const kap = el(parent, "abs", Object.assign({ overflow: "hidden" }, css));
    const im = document.createElement("img");
    const vid = VIDEOS[url] || null;
    let lastFrame = -1;
    Object.assign(im.style, { position: "absolute", left: "-4%", top: "-4%", width: "108%", height: "108%", objectFit: "cover",
                              transformOrigin: "50% 50%", filter: filter });
    im.src = url; kap.appendChild(im);
    UPLOADED.push(im.decode().catch(() => {}));
    return {
      kap, im,
      // Ken Burns: slow zoom/pan; the mode varies per scene, always smooth and continuous
      kb(t, d, mod = 0, power = 1) {
        if (vid) {
          // ping-pong loop: if the clip is shorter than the scene it continues by playing backwards (no jump)
          const n = Math.max(1, vid.n | 0), i = Math.max(0, Math.floor(t * (vid.fps || 30)));
          const loop = Math.max(1, 2 * n - 2), j = n <= 1 ? 0 : i % loop, k = j < n ? j : loop - j;
          if (k !== lastFrame) {
            lastFrame = k;
            im.src = vid.pattern.replace("%04d", String(k + 1).padStart(4, "0"));
            PENDING.push(im.decode().catch(() => {}));
          }
          power *= 0.35;                                   // on live footage a gentle camera move is enough
        }
        const e = inOut(clamp(t / Math.max(1, d + 0.5)));
        const m = mod % 3;
        const sc = m === 0 ? 1 + 0.10 * power * e : m === 1 ? 1.10 * power + (1 - power) - 0.08 * power * e : 1.04 + 0.06 * power * e;
        const x = m === 0 ? (-1.5 + 3 * e) * power : m === 1 ? 0 : (1.5 - 3 * e) * power;
        const y = m === 1 ? (1.5 - 3 * e) * power : m === 2 ? (-1 + 2 * e) * power : 0;
        im.style.transform = `scale(${sc}) translate(${x}%,${y}%)`;
      },
    };
  }
  // darkened photo placed behind data templates (shows the scene topic without overpowering the text)
  // sharp: the subject must be clear in the opening scene (when the viewer hears "this fish" they should see the fish); the text area is darkened
  function PhotoBack(root, url, sharp) {
    const f = Photo(root, url, { left: "0px", top: "0px", width: W + "px", height: H + "px" },
                   sharp ? "saturate(1.08) contrast(1.04)"
                          : T.light ? "saturate(0.9) blur(1.5px)" : "saturate(1.05) blur(2px)");
    el(root, "layer", { background: sharp
      ? (T.light
        ? "linear-gradient(180deg, rgba(243,237,226,.10) 0%, rgba(243,237,226,.55) 22%, rgba(243,237,226,.60) 45%, rgba(243,237,226,.08) 70%, rgba(243,237,226,.35) 100%)"
        : "linear-gradient(180deg, rgba(6,8,13,.15) 0%, rgba(6,8,13,.62) 22%, rgba(6,8,13,.66) 45%, rgba(6,8,13,.10) 70%, rgba(6,8,13,.45) 100%)")
      : T.light
      ? "linear-gradient(180deg, rgba(243,237,226,.78) 0%, rgba(243,237,226,.88) 60%, rgba(243,237,226,.94) 100%)"
      : "linear-gradient(180deg, rgba(6,8,13,.42) 0%, rgba(6,8,13,.62) 55%, rgba(6,8,13,.82) 100%)" });
    return f;
  }

  // ---------------------------------------------------------------- scenes
  const JROT = gt => -0.03 + gt * 0.003;     // Jupiter's slow rotation (the spot stays visible)
  const SCENES = {};

  SCENES.hook = (root) => {
    const J = Planet(root, "jupiter");
    const l1 = Txt(root, "INSIDE JUPITER", { size: 86, stroke: 5 });
    const l2 = Txt(root, "HOW MANY EARTHS", { size: 156, color: COLORS.yellow, stroke: 6, glow: accentA(.35) });
    const l3 = Txt(root, "FIT INSIDE?", { size: 156, stroke: 6 });
    const flash = el(root, "layer", { background: "#fff" });
    return (t, d, gt) => {
      let ox = 0, oy = 0;
      if (t < 0.4) { const a = 18 * (1 - t / 0.4); ox = a * Math.sin(t * 90); oy = a * Math.cos(t * 77); }
      const cy = lerp(2330, 2080, outCubic(prog(t, 0, 1.4))) - 20 * prog(t, 1.4, 3.0);
      J.set(540 + ox, cy + oy, 1500, 1, JROT(gt));
      l1.set(540 + ox, 560 + oy, ...pop(t, -0.30));
      l2.set(540 + ox, 725 + oy, ...pop(t, -0.12));
      l3.set(540 + ox, 890 + oy, ...pop(t, 0.12));
      flash.style.opacity = 0;   // the first frame may be the cover: no flash, only a shake
    };
  };

  const ROW_X0 = 540 - 935 / 2 + 42.5;
  SCENES.diameter = (root) => {
    const J = Planet(root, "jupiter");
    const E = Planet(root, "earth");
    const row = []; for (let i = 0; i < 10; i++) row.push(Planet(root, "earth", { glow: false }));
    const lbl = Txt(root, "EARTH", { size: 60, w: 700 });
    const title = Txt(root, "LET'S LINE THEM UP", { size: 74 });
    const cap = Txt(root, "DIAMETER", { size: 54, w: 600, color: COLORS.gray });
    const cnt = Txt(root, "1×", { size: 132, color: COLORS.yellow, glow: accentA(.35) });
    return (t, d, gt) => {
      const cy = 930;
      J.set(540, cy, 952 * outCubic(prog(t, 1.2, 2.3)), prog(t, 1.2, 1.5), JROT(gt));
      const m = outCubic(prog(t, 1.0, 2.0));
      const ed = lerp(300 * outBack(prog(t, 0, 0.5)), 85, m);
      E.set(lerp(540, ROW_X0, m), cy, ed, 1, gt * 0.01);
      lbl.set(540, cy + 200, 1, prog(t, 0.2, 0.45) * (1 - prog(t, 0.9, 1.15)));
      const [s0, o0] = pop(t, 0.1);
      title.set(540, 340, s0, o0 * (1 - prog(t, 1.9, 2.2)));
      let shown = 1, last = null;
      for (let i = 1; i <= 10; i++) {
        const ti = 2.5 + 0.2 * (i - 1);
        if (t >= ti) { shown = i + 1; last = ti; }
        row[i - 1].set(ROW_X0 + 85 * i, cy, 85 * outBack(prog(t, ti, ti + 0.25)), 1, gt * 0.01 + i * 0.07);
      }
      cap.set(540, 255, 1, prog(t, 2.3, 2.5));
      cnt.text(`${shown} LAYER`);
      const bump = last !== null ? 1 + 0.12 * (1 - prog(t, last, last + 0.18)) : 1;
      cnt.set(540, 365, bump, prog(t, 2.3, 2.5));
    };
  };

  function volumeDots() {
    const cx = 540, cy = 940, R = 438; let pitch = 21, pts;
    for (;;) {
      pts = []; const n = Math.floor(R / pitch) + 1;
      for (let j = -n; j <= n; j++) for (let i = -n; i <= n; i++) {
        const x = cx + i * pitch + (j % 2 ? pitch / 2 : 0), y = cy + j * pitch * 0.92;
        if ((x - cx) ** 2 + (y - cy) ** 2 <= R * R) pts.push([x, y]);
      }
      if (pts.length >= 1321) break; pitch -= 0.5;
    }
    pts.sort((a, b) => (b[1] - a[1]) || (a[0] - b[0]));
    return pts.slice(0, 1321);
  }
  const volValue = t => 1321 * outCubic(prog(t, 0.5, 4.3));

  SCENES.volume = (root) => {
    const J = Planet(root, "jupiter");
    const ring = el(root, "abs", { width: "900px", height: "900px", borderRadius: "50%",
      border: "3px solid rgba(255,255,255,.28)", transform: "translate(90px,490px)" });
    const cv = document.createElement("canvas"); cv.width = W; cv.height = H; cv.className = "abs";
    root.appendChild(cv); const g = cv.getContext("2d");
    const dots = volumeDots();
    const cap = Txt(root, "VOLUME", { size: 54, w: 600, color: COLORS.gray });
    const cnt = Txt(root, "0", { size: 156, color: COLORS.yellow, glow: accentA(.35) });
    const badge = Pill(root, "1,321 EARTHS!", { size: 74, h: 128, padX: 56, blur: true,
      border: "2px solid rgba(255,255,255,.25)" });
    return (t, d, gt) => {
      J.set(540, 940, 900, 0.42, JROT(gt));
      void ring;
      const k = Math.floor(volValue(t));
      g.clearRect(0, 0, W, H);
      for (let i = 0; i < k; i++) {
        const age = k - i, s = age < 40 ? 0.4 + 0.6 * (age / 40) : 1;
        const [x, y] = dots[i];
        g.fillStyle = age < 40 ? "#9fd0ff" : COLORS.blue;
        g.beginPath(); g.arc(x, y, 7.5 * s, 0, Math.PI * 2); g.fill();
      }
      cap.set(540, 270, 1, 1);
      cnt.text(fmt(k));
      cnt.set(540, 390, 1, 1);
      badge.set(540, 940, ...pop(t, 4.4));
    };
  };

  SCENES.mass = (root) => {
    const a1 = Txt(root, "BUT ONE", { size: 112 });
    const a2 = Txt(root, "THERE'S A SURPRISE", { size: 122, color: COLORS.yellow, glow: accentA(.35) });
    const lA = Txt(root, "VOLUME", { size: 50, w: 600, color: COLORS.gray, anchor: "lm" });
    const lB = Txt(root, "MASS", { size: 50, w: 600, color: COLORS.gray, anchor: "lm" });
    const track = (y) => el(root, "abs", { width: "860px", height: "100px", borderRadius: "50px",
      background: "rgba(255,255,255,.07)", transform: `translate(110px,${y}px)` });
    track(700); track(950);
    const barA = el(root, "abs", { height: "100px", borderRadius: "50px",
      background: "linear-gradient(90deg,#d9773e,#f2b277)", boxShadow: "0 0 40px rgba(236,152,84,.45)" });
    const barB = el(root, "abs", { height: "100px", borderRadius: "50px",
      background: "linear-gradient(90deg,#3d86e6,#8cc4ff)", boxShadow: "0 0 40px rgba(90,169,255,.45)" });
    const vA = Txt(root, "1,321 EARTHS", { size: 52, color: "#2a1606", anchor: "rm" });
    const vB = Txt(root, "318 EARTHS", { size: 52, anchor: "lm" });
    const note = Pill(root, "MOSTLY HYDROGEN AND HELIUM GAS", { size: 40, w: 700, h: 104, blur: true,
      bg: "rgba(255,255,255,.10)", border: "2px solid rgba(255,255,255,.3)" });
    return (t) => {
      a1.set(540, 320, ...pop(t, 0.0));
      a2.set(540, 450, ...pop(t, 0.2));
      lA.set(110, 650, 1, prog(t, 0.5, 0.7));
      const wa = 860 * outCubic(prog(t, 0.6, 1.8));
      barA.style.width = Math.max(0, wa) + "px"; barA.style.transform = "translate(110px,700px)";
      barA.style.display = wa > 4 ? "block" : "none";
      vA.set(110 + wa - 32, 750, 1, wa > 430 ? 1 : 0);
      lB.set(110, 900, 1, prog(t, 1.5, 1.7));
      const wb = 860 * 318 / 1321 * outCubic(prog(t, 1.6, 2.8));
      barB.style.width = Math.max(0, wb) + "px"; barB.style.transform = "translate(110px,950px)";
      barB.style.display = wb > 4 ? "block" : "none";
      vB.set(110 + wb + 28, 1000, 1, prog(t, 2.4, 2.7));
      note.set(540, 1230, ...pop(t, 3.0));
    };
  };

  const RS_D = 2200, RS_SPOT = [540, 760], SPOT_U = 0.32, SPOT_V = 0.40, SPOT_RU = 0.20;
  SCENES.redspot = (root) => {
    const zoom = el(root, "layer", { transformOrigin: `${RS_SPOT[0]}px ${RS_SPOT[1]}px` });
    const J = Planet(zoom, "jupiter", { glow: false });
    const flash = el(root, "layer", { background: "#fff" });
    const band = el(root, "abs", { width: "940px", height: "370px", borderRadius: "40px",
      background: "rgba(10,14,32,.62)", backdropFilter: "blur(18px)", border: "2px solid rgba(255,255,255,.14)",
      boxShadow: "0 24px 60px rgba(0,0,0,.45)", transform: "translate(70px,190px)" });
    const t1 = Txt(root, "GREAT RED SPOT", { size: 74 });
    const t2 = Txt(root, "WIDER THAN EARTH", { size: 70, color: COLORS.yellow, glow: accentA(.3) });
    const tag = Pill(root, "A STORM THAT HAS RAGED FOR 190+ YEARS", { size: 34, w: 700, h: 88,
      bg: "rgba(255,255,255,.12)", border: "2px solid rgba(255,255,255,.35)", shadow: "none" });
    const svg = sv(root, "svg", { width: W, height: H, style: "position:absolute;left:0;top:0" });
    const L = (w) => sv(svg, "line", { stroke: "#fff", "stroke-width": w, "stroke-linecap": "round" });
    const br = L(6), brL = L(6), brR = L(6);
    const dl = sv(svg, "line", { stroke: "rgba(255,255,255,.75)", "stroke-width": 4, "stroke-dasharray": "18 16" });
    const dr = sv(svg, "line", { stroke: "rgba(255,255,255,.75)", "stroke-width": 4, "stroke-dasharray": "18 16" });
    const E = Planet(root, "earth");
    const world_lbl = Txt(root, "EARTH", { size: 46, stroke: 4 });
    const half = SPOT_RU * RS_D / 2;
    const setL = (l, x1, y1, x2, y2, op) => { l.setAttribute("x1", x1); l.setAttribute("y1", y1);
      l.setAttribute("x2", x2); l.setAttribute("y2", y2); l.setAttribute("opacity", op); };
    return (t, d) => {
      const R = RS_D / 2;
      const k = lerp(1.35, 1.0, outCubic(prog(t, 0, 0.6))) * (1 + 0.06 * prog(t, 0.6, d));
      zoom.style.transform = `scale(${k})`;
      J.set(RS_SPOT[0] - SPOT_U * R, RS_SPOT[1] - SPOT_V * R, RS_D, 1, -0.03);
      flash.style.opacity = t < 0.16 ? 0.35 * (1 - t / 0.16) : 0;
      const bo = prog(t, 0.3, 0.5);
      band.style.opacity = bo; band.style.display = bo > 0 ? "block" : "none";
      t1.set(540, 268, ...pop(t, 0.35));
      t2.set(540, 372, ...pop(t, 0.55));
      tag.set(540, 482, ...pop(t, 0.8));
      const gx = outCubic(prog(t, 1.4, 2.0)), y = 620;
      const x0 = 540 - half * gx, x1 = 540 + half * gx, op = prog(t, 1.4, 1.6);
      setL(br, x0, y, x1, y, op); setL(brL, x0, y - 18, x0, y + 18, op); setL(brR, x1, y - 18, x1, y + 18, op);
      const y_end = lerp(y + 24, 1360, outCubic(prog(t, 2.0, 2.8)));
      const dop = prog(t, 2.0, 2.1);
      setL(dl, 540 - half, y + 24, 540 - half, y_end, dop); setL(dr, 540 + half, y + 24, 540 + half, y_end, dop);
      const ep = outBack(prog(t, 2.4, 3.1));
      E.set(540, lerp(1700, 1150, ep), 2 * half / 1.3, ep > 0.02 ? 1 : 0, 0.15 + t * 0.01);
      world_lbl.set(540, 1150, 1, prog(t, 3.0, 3.3));
    };
  };

  const JUP_DAY_H = 9 + 56 / 60;
  SCENES.day = (root) => {
    const h1 = Txt(root, "ONE DAY", { size: 112 });
    const h2 = Txt(root, "HOW LONG DOES IT TAKE?", { size: 86, color: COLORS.yellow, glow: accentA(.3) });
    const svg = sv(root, "svg", { width: W, height: H, style: "position:absolute;left:0;top:0" });
    const C = 2 * Math.PI * 190;
    const mk = (cx) => {
      const bgc = sv(svg, "circle", { cx, cy: 820, r: 190, fill: "none", stroke: "rgba(255,255,255,.12)", "stroke-width": 24 });
      const fg = sv(svg, "circle", { cx, cy: 820, r: 190, fill: "none", "stroke-width": 24, "stroke-linecap": "round",
                                     transform: `rotate(-90 ${cx} 820)` });
      return [bgc, fg];
    };
    const [eb, ef] = mk(290), [jb, jf] = mk(790);
    const E = Planet(root, "earth"), J = Planet(root, "jupiter");
    const n1 = Txt(root, "EARTH", { size: 54, w: 700 }), n2 = Txt(root, "JUPITER", { size: 54, w: 700 });
    const v1 = Txt(root, "0 hours", { size: 56, w: 700, color: COLORS.gray });
    const v2 = Txt(root, "0 hours", { size: 56, w: 700, color: COLORS.gray });
    return (t, d, gt) => {
      h1.set(540, 300, ...pop(t, 0.0)); h2.set(540, 420, ...pop(t, 0.2));
      const he = 24 * prog(t, 0.6, 4.6), hj = Math.min(he, JUP_DAY_H), done = he >= JUP_DAY_H;
      const [sc, op] = pop(t, 0.3);
      E.set(290, 820, 230 * sc, 1, he / 24 * 0.5);
      J.set(790, 820, 230 * sc, 1, JROT(gt) + hj / JUP_DAY_H * 0.5);
      for (const c of [eb, jb]) c.setAttribute("opacity", op);
      const arc = (c, frac, col) => { c.setAttribute("stroke", col); c.setAttribute("opacity", frac > 0.003 ? 1 : 0);
        c.setAttribute("stroke-dasharray", `${C * frac} ${C}`); };
      arc(ef, he / 24, COLORS.blue);
      arc(jf, hj / JUP_DAY_H, done ? COLORS.yellow : COLORS.orange);
      n1.set(290, 1080, 1, op); n2.set(790, 1080, 1, op);
      v1.text(`${Math.floor(he)} hour`); v1.set(290, 1160, 1, op);
      if (done) {
        v2.text("9 h 56 min"); v2.color(COLORS.yellow);
        const t0 = 0.6 + 4 * JUP_DAY_H / 24;
        v2.set(790, 1160, outBack(prog(t, t0, t0 + 0.3)), 1);
      } else { v2.text(`${Math.floor(hj)} hour`); v2.color(COLORS.gray); v2.set(790, 1160, 1, op); }
    };
  };

  SCENES.cta = (root) => {
    const q1 = Txt(root, "WHAT ABOUT SATURN", { size: 102 });
    const q2 = Txt(root, "HOW MANY EARTHS FIT?", { size: 94, color: COLORS.yellow, glow: accentA(.3) });
    const S = Saturn(root);
    const btn = Pill(root, "GUESS IN THE COMMENTS", { size: 50, color: "#14121e", bg: COLORS.yellow, h: 124, padX: 60,
      shadow: `0 0 60px ${accentA(.45)}, 0 18px 40px rgba(0,0,0,.4)` });
    const fade = el(root, "layer", { background: "#000" });
    return (t, d) => {
      q1.set(540, 330, ...pop(t, 0.0)); q2.set(540, 450, ...pop(t, 0.15));
      const s = outBack(prog(t, 0.3, 0.9));
      S.set(540, 880 + 12 * Math.sin(t * 2.2), 400 * s, s > 0.02 ? 1 : 0, t * 0.02);
      const [bs, bo] = pop(t, 1.2);
      btn.set(540, 1330, bs * (1 + 0.035 * Math.sin(Math.max(0, t - 1.2) * 6)), bo);
      fade.style.opacity = inOut(prog(t, d - 0.5, d));
    };
  };

  // Splits subtitles into meaningful units: ends at punctuation, number phrases ("two hundred seventy-two")
  // are kept together, a group is at most 5 words / ~22 letters. Fixed groups of 3 used to chop sentences into meaningless pieces.
  const NUMBER_WORD = new Set(["bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz", "on", "yirmi", "otuz",
    "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan", "yüz", "bin", "milyon", "milyar", "buçuk", "virgül", "yüzde",
    "eins", "zwei", "drei", "hundert", "tausend", "million", "one", "two", "three", "hundred", "thousand", "million"]);
  function isNumber(w) {
    const k = String(w).toLocaleLowerCase("tr").replace(/[^0-9a-zçğıöşüäß%,.]/g, "").replace(/[.,]+$/, "");
    return /^[0-9][0-9.,%]*$/.test(k) || NUMBER_WORD.has(k);
  }
  function subtitleGroups(words) {
    const g = []; let head = 0, letter = 0;
    for (let i = 0; i < words.length; i++) {
      const w = String(words[i]);
      letter += w.replace(/[^\p{L}\p{N}]/gu, "").length + 1;
      const n = i - head + 1;
      const punctuation = /[.,!?;:…]["'»”]?$/.test(w);
      const next = words[i + 1];
      // avoid splitting right before a number or right before the end of a sentence ("three times | more." / "272 | years")
      const wait = next !== undefined && !punctuation && (isNumber(w) || /[.,!?;:…]["'»”]?$/.test(next));
      const required = n >= 6 || letter >= 30;
      if (i === words.length - 1 || (punctuation && n >= 2) || required || ((n >= 4 || letter >= 18) && !wait)) {
        g.push([head, i + 1]); head = i + 1; letter = 0;
      }
    }
    // merge a leftover single-word group into the previous one (so a lone "IS." never stays on screen)
    for (let k = g.length - 1; k > 0; k--) {
      if (g[k][1] - g[k][0] === 1 && g[k - 1][1] - g[k - 1][0] <= 4) { g[k - 1][1] = g[k][1]; g.splice(k, 1); }
    }
    return g;
  }

  const LEGACY = new Set(["hook", "diameter", "volume", "mass", "redspot", "day", "cta"]);
  // ---------------------------------------------------------------- HUD: brand, subtitles, source
  function buildHud() {
    const hud = document.getElementById("hud");
    const brand = Txt(hud, BRAND, { size: 30, w: 700, color: COLORS.gray });
    brand.el.style.letterSpacing = "0.12em";
    const src = Txt(hud, SOURCE, { size: 26, w: 600, color: COLORS.gray });
    const style = T.subtitle || "outline";
    const capBox = el(hud, "abs", { width: W + "px", textAlign: "center", transform: "translate(0,1450px)", whiteSpace: "nowrap" });
    const capIc = el(capBox, style === "card" ? "cap-card_inner" : "", {});
    capBox.classList.add("cap-" + style);
    if (T.light) capBox.classList.add("cap-light");
    const bar = document.getElementById("progress");
    let curKey = "", spans = [];
    return (sc, t, dur, gt) => {
      brand.set(540, 190, 1, sc.type === "redspot" ? 0 : 0.8);
      src.set(540, 1860, 1, 0.55);
      bar.style.transform = `scaleX(${clamp(gt / total)})`;     // the viewer sees how much is left (increases watch time)
      if (sc.captions === false) { capBox.style.display = "none"; curKey = ""; return; }
      let words, times;
      if (Array.isArray(sc.words) && sc.words.length) {           // real timings from the voiceover
        words = sc.words.map(x => x.w); times = sc.words.map(x => x.s);
      } else {                                                      // no audio: estimate from the letter count
        words = sc.say.replace(/\[\[|\]\]/g, "").split(/\s+/).filter(Boolean);
        const lens = words.map(w => w.length + 2), tot = lens.reduce((a, b) => a + b, 0) || 1;
        let acc = 0; times = lens.map(L => { const v = 0.15 + (dur - 0.7) * acc / tot; acc += L; return v; });
      }
      if (!words.length) { capBox.style.display = "none"; return; }
      capBox.style.transform = `translate(0,${LEGACY.has(sc.type) ? 1450 : 1290 + LAYOUT_Y + 20}px)`;
      if (t < times[0]) { capBox.style.display = "none"; return; }
      capBox.style.display = "block";
      let idx = 0; for (let i = 0; i < words.length; i++) if (times[i] <= t) idx = i;
      if (!sc.__groups) sc.__groups = subtitleGroups(words);
      const group = sc.__groups.find(g => idx >= g[0] && idx < g[1]) || [idx, idx + 1];
      const c0 = group[0], key = sc.say + "|" + c0;
      if (key !== curKey) {
        capIc.innerHTML = ""; spans = [];
        for (let i = c0; i < Math.min(words.length, group[1]); i++) {
          const s = document.createElement("span"); s.className = "cap-word head"; s.textContent = words[i];
          capIc.appendChild(s); spans.push([i, s]);
        }
        curKey = key;
        // width: the widths of the words are summed (with centred overflow scrollWidth doesn't count the overflowing part);
        // room is left for the emphasised word's growth, outline and box padding → the line always stays on screen
        const base = style === "plain" ? 64 : 76, limit = style === "card" || style === "box" ? 840 : 900;
        for (const [, s] of spans) s.style.fontSize = base + "px";
        const gen = spans.map(([, s]) => s.offsetWidth + 20);
        const tw = gen.reduce((a, b) => a + b, 0);
        let widest = tw;
        if (tw > limit && spans.length > 1) {          // if it doesn't fit, split into two lines instead of shrinking (stays readable)
          let en = 1, best = Infinity, left = 0;
          for (let k = 1; k < spans.length; k++) {
            left += gen[k - 1];
            const m = Math.max(left, tw - left);
            if (m < best) { best = m; en = k; }
          }
          capIc.insertBefore(document.createElement("br"), spans[en][1]);
          widest = best;
        }
        const fs = widest > limit ? Math.max(44, base * limit / widest) : base;
        for (const [, s] of spans) s.style.fontSize = fs + "px";
      }
      // line entry: every new phrase group comes in with a slight bounce
      const groupHead = times[c0] || 0, gp = outBack(prog(t, groupHead, groupHead + 0.18));
      capIc.style.display = "inline-block";
      capIc.style.transform = `scale(${0.86 + 0.14 * gp})`;
      for (const [i, s] of spans) {
        const cur = i === idx;
        s.classList.toggle("on", cur);
        if (style === "outline") s.style.color = cur ? COLORS.yellow : "#fff";
        else if (style === "card") s.style.color = cur && !T.light ? COLORS.accText : "";
        else if (style === "plain") s.style.color = "#fff";
        else s.style.color = cur ? "" : "#fff";
        const b = cur ? 1 + 0.10 * (1 - prog(t, times[i], times[i] + 0.14)) : 1;
        s.style.transform = `scale(${b})`;
      }
    };
  }

  // ---------------------------------------------------------------- kinetic emphasis stickers
  // A number or foreign word in the narration pops up as a big sticker at the moment it is spoken; around it
  // particles burst out. Times are computed in render.py from the word timings (sc.pops).
  let stickerUpdate = () => {};
  function buildStickers() {
    const hud = document.getElementById("hud");
    const box = el(hud, "abs", { padding: "14px 30px 18px", borderRadius: "22px", background: THEME.accent, color: ACC_OVER,
      fontSize: "78px", whiteSpace: "nowrap", lineHeight: 1, display: "none", transformOrigin: "50% 50%",
      boxShadow: T.light ? "8px 8px 0 #1d1b16" : `0 18px 40px rgba(0,0,0,.45), 0 0 50px ${accentA(.45)}`,
      border: T.light ? "4px solid #1d1b16" : "4px solid rgba(255,255,255,.9)" });
    box.className = "abs head";
    const PN = 16, parts = [];
    for (let k = 0; k < PN; k++) {
      const s = 10 + (k * 7) % 12;
      parts.push(el(hud, "abs", { width: s + "px", height: s + "px", borderRadius: k % 3 ? "50%" : "3px",
        background: k % 2 ? THEME.accent : T.second, display: "none" }));
    }
    const KAL = 1.25;
    stickerUpdate = (sc, t, n) => {
      const pops = sc.pops || [];
      let p = null, j = -1;
      for (let k = 0; k < pops.length; k++) if (t >= pops[k].t && t < pops[k].t + KAL) { p = pops[k]; j = k; }
      if (!p) { box.style.display = "none"; parts.forEach(d => d.style.display = "none"); return; }
      const local = t - p.t, left = (n + j) % 2 === 0;
      const y = 1200 + LAYOUT_Y, aci = left ? -6 : 6;
      if (box.textContent !== p.text) {
        box.textContent = p.text; box.style.fontSize = "78px"; box.style.display = "block";
        let fs = 78; while (box.offsetWidth > 820 && fs > 36) { fs *= 0.92; box.style.fontSize = fs + "px"; }
      }
      box.style.display = "block";
      // the box must not overflow the screen ("late 1630" was being clipped): inset by half the width + room for tilt/bounce
      const half = box.offsetWidth * 0.56 + 30;
      const x = clamp(left ? 330 : 750, Math.min(540, half), Math.max(540, W - half));
      const [ps] = pop(local, 0, 0.32), exit = prog(local, KAL - 0.22, KAL);
      const sal = 1 + 0.03 * Math.sin(local * 9);
      box.style.opacity = 1 - exit;
      box.style.transform = `translate(${x}px,${y}px) translate(-50%,-50%) rotate(${aci + 4 * (1 - Math.min(1, ps))}deg) scale(${Math.max(0, ps) * sal * (1 - 0.3 * exit)})`;
      const bp = prog(local, 0.05, 0.7);
      parts.forEach((d, k) => {
        if (bp <= 0 || bp >= 1) { d.style.display = "none"; return; }
        const a = (k / PN) * Math.PI * 2 + 0.3, r = 120 + 260 * outCubic(bp) * (0.7 + 0.3 * ((k * 37) % 10) / 10);
        d.style.display = "block"; d.style.opacity = 1 - bp;
        d.style.transform = `translate(${x + Math.cos(a) * r}px,${y + Math.sin(a) * r * 0.7 + 80 * bp * bp}px) rotate(${bp * 360}deg)`;
      });
    };
  }

  // ---------------------------------------------------------------- setup and frame drawing
  const starts = []; let total = 0;
  for (const sc of PLAN) { starts.push(total); total += sc.dur; }
  let roots = [], updates = [], bgUpdate, hudUpdate, flash;
  // camera beats: a short "punch-in" roughly every 2 s within a scene (the eye sees something new, the viewer doesn't swipe away).
  // Times are computed in render.py and arrive as sc.beats (they line up with the sound effects).
  function hit(sc, t) {
    let last;
    for (const b of sc.beats || []) { if (b <= t) last = b; else break; }
    const hit = last === undefined ? 0 : Math.exp(-(t - last) * 9) * (1 - Math.exp(-(t - last) * 60));
    return 1 + 0.045 * (T.hit || 1) * hit;
  }
  // continuous camera: each scene with a different move (zoom in, pan, zoom out, drift) — the picture never freezes
  function camera(sc, t, n) {
    const d = Math.max(0.5, sc.dur), e = inOut(clamp(t / d)), k = (T.hit || 1), v = hit(sc, t);
    const mod = n % 4;
    let s = 1, x = 0, y = 0, r = 0;
    // calm, cinematic motion: small amplitude, smooth curve (no exaggerated rotation)
    if (mod === 0) s = 1 + 0.035 * k * e;
    else if (mod === 1) { s = 1.025; x = (-14 + 28 * e) * k; r = -0.2 + 0.4 * e; }
    else if (mod === 2) s = 1 + 0.04 * k * (1 - e);
    else { s = 1.025; y = (10 - 20 * e) * k; r = 0.25 - 0.5 * e; }
    return `translate(${x}px,${y + (sc.__dy || 0)}px) rotate(${r * k}deg) scale(${s * v})`;
  }

  async function init() {
    await Promise.all([900, 800, 700, 600].map(w => document.fonts.load(`${w} 80px InterD`, "ÇĞİÖŞÜçğıöşüÄäß")));
    await document.fonts.load("80px EmojiF", "😀🪐🇹🇷");
    for (const f of new Set([T.fTitle, T.fBody])) {
      if (f && f !== "InterD") await Promise.all([400, 700, 900].map(w => document.fonts.load(`${w} 80px ${f}`, "ÇĞİÖŞÜçğıöşüÄäß")));
    }
    document.getElementById("scenes").style.transform = `translateY(${LAYOUT_Y}px)`;
    flash = el(document.getElementById("hud"), "layer", { background: "#fff", opacity: 0, display: "none" });
    await Promise.all(Object.values(TEX).map(src => new Promise((ok, bad) => {
      const im = new Image(); im.onload = () => im.decode().then(ok, ok); im.onerror = bad; im.src = src; })));
    bgUpdate = buildBackground();
    hudUpdate = buildHud();
    buildStickers();
    const host = document.getElementById("scenes");
    for (const sc of PLAN) {
      const r = el(host, "scene");
      roots.push(r);
      if (!SCENES[sc.type]) throw new Error("Unknown scene type: " + sc.type);
      // invisible but laid out during setup so text sizes are measured correctly
      r.style.display = "block"; r.style.visibility = "hidden";
      const media = (sc.media || []).filter(m => m && m.url);
      // apart from scenes that draw their own world (map, descent, scale, anatomy, illustration), every scene
      // carries the topic's real photo behind it if available: breaks the same-dark-background + card look (slideshow feel)
      const back = media.length && !PHOTOGRAPHIC.has(sc.type) && !OWN_WORLD.has(sc.type) ? PhotoBack(r, media[0].url, sc.type === "hook_title") : null;
      const n = roots.length - 1;
      const background = !back && window.ENGINE.sceneBackground ? window.ENGINE.sceneBackground(r, sc, n) : null;
      const draw = SCENES[sc.type](r, sc.data || {}, sc);
      updates.push(back ? (t, d, gt) => { back.kb(t, d, n, 0.8); draw(t, d, gt); }
        : background && background.update ? (t, d, gt) => { background.update(t); draw(t, d, gt); } : draw);
      r.style.display = "none"; r.style.visibility = "visible";
    }
    await Promise.all(UPLOADED);
    centerVertical();
    window.__ready = true;
  }

  // Compact composition: scenes whose content gathers at the top and leaves the bottom half empty get the content block
  // is shifted down so it sits in the middle (between the brand line and the subtitles). Measured fully opened.
  const CENTERED = new Set(["bar_compare", "percent_ring", "fact_card", "timeline", "word_card", "chat", "versus",
                             "ranking", "news_brief", "icon_stats", "purchasing_power", "process_flow"]);
  function centerVertical() {
    const UPPER = 230, ALT = 1320, TARGET = 790;
    PLAN.forEach((sc, n) => {
      if (!CENTERED.has(sc.type) || (sc.media || []).length) return;
      const r = roots[n];
      r.style.display = "block"; r.style.transform = "none"; r.style.opacity = 1;
      try { updates[n](sc.dur * 0.97, sc.dur, starts[n] + sc.dur * 0.97); } catch (e) { r.style.display = "none"; return; }
      let upper = Infinity, alt = -Infinity;
      for (const e of r.querySelectorAll("*")) {
        const b = e.getBoundingClientRect();
        if (b.width < 2 || b.height < 2 || (b.width >= 1000 && b.height >= 1500)) continue;
        if (e.closest && e.closest("svg") && e.tagName.toLowerCase() !== "svg") continue;
        if (e.closest("[data-background]") || e.classList.contains("layer")) continue;      // the decorative background is not measured
        // also counts as invisible if one of its ancestors is transparent/hidden
        if (e.checkVisibility ? !e.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }) : false) continue;
        let see = 1;
        for (let a = e; a && a !== r; a = a.parentElement) see *= parseFloat(getComputedStyle(a).opacity || 1);
        if (see < 0.05) continue;
        upper = Math.min(upper, b.top); alt = Math.max(alt, b.bottom);
      }
      r.style.display = "none";
      if (!isFinite(upper)) return;
      let dy = TARGET - (upper + alt) / 2;
      dy = Math.min(dy, ALT - alt, 320);           // must not overflow into the subtitles
      dy = Math.max(dy, UPPER - upper, -40);           // must not climb into the brand line
      sc.__dy = Math.round(dy > 12 ? dy : 0);
    });
  }

  // Layout audit (for quality control, called on a few frames during render): reports text in visible scenes that
  // overflow, are too small to read or are clipped. Background decorations and the subtitle layer are excluded.
  window.audit = function () {
    const issue = [];
    const visible = e => {
      for (let x = e; x && x !== document.body; x = x.parentElement) {
        const cs = getComputedStyle(x);
        if (cs.display === "none" || cs.visibility === "hidden" || +cs.opacity < 0.05) return false;
      }
      return true;
    };
    for (const r of roots) {
      if (r.style.display === "none") continue;
      for (const e of r.querySelectorAll("*")) {
        const text = [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join("").trim();
        if (text.length < 2 || e.closest("[data-background]") || !visible(e)) continue;
        const b = e.getBoundingClientRect();
        if (b.width < 2 || b.height < 2) continue;
        const cs = getComputedStyle(e);
        const scale = e.offsetHeight ? b.height / e.offsetHeight : 1;
        const px = parseFloat(cs.fontSize) * scale;
        if (b.left < -8 || b.right > W + 8 || b.top < -8 || b.bottom > H + 8) issue.push({ kind: "overflow", text: text.slice(0, 40) });
        else if (px < 24) issue.push({ kind: "small", text: text.slice(0, 40), px: Math.round(px) });
        if (cs.overflow === "hidden" && cs.whiteSpace === "nowrap" && e.scrollWidth > e.clientWidth + 4)
          issue.push({ kind: "dashed", text: text.slice(0, 40) });
      }
    }
    return issue.slice(0, 12);
  };

  window.renderFrame = function (gt) {
    let i = 0;
    while (i < PLAN.length - 1 && gt >= starts[i + 1]) i++;
    const t = gt - starts[i], sc = PLAN[i];
    window.ENGINE.sceneTime = t;       // for small signs of life such as light moving over drawings (drawing.js)
    const inTrans = i > 0 && t < TRANSITION;
    for (let j = 0; j < roots.length; j++) {
      const vis = j === i || (inTrans && j === i - 1);
      roots[j].style.display = vis ? "block" : "none";
    }
    flash.style.display = "none";
    if (inTrans) {
      const p = PLAN[i - 1], a = t / TRANSITION;
      updates[i - 1](p.dur - 1 / 60, p.dur, starts[i - 1] + p.dur);
      const old = roots[i - 1].style, fresh = roots[i].style, last = 1;
      const kOld = camera(p, p.dur, i - 1), kNew = camera(sc, t, i);
      const with_photo = x => (x.media || []).length > 0 || PHOTOGRAPHIC.has(x.type);
      // transition variety: the channel's transition is the base; iris, depth and vertical push are sprinkled in (not every cut the same)
      const kind = THEME.design ? [T.transition, "iris", T.transition, "depth", T.transition, "push"][i % 6] : T.transition;
      fresh.clipPath = "none"; old.clipPath = "none"; fresh.filter = "none"; old.filter = "none";
      if (with_photo(p) || with_photo(sc)) {
        // cinematic dissolve on photo scenes: the old image melts away growing slightly, the new one settles on top
        const e = inOut(clamp(a));
        old.opacity = 1; old.transform = `scale(${1 + 0.04 * e}) ${kOld}`;
        fresh.opacity = e; fresh.transform = `scale(${1.04 - 0.04 * e}) ${kNew}`;
      } else if (kind === "iris") {
        // iris: the new scene opens with a circle growing from the centre of the screen
        const e = outCubic(clamp(a));
        old.opacity = 1; old.transform = `scale(${1 + 0.05 * e}) ${kOld}`;
        fresh.opacity = 1; fresh.transform = kNew;
        fresh.clipPath = `circle(${(e * 1250).toFixed(1)}px at 540px 820px)`;
      } else if (kind === "depth") {
        // depth: the old scene comes towards the camera and blurs, the new one comes into focus from behind
        const e = inOut(clamp(a));
        old.opacity = 1 - e; old.transform = `scale(${1 + 0.22 * e}) ${kOld}`; old.filter = `blur(${(10 * e).toFixed(1)}px)`;
        fresh.opacity = clamp(a * 1.6); fresh.transform = `scale(${lerp(0.86, 1, outCubic(clamp(a)))}) ${kNew}`;
        fresh.filter = `blur(${(8 * (1 - e)).toFixed(1)}px)`;
      } else if (kind === "push") {
        // vertical push: the new scene comes from below and pushes the old one up
        const e = inOut(clamp(a));
        old.opacity = 1 - 0.6 * e; old.transform = `translateY(${-H * 0.35 * e}px) scale(${1 - 0.05 * e}) ${kOld}`;
        fresh.opacity = 1; fresh.transform = `translateY(${H * (1 - outCubic(clamp(a)))}px) ${kNew}`;
      } else if (kind === "shift") {
        // quick slide: the old scene flies off to the left, the new one comes in from the right
        const e = inOut(clamp(a));
        old.opacity = 1 - clamp((a - 0.5) / 0.5);
        old.transform = `translateX(${-W * 0.9 * e}px) scale(${last * (1 - 0.06 * e)}) rotate(${-3 * e}deg) ${kOld}`;
        fresh.opacity = clamp(a / 0.35);
        fresh.transform = `translateX(${W * 0.9 * (1 - outCubic(clamp(a)))}px) rotate(${3 * (1 - e)}deg) ${kNew}`;
      } else if (kind === "flash") {
        // flash: short white burst, the new scene settles in from larger
        const pk = 1 - Math.abs(a - 0.4) / 0.6;
        flash.style.display = "block"; flash.style.opacity = 0.75 * clamp(pk) ** 2;
        old.opacity = a < 0.4 ? 1 : 0; old.transform = `scale(${last * (1 + 0.25 * outCubic(clamp(a / 0.4)))}) ${kOld}`;
        fresh.opacity = a < 0.4 ? 0 : 1; fresh.transform = `scale(${lerp(1.18, 1, outCubic(clamp((a - 0.4) / 0.6)))}) ${kNew}`;
      } else {
        // "pass-through": the old scene grows and disappears, the new one settles in from slightly smaller
        const outA = outCubic(clamp(a / 0.55));
        old.opacity = 1 - outA;
        old.transform = `scale(${last * lerp(1, 1.14, outA)}) ${kOld}`;
        const inA = outCubic(clamp((a - 0.3) / 0.7));
        fresh.opacity = inA;
        fresh.transform = `scale(${lerp(1.07, 1, inA)}) ${kNew}`;
      }
    } else {
      roots[i].style.opacity = 1;
      roots[i].style.clipPath = "none"; roots[i].style.filter = "none";
      roots[i].style.transform = camera(sc, t, i);
    }
    updates[i](t, sc.dur, gt);
    bgUpdate(gt);
    hudUpdate(sc, t, sc.dur, gt);
    stickerUpdate(sc, t, i);
    if (PENDING.length) { const p = Promise.all(PENDING.splice(0)); return p.then(() => true); }
    return true;
  };

  window.ENGINE = { W, H, THEME, SCHEME: T, Photo, PHOTOGRAPHIC, DRAWN, LAYOUT_Y, wait: p => UPLOADED.push(p), COLORS, LOCALE, accentA, clamp, prog, outCubic, inOut, outBack, lerp, pop, el, sv,
                   Txt, Pill, Planet, Saturn, fitText, fmtNum, fmtSmart, fmtPct, SCENES };
  window.addEventListener("load", () => {
    init().catch(e => { window.__error = String(e && e.stack || e); });
  });
})();
