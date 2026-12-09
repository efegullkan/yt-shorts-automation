/* =====================================================================
   TOPIC-SPECIFIC DESIGN LANGUAGE — vector drawings, maps, infographics, a background unique to each video.
   Every video carries its own palette, background motif and drawing style (THEME.design, engine/design.py).
   Drawings (silhouette / icon / map) are downloaded and cleaned on the Python side; here they are painted with the palette.
   Template field definitions: engine/templates.py
   ===================================================================== */
(function () {
  "use strict";
  const M = window.ENGINE;
  const { W, H, THEME, SCHEME, COLORS, accentA, clamp, prog, outCubic, inOut, outBack, lerp, pop, el, sv, Txt, Pill,
          fmtNum, fmtSmart, SCENES, Block, GLASS } = M;
  const TS = THEME.design || null;
  const ACC = COLORS.yellow, ACCT = COLORS.accText, OVER = COLORS.onAccent, TEXT = COLORS.white;
  const SECOND = (TS && TS.second) || "#5aa9ff";
  const SHINE = (TS && TS.shine) || "#ffffff";
  const STYLE = (TS && TS.style) || "flat";
  const SVGNS = "http://www.w3.org/2000/svg";
  const hex2rgb = h => { const f = String(h).replace("#", ""); return [0, 2, 4].map(i => parseInt(f.slice(i, i + 2), 16)); };
  const rgba = (h, a) => { const c = hex2rgb(h); return `rgba(${c[0]},${c[1]},${c[2]},${a})`; };
  let COUNTER = 0;
  const uid = p => `${p}${++COUNTER}`;
  function rng(seed) { let s = seed >>> 0; return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; }
  const SEED = [...String((TS && TS.palette) || "x") + (THEME.brand || "")].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 11);

  // ================================================================ per-video background
  // Dark palette gradient + topic motif (waves, topography, light beams...) + moving lights that add depth.
  M.topicBackground = function () {
    for (const id of ["nebula", "twinkle"]) document.getElementById(id).style.display = "none";
    const bg = document.getElementById("bg");
    const z = SCHEME.light ? [TS.light_background[0], TS.light_background[1], TS.light_background[1]] : TS.background;
    bg.style.background = `linear-gradient(180deg, ${z[0]} 0%, ${z[1]} 52%, ${z[2]} 100%)`;
    const c = document.getElementById("bgcanvas");
    c.style.display = "block";
    const g = c.getContext("2d");
    g.clearRect(0, 0, c.width, c.height);
    const r = rng(SEED);
    const line = SCHEME.light ? "rgba(20,20,30," : `rgba(${hex2rgb(SHINE).join(",")},`;
    const motif = TS.motif || "particles";
    const CH = c.height, CW = c.width;
    g.lineCap = "round";
    if (motif === "waves") {
      for (let k = 0; k < 26; k++) {
        const y0 = 120 + k * 88, a = 10 + r() * 22, f = 0.004 + r() * 0.004, ph = r() * 6.28;
        g.strokeStyle = line + (0.05 + 0.05 * r()) + ")"; g.lineWidth = 2 + r() * 2;
        g.beginPath();
        for (let x = -20; x <= CW + 20; x += 12) g.lineTo(x, y0 + a * Math.sin(x * f + ph) + 6 * Math.sin(x * f * 3.1 + ph));
        g.stroke();
      }
    } else if (motif === "contours") {
      for (let m = 0; m < 4; m++) {
        const cx = r() * CW, cy = 200 + r() * (CH - 400), harm = [1, 2, 3, 5].map(() => [r() * 0.18, r() * 6.28]);
        for (let k = 1; k < 16; k++) {
          const R = k * (34 + r() * 6);
          g.strokeStyle = line + (k % 5 === 0 ? 0.12 : 0.06) + ")"; g.lineWidth = k % 5 === 0 ? 2.6 : 1.6;
          g.beginPath();
          for (let a = 0; a <= 6.30; a += 0.05) {
            let rr = R; harm.forEach(([amp, ph], j) => { rr += R * amp * Math.sin((j + 2) * a + ph) / (j + 1); });
            g.lineTo(cx + rr * Math.cos(a), cy + rr * Math.sin(a) * 1.1);
          }
          g.closePath(); g.stroke();
        }
      }
    } else if (motif === "grid") {
      for (let x = 0; x <= CW; x += 30) { g.fillStyle = line + (x % 150 === 0 ? 0.09 : 0.035) + ")"; g.fillRect(x, 0, x % 150 === 0 ? 2 : 1, CH); }
      for (let y = 0; y <= CH; y += 30) { g.fillStyle = line + (y % 150 === 0 ? 0.09 : 0.035) + ")"; g.fillRect(0, y, CW, y % 150 === 0 ? 2 : 1); }
      g.fillStyle = line + "0.25)";
      for (let x = 0; x <= CW; x += 150) for (let y = 0; y <= CH; y += 150) { g.fillRect(x - 7, y, 16, 2); g.fillRect(x, y - 7, 2, 16); }
    } else if (motif === "stars") {
      for (let i = 0; i < 1100; i++) {
        const b = r(); g.fillStyle = line + (0.25 + 0.75 * b * b) + ")";
        g.beginPath(); g.arc(r() * CW, r() * CH, b > 0.97 ? 2 : 1, 0, 6.29); g.fill();
      }
    } else if (motif === "dots") {
      for (let y = 15; y < CH; y += 30) for (let x = 15; x < CW; x += 30) {
        const d = Math.hypot(x - CW * 0.7, y - CH * 0.3) / CH;
        g.fillStyle = line + Math.max(0, 0.13 - d * 0.12) + ")";
        g.beginPath(); g.arc(x, y, 3, 0, 6.29); g.fill();
      }
    } else if (motif === "hexagons") {
      const s = 46, hh = s * Math.sqrt(3);
      for (let row = -1; row < CH / hh + 1; row++) for (let col = -1; col < CW / (s * 1.5) + 1; col++) {
        const cx = col * s * 1.5, cy = row * hh + (col % 2 ? hh / 2 : 0), d = r();
        g.strokeStyle = line + (d > 0.93 ? 0.2 : 0.055) + ")"; g.lineWidth = d > 0.93 ? 2.5 : 1.5;
        g.beginPath();
        for (let k = 0; k < 6; k++) g.lineTo(cx + s * 0.92 * Math.cos(k * Math.PI / 3), cy + s * 0.92 * Math.sin(k * Math.PI / 3));
        g.closePath(); g.stroke();
      }
    } else if (motif === "rays") {
      // light beams are drawn onto the canvas once (huge masked DOM elements were expensive on every frame)
      for (let i = 0; i < 7; i++) {
        const x = r() * CW, w = 120 + r() * 220, slope = -0.12 + r() * 0.24;
        for (let k = 0; k < 14; k++) {
          const f = k / 13, ww = w * (0.35 + 0.65 * (1 - Math.abs(f - 0.5) * 2));
          const gr = g.createLinearGradient(0, 0, 0, CH * 0.75);
          gr.addColorStop(0, line + "0.022)"); gr.addColorStop(1, line + "0)");
          g.fillStyle = gr;
          g.beginPath(); g.moveTo(x - ww / 2, 0); g.lineTo(x + ww / 2, 0);
          g.lineTo(x + ww / 2 + slope * CH * 0.75 + ww * 0.6, CH * 0.75); g.lineTo(x - ww / 2 + slope * CH * 0.75 - ww * 0.6, CH * 0.75);
          g.closePath(); g.fill();
        }
      }
      for (let i = 0; i < 160; i++) { const b = r(); g.fillStyle = line + (0.04 + 0.1 * b) + ")"; g.beginPath(); g.arc(r() * CW, r() * CH, 1 + b * 2, 0, 6.29); g.fill(); }
    } else if (motif === "bubbles" || motif === "particles") {
      for (let i = 0; i < 220; i++) {
        const b = r(); g.fillStyle = line + (0.04 + 0.12 * b) + ")";
        g.beginPath(); g.arc(r() * CW, r() * CH, 1 + b * 2.4, 0, 6.29); g.fill();
      }
    }
    // live layer: depth lights (accent + shine colour), moving elements depending on the motif
    const shines = [[accentA(SCHEME.light ? 0.18 : 0.30), 820, 0.78, 0.18], [rgba(SECOND, SCHEME.light ? 0.14 : 0.20), 720, 0.15, 0.62],
                     [rgba(SHINE, SCHEME.light ? 0.10 : 0.10), 600, 0.6, 0.92]].map(([col, s, x, y]) => {
      const b = el(bg, "abs", { width: s + "px", height: s + "px", borderRadius: "50%",
        background: `radial-gradient(circle, ${col} 0%, rgba(0,0,0,0) 68%)` });
      return [b, s, x, y];
    });
    const animated = [];
    if (motif === "bubbles" || motif === "particles") {
      for (let i = 0; i < 34; i++) {
        const s = motif === "bubbles" ? 10 + r() * 34 : 3 + r() * 7;
        const d = el(bg, "abs", { width: s + "px", height: s + "px", borderRadius: "50%",
          border: motif === "bubbles" ? `2px solid ${line}0.28)` : "none",
          background: motif === "bubbles" ? `radial-gradient(circle at 32% 30%, ${line}0.35) 0%, rgba(0,0,0,0) 35%)`
                                           : `radial-gradient(circle, ${line}0.75) 0%, rgba(0,0,0,0) 70%)` });
        animated.push(["particle", d, r() * W, r() * H, 20 + r() * (motif === "bubbles" ? 60 : 25), r() * 6.28, s]);
      }
    }
    // fixed, very subtle texture: keeps a flat digital background from looking "cheap" (doesn't change per frame → file size and render speed are preserved)
    const pieces = el(bg, "layer", { opacity: SCHEME.light ? 0.12 : 0.22 });
    (function () {   // film grain: keeps a flat digital background from looking "cheap"
      const cv = document.createElement("canvas"); cv.width = 360; cv.height = 640;
      const gg = cv.getContext("2d"), im = gg.createImageData(360, 640), rr = rng(SEED + 5);
      for (let i = 0; i < im.data.length; i += 4) { const v = rr() * 255; im.data[i] = im.data[i + 1] = im.data[i + 2] = v; im.data[i + 3] = 22; }
      gg.putImageData(im, 0, 0);
      pieces.style.backgroundImage = `url(${cv.toDataURL()})`; pieces.style.backgroundSize = "360px 640px";
    })();
    return gt => {
      c.style.transform = `translate(${-8 * Math.sin(gt * 0.05)}px,${-(240 - gt * 4) % 480}px)`;
      shines.forEach(([b, s, x, y], i) => {
        b.style.transform = `translate(${x * W - s / 2 + Math.sin(gt * 0.22 + i * 2) * 110}px,${y * H - s / 2 + Math.cos(gt * 0.18 + i) * 130}px)`;
      });
      for (const h of animated) {
        {
          const [, d, x, y, v, ph, s] = h;
          const yy = ((y - gt * v) % (H + 100) + H + 100) % (H + 100) - 50;
          d.style.transform = `translate(${x + 26 * Math.sin(gt * 0.6 + ph)}px,${yy}px)`;
          d.style.opacity = 0.35 + 0.4 * Math.abs(Math.sin(gt * 0.5 + ph)) * (s > 20 ? 0.8 : 1);
        }
      }
    };
  };

  // ================================================================ vector drawing (silhouette / icon / coloured drawing)
  // style: flat (gradient fill), line (outline + light fill), glow (glowing outline), duotone (two tones with a patterned texture)
  function Drawing(parent, asset, boxW, boxH, o = {}) {
    const kap = el(parent, "abs", { width: boxW + "px", height: boxH + "px", transformOrigin: "50% 50%", willChange: "transform" });
    if (!asset || !asset.svg) return fallbackDrawing(kap, boxW, boxH, o);
    kap.innerHTML = asset.svg;
    const svg = kap.querySelector("svg");
    svg.setAttribute("width", boxW); svg.setAttribute("height", boxH);
    svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
    svg.style.overflow = "visible";
    const style = o.style || STYLE;
    const colored = asset.kind === "colored";
    const shapes = [...svg.querySelectorAll("path,circle,ellipse,rect,polygon,polyline,line")];
    let defs = svg.querySelector("defs"); if (!defs) { defs = document.createElementNS(SVGNS, "defs"); svg.insertBefore(defs, svg.firstChild); }
    const gid = uid("g"), pid = uid("p");
    const make = (tag, at, p = defs) => { const e = document.createElementNS(SVGNS, tag); for (const k in at) e.setAttribute(k, at[k]); p.appendChild(e); return e; };
    const lg = make("linearGradient", { id: gid, x1: "0", y1: "0", x2: "0.35", y2: "1" });
    const c1 = SCHEME.light ? THEME.accent : SHINE;
    make("stop", { offset: "0", "stop-color": c1 }, lg);
    const middlePause = make("stop", { offset: "0.45", "stop-color": THEME.accent }, lg);
    const shinePhase = (asset.svg.length % 600) / 100;      // deterministic: no flicker between parallel render chunks
    make("stop", { offset: "1", "stop-color": SECOND, "stop-opacity": SCHEME.light ? 1 : 0.85 }, lg);
    const pat = make("pattern", { id: pid, width: "8", height: "8", patternUnits: "userSpaceOnUse", patternTransform: "rotate(35) scale(" + (Math.max(asset.en, asset.size) / 300) + ")" });
    make("rect", { width: "8", height: "8", fill: SECOND }, pat);
    make("rect", { width: "3.2", height: "8", fill: THEME.accent }, pat);
    let outlined = false;
    if (!colored) {
      for (const s of shapes) {
        const f = (s.getAttribute("fill") || "").toLowerCase();
        if (f !== "none") s.removeAttribute("fill");
        const st = (s.getAttribute("stroke") || "").toLowerCase();
        if (st && st !== "none") { s.setAttribute("stroke", "currentColor"); outlined = true; }
        s.removeAttribute("style");
      }
      for (const gEl of svg.querySelectorAll("g")) { if ((gEl.getAttribute("fill") || "") !== "none") gEl.removeAttribute("fill"); gEl.removeAttribute("style"); }
      svg.style.color = THEME.accent;
      if (style === "line" || style === "glow") {
        // on a dark background the inside of the silhouette must be visible too (the old near-black fill almost hid the drawing)
        svg.style.fill = style === "glow" ? (SCHEME.light ? "rgba(255,255,255,.6)" : accentA(0.30)) : accentA(SCHEME.light ? 0.14 : 0.22);
        svg.style.stroke = style === "glow" ? SHINE : THEME.accent;
        for (const s of shapes) { s.setAttribute("vector-effect", "non-scaling-stroke"); s.setAttribute("stroke-width", style === "glow" ? 3.5 : 4); s.setAttribute("stroke-linejoin", "round"); }
      } else if (style === "duotone") svg.style.fill = `url(#${pid})`;
      else svg.style.fill = `url(#${gid})`;
    }
    // draw-on reveal: path length is normalised to 1 for outlines
    for (const s of shapes) s.setAttribute("pathLength", "1");
    // a single shadow with a small radius: a big blur is expensive on every frame (the glow comes from the scene's light halo)
    const shadow = SCHEME.light ? "drop-shadow(0 14px 14px rgba(0,0,0,.18))"
      : (style === "glow" ? `drop-shadow(0 0 8px ${accentA(.7)})` : "drop-shadow(0 18px 16px rgba(0,0,0,.45))");
    kap.style.filter = shadow;
    const lineStyle = (style === "line" || style === "glow") && !colored;
    return {
      kap, svg, asset, fallback: false,
      // p: 0→1 reveal progress (once finished the style is left alone → the browser doesn't repaint)
      draw(p) {
        p = clamp(p);
        if (p === this._last) return;
        this._last = p;
        if (lineStyle || (outlined && !colored)) {
          const q = clamp(p / 0.75);
          for (const s of shapes) { s.style.strokeDasharray = "1"; s.style.strokeDashoffset = String(1 - q); }
          svg.style.fillOpacity = clamp((p - 0.55) / 0.45);
          kap.style.clipPath = "none";
        } else {
          const q = outCubic(clamp(p));
          kap.style.clipPath = `inset(-12% ${(1 - q) * 100}% -12% -12%)`;     // curtain opening from left to right
        }
      },
      set(x, y, s = 1, op = 1, rot = 0) {
        kap.style.display = op <= 0.01 ? "none" : "block";
        kap.style.opacity = op;
        kap.style.transform = `translate(${x - boxW / 2}px,${y - boxH / 2}px) rotate(${rot}deg) scale(${s})`;
        // slowly sweeping light: the highlight on the silhouette glides slowly (breaks the static "sticker" feel)
        if (!colored && style !== "line" && style !== "glow" && style !== "duotone") {
          const z = M.sceneTime || 0;
          middlePause.setAttribute("offset", (0.42 + 0.2 * Math.sin(z * 1.1 + shinePhase)).toFixed(3));
        }
      },
    };
  }
  // if no drawing was found: an elegant placeholder (ring + glow) so no empty frame is shown
  function fallbackDrawing(kap, w, h, o) {
    const r = Math.min(w, h) * 0.36;
    kap.innerHTML = `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="overflow:visible">
      <circle cx="${w / 2}" cy="${h / 2}" r="${r}" fill="${accentA(.12)}" stroke="${THEME.accent}" stroke-width="6" pathLength="1"/>
      <circle cx="${w / 2}" cy="${h / 2}" r="${r * 0.62}" fill="none" stroke="${rgba(SHINE, .5)}" stroke-width="3" stroke-dasharray="0.02 0.04" pathLength="1"/>
      ${o.emoji ? `<text x="${w / 2}" y="${h / 2}" font-size="${r}" text-anchor="middle" dominant-baseline="central" font-family="EmojiF">${o.emoji}</text>` : ""}
    </svg>`;
    return { kap, fallback: true, draw(p) { kap.style.clipPath = `circle(${outCubic(clamp(p)) * 75}% at 50% 50%)`; },
      set(x, y, s = 1, op = 1, rot = 0) { kap.style.opacity = op; kap.style.display = op <= 0.01 ? "none" : "block";
        kap.style.transform = `translate(${x - w / 2}px,${y - h / 2}px) rotate(${rot}deg) scale(${s})`; } };
  }

  // Silhouette profile: stamps the drawing onto a small canvas and finds the top/bottom edge of each column (to position callouts).
  // In side views such as fish/sharks the tail stalk is the thinnest part → the head side is inferred from it.
  function removeProfile(asset) {
    return new Promise(ok => {
      if (!asset || !asset.svg) return ok(null);
      const im = new Image();
      const svgText = asset.svg.replace("<svg", `<svg width="${Math.round(240 * asset.en / Math.max(asset.en, asset.size))}" height="${Math.round(240 * asset.size / Math.max(asset.en, asset.size))}"`);
      im.onload = () => {
        const w = im.width, h = im.height, c = document.createElement("canvas"); c.width = w; c.height = h;
        const g = c.getContext("2d"); g.drawImage(im, 0, 0);
        let d; try { d = g.getImageData(0, 0, w, h).data; } catch (e) { return ok(null); }
        const upper = [], alt = [];
        for (let x = 0; x < w; x++) {
          let u = -1, a = -1;
          for (let y = 0; y < h; y++) if (d[(y * w + x) * 4 + 3] > 40) { if (u < 0) u = y; a = y; }
          upper.push(u < 0 ? null : u / h); alt.push(a < 0 ? null : a / h);
        }
        const thickness = i => (upper[i] === null ? 0 : alt[i] - upper[i]);
        const smallest = (a, b) => { let m = 9; for (let i = Math.floor(a * w); i < Math.floor(b * w); i++) { const k = thickness(i); if (k > 0.02) m = Math.min(m, k); } return m; };
        // the tips (nose, tail fin) are excluded: the tail stalk lies between 60-88% of the body
        const headLeft = smallest(0.6, 0.88) <= smallest(0.12, 0.4);   // if the thin tail stalk is on the right, the head is on the left
        ok({ w, upper, alt, headLeft });
      };
      im.onerror = () => ok(null);
      im.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svgText);
    });
  }

  // ---------------------------------------------------------------- shared parts
  const TITLE_Y = 250;
  function Title(root, text, o = {}) {
    if (!text) return null;
    const b = Block(root, text, { size: o.size || 76, w: 940, kinetic: true, maxH: o.maxH || 190, min: 40 });
    const line = el(root, "abs", { height: "8px", borderRadius: "4px", background: ACC, boxShadow: `0 0 20px ${accentA(.5)}`, transformOrigin: "50% 50%" });
    return {
      h: b.h,
      set(t, y = TITLE_Y, t0 = 0) {
        b.set(540, y, 1, 1); b.kinetic(t, t0, 0.06, 0.4);
        const p = outCubic(prog(t, t0 + 0.25, t0 + 0.75));
        line.style.opacity = p; line.style.width = (180 * p) + "px";
        line.style.transform = `translate(${540 - 90 * p}px,${y + b.h + 18}px)`;
      },
    };
  }
  const depth = (t, d, k) => { const e = inOut(clamp(t / Math.max(1, d))); return { s: 1 + 0.05 * k * e, y: -18 * k * e }; };

  // ================================================================ 1. illus_hero
  SCENES.illus_hero = (root, d, sc) => {
    const v = (sc.assets || {}).art;
    const ring = el(root, "abs", { width: "980px", height: "980px", left: "50px", top: "160px", borderRadius: "50%",
      border: `2px dashed ${SCHEME.light ? "rgba(0,0,0,.18)" : rgba(SHINE, .18)}`, boxSizing: "border-box" });
    const ring2 = el(root, "abs", { width: "760px", height: "760px", left: "160px", top: "270px", borderRadius: "50%",
      background: `radial-gradient(circle, ${accentA(SCHEME.light ? .20 : .32)} 0%, ${accentA(0)} 66%)` });
    const boxW = 960, boxH = 640;
    const art = Drawing(root, v, boxW, boxH, { emoji: d.emoji });
    const background = el(root, "abs", { width: "640px", height: "60px", left: "220px", top: "940px", borderRadius: "50%",
      background: `radial-gradient(ellipse, ${SCHEME.light ? "rgba(0,0,0,.20)" : "rgba(0,0,0,.45)"} 0%, rgba(0,0,0,0) 70%)` });
    const label = d.tag ? Pill(root, d.tag, { size: 38, h: 72, padX: 30, bg: ACC, color: OVER, shadow: `0 10px 30px ${accentA(.35)}` }) : null;
    const b = Block(root, d.title, { size: 96, w: 940, kinetic: true, maxH: 230, min: 48 });
    // MOTION: the drawing animates in place (it doesn't move across the screen, so silhouettes of unknown direction never walk backwards):
    // walk/run: stepping bounce + dust, swim: body wave + bubbles, fly: wing flapping + wind lines, crawl: crawling,
    // grow: grows from small, pulse: beats like a heart. idle: gentle hover.
    const motion = ["walk", "run", "swim", "fly", "crawl", "grow", "pulse"].includes(d.motion) ? d.motion : "idle";
    const part = { swim: 14, fly: 10, walk: 8, run: 10, crawl: 6 }[motion] || 0;
    const grain = Array.from({ length: part }, (_, i) => {
      const e = el(root, "abs", motion === "swim"
        ? { width: (10 + (i * 7) % 18) + "px", height: (10 + (i * 7) % 18) + "px", borderRadius: "50%", border: `3px solid ${rgba(SHINE, .55)}`, boxSizing: "border-box" }
        : motion === "fly"
          ? { width: (90 + (i * 37) % 120) + "px", height: "4px", borderRadius: "2px", background: rgba(SHINE, .35) }
          : { width: (16 + (i * 11) % 22) + "px", height: (16 + (i * 11) % 22) + "px", borderRadius: "50%", background: SCHEME.light ? "rgba(29,27,22,.18)" : rgba(SHINE, .22) });
      return { e, x: 140 + ((i * 271) % 800), phase: (i * 0.37) % 1, speed: 0.5 + (i % 3) * 0.25 };
    });
    return (t, dur) => {
      const k = depth(t, dur, 1);
      ring.style.transform = `rotate(${t * 6}deg) scale(${1 + 0.03 * k.s})`;
      ring2.style.transform = `scale(${0.9 + 0.1 * outCubic(prog(t, 0, 0.8)) + 0.03 * Math.sin(t * 1.4)})`;
      art.draw(prog(t, 0.05, 1.0));
      const g = 0.94 + 0.06 * outCubic(prog(t, 0, 0.9));
      let ax = 540, ay = 620 + 10 * Math.sin(t * 1.6), as = g, ar = 0.6 * Math.sin(t * 0.9), sx = 1, sy = 1, sk = 0;
      if (motion === "walk" || motion === "run") {
        const f = motion === "run" ? 9 : 5.5;
        ay = 640 - Math.abs(Math.sin(t * f)) * (motion === "run" ? 34 : 18); ar = (motion === "run" ? 4 : 2.2) * Math.sin(t * f);
        sy = 1 - 0.025 * Math.abs(Math.cos(t * f));
      } else if (motion === "swim") {
        ay = 620 + 22 * Math.sin(t * 1.8); ar = 3 * Math.sin(t * 1.8 + 0.6); sk = 3.5 * Math.sin(t * 3.2);
      } else if (motion === "fly") {
        ay = 600 + 30 * Math.sin(t * 1.5); ar = 3 * Math.sin(t * 1.5); sy = 0.9 + 0.1 * Math.abs(Math.cos(t * 7));
      } else if (motion === "crawl") {
        ay = 650; sx = 1 + 0.03 * Math.sin(t * 3); sy = 1 - 0.03 * Math.sin(t * 3); ar = 0;
      } else if (motion === "grow") {
        as = 0.35 + 0.65 * outCubic(prog(t, 0.1, Math.max(1.2, dur * 0.7)));
      } else if (motion === "pulse") {
        const beat = Math.pow(Math.max(0, Math.sin(t * 5.2)), 8);
        as = g * (1 + 0.07 * beat);
      }
      art.set(ax, ay + k.y, as * k.s, 1, ar);
      if (sx !== 1 || sy !== 1 || sk) {
        art.kap.style.transform += ` scale(${sx},${sy}) skewY(${sk}deg)`;
      }
      grain.forEach(p => {
        const u = (t * 0.35 * p.speed + p.phase) % 1;
        if (motion === "swim") { p.e.style.opacity = Math.sin(Math.PI * u) * 0.9; p.e.style.transform = `translate(${p.x + 20 * Math.sin(t * 2 + p.phase * 6)}px,${1000 - u * 700}px)`; }
        else if (motion === "fly") { p.e.style.opacity = Math.sin(Math.PI * u) * 0.8; p.e.style.transform = `translate(${1100 - u * 1300}px,${300 + p.phase * 640}px)`; }
        else { p.e.style.opacity = Math.sin(Math.PI * u) * 0.7; p.e.style.transform = `translate(${p.x + (u - 0.5) * 120}px,${930 - u * 60}px) scale(${0.6 + u})`; }
      });
      background.style.opacity = 0.7 + 0.15 * Math.sin(t * 1.6);
      if (label) { const [s, o] = pop(t, 0.35); label.set(540, 1005, s, o); }
      b.set(540, 1060, 1, 1); b.kinetic(t, 0.25, 0.07, 0.42);
    };
  };

  // ================================================================ 2. anatomy (labelled drawing)
  const PART = { head: [0.13, "m"], eye: [0.08, "u"], mouth: [0.03, "m"], gills: [0.22, "m"], back: [0.42, "u"],
                  fin: [0.33, "a"], belly: [0.45, "a"], tail: [0.93, "m"], body: [0.55, "m"], skin: [0.66, "u"] };
  SCENES.anatomy = (root, d, sc) => {
    const v = (sc.assets || {}).art;
    const head = Title(root, d.title, { size: 70 });
    const AX = 60, AY = 520, AW = 960, AH = 460;
    const art = Drawing(root, v, AW, AH);
    const lines = sv(el(root, "layer"), "svg", { width: W, height: H, style: "position:absolute;left:0;top:0;overflow:visible" });
    const callouts = (d.callouts || []).slice(0, 4).map((c, i) => {
      const card = el(root, "abs", Object.assign({}, GLASS, { padding: "16px 24px", maxWidth: "430px", boxSizing: "border-box" }));
      const t1 = el(card, "body", { fontSize: "38px", fontWeight: 800, color: TEXT, lineHeight: 1.15 });
      t1.textContent = c.text;
      const point = sv(lines, "circle", { r: 13, fill: THEME.accent, stroke: SCHEME.light ? "#1d1b16" : "#fff", "stroke-width": 4 });
      const halo = sv(lines, "circle", { r: 13, fill: "none", stroke: THEME.accent, "stroke-width": 3 });
      const path = sv(lines, "path", { fill: "none", stroke: SCHEME.light ? "#1d1b16" : rgba(SHINE, .85), "stroke-width": 4, "stroke-linecap": "round", pathLength: 1 });
      return { c, card, point, halo, path, i, cx: 0, cy: 0 };
    });
    // positions: computed once the silhouette profile is ready (estimated at first)
    let ready = false;
    const place = prof => {
      const ratio = v ? v.en / v.size : 2;
      let gw = AW, gh = AW / ratio; if (gh > AH) { gh = AH; gw = AH * ratio; }
      const ox = AX + (AW - gw) / 2, oy = AY + (AH - gh) / 2;
      const upperQueue = [], bottomQueue = [];
      callouts.forEach(co => {
        let [fx, place] = PART[co.c.part] || [0.5, "m"];
        if (prof && !prof.headLeft) fx = 1 - fx;
        let fy = 0.5;
        if (prof) {
          let i = Math.round(fx * (prof.w - 1)), step = 0;
          while (prof.upper[i] === null && step < prof.w) { step++; i = Math.min(prof.w - 1, Math.max(0, Math.round(fx * (prof.w - 1)) + (step % 2 ? step : -step) / 2 | 0)); }
          const u = prof.upper[i] ?? 0.3, a = prof.alt[i] ?? 0.7;
          fy = place === "u" ? u + (a - u) * 0.12 : place === "a" ? a - (a - u) * 0.12 : (u + a) / 2;
        } else fy = place === "u" ? 0.25 : place === "a" ? 0.75 : 0.5;
        co.cx = ox + fx * gw; co.cy = oy + fy * gh;
        (place === "a" ? bottomQueue : upperQueue).push(co);
      });
      // top labels above the drawing, bottom ones below; sorted by x so they don't overlap
      const arrange = (list, y) => {
        list.sort((a, b) => a.cx - b.cx);
        const n = list.length;
        list.forEach((co, j) => {
          const kw = Math.min(430, co.card.offsetWidth || 400);
          const targetX = n === 1 ? co.cx : lerp(60 + kw / 2, 1020 - kw / 2, n === 1 ? 0.5 : j / (n - 1));
          co.kx = Math.max(40 + kw / 2, Math.min(1040 - kw / 2, targetX)); co.ky = y; co.kw = kw;
        });
      };
      if (upperQueue.length > 2) bottomQueue.push(upperQueue.pop());
      if (bottomQueue.length > 2) upperQueue.unshift(bottomQueue.shift());
      arrange(upperQueue, AY - 40); arrange(bottomQueue, AY + AH + 40);
      upperQueue.forEach(co => (co.upper = true)); bottomQueue.forEach(co => (co.upper = false));
      ready = true;
    };
    place(null);
    if (M.wait) M.wait(removeProfile(v).then(p => { if (p) place(p); }));
    return (t, dur) => {
      const k = depth(t, dur, 0.6);
      if (head) head.set(t, TITLE_Y);
      art.draw(prog(t, 0.1, 1.1));
      art.set(AX + AW / 2, AY + AH / 2 + k.y * 0.5, k.s, 1);
      if (!ready) return;
      const n = callouts.length;
      callouts.forEach((co, j) => {
        const t0 = lerp(0.9, Math.max(1.2, dur * 0.62), n <= 1 ? 0 : j / (n - 1));
        const p = prog(t, t0, t0 + 0.45), q = outCubic(p);
        const kh = co.card.offsetHeight || 80;
        const ky = co.upper ? co.ky - kh : co.ky;
        co.card.style.opacity = q;
        co.card.style.transform = `translate(${co.kx - co.kw / 2}px,${ky + (co.upper ? 1 : -1) * 20 * (1 - q)}px)`;
        const ex = co.kx, ey = co.upper ? co.ky : co.ky;
        const cx = co.cx, cy = co.cy + k.y * 0.5;
        co.path.setAttribute("d", `M${cx},${cy} L${cx},${lerp(cy, ey, 0.5)} L${ex},${lerp(cy, ey, 0.5)} L${ex},${ey}`);
        co.path.style.strokeDasharray = "1"; co.path.style.strokeDashoffset = String(1 - clamp(p * 1.4));
        co.point.setAttribute("cx", cx); co.point.setAttribute("cy", cy);
        co.point.setAttribute("r", 13 * outBack(clamp(p * 2)));
        const nab = ((t - t0) % 1.4) / 1.4;
        co.halo.setAttribute("cx", cx); co.halo.setAttribute("cy", cy);
        co.halo.setAttribute("r", 13 + 30 * nab); co.halo.setAttribute("opacity", p > 0 ? (1 - nab) * 0.8 : 0);
      });
    };
  };

  // ================================================================ 3. size_compare (to-scale size comparison)
  const REF = {
    human: { svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 200"><g><ellipse cx="40" cy="16" rx="12.5" ry="14.5"/><path d="M33 30 L47 30 L48 36 Q62 38 67 46 Q70 52 70 60 L73 100 Q73 106 68 106 Q64 106 63 100 L59 62 L57 62 L58 108 L56 188 Q56 197 49 197 Q43 197 43 190 L41 118 L39 118 L37 190 Q37 197 31 197 Q24 197 24 188 L22 108 L23 62 L21 62 L17 100 Q16 106 12 106 Q7 106 7 100 L10 60 Q10 52 13 46 Q18 38 32 36 Z"/></g></svg>`,
             en: 80, size: 200, measure: 1.75, axis: "size" },
    car: { svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 450 140"><g fill-rule="evenodd"><path d="M10 92 Q8 70 30 66 L110 58 Q150 22 200 18 L290 18 Q330 20 365 56 L420 64 Q444 70 442 96 L440 108 Q438 114 430 114 L392 114 A38 38 0 0 0 318 114 L132 114 A38 38 0 0 0 58 114 L18 114 Q10 114 10 106 Z M140 58 L200 30 L250 30 L250 58 Z M264 58 L264 30 L292 30 Q320 34 345 58 Z"/><circle cx="95" cy="112" r="28"/><circle cx="355" cy="112" r="28"/></g></svg>`,
           en: 450, size: 140, measure: 4.5, axis: "en" },
    bus: { svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 330"><g fill-rule="evenodd"><path d="M20 40 Q20 10 50 10 L1140 10 Q1185 12 1190 60 L1192 270 Q1192 286 1176 286 L1020 286 A62 62 0 0 0 900 286 L330 286 A62 62 0 0 0 210 286 L36 286 Q20 286 20 270 Z M60 50 L60 150 L230 150 L230 50 Z M260 50 L260 150 L430 150 L430 50 Z M460 50 L460 150 L630 150 L630 50 Z M660 50 L660 150 L830 150 L830 50 Z M860 50 L860 150 L1030 150 L1030 50 Z M1060 50 L1060 150 L1160 150 Q1158 70 1140 50 Z"/><circle cx="270" cy="282" r="48"/><circle cx="960" cy="282" r="48"/></g></svg>`,
           en: 1200, size: 330, measure: 12, axis: "en" },
    airliner: { svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 320"><g><path d="M40 176 Q22 150 70 140 L800 120 Q880 118 940 140 Q992 160 960 186 Q910 210 800 210 L90 202 Q55 200 40 176 Z"/><path d="M70 146 L20 30 L95 30 L200 142 Z"/><path d="M50 168 L4 182 L70 188 Z"/><path d="M440 180 L590 180 L380 310 L310 310 Z"/><path d="M460 128 L560 126 L420 80 L388 80 Z"/></g></svg>`,
                en: 1000, size: 320, measure: 70, axis: "en" },
    coin: { svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><g fill-rule="evenodd"><circle cx="50" cy="50" r="49"/><path d="M50 12 A38 38 0 1 0 50.01 12 Z M50 18 A32 32 0 1 1 49.99 18 Z"/></g></svg>`,
            en: 100, size: 100, measure: 0.026, axis: "en" },
    phone: { svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 72 146"><g fill-rule="evenodd"><path d="M12 0 L60 0 Q72 0 72 12 L72 134 Q72 146 60 146 L12 146 Q0 146 0 134 L0 12 Q0 0 12 0 Z M6 14 L6 132 L66 132 L66 14 Z"/><rect x="28" y="5" width="16" height="4" rx="2"/></g></svg>`,
             en: 72, size: 146, measure: 0.15, axis: "size" },
    building: { svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 300"><g fill-rule="evenodd"><path d="M0 12 L60 0 L120 12 L120 300 L0 300 Z ${Array.from({ length: 10 }, (_, k) => [14, 50, 86].map(x => `M${x} ${26 + k * 27} L${x + 20} ${26 + k * 27} L${x + 20} ${42 + k * 27} L${x} ${42 + k * 27} Z`).join(" ")).join(" ")}"/></g></svg>`,
                en: 120, size: 300, measure: 30, axis: "size" },
  };
  const REF_NAME = { tr: { human: "İnsan", car: "Otomobil", bus: "Otobüs", airliner: "Yolcu uçağı", coin: "Madeni para",
                         phone: "Akıllı telefon", building: "10 katlı bina" },
                   de: { human: "Mensch", car: "Auto", bus: "Bus", airliner: "Flugzeug", coin: "Münze", phone: "Smartphone",
                         building: "10-stöckiges Haus" },
                   en: { human: "Human", car: "Car", bus: "Bus", airliner: "Airliner", coin: "Coin", phone: "Smartphone",
                         building: "10-storey building" } }[THEME.lang] || {};
  // The drawing's real (tight) bounds: most icon/silhouette files have empty padding, so the comparison
  // looked (a 16-pixel bus inside a 24x24 box drawn as "12 m" came out around 8 m). The viewBox is
  // tightened to the drawing itself; the aspect ratio is taken from here too.
  function tighten(asset) {
    if (!asset || !asset.svg) return asset;
    const tmp = el(document.body, "abs", { left: "-6000px", top: "0px", width: "600px", height: "600px", visibility: "hidden" });
    try {
      tmp.innerHTML = asset.svg;
      const s = tmp.querySelector("svg");
      if (!s) return asset;
      s.setAttribute("width", 600); s.setAttribute("height", 600);
      const b = s.getBBox();
      if (!(b && b.width > 0 && b.height > 0)) return asset;
      s.setAttribute("viewBox", `${b.x} ${b.y} ${b.width} ${b.height}`);
      s.removeAttribute("width"); s.removeAttribute("height");
      return Object.assign({}, asset, { svg: s.outerHTML, en: b.width, size: b.height });
    } catch (e) { return asset; } finally { tmp.remove(); }
  }
  SCENES.size_compare = (root, d, sc) => {
    const sub = d.subject || {};
    const unit = d.unit === "cm" ? 0.01 : 1;
    const L = Math.max(0.001, (+sub.size || 1) * unit);
    // the reference must be of similar size to the subject: if it's more than 9x off the drawing ends up either an ant or a giant → best reference
    let refName = REF[d.ref] ? d.ref : "human";
    const ratioFar = a => Math.abs(Math.log(L / REF[a].measure));
    if (Math.exp(ratioFar(refName)) > 9) {
      refName = Object.keys(REF).sort((a, b) => Math.abs(Math.log(L / (REF[a].measure * 1.6))) - Math.abs(Math.log(L / (REF[b].measure * 1.6))))[0];
    }
    const ref = REF[refName];
    const v = tighten((sc.assets || {}).art);
    const rv = tighten({ svg: ref.svg, en: ref.en, size: ref.size, kind: "icon" });
    const head = Title(root, d.title, { size: 70 });
    const subRatio = v && v.svg ? v.size / v.en : 0.4;                  // height / width
    // measure axis: for tall drawings (giraffe, tree, building) the given value is the height
    const axis = sub.axis === "height" || sub.axis === "length" ? sub.axis : (subRatio > 1.15 ? "height" : "length");
    const subEnM = axis === "height" ? L / subRatio : L, subSizeM = axis === "height" ? L : L * subRatio;
    const rRatio = rv.size / rv.en;
    const refEnM = ref.axis === "size" ? ref.measure / rRatio : ref.measure, refSizeM = ref.axis === "size" ? ref.measure : ref.measure * rRatio;
    const empty = Math.max(subEnM, refEnM) * 0.14;
    let scale = 820 / (subEnM + refEnM + empty);
    scale = Math.min(scale, 540 / Math.max(subSizeM, refSizeM));
    const subW = subEnM * scale, subH = subSizeM * scale, refW = refEnM * scale, refH = refSizeM * scale;
    const BACKGROUND = 1080, gap = empty * scale;
    const leftPad = axis === "height" ? 90 : 0;                      // room on the left for the vertical measure arrow
    const topW = leftPad + subW + gap + refW, x0 = 540 - topW / 2 + leftPad;
    const backgroundLine = el(root, "abs", { height: "4px", background: SCHEME.light ? "#1d1b16" : rgba(SHINE, .6), left: "60px", top: BACKGROUND + "px", transformOrigin: "0 50%", width: "960px" });
    const ruler = sv(el(root, "layer"), "svg", { width: W, height: H, style: "position:absolute;left:0;top:0" });
    const art = Drawing(root, v, Math.max(8, subW), Math.max(8, subH));
    const refC = Drawing(root, rv, Math.max(6, refW), Math.max(6, refH), { style: "flat" });
    refC.kap.style.filter = "none";
    refC.svg && (refC.svg.style.fill = SCHEME.light ? "#1d1b16" : rgba(SHINE, .9));
    // magnifier ring for a drawing that ends up very small (the comparison stays correct and the detail is visible too)
    const small = Math.min(Math.max(subW, subH), Math.max(refW, refH)) < 70;
    const ring = small ? el(root, "abs", { width: "130px", height: "130px", borderRadius: "50%", border: `4px solid ${THEME.accent}`, boxSizing: "border-box" }) : null;
    const subLbl = Txt(root, "", { size: 64, color: ACCT, glow: accentA(.4) });
    const subName = Txt(root, sub.label || "", { size: 40, w: 700, color: TEXT });
    const refLbl = Txt(root, `${REF_NAME[refName] || ""} · ${fmtSmart(ref.measure < 1 ? ref.measure * 100 : ref.measure)} ${ref.measure < 1 ? "cm" : "m"}`, { size: 34, w: 700, color: COLORS.gray });
    const ok = sv(ruler, "path", { fill: "none", stroke: THEME.accent, "stroke-width": 5, "stroke-linecap": "round" });
    const ticks = [];
    if (axis === "length") {
      const step = [0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1, 2, 5, 10, 20, 50, 100].find(a => L / a <= 12) || 100;
      for (let m = 0; m <= L + 1e-9; m += step) ticks.push(sv(ruler, "line", { x1: x0 + m * scale, x2: x0 + m * scale, y1: BACKGROUND + 14, y2: BACKGROUND + (Math.round(m / step) % 5 === 0 ? 44 : 30), stroke: SCHEME.light ? "#1d1b16" : rgba(SHINE, .55), "stroke-width": 3 }));
    }
    const writeUnit = d.unit === "cm" ? "cm" : "m";
    return (t, dur) => {
      if (head) head.set(t, TITLE_Y);
      const zp = outCubic(prog(t, 0.05, 0.6));
      backgroundLine.style.transform = `scaleX(${zp})`;
      ticks.forEach((tk, i) => tk.setAttribute("opacity", prog(t, 0.2 + i * 0.03, 0.35 + i * 0.03)));
      const p = outCubic(prog(t, 0.3, 1.1));
      art.draw(prog(t, 0.3, 1.2));
      // the subject's base sits on the ground; a gentle "breathing" motion keeps it alive
      const breath = 1 + 0.012 * Math.sin(t * 2.2);
      art.set(x0 + subW / 2 - 40 * (1 - p), BACKGROUND - subH / 2 - 2, breath, prog(t, 0.3, 0.5));
      const [rs, ro] = pop(t, 0.9, 0.45);
      refC.draw(1);
      refC.set(x0 + subW + gap + refW / 2, BACKGROUND - refH / 2 - 2, Math.min(1, Math.max(0.01, rs)), ro);
      if (ring) {
        const smallX = subW < refW ? x0 + subW / 2 : x0 + subW + gap + refW / 2, smallY = BACKGROUND - (subW < refW ? subH : refH) / 2;
        const [hs, ho] = pop(t, 1.2, 0.4);
        ring.style.opacity = ho; ring.style.transform = `translate(${smallX - 65}px,${smallY - 65}px) scale(${Math.max(0.01, hs)})`;
      }
      // measure arrow: horizontal above the subject for length, vertical to its left for height
      const op = outCubic(prog(t, 0.8, 1.5));
      if (axis === "length") {
        const okY = BACKGROUND - subH - 70, xa = x0, xb = x0 + subW * op;
        ok.setAttribute("d", `M${xa},${okY - 16} L${xa},${okY + 16} M${xa},${okY} L${xb},${okY} M${xb},${okY - 16} L${xb},${okY + 16}`);
        subLbl.set(clamp(x0 + subW / 2, 150, 930), okY - 56, 1, prog(t, 0.8, 1.0));
      } else {
        const okX = x0 - 40, ya = BACKGROUND, yb = BACKGROUND - subH * op;
        ok.setAttribute("d", `M${okX - 16},${ya} L${okX + 16},${ya} M${okX},${ya} L${okX},${yb} M${okX - 16},${yb} L${okX + 16},${yb}`);
        subLbl.set(clamp(x0 + subW / 2, 150, 930), Math.max(TITLE_Y + 150, BACKGROUND - subH - 60), 1, prog(t, 0.8, 1.0));
      }
      ok.setAttribute("opacity", prog(t, 0.8, 0.9));
      subLbl.text(`${fmtSmart((+sub.size || 0) * op, +sub.size)} ${writeUnit}`);
      subName.set(clamp(x0 + subW / 2, 170, 910), BACKGROUND + 95, 1, prog(t, 0.6, 0.9));
      refLbl.set(clamp(x0 + subW + gap + refW / 2, 170, 870), BACKGROUND + 150, 1, ro);
    };
  };

  // ================================================================ 4. map_focus (map flying from the world into a region)
  const MW = 2000;
  const proj = (lon, lat) => {
    const la = Math.max(-80, Math.min(84, lat)) * Math.PI / 180;
    return [(lon + 180) / 360 * MW, MW / 2 - (MW / (2 * Math.PI)) * Math.log(Math.tan(Math.PI / 4 + la / 2))];
  };
  SCENES.map_focus = (root, d, sc) => {
    const data = (sc.assets || {}).map || null;
    const head = Title(root, d.title, { size: 70 });
    const PX = 40, PY = 420, PW = 1000, PH = 820;
    const panel = el(root, "abs", Object.assign({}, GLASS, { left: PX + "px", top: PY + "px", width: PW + "px", height: PH + "px", overflow: "hidden", boxSizing: "border-box" }));
    const svg = sv(panel, "svg", { width: PW, height: PH, style: "position:absolute;left:0;top:0" });
    const accent = new Set((data && data.accent) || []);
    const land = sv(svg, "g", { fill: SCHEME.light ? "rgba(29,27,22,.10)" : rgba(SHINE, .10), stroke: SCHEME.light ? "rgba(29,27,22,.35)" : rgba(SHINE, .28), "stroke-width": 1.2 });
    const vg = sv(svg, "g", { fill: THEME.accent, "fill-opacity": 0.85, stroke: SCHEME.light ? "#1d1b16" : SHINE, "stroke-width": 2 });
    vg.style.filter = `drop-shadow(0 0 12px ${accentA(.7)})`;
    const grid = sv(svg, "g", { stroke: SCHEME.light ? "rgba(0,0,0,.08)" : rgba(SHINE, .07), "stroke-width": 1, fill: "none" });
    const box = [Infinity, Infinity, -Infinity, -Infinity];
    const addToBox = (x, y) => { box[0] = Math.min(box[0], x); box[1] = Math.min(box[1], y); box[2] = Math.max(box[2], x); box[3] = Math.max(box[3], y); };
    for (let lon = -180; lon <= 180; lon += 15) { const a = proj(lon, -80), b = proj(lon, 84); sv(grid, "line", { x1: a[0], y1: a[1], x2: b[0], y2: b[1], "vector-effect": "non-scaling-stroke" }); }
    for (let lat = -75; lat <= 75; lat += 15) { const a = proj(-180, lat), b = proj(180, lat); sv(grid, "line", { x1: a[0], y1: a[1], x2: b[0], y2: b[1], "vector-effect": "non-scaling-stroke" }); }
    if (data && data.countries) {
      for (const u of data.countries) {
        let pathD = "";
        const accented = accent.has(u.name);
        for (const h of u.rings) {
          let previous = null;
          h.forEach(([lon, lat], i) => {
            let [x, y] = proj(lon, lat);
            if (previous && Math.abs(x - previous) > MW / 2) x += x < previous ? MW : -MW;   // international date line
            pathD += (i ? "L" : "M") + x.toFixed(1) + "," + y.toFixed(1);
            previous = x;
            if (accented) addToBox(x, y);
          });
          pathD += "Z";
        }
        const p = sv(accented ? vg : land, "path", { d: pathD, "vector-effect": "non-scaling-stroke" });
        void p;
      }
    }
    // zone (glow with a radius) and markers
    const region = d.zone && isFinite(d.zone.lat) && isFinite(d.zone.lon) ? (() => {
      const [x, y] = proj(d.zone.lon, d.zone.lat);
      const rKm = Math.max(50, Math.min(4000, +d.zone.radius_km || 500));
      const r = (rKm / 111.32) / 360 * MW / Math.max(0.2, Math.cos(d.zone.lat * Math.PI / 180));
      addToBox(x - r, y - r); addToBox(x + r, y + r);
      const gid = uid("zg"), defs = sv(svg, "defs", {});
      const rg = sv(defs, "radialGradient", { id: gid });
      sv(rg, "stop", { offset: "0", "stop-color": THEME.accent, "stop-opacity": 0.55 });
      sv(rg, "stop", { offset: "1", "stop-color": THEME.accent, "stop-opacity": 0 });
      const full = sv(svg, "circle", { cx: x, cy: y, r, fill: `url(#${gid})` });
      const ring = sv(svg, "circle", { cx: x, cy: y, r, fill: "none", stroke: THEME.accent, "stroke-width": 3, "stroke-dasharray": "10 8", "vector-effect": "non-scaling-stroke" });
      return { x, y, r, full, ring, label: d.zone.label };
    })() : null;
    const markers = (d.markers || []).filter(m => isFinite(m.lat) && isFinite(m.lon)).slice(0, 3).map(m => {
      const [x, y] = proj(m.lon, m.lat); addToBox(x, y);
      const lbl = el(panel, "abs", { padding: "8px 18px", borderRadius: "14px", background: SCHEME.light ? "#fffdf8" : "rgba(6,10,18,.82)",
        border: `2px solid ${THEME.accent}`, color: TEXT, fontSize: "34px", fontWeight: 800, whiteSpace: "nowrap" });
      lbl.className = "abs body"; lbl.textContent = m.label;
      const point = el(panel, "abs", { width: "26px", height: "26px", borderRadius: "50%", background: THEME.accent, border: "4px solid #fff", boxSizing: "border-box", boxShadow: `0 0 20px ${accentA(.8)}` });
      const wave = el(panel, "abs", { width: "26px", height: "26px", borderRadius: "50%", border: `3px solid ${THEME.accent}`, boxSizing: "border-box" });
      return { x, y, lbl, point, wave };
    });
    const regionLabel = region && region.label ? (() => {
      const e = el(panel, "abs", { padding: "8px 18px", borderRadius: "14px", background: ACC, color: OVER, fontSize: "34px", fontWeight: 900, whiteSpace: "nowrap" });
      e.className = "abs head"; e.textContent = region.label; return e; })() : null;
    // camera: whole world → focus box (panel aspect ratio, with margin)
    const worldG = (() => { const a = proj(-180, 78), b = proj(180, -58); return [0, a[1], MW, b[1] - a[1]]; })();
    const focus = (() => {
      if (!isFinite(box[0])) return worldG;
      let [x1, y1, x2, y2] = box;
      let w = Math.max(60, x2 - x1), h = Math.max(60, y2 - y1);
      const pad = 0.45; x1 -= w * pad; y1 -= h * pad; w *= 1 + 2 * pad; h *= 1 + 2 * pad;
      const ratio = PW / PH;
      if (w / h > ratio) { const nh = w / ratio; y1 -= (nh - h) / 2; h = nh; } else { const nw = h * ratio; x1 -= (nw - w) / 2; w = nw; }
      if (w > worldG[2]) return worldG;
      return [x1, y1, w, h];
    })();
    const headG = (() => { const [x, y, w, h] = worldG; const ratio = PW / PH, nh = w / ratio; return [x, y + (h - nh) / 2, w, nh]; })();
    return (t, dur) => {
      if (head) head.set(t, TITLE_Y);
      const [ps, po] = pop(t, 0, 0.5);
      panel.style.opacity = po; panel.style.transform = `scale(${0.96 + 0.04 * Math.min(1, ps)})`;
      const u = inOut(prog(t, 0.35, 1.8)), sur = 1 - 0.04 * prog(t, 1.8, dur);
      const v = headG.map((b, i) => lerp(b, focus[i], u));
      const cx = v[0] + v[2] / 2, cy = v[1] + v[3] / 2, vw = v[2] * sur, vh = v[3] * sur;
      const vb = [cx - vw / 2, cy - vh / 2, vw, vh];
      svg.setAttribute("viewBox", vb.map(x => x.toFixed(2)).join(" "));
      const to_screen = (x, y) => [(x - vb[0]) / vb[2] * PW, (y - vb[1]) / vb[3] * PH];
      vg.setAttribute("fill-opacity", (0.25 + 0.6 * prog(t, 0.9, 1.6)).toFixed(3));
      if (region) {
        const g = prog(t, 1.2, 1.9);
        region.full.setAttribute("opacity", g * (0.85 + 0.15 * Math.sin(t * 2.4)));
        region.ring.setAttribute("opacity", g);
        region.ring.setAttribute("stroke-dashoffset", -t * 30);
        if (regionLabel) { const [ex, ey] = to_screen(region.x, region.y - region.r); regionLabel.style.opacity = prog(t, 1.5, 1.8);
          regionLabel.style.transform = `translate(${ex - regionLabel.offsetWidth / 2}px,${Math.max(20, ey - 70)}px)`; }
      }
      markers.forEach((m, j) => {
        const t0 = 1.4 + j * 0.35, [ex, ey] = to_screen(m.x, m.y), [s, o] = pop(t, t0, 0.4);
        m.point.style.opacity = o; m.point.style.transform = `translate(${ex - 13}px,${ey - 13}px) scale(${Math.max(0, s)})`;
        const nab = ((t - t0) % 1.5) / 1.5;
        m.wave.style.opacity = t > t0 ? (1 - nab) : 0; m.wave.style.transform = `translate(${ex - 13}px,${ey - 13}px) scale(${1 + nab * 3})`;
        const lw = m.lbl.offsetWidth, left = ex + 30 + lw > PW - 20;
        m.lbl.style.opacity = prog(t, t0 + 0.15, t0 + 0.4);
        m.lbl.style.transform = `translate(${left ? ex - 30 - lw : ex + 30}px,${ey - 30}px)`;
      });
    };
  };

  // ================================================================ 4b. route_map — route, moving ships, measured strait
  // The map flies into the region; the route (shipping lane, trade route, migration path) is drawn progressively and ships/vehicles
  // flow along it facing their direction. Optional: a longer alternative route (grey, dashed) and the measured distance between two shores
  // distance — at the end of the scene the camera approaches the narrow point and the measure line opens with its label.
  SCENES.route_map = (root, d, sc) => {
    const data = (sc.assets || {}).map || null;
    // full-screen atlas background (map.js): deep ocean, coastlines with water lines, raised land
    const PW = 1080, PH = 1920;
    const panel = el(root, "abs", { left: "0px", top: "0px", width: PW + "px", height: PH + "px", overflow: "hidden" });
    const A = M.AtlasBackground(panel, data);
    const svg = A.svg;
    M.Cover(panel);
    const head = Title(root, d.title, { size: 62 });
    const accents = ((data && data.accent) || []).map(name => A.countryPaint(name)).filter(Boolean);
    accents.forEach(b => { b.fill.setAttribute("fill", THEME.accent); b.goal.setAttribute("opacity", 0); });
    const box = [Infinity, Infinity, -Infinity, -Infinity];
    const add = (x, y) => { box[0] = Math.min(box[0], x); box[1] = Math.min(box[1], y); box[2] = Math.max(box[2], x); box[3] = Math.max(box[3], y); };
    const points = (d.route || []).filter(p => isFinite(p.lat) && isFinite(p.lon)).slice(0, 6).map(p => { const [x, y] = proj(p.lon, p.lat); add(x, y); return { x, y, label: p.label }; });
    const deviation = (d.detour || []).filter(p => isFinite(p.lat) && isFinite(p.lon)).slice(0, 6).map(p => { const [x, y] = proj(p.lon, p.lat); add(x, y); return { x, y }; });
    const m = d.measure && [d.measure.lat1, d.measure.lon1, d.measure.lat2, d.measure.lon2].every(isFinite) ? d.measure : null;
    const mA = m ? proj(m.lon1, m.lat1) : null, mB = m ? proj(m.lon2, m.lat2) : null;
    if (m) { add(...mA); add(...mB); }
    const pathStr = pts => pts.map((p, i) => (i ? "L" : "M") + p.x.toFixed(2) + "," + p.y.toFixed(2)).join("");
    const length = pts => pts.reduce((a, p, i) => i ? a + Math.hypot(p.x - pts[i - 1].x, p.y - pts[i - 1].y) : 0, 0);
    const deviationPath = deviation.length > 1 ? sv(svg, "path", { d: pathStr(deviation), fill: "none", stroke: SCHEME.light ? "rgba(29,27,22,.45)" : rgba(SHINE, .45),
      "stroke-width": 5, "stroke-dasharray": "10 10", "stroke-linecap": "round", "vector-effect": "non-scaling-stroke" }) : null;
    const routeShadow = points.length > 1 ? sv(svg, "path", { d: pathStr(points), fill: "none", stroke: accentA(.25), "stroke-width": 16,
      "stroke-linecap": "round", "stroke-linejoin": "round", "vector-effect": "non-scaling-stroke" }) : null;
    const route = points.length > 1 ? sv(svg, "path", { d: pathStr(points), fill: "none", stroke: THEME.accent, "stroke-width": 6,
      "stroke-linecap": "round", "stroke-linejoin": "round", "vector-effect": "non-scaling-stroke" }) : null;
    const L = length(points);
    // position on the route (0..1) → map coordinate + heading
    const onRoutePoint = u => {
      let remaining = clamp(u) * L;
      for (let i = 1; i < points.length; i++) {
        const a = points[i - 1], b = points[i], s = Math.hypot(b.x - a.x, b.y - a.y);
        if (remaining <= s || i === points.length - 1) { const f = s ? Math.min(1, remaining / s) : 0; return { x: lerp(a.x, b.x, f), y: lerp(a.y, b.y, f), aci: Math.atan2(b.y - a.y, b.x - a.x) }; }
        remaining -= s;
      }
      return { x: points[0].x, y: points[0].y, aci: 0 };
    };
    const label = (text, accented) => { const e = el(panel, "abs", { padding: "8px 18px", borderRadius: "14px", whiteSpace: "nowrap", fontSize: "32px", fontWeight: 800,
      background: accented ? ACC : (SCHEME.light ? "#fffdf8" : "rgba(6,10,18,.84)"), color: accented ? OVER : TEXT, border: `2px solid ${THEME.accent}` });
      e.className = "abs body"; e.textContent = text; return e; };
    const nShip = Math.max(0, Math.min(8, d.ships | 0));
    const SHIP = `<svg viewBox="0 0 60 30" width="58" height="29"><path d="M2 14 L44 6 L58 15 L44 24 Z" fill="${THEME.accent}" stroke="${SCHEME.light ? "#1d1b16" : "#fff"}" stroke-width="2.5"/><rect x="14" y="10" width="20" height="10" rx="2" fill="${SCHEME.light ? "#1d1b16" : "rgba(0,0,0,.45)"}"/></svg>`;
    const ships = Array.from({ length: nShip }, () => { const g = el(panel, "abs", { width: "58px", height: "29px", transformOrigin: "50% 50%" }); g.innerHTML = SHIP; return g; });
    // labels are added after the ships: they stay on top and remain readable
    const pause = points.filter(p => p.label).map(p => ({ ...p, lbl: label(p.label, false),
      point: el(panel, "abs", { width: "22px", height: "22px", borderRadius: "50%", background: THEME.accent, border: "4px solid #fff", boxSizing: "border-box" }) }));
    const deviationLabel = deviation.length > 1 && d.detour_label ? label(d.detour_label, false) : null;
    const measure = m ? sv(svg, "path", { fill: "none", stroke: "#fff", "stroke-width": 6, "stroke-linecap": "round", "vector-effect": "non-scaling-stroke" }) : null;
    const measureLabel = m && m.label ? label(m.label, true) : null;
    // camera: world → route box → (if any) the measured narrow point; the box fits the safe area of the screen (between title and subtitles)
    const boxFocus = (k, pad, least) => M.atlasFrame(k, pad, least);
    const worldG = M.atlasWorld;
    const regionG = isFinite(box[0]) ? boxFocus(box, 0.18, 30) : worldG;
    // close-up ~250 km: so the coastlines of the map data can be told apart (a strait a few km wide is the line width on the map;
    // the measure line is drawn schematically at least 180 pixels long; the label states the real distance)
    const dar = m ? boxFocus([Math.min(mA[0], mB[0]), Math.min(mA[1], mB[1]), Math.max(mA[0], mB[0]), Math.max(mA[1], mB[1])], 0.3, 14) : null;
    return (t, dur) => {
      if (head) head.set(t, 250);
      panel.style.opacity = prog(t, 0, 0.35);
      const yak = inOut(prog(t, 0.1, 1.5));
      const T2 = m ? Math.max(2.2, dur * 0.62) : dur + 1;              // start of the approach to the narrow point
      const yak2 = m ? inOut(prog(t, T2, Math.min(dur - 0.3, T2 + 1.3))) : 0;
      let v = M.atlasFlight(worldG, regionG, yak);
      if (m) v = M.atlasFlight(v, dar, yak2);
      // slow push-in after arriving (the camera never freezes)
      const sur = 1 - 0.05 * prog(t, 1.5, dur), c = [v[0] + v[2] / 2, v[1] + v[3] / 2];
      v = [c[0] - v[2] * sur / 2, c[1] - v[3] * sur / 2, v[2] * sur, v[3] * sur];
      A.camera(v);
      const to_screen = (x, y) => A.to_screen(x, y);
      const vo = prog(t, 0.8, 1.4);
      accents.forEach(b => { b.fill.setAttribute("fill-opacity", (0.62 * vo).toFixed(3)); b.edge.setAttribute("stroke-opacity", (0.85 * vo).toFixed(3)); });
      // the route is drawn
      const draw = prog(t, 0.9, Math.max(1.8, Math.min(T2, dur * 0.55)));
      if (route) {        // the line is not drawn with a dash trick but by rebuilding the first "draw" portion of the route
        const part = [];
        let remaining = draw * L;
        for (let i = 0; i < points.length; i++) {
          if (i === 0) { part.push(points[0]); continue; }
          const a = points[i - 1], b = points[i], sL = Math.hypot(b.x - a.x, b.y - a.y);
          if (remaining >= sL) { part.push(b); remaining -= sL; continue; }
          const f = sL ? remaining / sL : 0; part.push({ x: lerp(a.x, b.x, f), y: lerp(a.y, b.y, f) }); break;
        }
        const dd = draw > 0.001 ? pathStr(part) : "";
        route.setAttribute("d", dd); routeShadow.setAttribute("d", dd);
      }
      if (deviationPath) deviationPath.setAttribute("opacity", prog(t, 1.4, 1.9) * (1 - 0.6 * yak2));
      if (deviationLabel) { const p = deviation[Math.floor(deviation.length / 2)], [ex, ey] = to_screen(p.x, p.y); deviationLabel.style.opacity = prog(t, 1.6, 2.0) * (1 - yak2);
        deviationLabel.style.transform = `translate(${clamp(ex - deviationLabel.offsetWidth / 2, 16, PW - deviationLabel.offsetWidth - 16)}px,${clamp(ey + 24, 330, 1270)}px)`; }
      const placed = [];                 // label boxes placed on this frame (overlapping labels get shifted)
      pause.forEach((p, j) => {
        const [ex, ey] = to_screen(p.x, p.y), o = prog(t, 1.0 + j * 0.25, 1.3 + j * 0.25) * (1 - 0.8 * yak2);
        p.point.style.opacity = o; p.point.style.transform = `translate(${ex - 11}px,${ey - 11}px)`;
        const lw = p.lbl.offsetWidth, lh = p.lbl.offsetHeight || 52;
        let lx = ex + 24 + lw < PW - 10 ? ex + 24 : ex - 24 - lw, ly = ey - lh / 2;
        const collides = (x, y) => placed.some(r => x < r[0] + r[2] + 6 && x + lw + 6 > r[0] && y < r[1] + r[3] + 6 && y + lh + 6 > r[1]);
        for (const dy of [0, lh + 10, -(lh + 10), 2 * (lh + 10), -2 * (lh + 10)]) {
          if (!collides(lx, ey - lh / 2 + dy)) { ly = ey - lh / 2 + dy; break; }
        }
        lx = clamp(lx, 16, PW - lw - 16); ly = clamp(ly, 330, 1330 - lh);
        if (o > 0.05) placed.push([lx, ly, lw, lh]);
        p.lbl.style.opacity = o; p.lbl.style.transform = `translate(${lx}px,${ly}px)`;
      });
      // ships flow along the route, spaced out and continuously
      ships.forEach((g, i) => {
        const u = ((t - 1.2) * 0.11 + i / Math.max(1, nShip)) % 1;
        if (t < 1.2 + i * 0.15 || u > draw + 0.001) { g.style.opacity = 0; return; }
        const p = onRoutePoint(u), [ex, ey] = to_screen(p.x, p.y);
        g.style.opacity = Math.min(1, prog(t, 1.2 + i * 0.15, 1.5 + i * 0.15)) * (u < 0.04 ? u / 0.04 : u > 0.96 ? (1 - u) / 0.04 : 1);
        g.style.transform = `translate(${ex - 29}px,${ey - 14.5}px) rotate(${p.aci}rad) scale(${1.0 + 0.5 * yak2})`;
      });
      if (measure) {
        const q = outCubic(prog(t, T2 + 0.8, T2 + 1.5));
        // the measure line is extended from its midpoint to at least 180 px on screen (schematic)
        const mx = (mA[0] + mB[0]) / 2, my = (mA[1] + mB[1]) / 2, gL = Math.hypot(mB[0] - mA[0], mB[1] - mA[1]) || 1e-6;
        const leastL = 180 / PW * v[2], layer = Math.max(1, leastL / gL);
        const pA = [mx + (mA[0] - mx) * layer, my + (mA[1] - my) * layer], pB = [mx + (mB[0] - mx) * layer, my + (mB[1] - my) * layer];
        const ax = pA[0], ay = pA[1], bx = lerp(pA[0], pB[0], q), by = lerp(pA[1], pB[1], q);
        const nx = -(pB[1] - pA[1]), ny = pB[0] - pA[0], nl = Math.hypot(nx, ny) || 1, k = v[2] * 0.02;
        measure.setAttribute("d", `M${ax + nx / nl * k},${ay + ny / nl * k} L${ax - nx / nl * k},${ay - ny / nl * k} M${ax},${ay} L${bx},${by}` +
          (q > 0.98 ? ` M${pB[0] + nx / nl * k},${pB[1] + ny / nl * k} L${pB[0] - nx / nl * k},${pB[1] - ny / nl * k}` : ""));
        measure.setAttribute("opacity", prog(t, T2 + 0.8, T2 + 0.9));
        if (measureLabel) { const [ex, ey] = to_screen((mA[0] + mB[0]) / 2, (mA[1] + mB[1]) / 2); const [s2, o2] = pop(t, T2 + 1.3, 0.35);
          measureLabel.style.opacity = o2; measureLabel.style.transform = `translate(${clamp(ex - measureLabel.offsetWidth / 2, 16, PW - measureLabel.offsetWidth - 16)}px,${clamp(ey - 90, 330, 1270)}px) scale(${Math.max(0, s2)})`; }
      }
    };
  };

  // ================================================================ 5. depth_scale — cinematic descent / ascent
  // The camera descends with the subject through the water column (or the sky): light fades with depth, particles drift upwards,
  // the counter spins, to-scale reference silhouettes (building, tower, mountain) pass by; at the end the camera zooms out and shows
  // the whole scale in one frame (optionally with a much larger comparison object, e.g. Everest).
  const SHAPE = {
    // normalised silhouettes: in a 0..1 box, top y=0, base y=1; ratio = width / height
    building: { ratio: 0.2, d: "M0.30 1 L0.30 0.20 L0.38 0.20 L0.38 0.10 L0.46 0.10 L0.48 0 L0.52 0 L0.54 0.10 L0.62 0.10 L0.62 0.20 L0.70 0.20 L0.70 1 Z M0 1 L0 0.42 L0.30 0.42 L0.30 1 Z M0.70 1 L0.70 0.36 L1 0.36 L1 1 Z" },
    tower: { ratio: 0.34, d: "M0.49 0 L0.51 0 L0.55 0.30 L0.62 0.55 L0.80 0.86 L1 1 L0.70 1 Q0.5 0.80 0.30 1 L0 1 L0.20 0.86 L0.38 0.55 L0.45 0.30 Z" },
    mountain: { ratio: 2.4, d: "M0 1 L0.18 0.55 L0.27 0.62 L0.42 0.12 L0.47 0.20 L0.53 0 L0.62 0.24 L0.70 0.18 L0.84 0.58 L0.92 0.52 L1 1 Z" },
    person: { ratio: 0.32, d: "M0.5 0 A0.13 0.065 0 1 1 0.49 0 Z M0.25 0.16 L0.75 0.16 L0.85 0.55 L0.70 0.55 L0.66 1 L0.54 1 L0.5 0.62 L0.46 1 L0.34 1 L0.30 0.55 L0.15 0.55 Z" },
  };
  const hexMix = (a, b, t) => { const x = hex2rgb(a), y = hex2rgb(b); return "#" + x.map((v, i) => Math.round(v + (y[i] - v) * clamp(t)).toString(16).padStart(2, "0")).join(""); };
  const shapeGuess = l => { const s = String(l || "").toLocaleLowerCase("tr");
    return /dağ|everest|mount|berg|tepe|zirve|k2|alp/.test(s) ? "mountain" : /kule|tower|eyfel|eiffel|turm/.test(s) ? "tower"
         : /bina|gökdelen|building|empire|burj|halife|kat|haus|plaza/.test(s) ? "building" : /insan|kişi|person|mensch/.test(s) ? "person" : "none"; };
  const pickStep = interval => { const ham = interval / 6, us = Math.pow(10, Math.floor(Math.log10(Math.max(1e-9, ham))));
    for (const k of [1, 2, 2.5, 5, 10]) if (ham <= k * us) return k * us; return 10 * us; };

  SCENES.depth_scale = (root, d, sc) => {
    const v = (sc.assets || {}).art;
    const down = d.direction !== "up";
    const max = Math.max(1e-9, +d.max || 1), unit = d.unit || "";
    const direction = down ? 1 : -1;                         // world y: down (+) is depth, up (-) is height
    const compare = d.compare && +d.compare.value > 0 ? { label: d.compare.label || "", value: +d.compare.value,
      shape: d.compare.shape || shapeGuess(d.compare.label) } : null;
    // colours: surface (lit) → middle (dark shade of the palette accent) → bottom (almost black)
    const ZK = (TS && TS.background) || ["#0b2a3a", "#06121c", "#020609"];
    // labels on a dark, semi-transparent background: readable both in a bright sky and in the dark depths
    const LABEL = { padding: "10px 20px", boxSizing: "border-box", whiteSpace: "nowrap", borderRadius: "18px",
      background: rgba(hexMix(ZK[2], "#000000", 0.3), 0.74), border: `2px solid ${rgba(SHINE, .28)}` };
    const S0 = hexMix(THEME.accent, ZK[0], 0.5), S1 = hexMix(THEME.accent, ZK[1], 0.84), S2 = hexMix(ZK[2], "#000000", 0.6);
    const SKY0 = hexMix(SHINE, THEME.accent, 0.3), SKY1 = hexMix(ZK[0], THEME.accent, 0.3);   // horizon light, top dark
    const color = f => f < 0.35 ? hexMix(S0, S1, f / 0.35) : hexMix(S1, S2, (f - 0.35) / 0.65);
    const su = el(root, "abs", { left: "-60px", top: "-60px", width: (W + 120) + "px", height: (H + 120) + "px" });
    su.setAttribute("data-background", "1");
    const sky = el(root, "abs", { left: "-60px", top: "-60px", width: (W + 120) + "px", height: "0px" });
    sky.setAttribute("data-background", "1");
    // light beams (down from the surface, fading with depth)
    const beam = sv(el(root, "layer"), "svg", { width: W, height: H, style: "position:absolute;left:0;top:0;overflow:visible" });
    const beams = [0, 1, 2, 3, 4].map(i => sv(beam, "polygon", { fill: rgba(SHINE, 0.07 + 0.03 * (i % 2)) }));
    const world = sv(el(root, "layer"), "svg", { width: W, height: H, style: "position:absolute;left:0;top:0;overflow:visible" });
    const surfaceLine = sv(world, "path", { fill: "none", stroke: rgba(SHINE, .85), "stroke-width": 5, "stroke-linecap": "round" });
    // reference silhouettes (to scale): in down mode the top is at the surface, the base at its own value; the comparison object sits above the surface
    const refs = (d.items || []).slice(0, 4).map((it, i) => ({ it, value: +it.value || 0, shape: it.shape || shapeGuess(it.label), i }));
    const shapeEl = (shape, colorS) => shape && SHAPE[shape] ? sv(world, "path", { d: SHAPE[shape].d, fill: colorS, stroke: rgba(SHINE, .75),
      "stroke-width": 3, "vector-effect": "non-scaling-stroke", "stroke-linejoin": "round" }) : null;
    // silhouettes: dark fill + light outline: readable both in bright water and in the sky
    refs.forEach(r => { r.el = shapeEl(r.shape, rgba(hexMix(ZK[2], THEME.accent, 0.15), 0.55)); });
    const compareEl = compare ? shapeEl(compare.shape === "none" ? "mountain" : compare.shape, hexMix(ZK[1], THEME.accent, 0.3)) : null;
    const lastCard = el(root, "abs", LABEL);
    lastCard.innerHTML = `<div class="head" style="font-size:44px;color:${ACCT};line-height:1.05">${fmtSmart(max)} ${unit}</div>`;
    // marker lines and labels
    const marker = refs.map(r => {
      const cz = sv(world, "line", { stroke: rgba(SHINE, .7), "stroke-width": 3, "stroke-dasharray": "14 12" });
      const card = el(root, "abs", LABEL);
      card.innerHTML = `<div class="head" style="font-size:40px;color:${ACCT};line-height:1.05">${fmtSmart(r.value)} ${unit}</div>` +
        `<div class="body" style="font-size:30px;font-weight:700;color:var(--text);line-height:1.1;margin-top:2px">${M.esc ? M.esc(r.it.label) : String(r.it.label).replace(/[<>&]/g, "")}</div>`;
      return Object.assign(r, { cz, card });
    });
    const compareCard = compare ? el(root, "abs", LABEL) : null;
    if (compareCard) compareCard.innerHTML = `<div class="head" style="font-size:40px;color:${ACCT};line-height:1.05">${fmtSmart(compare.value)} ${unit}</div>` +
      `<div class="body" style="font-size:30px;font-weight:700;color:var(--text);line-height:1.1;margin-top:2px">${String(compare.label).replace(/[<>&]/g, "")}</div>`;
    // ruler (ticks reused depending on the world scale)
    const ruler = [...Array(16)].map(() => ({ c: el(root, "abs", { left: "56px", width: "34px", height: "3px", background: rgba(SHINE, .55) }),
      t: el(root, "abs body", { left: "100px", fontSize: "28px", fontWeight: 700, color: rgba(SHINE, .75), whiteSpace: "nowrap" }) }));
    // particles (marine snow / dust): drift upwards, more visible with depth
    const r0 = rng(SEED + 7);
    const particle = [...Array(42)].map(() => ({ x: r0() * W, y: r0() * H, b: 2 + r0() * 5, k: 0.35 + r0() * 0.9,
      e: el(root, "abs", { width: "8px", height: "8px", borderRadius: "50%", background: SHINE }) }));
    particle.forEach(q => { q.e.style.width = q.e.style.height = q.b + "px"; });
    // subject and bubbles
    const OW = 320, OH = 200;
    const art = v ? Drawing(root, v, OW, OH) : null;
    const point = art ? null : el(root, "abs", { width: "46px", height: "46px", borderRadius: "50%", background: THEME.accent,
      boxShadow: `0 0 40px ${accentA(.9)}`, border: `5px solid ${rgba(SHINE, .9)}`, boxSizing: "border-box" });
    const bubble = [...Array(10)].map((_, i) => ({ f: i / 10, e: el(root, "abs", { width: "14px", height: "14px", borderRadius: "50%",
      border: `3px solid ${rgba(SHINE, .7)}`, boxSizing: "border-box" }) }));
    const head = Title(root, d.title, { size: 62 });
    const counter = Txt(root, "", { size: 120, color: ACCT, glow: accentA(.45), anchor: "rm" });
    const unitT = Txt(root, unit, { size: 46, w: 800, color: TEXT, anchor: "lm" });

    // camera: descent (ppm1, follows the subject) → zoom out (ppm2, the whole scale)
    const ALT = 1230, UPPER = 560;                       // screen band the scale must fit into when zoomed out (above the subtitles)
    const upper = compare && down ? -compare.value : (compare && !down ? -Math.max(max, compare.value) : (down ? 0 : -max));
    const alt = down ? max : 0;
    const ppm1 = H / (max * 0.42), ppm2 = (ALT - UPPER) / Math.max(1e-9, alt - upper) * 0.92;
    const center2 = (upper + alt) / 2;
    const screenY = (m, cam, ppm) => 860 + (m - cam) * ppm;     // world → screen

    return (t, dur) => {
      const t1 = Math.max(1.2, dur * (compare ? 0.56 : 0.66)), t2 = Math.max(t1 + 0.6, dur * 0.86);
      const p = inOut(prog(t, 0.25, t1));                       // descent progress
      const z = inOut(prog(t, t1 + 0.1, t2));                   // zoom out
      const deep = max * p, oy = direction * deep;                 // the subject's world y
      const ppm = ppm1 + (ppm2 - ppm1) * z;
      const cam = oy + (center2 - oy) * z - (1 - z) * 0;        // camera centre
      const Y = m => screenY(m, cam, ppm);
      // water / sky colours
      const surfaceY = Y(0);
      const fr = m => down ? clamp(m / max) : clamp(-m / max);
      const upperM = cam + (0 - 860) / ppm, altM = cam + (H - 860) / ppm;
      if (down) {
        const a0 = Math.max(0, upperM);
        su.style.top = (Math.max(-60, surfaceY)) + "px";
        su.style.height = (H + 120 - Math.max(0, surfaceY + 60)) + "px";
        su.style.background = `linear-gradient(180deg, ${color(fr(a0))} 0%, ${color(fr((a0 + altM) / 2))} 55%, ${color(fr(altM))} 100%)`;
        sky.style.height = Math.max(0, surfaceY + 60) + "px";
        sky.style.background = `linear-gradient(180deg, ${SKY1} 0%, ${SKY0} 100%)`;
      } else {
        // up: the sky darkens with altitude; the ground is at the bottom
        su.style.top = "-60px"; su.style.height = (H + 120) + "px";
        su.style.background = `linear-gradient(180deg, ${color(fr(Math.min(0, upperM)))} 0%, ${color(fr(Math.min(0, altM)))} 100%)`;
        sky.style.top = Math.min(H + 60, surfaceY) + "px"; sky.style.height = Math.max(0, H + 60 - surfaceY) + "px";
        sky.style.background = `linear-gradient(180deg, ${hexMix(ZK[0], "#000000", 0.2)} 0%, ${ZK[2]} 100%)`;
      }
      // surface wave
      let dP = "";
      for (let x = -20; x <= W + 20; x += 30) dP += (x < 0 ? "M" : "L") + x + "," + (surfaceY + 7 * Math.sin(x * 0.012 + t * 2.2)).toFixed(1);
      surfaceLine.setAttribute("d", dP);
      surfaceLine.style.opacity = surfaceY > -40 && surfaceY < H + 40 ? 1 : 0;
      // beams: downwards from the surface, fading with depth
      const hz = down ? clamp(1 - fr(Math.max(0, upperM)) * 2.6) * (1 - 0.6 * z) : 0;
      beams.forEach((pl, i) => {
        const x0 = 120 + i * 200 + 40 * Math.sin(t * 0.6 + i), gen = 70 + 30 * (i % 3), size = 1400;
        const y0 = Math.max(-40, surfaceY);
        pl.setAttribute("points", `${x0},${y0} ${x0 + gen},${y0} ${x0 + gen * 3 + 260},${y0 + size} ${x0 + 160},${y0 + size}`);
      });
      beam.style.opacity = hz;
      // reference silhouettes and markers
      const SX = 300;                                         // horizontal centre of the silhouettes
      refs.forEach((r, i) => {
        const yT = down ? Y(0) : Y(-r.value), yB = down ? Y(r.value) : Y(0);
        if (r.el) {
          const h = Math.max(1, yB - yT), w = h * SHAPE[r.shape].ratio;
          r.el.setAttribute("transform", `translate(${SX + (i - (refs.length - 1) / 2) * Math.min(160, w + 30) - w / 2},${yT}) scale(${w},${h})`);
          r.el.style.opacity = 0.35 + 0.65 * Math.max(z, clamp((p * max - r.value * 0.5) / Math.max(1e-9, r.value * 0.5)));
        }
        const yy = Y(direction * r.value);
        r.cz.setAttribute("x1", 120); r.cz.setAttribute("x2", W - 40); r.cz.setAttribute("y1", yy); r.cz.setAttribute("y2", yy);
        const passed = clamp((deep - r.value) / (max * 0.04) + 1);
        // when zoomed out the labels of small references overlap: only the ones spaced far enough apart remain
        const crowd = refs.some(o => o !== r && o.value > r.value && Math.abs(o.value - r.value) * ppm < 90);
        const g = Math.max(passed * (1 - z), z * (crowd ? 0 : 1) * clamp((r.value * ppm) / 70));
        r.cz.style.opacity = 0.25 + 0.75 * g;
        r.card.style.opacity = g;
        const kh = r.card.offsetHeight || 96;
        r.card.style.transform = `translate(${W - 60 - (r.card.offsetWidth || 360)}px,${yy - kh - 10 - i * 4}px) scale(${0.9 + 0.1 * g})`;
      });
      if (compareEl) {
        const yT = Y(-compare.value), yB = Y(0), h = Math.max(1, yB - yT), sk = SHAPE[compare.shape] || SHAPE.mountain, w = Math.min(W * 1.1, h * sk.ratio);
        compareEl.setAttribute("transform", `translate(${W / 2 - w / 2},${yT}) scale(${w},${h})`);
        compareEl.style.opacity = clamp((z - 0.72) * 4);
        compareCard.style.opacity = clamp((z - 0.6) * 2.5);
        compareCard.style.transform = `translate(${W / 2 + 70}px,${yT + 10}px)`;
      }
      // ruler
      const step = pickStep((altM - upperM));
      const head0 = Math.ceil(upperM / step) * step;
      ruler.forEach((c, i) => {
        const m = head0 + i * step, y = Y(m), see = y > 330 && y < H - 120 && (down ? m >= 0 : m <= 0);
        c.c.style.opacity = c.t.style.opacity = see ? clamp(1 - 2 * z) : 0;
        c.c.style.transform = c.t.style.transform = `translate(0,${y - 1}px)`;
        c.t.style.transform = `translate(0,${y - 18}px)`;
        if (see) c.t.textContent = `${fmtSmart(Math.abs(m), step)} ${unit}`;
      });
      // particles: drift upwards as the camera descends (parallax); more visible in the depths
      const flow = cam * ppm1;
      particle.forEach(q => {
        const y = ((q.y - flow * q.k * 0.18) % H + H) % H;
        q.e.style.transform = `translate(${q.x + 10 * Math.sin(t * 0.7 + q.y)}px,${y}px)`;
        q.e.style.opacity = (down ? (0.15 + 0.5 * fr(Math.max(0, cam))) : 0.35) * (1 - z) * (surfaceY < y ? 1 : 0);
      });
      // subject: in the middle of the screen during the descent (the camera follows it); shrinks to its real position on zoom-out
      const ox = lerp(620, SX + 300, z), oyE = Y(oy);
      const os = lerp(1, 0.5, z);
      if (art) { art.draw(prog(t, 0, 0.6)); art.set(ox, oyE, os, prog(t, 0, 0.3), (down ? 12 : -12) * (1 - z) + 3 * Math.sin(t * 2)); }
      if (point) point.style.transform = `translate(${ox - 23}px,${oyE - 23}px) scale(${os})`;
      lastCard.style.opacity = clamp((z - 0.6) * 2.5);
      lastCard.style.transform = `translate(${ox + 90}px,${oyE - 30}px)`;
      bubble.forEach(b => {
        const f = ((t * 0.6 + b.f) % 1);
        b.e.style.transform = `translate(${ox + 40 * Math.sin(b.f * 9 + t)}px,${oyE - 40 - f * 380}px) scale(${1 - f * 0.6})`;
        b.e.style.opacity = down ? (1 - f) * 0.8 * (1 - z) * prog(t, 0.3, 0.6) : 0;
      });
      if (head) head.set(t, TITLE_Y);
      const shown = z > 0.02 ? max : deep;
      counter.text(fmtSmart(shown, max));
      counter.set(W - 210, 400, 1, prog(t, 0.2, 0.5));
      unitT.set(W - 196, 408, 1, prog(t, 0.2, 0.5));
    };
  };


  // ================================================================ mechanism — animates HOW an event happens
  // The subject's drawing is on stage; steps act in turn on the relevant point of the subject (bottom / top / front / back / centre) as a physical
  // effect: push arrows, impact rings, air-pocket bubbles, flow particles, heat, spark, rotation.
  // The ambient layer (water surface, ground, air) shows where the event takes place. Reusable for any topic.
  SCENES.mechanism = (root, d, sc) => {
    const v = (sc.assets || {}).art;
    const head = Title(root, d.title, { size: 64 });
    const ambient = d.medium || "none";
    const AX = 90, AY = 470, AW = 900, AH = 430;
    const ratio = v ? v.en / v.size : 2;
    let gw = AW, gh = AW / ratio; if (gh > AH) { gh = AH; gw = AH * ratio; }
    const ox = AX + (AW - gw) / 2, oy = AY + (AH - gh) / 2, cx = ox + gw / 2, cy = oy + gh / 2;
    const SURFACE = oy + gh * 0.97;                              // water surface / ground: the subject's base
    // ambient
    const ambientLayer = el(root, "layer", {});
    if (ambient === "water") {
      const SU = hexMix("#2f8fc4", THEME.accent, 0.2);       // water is water-coloured regardless of the palette
      ambientLayer.style.background = `linear-gradient(180deg, transparent 0px, transparent ${SURFACE}px, ${rgba(SU, .45)} ${SURFACE}px, ${rgba(SU, .18)} ${SURFACE + 380}px, transparent ${SURFACE + 560}px)`;
    } else if (ambient === "ground") {
      ambientLayer.style.background = `linear-gradient(180deg, transparent ${SURFACE}px, ${rgba(SHINE, .10)} ${SURFACE}px, transparent ${SURFACE + 300}px)`;
    }
    const svgK = sv(el(root, "layer"), "svg", { width: W, height: H, style: "position:absolute;left:0;top:0;overflow:visible" });
    const surface = ambient === "water" || ambient === "ground"
      ? sv(svgK, "path", { fill: "none", stroke: rgba(SHINE, ambient === "water" ? .8 : .5), "stroke-width": 5, "stroke-linecap": "round" }) : null;
    const art = Drawing(root, v, gw, gh);
    const effectK = sv(el(root, "layer"), "svg", { width: W, height: H, style: "position:absolute;left:0;top:0;overflow:visible" });
    let headLeft = true;
    if (M.wait && v) M.wait(removeProfile(v).then(p => { if (p) headLeft = p.headLeft; }));
    const point = at => {
      const on = headLeft ? ox + gw * 0.12 : ox + gw * 0.88, back = headLeft ? ox + gw * 0.85 : ox + gw * 0.15;
      return at === "top" ? [cx, oy + gh * 0.12] : at === "bottom" ? [cx, SURFACE] : at === "front" ? [on, cy]
           : at === "back" ? [back, cy] : [cx, cy];
    };
    const forward = () => (headLeft ? -1 : 1);                 // direction the subject faces (x)
    // arrow drawing: thick shaft + head; appears "growing" via pathLength
    const ok = () => {
      const g = sv(effectK, "g", {});
      g.style.filter = `drop-shadow(0 0 10px ${accentA(.8)})`;
      const body = sv(g, "path", { fill: "none", stroke: THEME.accent, "stroke-width": 24, "stroke-linecap": "round", pathLength: 1 });
      const three = sv(g, "path", { fill: THEME.accent, stroke: rgba(SHINE, .9), "stroke-width": 3 });
      return { g, draw(x1, y1, x2, y2, p) {
        const xe = x1 + (x2 - x1) * p, ye = y1 + (y2 - y1) * p, a = Math.atan2(y2 - y1, x2 - x1);
        body.setAttribute("d", `M${x1},${y1} L${xe},${ye}`);
        const L = 56, Wd = 38, bx = xe - Math.cos(a) * L, by = ye - Math.sin(a) * L;
        three.setAttribute("d", `M${xe + Math.cos(a) * 6},${ye + Math.sin(a) * 6} L${bx - Math.sin(a) * Wd},${by + Math.cos(a) * Wd} L${bx + Math.sin(a) * Wd},${by - Math.cos(a) * Wd} Z`);
        g.style.opacity = p > 0 ? 1 : 0;
      } };
    };
    const steps = (d.steps || []).slice(0, 4).map((st, i) => {
      const e = { st, i, kind: st.effect || "push_down", at: st.at || "center" };
      e.ok = ["push_down", "push_up", "push_back", "push_forward"].includes(e.kind) ? ok() : null;
      e.rings = ["ripple", "push_down"].includes(e.kind) ? [0, 1, 2].map(() => sv(effectK, "ellipse", { fill: "none", stroke: rgba(SHINE, .8), "stroke-width": 5 })) : [];
      e.pocket = e.kind === "bubbles" ? sv(effectK, "path", { fill: "rgba(255,255,255,.16)", stroke: rgba(SHINE, .95), "stroke-width": 5 }) : null;
      e.bubble = e.kind === "bubbles" ? [...Array(14)].map((_, k) => ({ k, c: sv(effectK, "circle", { fill: rgba(SHINE, .18), stroke: rgba(SHINE, .9), "stroke-width": 3 }) })) : [];
      e.flow = e.kind === "flow" ? [...Array(16)].map((_, k) => ({ k, c: sv(effectK, "circle", { r: 9, fill: THEME.accent }) })) : [];
      e.isi = e.kind === "heat" ? [0, 1, 2, 3].map(() => sv(effectK, "path", { fill: "none", stroke: WARM_COLOR, "stroke-width": 7, "stroke-linecap": "round" })) : [];
      e.spark = e.kind === "spark" ? [...Array(10)].map(() => sv(effectK, "line", { stroke: ACC, "stroke-width": 6, "stroke-linecap": "round" })) : [];
      e.turn = e.kind === "rotate" ? sv(effectK, "path", { fill: "none", stroke: THEME.accent, "stroke-width": 12, "stroke-linecap": "round", pathLength: 1 }) : null;
      e.name = Pill(root, `${i + 1}. ${st.text}`, { size: 38, h: 76, padX: 30 });
      return e;
    });
    const n = steps.length;
    const points = steps.map((_, i) => el(root, "abs", { width: "18px", height: "18px", borderRadius: "50%", background: rgba(SHINE, .3),
      transform: `translate(${540 - (n - 1) * 17 + i * 34 - 9}px, 1222px)` }));
    return (t, dur) => {
      if (head) head.set(t, 250);
      const head0 = 0.35, uz = Math.max(0.8, (dur * 0.92 - head0) / Math.max(1, n));
      const active = Math.min(n - 1, Math.max(0, Math.floor((t - head0) / uz)));
      // the subject's reaction: push down → bounce up, push forward → slide ahead
      let dx = 0, dy = 0;
      steps.forEach((e, i) => {
        const q = clamp((t - head0 - i * uz) / uz);            // 0→1 progress of this step
        const hit = q > 0 && q < 1 ? Math.sin(q * Math.PI) : 0;
        if (e.kind === "push_down") dy -= 14 * hit;
        if (e.kind === "push_forward") dx += 18 * hit * forward();
      });
      art.draw(prog(t, 0, 0.6));
      art.set(cx + dx, cy + dy + 4 * Math.sin(t * 3), 1, 1, 0);
      if (surface) {
        let p = "";
        for (let x = -20; x <= W + 20; x += 24) p += (x < 0 ? "M" : "L") + x + "," + (SURFACE + 6 * Math.sin(x * 0.02 + t * 3)).toFixed(1);
        surface.setAttribute("d", p);
      }
      steps.forEach((e, i) => {
        const q = clamp((t - head0 - i * uz) / uz), skip = t - head0 - i * uz;
        const visible = skip >= 0 ? (i === active ? 1 : 0.28) : 0;      // the trail of past steps stays faint
        const [x, y] = point(e.at);
        const repeat = skip >= 0 ? ((skip % uz) / uz) : 0;              // cyclic motion within a step
        if (e.ok) {
          const L = 260, f = forward();
          let [x1, y1, x2, y2] = e.kind === "push_down" ? [x + 70, y - L + 40, x + 70, y + 60] : e.kind === "push_up" ? [x + 70, y + 160, x + 70, y - L + 60]
            : e.kind === "push_back" ? [x, y, x - f * L, y] : [x, y, x + f * L, y];
          // horizontal arrows must not overflow the screen: the tip stays at the edge, the shaft overlaps the drawing if needed
          if (y1 === y2) { x2 = Math.max(80, Math.min(W - 80, x2)); if (Math.abs(x2 - x1) < 200) x1 = x2 - Math.sign(x2 - x1 || f) * 200; }
          e.ok.draw(x1, y1, x2, y2, outCubic(clamp(q * 2.2)));
          e.ok.g.style.opacity = visible;
        }
        e.rings.forEach((h, k) => {
          const r = clamp(repeat * 1.3 - k * 0.22), yy = e.kind === "push_down" ? SURFACE : y;
          h.setAttribute("cx", x); h.setAttribute("cy", yy);
          h.setAttribute("rx", 40 + 230 * r); h.setAttribute("ry", 12 + 60 * r);
          h.style.opacity = skip >= 0 && i === active ? (1 - r) * 0.9 : 0;
        });
        if (e.pocket) {
          // air pocket: a cavity that opens into the water under the foot, then closes
          const ac = Math.sin(clamp(repeat * 1.15) * Math.PI), yy = e.at === "bottom" ? SURFACE : y;
          const gen = 70 + 60 * ac, der = 230 * ac;
          e.pocket.setAttribute("d", `M${x - gen},${yy} C${x - gen},${yy + der * 0.8} ${x - gen * 0.4},${yy + der} ${x},${yy + der} C${x + gen * 0.4},${yy + der} ${x + gen},${yy + der * 0.8} ${x + gen},${yy} Z`);
          e.pocket.style.opacity = visible * (ac > 0.02 ? 1 : 0);
        }
        e.bubble.forEach(b => {
          const a = b.k * 2.4, yar = 40 + 70 * ((b.k * 37) % 10) / 10, buy = clamp(q * 1.6);
          const close = clamp((q - 0.75) * 4);                   // the air pocket closes at the end
          b.c.setAttribute("cx", x + Math.cos(a) * yar * buy * 1.6);
          b.c.setAttribute("cy", (e.at === "bottom" ? SURFACE + 150 : y) + Math.sin(a) * yar * buy * 0.8 - 60 * repeat);
          b.c.setAttribute("r", (12 + (b.k % 4) * 9) * buy * (1 - 0.7 * close));
          b.c.style.opacity = visible;
        });
        e.flow.forEach(p => {
          const f = ((t * 0.5 + p.k / 16) % 1), back = point("back"), on = point("front");
          p.c.setAttribute("cx", lerp(back[0], on[0], f)); p.c.setAttribute("cy", cy + 40 * Math.sin(f * Math.PI * 2 + p.k));
          p.c.style.opacity = skip >= 0 ? (i === active ? 0.95 : 0.25) * Math.sin(f * Math.PI) : 0;
        });
        e.isi.forEach((h, k) => {
          const xx = x - 90 + k * 60, yy = y - 40 - 120 * ((repeat + k * 0.25) % 1);
          h.setAttribute("d", `M${xx},${yy + 90} q 18,-22 0,-45 q -18,-22 0,-45`);
          h.style.opacity = visible * (1 - ((repeat + k * 0.25) % 1));
        });
        e.spark.forEach((c, k) => {
          const a = k / 10 * Math.PI * 2, r1 = 30 + 80 * repeat, r2 = r1 + 50;
          c.setAttribute("x1", x + Math.cos(a) * r1); c.setAttribute("y1", y + Math.sin(a) * r1);
          c.setAttribute("x2", x + Math.cos(a) * r2); c.setAttribute("y2", y + Math.sin(a) * r2);
          c.style.opacity = visible * (1 - repeat);
        });
        if (e.turn) {
          const r = 120, a0 = t * 2.4;
          e.turn.setAttribute("d", `M${x + r * Math.cos(a0)},${y + r * Math.sin(a0)} A${r},${r} 0 1 1 ${x + r * Math.cos(a0 + 4.5)},${y + r * Math.sin(a0 + 4.5)}`);
          e.turn.style.strokeDasharray = "1"; e.turn.style.strokeDashoffset = String(1 - clamp(q * 2));
          e.turn.style.opacity = visible;
        }
        // step text: only the active step, at the bottom (above the subtitles)
        const [s0, o0] = pop(t, head0 + i * uz, 0.35);
        e.name.set(540, 1140, s0, i === active ? o0 : 0);
        points[i].style.background = i <= active && skip >= 0 ? THEME.accent : rgba(SHINE, .3);
      });
    };
  };
  const WARM_COLOR = "#ff6a3d";

  // ================================================================ 6. icon_stats (value cards with icons)
  SCENES.icon_stats = (root, d, sc) => {
    const icons = (sc.assets || {}).icons || [];
    const head = Title(root, d.title, { size: 70 });
    const n = Math.min(3, (d.items || []).length);
    const KH = 220, SEARCH = 40, topH = n * KH + (n - 1) * SEARCH;
    const upper = Math.max(d.title ? 470 : 360, 780 - topH / 2);     // gather the cards in the middle of the screen
    const lines = (d.items || []).slice(0, 3).map((it, i) => {
      const card = el(root, "abs", Object.assign({}, GLASS, { left: "70px", width: "940px", height: KH + "px", boxSizing: "border-box" }));
      const circle = el(card, "abs", { left: "34px", top: (KH / 2 - 70) + "px", width: "140px", height: "140px", borderRadius: "50%",
        background: accentA(SCHEME.light ? .18 : .16), border: `3px solid ${THEME.accent}`, boxSizing: "border-box" });
      const ik = Drawing(card, icons[i] ? Object.assign({}, icons[i], { kind: "icon" }) : null, 84, 84, { style: "flat" });
      if (!icons[i] && ik.kap) ik.kap.innerHTML = `<div style="width:84px;height:84px;display:flex;align-items:center;justify-content:center;font-size:56px;font-weight:900;color:${ACCT}" class="head">${i + 1}</div>`;
      if (ik.svg) { ik.svg.style.fill = THEME.accent; ik.svg.style.color = THEME.accent; ik.kap.style.filter = `drop-shadow(0 0 12px ${accentA(.5)})`; }
      const value = el(card, "abs head", { left: "210px", top: "34px", fontSize: "84px", color: ACCT, whiteSpace: "nowrap", lineHeight: 1 });
      value.textContent = it.value;
      const label = el(card, "abs body", { left: "212px", top: "130px", fontSize: "40px", fontWeight: 700, color: TEXT, width: "700px", lineHeight: 1.15 });
      label.textContent = it.label;
      M.fitText(value, 700, 100, 40);
      return { card, circle, ik, y: upper + i * (KH + SEARCH) };
    });
    return (t, dur) => {
      if (head) head.set(t, TITLE_Y);
      lines.forEach((s, i) => {
        const t0 = lerp(0.25, Math.max(0.6, dur * 0.45), n <= 1 ? 0 : i / (n - 1));
        const q = outCubic(prog(t, t0, t0 + 0.5));
        s.card.style.opacity = q;
        s.card.style.transform = `translate(${(1 - q) * (i % 2 ? 120 : -120)}px,${s.y}px)`;
        const [ds] = pop(t, t0 + 0.15, 0.45);
        s.circle.style.transform = `scale(${Math.max(0, ds)})`;
        s.ik.draw(prog(t, t0 + 0.2, t0 + 0.9));
        s.ik.set(34 + 70, KH / 2, 1 + 0.04 * Math.sin((t - t0) * 2.2), q, 0);
      });
    };
  };

  // ================================================================ scene background variety
  // When the whole video ran on the same background it felt like a "slideshow". Some photo-less scenes get their own background:
  // a spotlight, a second colour tone or a huge faint watermark of the scene's keyword/number (depth tied to the topic).
  // the watermark is only used when the scene contains a number/year (a random word would look meaningless)
  function keyPhrase(sc) {
    const d = sc.data || {};
    if (typeof d.value === "number") return String(Math.round(d.value)).slice(0, 6);
    const candidate = [d.title, d.label, d.text, d.kicker, ...(d.lines || [])].filter(Boolean).join(" ");
    const number = String(candidate).match(/\d[\d.,]*/);
    return number ? number[0].replace(/[.,]$/, "").slice(0, 6) : "";
  }
  M.sceneBackground = function (root, sc, i) {
    if (!TS || ["type_punch", "hook_title", "question_cta", "map_focus"].includes(sc.type)) return null;
    let kind = ["", "spot", "filigran", "tone"][i % 4];
    if (!kind) return null;
    if (kind === "filigran" && !keyPhrase(sc)) kind = "spot";
    // may shift when the scene is centred vertically: the background layer is large enough to overflow
    const layer = el(root, "abs", { left: "-60px", top: "-420px", width: (W + 120) + "px", height: (H + 840) + "px" });
    layer.dataset.background = "1";
    if (kind === "spot") {
      layer.style.background = SCHEME.light
        ? `radial-gradient(ellipse 70% 45% at 50% 40%, rgba(255,255,255,.55) 0%, rgba(0,0,0,0) 70%), linear-gradient(180deg, ${TS.light_background[0]}, ${TS.light_background[1]})`
        : `radial-gradient(ellipse 65% 40% at 50% 42%, ${accentA(.22)} 0%, rgba(0,0,0,0) 70%), radial-gradient(ellipse 120% 90% at 50% 45%, rgba(0,0,0,0) 40%, rgba(0,0,0,.75) 100%), ${TS.background[2]}`;
      layer.style.opacity = 0.92;
    } else if (kind === "tone") {
      layer.style.background = SCHEME.light ? `linear-gradient(160deg, ${rgba(SECOND, .18)}, ${TS.light_background[1]})`
        : `linear-gradient(160deg, ${rgba(SECOND, .30)} 0%, ${TS.background[1]} 45%, ${TS.background[2]} 100%)`;
      layer.style.opacity = 0.9;
      el(layer, "abs", { width: "100%", height: "100%", backgroundImage: `repeating-linear-gradient(115deg, ${SCHEME.light ? "rgba(0,0,0,.035)" : rgba(SHINE, .035)} 0 2px, transparent 2px 26px)` });
    } else {
      const text = keyPhrase(sc);
      layer.style.background = SCHEME.light ? "rgba(255,255,255,.25)" : "rgba(0,0,0,.35)";
      const f = el(layer, "abs head", { left: "0px", top: "0px", fontSize: "520px", lineHeight: 1, whiteSpace: "nowrap",
        color: "transparent", WebkitTextStroke: `3px ${SCHEME.light ? "rgba(0,0,0,.10)" : rgba(SHINE, .10)}` });
      f.textContent = text;
      return { layer, f, update: t => { f.style.transform = `translate(${-60 - t * 28}px, 1500px) rotate(-8deg)`; } };
    }
    return { layer, update: null };
  };

  Object.assign(M, { Drawing, Title, rgba, SECOND, SHINE });
})();
