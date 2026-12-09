/* =====================================================================
   DOCUMENTARY SCENES — animations that SHOW what happened instead of WRITING it on a card.
   crowd_scene   : people in front of a stall / market: the crowd grows (craze, competition) or scatters (panic);
                   the price tag on the stall rises or crashes at the same time
   handoff_chain : an object/contract passes from hand to hand and the price rises with every handoff; if the chain
                   breaks, the last buyer is left holding it (speculation, debt chains, how a rumour spreads)
   boom_bust     : a boom and bust you can feel: the line climbs faster and faster, flashes at the peak, then crashes with a shake
   period_art    : a period painting/engraving full screen, slow camera pan across it + museum label
   Field definitions: engine/templates.py. Human figures are drawn here (no external images needed).
   ===================================================================== */
(function () {
  "use strict";
  const M = window.ENGINE;
  const { W, H, THEME, SCHEME, COLORS, LOCALE, accentA, clamp, prog, outCubic, inOut, outBack, lerp, pop, el, Txt, Pill,
          SCENES, Block, Drawing, Title, rgba, SECOND, SHINE, Photo } = M;
  const ACC = COLORS.yellow, ACCT = COLORS.accText, OVER = COLORS.onAccent, TEXT = COLORS.white, GRAY = COLORS.gray;
  const WARM = "#ff5a3c", COLD = "#7fb2ff";
  const SVGNS = "http://www.w3.org/2000/svg";
  const AC = SCHEME.light;

  function rng(seed) { let s = (seed >>> 0) || 7; return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; }
  const seed = s => [...String(s || "x")].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 17);
  const svgEl = (name, at = {}, parent) => {
    const e = document.createElementNS(SVGNS, name);
    for (const [k, v] of Object.entries(at)) e.setAttribute(k, v);
    if (parent) parent.appendChild(e);
    return e;
  };

  // ---------------------------------------------------------------- price text: extract the number, write intermediate values
  // "1.000 gulden" → {n: 1000, on: "", last: " gulden"}; null if there is no number (then the label switches halfway)
  function splitPrice(s) {
    const m = String(s || "").match(/^(\D*?)(\d(?:[\d.,]|\s(?=\d))*)(.*)$/);
    if (!m) return null;
    let r = m[2].trim().replace(/\s/g, "");
    if (/[.,]\d{3}(?!\d)/.test(r) && !/[.,]\d{1,2}$/.test(r)) r = r.replace(/[.,]/g, "");
    else r = r.replace(/\.(?=\d{3})/g, "").replace(",", ".");
    const n = parseFloat(r);
    return isFinite(n) ? { n, on: m[1], last: m[3] } : null;
  }
  // intermediate values should look "round" (302 → 300, 1.127 → 1.100) so the moving label stays readable
  const writeNumber = n => {
    const b = n >= 10000 ? 500 : n >= 1000 ? 50 : n >= 100 ? 10 : n >= 10 ? 1 : 0.5;
    return (Math.round(n / b) * b).toLocaleString(LOCALE);
  };
  // intermediate price text from a to b (geometric: prices grow exponentially) at ratio e
  function searchPrice(a, b, e) {
    const A = splitPrice(a), B = splitPrice(b);
    if (!A || !B || A.n <= 0 || B.n <= 0) return e < 0.5 ? (a || "") : (b || "");
    const v = Math.exp(lerp(Math.log(A.n), Math.log(B.n), clamp(e)));
    const ek = B.last || A.last;
    return `${B.on || A.on}${writeNumber(e >= 1 ? B.n : v)}${ek}`;
  }

  // ---------------------------------------------------------------- human figure (flat vector, period clothing)
  const SKIN = ["#f1d3b3", "#d9a97f", "#b07a52", "#e8c39e", "#8d5b3c"];
  const OUTFIT_OLD = ["#2b2a33", "#3d2f2a", "#4a3b2c", "#23303b", "#5a2e2a", "#3a3f2c", "#6b5133"];
  const OUTFIT_NEW = ["#3b6ea8", "#a8473b", "#4f8a5b", "#7a5aa8", "#c48a2c", "#3b8a8a", "#8a3b6e", "#5b5f6b"];
  function Person(parent, o = {}) {
    const r = o.rnd || Math.random;
    const old = o.period === "historic";
    const size = o.size || 230;
    const kap = el(parent, "abs", { width: (size * 0.5) + "px", height: size + "px", transformOrigin: "50% 100%", willChange: "transform" });
    const svg = svgEl("svg", { viewBox: "0 0 100 220", width: size * 0.5, height: size, style: "overflow:visible" }, kap);
    const clothing = o.color || (old ? OUTFIT_OLD : OUTFIT_NEW)[Math.floor(r() * (old ? OUTFIT_OLD : OUTFIT_NEW).length)];
    const skin = SKIN[Math.floor(r() * SKIN.length)];
    const trousers = old ? "#1c1a1f" : ["#2a2e3a", "#3a3328", "#1f2a33"][Math.floor(r() * 3)];
    const outline = AC ? "#1d1b16" : "rgba(0,0,0,.55)";
    const g = svgEl("g", {}, svg);
    // legs (rotate at the hip)
    const leg = [38, 54].map(x => {
      const b = svgEl("g", {}, g);
      svgEl("rect", { x, y: 148, width: 11, height: 64, rx: 5, fill: trousers, stroke: outline, "stroke-width": 1.5 }, b);
      svgEl("ellipse", { cx: x + 6, cy: 213, rx: 9, ry: 5, fill: "#151417" }, b);
      return b;
    });
    // body (period: long coat + white collar)
    const body = old
      ? "M27 78 Q50 66 73 78 L80 168 Q50 176 20 168 Z"
      : "M28 78 Q50 68 72 78 L75 152 Q50 158 25 152 Z";
    svgEl("path", { d: body, fill: clothing, stroke: outline, "stroke-width": 2 }, g);
    if (old) svgEl("ellipse", { cx: 50, cy: 74, rx: 19, ry: 7, fill: "#efe9dc", stroke: outline, "stroke-width": 1.2 }, g);
    // arms (rotate at the shoulder)
    const arm = [[24, 1], [76, -1]].map(([x]) => {
      const k = svgEl("g", {}, g);
      svgEl("rect", { x: x - 5.5, y: 76, width: 11, height: 62, rx: 5.5, fill: clothing, stroke: outline, "stroke-width": 1.5 }, k);
      svgEl("circle", { cx: x, cy: 140, r: 6.5, fill: skin }, k);
      return k;
    });
    // head + hat
    const head = svgEl("g", {}, g);
    svgEl("circle", { cx: 50, cy: 44, r: 20, fill: skin, stroke: outline, "stroke-width": 1.5 }, head);
    if (old && r() < 0.8) {
      svgEl("ellipse", { cx: 50, cy: 30, rx: 31, ry: 6.5, fill: "#16151a" }, head);
      svgEl("path", { d: "M35 30 L37 6 Q50 2 63 6 L65 30 Z", fill: "#16151a" }, head);
    } else if (!old && r() < 0.35) {
      svgEl("path", { d: "M30 38 Q50 14 70 38 Z", fill: ["#2a2e3a", "#6b4a2c", "#a8473b"][Math.floor(r() * 3)] }, head);
    } else {
      svgEl("path", { d: "M31 40 Q34 20 50 22 Q66 20 69 40 Q60 30 50 31 Q40 30 31 40 Z", fill: ["#2b1d14", "#4a3020", "#151012", "#7a5a3a"][Math.floor(r() * 4)] }, head);
    }
    let direction = 1;
    return {
      kap,
      // pose: "dur" (standing) | "sevin" (cheering, arms up) | "kos" (running) | "multi" (slumped shoulders) | "marker" (pointing)
      set(x, footY, s = 1, op = 1, pose = "dur", phase = 0, tone = 0) {
        if (op <= 0.01) { kap.style.display = "none"; return; }
        kap.style.display = "block"; kap.style.opacity = op;
        const sway = pose === "kos" ? Math.sin(phase * 14) : Math.sin(phase * 3) * 0.15;
        const slope = pose === "kos" ? 10 * direction : pose === "multi" ? 0 : Math.sin(phase * 2) * 1.5;
        const zip = pose === "kos" ? Math.abs(Math.sin(phase * 14)) * 10 : pose === "sevin" ? Math.abs(Math.sin(phase * 7)) * 8 : 0;
        kap.style.transform = `translate(${x - size * 0.25}px,${footY - size - zip}px) scale(${s * direction},${s}) rotate(${slope}deg)`;
        const kAci = pose === "sevin" ? [145 + 15 * Math.sin(phase * 9), -145 - 15 * Math.sin(phase * 9 + 1)]
          : pose === "kos" ? [40 * sway, -40 * sway] : pose === "multi" ? [6, -6] : pose === "marker" ? [8, -100] : [6 + 4 * sway, -6 - 4 * sway];
        arm[0].setAttribute("transform", `rotate(${kAci[0]} 24 80)`);
        arm[1].setAttribute("transform", `rotate(${kAci[1]} 76 80)`);
        const bAci = pose === "kos" ? 32 * sway : 0;
        leg[0].setAttribute("transform", `rotate(${bAci} 43 150)`);
        leg[1].setAttribute("transform", `rotate(${-bAci} 59 150)`);
        head.setAttribute("transform", pose === "multi" ? "translate(0 10) rotate(12 50 44)" : "");
        g.style.filter = tone > 0 ? `sepia(${tone}) saturate(${1 + 3 * tone}) hue-rotate(-${30 * tone}deg) brightness(${1 - 0.1 * tone})` : "";
      },
      direction(v) { direction = v < 0 ? -1 : 1; },
    };
  }

  // badge whose text can change later (like Pill; the text can be updated every frame)
  function Badge(parent, text, o = {}) {
    const e = el(parent, "pill head");
    e.textContent = text || "";
    Object.assign(e.style, { fontSize: (o.size || 44) + "px", fontWeight: 900, color: o.color || "#fff", background: o.bg || "rgba(0,0,0,.7)",
      padding: `0 ${o.padX || 26}px`, height: (o.h || 80) + "px", border: o.border || "none",
      boxShadow: o.shadow || "0 12px 30px rgba(0,0,0,.4)", whiteSpace: "nowrap" });
    return {
      el: e,
      text(v) { if (e.textContent !== v) e.textContent = v; },
      set(x, y, s = 1, op = 1) {
        if (op <= 0.01 || s <= 0.03) { e.style.display = "none"; return; }
        e.style.display = "flex"; e.style.opacity = op;
        e.style.transform = `translate(${x}px,${y}px) translate(-50%,-50%) scale(${s})`;
      },
    };
  }

  // price tag (hangs on a string, sways, turns red as it heats up)
  function Label(root, size = 92) {
    const ip = el(root, "abs", { width: "4px", height: "70px", background: AC ? "#1d1b16" : rgba(SHINE, .75), transformOrigin: "50% 0%" });
    const e = el(root, "abs head", { padding: `14px ${Math.round(size * 0.42)}px 18px`, borderRadius: "20px", fontSize: size + "px",
      whiteSpace: "nowrap", background: ACC, color: OVER, boxShadow: "0 18px 40px rgba(0,0,0,.45)", transformOrigin: "50% -50px" });
    return {
      e,
      set(x, y, text, warm = 0, aci = 0, op = 1) {
        ip.style.opacity = e.style.opacity = op;
        if (e.textContent !== text) e.textContent = text;
        e.style.background = warm > 0 ? `color-mix(in srgb, ${WARM} ${Math.round(warm * 100)}%, ${ACC})` : ACC;
        e.style.color = warm > 0.55 ? "#fff" : OVER;
        ip.style.transform = `translate(${x - 2}px,${y - 70}px) rotate(${aci}deg)`;
        e.style.transform = `translate(${x - e.offsetWidth / 2}px,${y}px) rotate(${aci}deg)`;
      },
    };
  }

  // ---------------------------------------------------------------- 1. crowd_scene
  SCENES.crowd_scene = (root, d, sc) => {
    const r = rng(seed(JSON.stringify(d)));
    const period = d.era === "historic" ? "historic" : "modern";
    const mod = ["calm", "frenzy", "panic"].includes(d.mood) ? d.mood : "frenzy";
    const head = Title(root, d.title, { size: 66 });
    const v = (sc.assets || {}).art;
    // background: stall (awning + counter + sign)
    const TX = 540, TY = 640;                                     // stall centre
    const shine = el(root, "abs", { width: "900px", height: "900px", left: "90px", top: "260px", borderRadius: "50%",
      background: `radial-gradient(circle, ${accentA(mod === "panic" ? .10 : .26)} 0%, rgba(0,0,0,0) 62%)` });
    const awning = el(root, "abs", { left: (TX - 330) + "px", top: (TY - 140) + "px", width: "660px", height: "110px",
      borderRadius: "18px 18px 40px 40px", boxShadow: "0 18px 40px rgba(0,0,0,.35)",
      background: `repeating-linear-gradient(90deg, ${ACC} 0 66px, ${AC ? "#fffdf8" : "#f3ead8"} 66px 132px)` });
    const post = [TX - 300, TX + 290].map(x => el(root, "abs", { left: x + "px", top: (TY - 40) + "px", width: "12px", height: "330px",
      background: AC ? "#1d1b16" : "#3a2c22", borderRadius: "6px" }));
    const counter_top = el(root, "abs", { left: (TX - 320) + "px", top: (TY + 170) + "px", width: "640px", height: "130px",
      borderRadius: "14px", background: AC ? "#c79a5b" : "linear-gradient(180deg,#8a6038,#5e3f24)",
      border: AC ? "4px solid #1d1b16" : "2px solid rgba(0,0,0,.4)", boxShadow: "0 20px 50px rgba(0,0,0,.45)" });
    const sign = d.sign ? el(root, "abs head", { left: "0px", top: "0px", padding: "10px 30px", fontSize: "46px", whiteSpace: "nowrap",
      background: AC ? "#1d1b16" : "rgba(10,8,6,.82)", color: AC ? "#fffdf8" : ACCT, borderRadius: "12px",
      border: `3px solid ${ACC}` }) : null;
    if (sign) sign.textContent = d.sign;
    const product = Drawing(root, v, 230, 230, { emoji: d.emoji });
    const label = (d.price_from || d.price_to) ? Label(root, 84) : null;
    // crowd: three rows, large in front, small at the back; feet stay inside the safe area
    const n0 = Math.max(0, Math.min(40, d.from | 0)), n1 = Math.max(0, Math.min(40, d.to | 0));
    const N = Math.max(n0, n1, 1);
    const QUEUE = [{ y: 1010, s: 0.78, count: 11 }, { y: 1095, s: 0.9, count: 12 }, { y: 1190, s: 1.0, count: 17 }];
    const places = [];
    for (const sr of QUEUE) for (let i = 0; i < sr.count; i++) {
      const x = lerp(70, 1010, (i + 0.5 + (r() - 0.5) * 0.5) / sr.count);
      places.push({ x, y: sr.y + (r() - 0.5) * 16, s: sr.s * (0.92 + 0.16 * r()) });
    }
    // fill from the middle outwards (front of the stall first), back rows first
    places.sort((a, b) => (a.y - b.y) * 0.004 + Math.abs(a.x - TX) / 1000 - Math.abs(b.x - TX) / 1000 + (r() - 0.5) * 0.25);
    const people = places.slice(0, N).sort((a, b) => a.y - b.y).map((place, i) => {
      const k = Person(root, { period, rnd: r, size: 270 });
      return { k, ...place, gel: r(), side: place.x < TX ? -1 : 1, phase: r() * 6 };
    });
    // order of people: who arrives first / who flees first (random but fixed)
    const queue = people.map((_, i) => i).sort(() => r() - 0.5);
    const bubble = mod !== "calm" ? [0, 1].map(() => Badge(root, "", { size: 34, h: 62, padX: 18, bg: mod === "panic" ? "#3a0f0b" : ACC,
      color: mod === "panic" ? "#ffb4a8" : OVER, shadow: "0 8px 20px rgba(0,0,0,.35)" })) : [];
    const danger = mod === "panic" ? el(root, "layer", { background: "radial-gradient(circle at 50% 40%, rgba(255,60,40,0) 30%, rgba(255,40,20,.28) 100%)" }) : null;
    return (t, dur) => {
      if (head) head.set(t, 250);
      const T0 = 0.35, T1 = Math.max(T0 + 1, dur * 0.78);
      const e = inOut(clamp((t - T0) / (T1 - T0)));              // progress of the event
      // shake: as panic sets in
      let ox = 0, oy = 0;
      if (mod === "panic" && t > T0 && t < T0 + 0.5) { const a = 12 * (1 - (t - T0) / 0.5); ox = a * Math.sin(t * 90); oy = a * Math.cos(t * 70); }
      const g = outCubic(prog(t, 0, 0.5));
      awning.style.transform = `translate(${ox}px,${oy - 30 * (1 - g)}px)`; awning.style.opacity = g;
      post.forEach(x => { x.style.transform = `translate(${ox}px,${oy}px)`; x.style.opacity = g; });
      counter_top.style.transform = `translate(${ox}px,${oy}px)`; counter_top.style.opacity = g;
      shine.style.opacity = g;
      if (sign) sign.style.transform = `translate(${TX - sign.offsetWidth / 2 + ox}px,${TY - 128 + oy}px)`, sign.style.opacity = g;
      product.draw && product.draw(prog(t, 0.1, 0.6));
      product.set(TX - 210 + ox, TY + 150 + oy - 8 * Math.sin(t * 2), 0.85, g);
      // price
      if (label) {
        const sic = mod === "panic" ? 0.25 + 0.75 * e : mod === "frenzy" ? 0.8 * e : 0;
        const aci = 5 * Math.sin(t * (mod === "calm" ? 1.5 : 4)) * (mod === "calm" ? 0.4 : 1) + (mod === "panic" ? 8 * e : 0);
        const fall = mod === "panic" ? 50 * outCubic(e) : 0;
        label.set(TX + ox, TY + 10 + fall + oy, searchPrice(d.price_from, d.price_to, e), sic, aci, prog(t, 0.2, 0.5));
      }
      // people
      const targetNumber = Math.round(lerp(n0, n1, e));
      people.forEach((p, i) => {
        const s = queue.indexOf(i);
        let x = p.x, op = 1, pose = mod === "frenzy" ? (e > 0.35 && (i % 3 === 0 || e > 0.7) ? "sevin" : "dur") : "dur";
        if (n1 >= n0) {                                         // arrival: walks in from outside to their spot
          if (s >= targetNumber && s >= n0) { op = 0; }
          else if (s >= n0) {
            const arrival = T0 + ((s - n0 + 1) / Math.max(1, n1 - n0)) * (T1 - T0);
            const q = clamp(1 - (arrival - t) / 0.9);
            x = lerp(p.side < 0 ? -120 : 1200, p.x, outCubic(q));
            if (q < 1) { pose = "kos"; p.k.direction(-p.side); } else p.k.direction(p.x < TX ? 1 : -1);
            op = q > 0 ? 1 : 0;
          } else p.k.direction(p.x < TX ? 1 : -1);
        } else {                                                // scatter: runs out in panic
          const remaining = n1, outgoing = n0 - n1;
          if (s >= n0) op = 0;
          else if (s >= remaining) {
            const takeoff = T0 + ((s - remaining) / Math.max(1, outgoing)) * (T1 - T0) * 0.8;
            const q = clamp((t - takeoff) / 1.1);
            x = lerp(p.x, p.side < 0 ? -160 : 1240, inOut(q) * q);
            pose = q > 0 ? "kos" : "marker";
            p.k.direction(q > 0 ? p.side : (p.x < TX ? 1 : -1));
          } else { pose = e > 0.3 ? "multi" : "marker"; p.k.direction(p.x < TX ? 1 : -1); }
        }
        p.k.set(x + ox, p.y + oy, p.s, op * prog(t, 0, 0.3), pose, t + p.phase, mod === "panic" ? 0.35 * e : 0);
      });
      // bid / panic bubble above a few people
      bubble.forEach((b, j) => {
        // bubbles on people at the edges (so they don't overlap the price tag in the middle): one left, one right
        const active = people.filter((p, i) => queue.indexOf(i) < Math.max(targetNumber, 1)
          && (j === 0 ? p.x < TX - 230 : p.x > TX + 230) && p.y > 1050);
        const p = active.length ? active[(j * 5 + Math.floor(t * 1.3)) % active.length] : null;
        const age = (t * 1.3) % 1;
        if (!p || t < T0 + 0.4 + j * 0.25) { b.set(0, 0, 1, 0); return; }
        const text = mod === "panic" ? { tr: "Sat!", de: "Verkaufen!", en: "Sell!" }[THEME.lang] || "Sat!"
          : searchPrice(d.price_from, d.price_to, clamp(e + 0.08 * j));
        b.text(text);
        b.set(clamp(p.x, 150, 930) + ox, p.y - 270 * p.s - 50 - 40 * age + oy, 1, Math.sin(Math.PI * age));
      });
      if (danger) danger.style.opacity = 0.9 * e;
    };
  };

  // ---------------------------------------------------------------- 2. handoff_chain
  SCENES.handoff_chain = (root, d, sc) => {
    const r = rng(seed(JSON.stringify(d)));
    const period = d.era === "historic" ? "historic" : "modern";
    const steps = (d.steps || []).slice(0, 5);
    const n = Math.max(2, steps.length);
    const broken = !!d.broken;
    const slot = n + (broken ? 1 : 0);
    const head = Title(root, d.title, { size: 66 });
    const AY = 1080;                                              // foot level
    const xs = Array.from({ length: slot }, (_, i) => lerp(slot > 4 ? 110 : 170, slot > 4 ? 970 : 910, slot === 1 ? 0.5 : i / (slot - 1)));
    const size = slot > 4 ? 300 : 340;
    const background = el(root, "abs", { left: "40px", top: (AY + 4) + "px", width: "1000px", height: "6px", borderRadius: "3px",
      background: AC ? "rgba(29,27,22,.25)" : rgba(SHINE, .18) });
    const people = steps.map((a, i) => {
      const k = Person(root, { period, rnd: r, size });
      const name = Txt(root, a.who || "", { size: slot > 4 ? 34 : 40, w: 800, color: TEXT });
      const price = Pill(root, a.price || "", { size: slot > 3 ? 36 : 42, h: slot > 3 ? 66 : 76, padX: 18, bg: ACC, color: OVER,
        shadow: "0 10px 24px rgba(0,0,0,.4)" });
      return { k, name, price, x: xs[i], phase: r() * 5 };
    });
    // empty slot: the buyer who never came (dashed silhouette + question mark)
    const empty = broken ? el(root, "abs", { width: (size * 0.5) + "px", height: size + "px", left: (xs[n] - size * 0.25) + "px", top: (AY - size) + "px",
      border: `4px dashed ${rgba(SHINE, .45)}`, borderRadius: `${size * 0.25}px ${size * 0.25}px 18px 18px`, boxSizing: "border-box" }) : null;
    const question = broken ? Txt(root, "?", { size: 140, color: rgba(SHINE, .6) }) : null;
    // the object changing hands: a drawing if there is an icon, otherwise a sealed paper (contract)
    const v = (sc.assets || {}).art;
    const object = el(root, "abs", { width: "150px", height: "180px", transformOrigin: "50% 50%" });
    if (v && v.svg) { const c = Drawing(object, v, 150, 150); c.set(75, 75, 1, 1); }
    else {
      object.style.transform = "scale(.8)";
      const paper = el(object, "abs", { left: "10px", top: "0px", width: "130px", height: "168px", borderRadius: "10px",
        background: "#f3ead8", border: "3px solid #8a6a3c", boxShadow: "0 14px 30px rgba(0,0,0,.45)" });
      for (let i = 0; i < 5; i++) el(paper, "abs", { left: "16px", top: (26 + i * 22) + "px", width: (i === 4 ? 60 : 96) + "px", height: "6px",
        borderRadius: "3px", background: "rgba(80,60,30,.45)" });
      el(paper, "abs", { left: "78px", top: "118px", width: "40px", height: "40px", borderRadius: "50%", background: "#b3261e",
        boxShadow: "inset 0 0 0 5px rgba(0,0,0,.2)" });
    }
    const objectName = d.item ? Pill(root, d.item, { size: 34, h: 60, padX: 18, bg: AC ? "#1d1b16" : "rgba(0,0,0,.7)", color: "#fff",
      border: `2px solid ${ACC}`, shadow: "none" }) : null;
    const cross = broken ? Txt(root, "✕", { size: 200, color: WARM }) : null;
    const brokenText = broken && d.broken_text ? Pill(root, d.broken_text, { size: 50, h: 96, padX: 34, bg: WARM, color: "#fff" }) : null;
    const ok = el(root, "abs", { height: "6px", borderRadius: "3px", background: `linear-gradient(90deg, ${accentA(0)}, ${ACC})` });
    return (t, dur) => {
      if (head) head.set(t, 250);
      const T0 = 0.5, step = Math.max(0.7, (dur * (broken ? 0.66 : 0.8) - T0) / Math.max(1, n - 1));
      const lastArrival = T0 + step * (n - 1);
      // where the object is: it arcs from person i to person i+1
      let pos = 0;
      for (let i = 0; i < n - 1; i++) pos += outCubic(clamp((t - (T0 + step * i) - step * 0.35) / (step * 0.6)));
      const i0 = Math.min(n - 1, Math.floor(pos)), f = pos - i0;
      let nx = lerp(people[i0].x, people[Math.min(n - 1, i0 + 1)].x, f);
      let ny = AY - size * 0.40 - Math.sin(Math.PI * f) * 200;
      let nr = Math.sin(Math.PI * f) * 18, nop = prog(t, 0, 0.3);
      // break: reaches from the last person to the empty slot, nobody is there → it falls
      let snap = 0;
      if (broken) {
        snap = clamp((t - lastArrival - 0.35) / 0.9);
        if (snap > 0) {
          const go = Math.min(1, snap * 1.8), fall = clamp((snap - 0.55) / 0.45);
          nx = lerp(people[n - 1].x, lerp(people[n - 1].x, xs[n], 0.55), outCubic(go));
          ny = AY - size * 0.40 - Math.sin(Math.PI * go) * 90 + 260 * fall * fall;
          nr = 40 * fall;
        }
      }
      object.style.opacity = nop;
      object.style.transform = `translate(${nx - 75}px,${ny - 90}px) rotate(${nr}deg) scale(.8)`;
      if (objectName) objectName.set(nx, ny + 100, 1, nop * (snap > 0.5 ? 1 - (snap - 0.5) * 2 : 1));
      people.forEach((p, i) => {
        const arrival = i === 0 ? T0 * 0.6 : T0 + step * (i - 1) + step * 0.95;
        const at_hand = i0 === i && f < 0.05;
        const lastPerson = i === n - 1;
        const sad = broken && lastPerson && snap > 0.55;
        const pose = sad ? "multi" : at_hand && t > arrival && t < arrival + 0.6 && i > 0 ? "sevin" : (Math.abs(i - pos) < 0.6 ? "marker" : "dur");
        p.k.direction(i < pos ? 1 : -1);
        p.k.set(p.x, AY, 1, prog(t, 0.05 * i, 0.3 + 0.05 * i), pose, t + p.phase, sad ? 0.6 : 0);
        p.name.set(p.x, AY + 40, 1, prog(t, 0.1 + 0.05 * i, 0.4 + 0.05 * i));
        const [s, o] = pop(t, arrival, 0.35);
        p.price.set(p.x, AY - size - 60 - (slot > 3 && i % 2 ? 78 : 0), s, o);
      });
      // transition arrow (at ground level, progress)
      const okx = lerp(people[0].x, people[n - 1].x, pos / Math.max(1, n - 1));
      ok.style.width = Math.max(0, okx - people[0].x) + "px";
      ok.style.transform = `translate(${people[0].x}px,${AY + 90}px)`;
      ok.style.opacity = 0.8 * prog(t, T0, T0 + 0.3);
      if (empty) { empty.style.opacity = prog(t, lastArrival, lastArrival + 0.4); question.set(xs[n], AY - size * 0.55, 1, prog(t, lastArrival + 0.1, lastArrival + 0.5)); }
      if (cross) { const [s, o] = pop(t, lastArrival + 1.0, 0.3); cross.set(xs[n], AY - size * 0.5, s, o); }
      if (brokenText) { const [s, o] = pop(t, lastArrival + 1.15, 0.35); brokenText.set(540, 470, s, o); }
      background.style.opacity = prog(t, 0, 0.4);
    };
  };

  // ---------------------------------------------------------------- 3. boom_bust
  SCENES.boom_bust = (root, d, sc) => {
    const pts = (d.points || []).slice(0, 8).map(p => ({ label: String(p.label || ""), v: +p.value || 0 }));
    const n = pts.length;
    const head = Title(root, d.title, { size: 66 });
    const X0 = 110, X1 = 970, Y0 = 1120, Y1 = 470;
    const vmax = Math.max(1e-9, ...pts.map(p => p.v)), vmin = Math.min(0, ...pts.map(p => p.v));
    const apex = pts.reduce((b, p, i) => (p.v > pts[b].v ? i : b), 0);
    const X = i => lerp(X0, X1, n <= 1 ? 0.5 : i / (n - 1));
    const Y = v => lerp(Y0, Y1, (v - vmin) / (vmax - vmin || 1));
    const svg = svgEl("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, style: "position:absolute;left:0;top:0;overflow:visible" });
    root.appendChild(svg);
    const defs = svgEl("defs", {}, svg);
    const grad = svgEl("linearGradient", { id: "bbField", x1: 0, y1: 0, x2: 0, y2: 1 }, defs);
    const d1 = svgEl("stop", { offset: "0%", "stop-color": ACC, "stop-opacity": 0.45 }, grad);
    const d2 = svgEl("stop", { offset: "100%", "stop-color": ACC, "stop-opacity": 0 }, grad);
    const grid = svgEl("g", { opacity: 0.5 }, svg);
    for (let k = 0; k <= 4; k++) svgEl("line", { x1: X0, x2: X1, y1: lerp(Y0, Y1, k / 4), y2: lerp(Y0, Y1, k / 4),
      stroke: AC ? "rgba(29,27,22,.12)" : rgba(SHINE, .10), "stroke-width": 2 }, grid);
    const field = svgEl("path", { fill: "url(#bbField)" }, svg);
    const line = svgEl("path", { fill: "none", stroke: ACC, "stroke-width": 12, "stroke-linecap": "round", "stroke-linejoin": "round" }, svg);
    const collapse = svgEl("path", { fill: "none", stroke: WARM, "stroke-width": 12, "stroke-linecap": "round", "stroke-linejoin": "round" }, svg);
    const point = svgEl("circle", { r: 18, fill: "#fff", stroke: ACC, "stroke-width": 8 }, svg);
    const ring = svgEl("circle", { r: 20, fill: "none", stroke: ACC, "stroke-width": 6 }, svg);
    const labels = pts.map(p => { const e = Txt(root, p.label, { size: n > 6 ? 28 : 34, w: 700, color: GRAY }); return e; });
    const value = Badge(root, "", { size: 44, h: 80, padX: 26, bg: AC ? "#1d1b16" : "rgba(0,0,0,.72)", color: "#fff", border: `3px solid ${ACC}`, shadow: "none" });
    const peak = d.peak_text ? Pill(root, d.peak_text, { size: 44, h: 84, padX: 28, bg: ACC, color: OVER }) : null;
    const multiText = d.crash_text ? Pill(root, d.crash_text, { size: 48, h: 90, padX: 30, bg: WARM, color: "#fff" }) : null;
    const flash = el(root, "layer", { background: "#fff", opacity: 0 });
    const danger = el(root, "layer", { background: "radial-gradient(circle at 50% 55%, rgba(255,60,40,0) 25%, rgba(255,40,20,.32) 100%)", opacity: 0 });
    const dust = Array.from({ length: 14 }, (_, i) => el(root, "abs", { width: "14px", height: "14px", borderRadius: "3px",
      background: i % 2 ? WARM : ACC, opacity: 0 }));
    const unit = d.unit ? " " + d.unit : "";
    const path = (last, head_ = 0) => {
      let s = "";
      for (let i = head_; i <= Math.min(last, n - 1 + 1e-9); i++) {
        const k = Math.floor(i), f = i - k;
        if (k >= n - 1) { s += `${s ? "L" : "M"}${X(n - 1)},${Y(pts[n - 1].v)}`; break; }
        s += `${s ? "L" : "M"}${X(k)},${Y(pts[k].v)}`;
      }
      const k = Math.floor(last), f = last - k;
      if (k < n - 1 && f > 0) s += `L${lerp(X(k), X(k + 1), f)},${lerp(Y(pts[k].v), Y(pts[k + 1].v), f)}`;
      return s;
    };
    return (t, dur) => {
      if (head) head.set(t, 250);
      // timing: rise (accelerating) → short pause at the peak → crash (fast)
      const Tr0 = 0.4, Tr1 = Math.max(Tr0 + 1, dur * (apex < n - 1 ? 0.55 : 0.85)), Tc0 = Tr1 + 0.45, Tc1 = Math.min(dur - 0.3, Tc0 + Math.max(0.6, dur * 0.18));
      const load = Math.pow(clamp((t - Tr0) / (Tr1 - Tr0)), 1.6) * apex;
      const multi = apex < n - 1 ? apex + outCubic(clamp((t - Tc0) / (Tc1 - Tc0))) * (n - 1 - apex) : apex;
      const progress = t < Tc0 ? load : multi;
      // shake (at the start of the crash)
      let ox = 0, oy = 0;
      if (t > Tc0 && t < Tc0 + 0.55 && apex < n - 1) { const a = 16 * (1 - (t - Tc0) / 0.55); ox = a * Math.sin(t * 95); oy = a * Math.cos(t * 81); }
      svg.style.transform = `translate(${ox}px,${oy}px)`;
      grid.setAttribute("opacity", 0.5 * prog(t, 0, 0.4));
      line.setAttribute("d", path(Math.min(progress, apex)));
      const multiPath = progress > apex ? path(progress, apex) : "";
      collapse.setAttribute("d", multiPath);
      const lastX = progress >= n - 1 ? X(n - 1) : lerp(X(Math.floor(progress)), X(Math.min(n - 1, Math.floor(progress) + 1)), progress % 1);
      const lastV = progress >= n - 1 ? pts[n - 1].v : lerp(pts[Math.floor(progress)].v, pts[Math.min(n - 1, Math.floor(progress) + 1)].v, progress % 1);
      const lastY = Y(lastV);
      field.setAttribute("d", `${path(progress)} L${lastX},${Y0} L${X0},${Y0} Z`);
      const crisis = progress > apex + 0.05;
      d1.setAttribute("stop-color", crisis ? WARM : ACC); d2.setAttribute("stop-color", crisis ? WARM : ACC);
      point.setAttribute("cx", lastX); point.setAttribute("cy", lastY); point.setAttribute("stroke", crisis ? WARM : ACC);
      point.setAttribute("opacity", prog(t, Tr0, Tr0 + 0.2));
      const nab = (t * 1.8) % 1;
      ring.setAttribute("cx", lastX); ring.setAttribute("cy", lastY); ring.setAttribute("r", 20 + 40 * nab);
      ring.setAttribute("opacity", (1 - nab) * prog(t, Tr0, Tr0 + 0.2)); ring.setAttribute("stroke", crisis ? WARM : ACC);
      // current value + label
      const lab = pts[Math.min(n - 1, Math.round(progress))].label;
      const text = `${lab}: ${lastV.toLocaleString(LOCALE, { maximumFractionDigits: lastV < 10 ? 1 : 0 })}${unit}`;
      value.text(text);
      value.set(clamp(lastX, 220, 860), lastY - 90, 1, prog(t, Tr0 + 0.1, Tr0 + 0.4));
      labels.forEach((e, i) => e.set(X(i), Y0 + 50, 1, i <= progress + 0.5 ? 1 : 0.25));
      // peak moment: white flash + badge
      const zp = t - Tr1;
      flash.style.opacity = zp > 0 && zp < 0.25 ? 0.35 * (1 - zp / 0.25) : 0;
      if (peak) { const [s, o] = pop(t, Tr1 - 0.05, 0.35); peak.set(clamp(X(apex), 260, 820), Math.max(400, Y(pts[apex].v) - 190), s, o * (crisis ? 0.75 : 1)); }
      if (multiText) { const [s, o] = pop(t, Tc0 + 0.35, 0.35); multiText.set(540, Y0 - 120, s, o); }
      danger.style.opacity = crisis ? 0.9 * clamp((progress - apex) / Math.max(0.5, n - 1 - apex)) : 0;
      // pieces falling during the crash
      dust.forEach((p, i) => {
        const tt = t - Tc0 - i * 0.05;
        if (tt <= 0 || !crisis) { p.style.opacity = 0; return; }
        const vx = (i % 2 ? 1 : -1) * (40 + (i * 37) % 120), g = 900;
        p.style.opacity = String(Math.max(0, 1 - tt / 1.4));
        p.style.transform = `translate(${X(apex) + vx * tt}px,${Y(pts[apex].v) + 0.5 * g * tt * tt - 120 * tt}px) rotate(${tt * 400}deg)`;
      });
    };
  };

  // ---------------------------------------------------------------- 4. period_art
  SCENES.period_art = (root, d, sc) => {
    const m = ((sc && sc.media) || []).filter(x => x && x.url)[0];
    // if no artwork was found the topic background shows and the museum label stays large in the middle (never an empty black screen)
    const kap = el(root, "abs", { left: "0px", top: "0px", width: W + "px", height: H + "px", overflow: "hidden",
      background: m ? "#120e0a" : "transparent" });
    let im = null, iw = 0, ih = 0;
    if (m) {
      im = document.createElement("img");
      Object.assign(im.style, { position: "absolute", left: "0px", top: "0px", transformOrigin: "0 0",
        filter: "sepia(.12) saturate(1.05) contrast(1.04)" });
      im.src = m.url; kap.appendChild(im);
      M.wait(im.decode().then(() => { iw = im.naturalWidth; ih = im.naturalHeight; }).catch(() => {}));
    }
    // canvas texture + vignette + gold inner frame
    el(root, "layer", { background: "radial-gradient(ellipse at 50% 42%, rgba(0,0,0,0) 45%, rgba(0,0,0,.55) 100%)" });
    el(root, "layer", { background: "linear-gradient(180deg, rgba(0,0,0,.35) 0%, rgba(0,0,0,0) 18%, rgba(0,0,0,0) 52%, rgba(0,0,0,.78) 74%, rgba(0,0,0,.92) 100%)" });
    el(root, "abs", { left: "36px", top: "36px", width: (W - 72) + "px", height: (H - 72) + "px", border: `2px solid ${accentA(.45)}`, boxSizing: "border-box" });
    // museum label: title + year + artist (from the attribution)
    const plate = el(root, "abs", { left: "70px", top: "0px", width: "940px", padding: "26px 34px 28px", boxSizing: "border-box",
      background: "rgba(14,11,8,.78)", borderLeft: `8px solid ${ACC}`, borderRadius: "6px", backdropFilter: "blur(6px)" });
    const upper = el(plate, "head", { fontSize: "60px", color: "#fff", lineHeight: 1.08 });
    upper.textContent = d.title || "";
    const alt = el(plate, "body", { fontSize: "36px", color: "rgba(255,255,255,.72)", marginTop: "10px" });
    const artist = m && m.credit ? String(m.credit).split("/")[0].trim().slice(0, 48) : "";
    alt.textContent = [d.year, artist].filter(Boolean).join(" · ");
    if (!alt.textContent) alt.style.display = "none";
    const focus = { left: 0, center: 0.5, right: 1, top: 0, bottom: 1 }[d.focus] ?? 0.5;
    return (t, dur) => {
      if (im && iw && ih) {
        // scale so the image covers the screen; slow pan along the long edge (towards the focus point) + gentle zoom-in
        const e = inOut(clamp(t / Math.max(1, dur + 0.4)));
        const s0 = Math.max(W / iw, H / ih) * (1.04 + 0.08 * e);
        const fw = iw * s0, fh = ih * s0;
        const horizontal = fw - W > fh - H;
        const head_ = d.focus ? (focus < 0.5 ? 1 : focus > 0.5 ? 0 : 0.3) : 0.2, last = d.focus ? focus : 0.8;
        const u = lerp(head_, last, e);
        const x = horizontal ? -(fw - W) * u : -(fw - W) / 2, y = horizontal ? -(fh - H) * 0.42 : -(fh - H) * u;
        im.style.width = fw + "px"; im.style.height = fh + "px";
        im.style.transform = `translate(${x}px,${y}px)`;
      }
      const g = outCubic(prog(t, 0.35, 0.9));
      plate.style.opacity = d.title ? g : 0;
      plate.style.transform = `translate(${-40 * (1 - g)}px, ${(m ? 1150 : 820) - plate.offsetHeight}px)`;
    };
  };
})();
