/* =====================================================================
   STORYTELLING INFOGRAPHICS — templates that show information as a visual event instead of a "card".
   type_punch       : huge typographic emphasis (one number / one word), full screen in the accent colour
   price_rise       : how the price of the same product rose over the years (the tag flips, the colour warms up)
   purchasing_power : how many you can buy with the same money over time (products disappear one by one)
   line_chart       : data over time, drawn as a line; optional logarithmic axis
   process_flow     : cause → effect chain; an arrow from the last step back to the first for a "vicious circle"
   Field definitions: engine/templates.py. Drawings (icons) are downloaded by app/art.py.
   ===================================================================== */
(function () {
  "use strict";
  const M = window.ENGINE;
  const { W, THEME, SCHEME, COLORS, accentA, clamp, prog, outCubic, inOut, outBack, lerp, pop, el, sv, Txt, Pill,
          fmtSmart, SCENES, Block, GLASS, esc, Drawing, Title, rgba, SECOND, SHINE } = M;
  const ACC = COLORS.yellow, ACCT = COLORS.accText, OVER = COLORS.onAccent, TEXT = COLORS.white, GRAY = COLORS.gray;
  const ESTIMATED = { tr: "Tahmini", de: "Geschätzt", en: "Estimate" }[THEME.lang] || "Estimate";
  const WARM = "#ff5a3c";
  const notBadge = (root, text) => text ? Pill(root, text, { size: 32, h: 64, padX: 24, bg: SCHEME.light ? "#1d1b16" : "rgba(0,0,0,.55)",
    color: "#fff", border: `2px solid ${THEME.accent}`, shadow: "none" }) : null;

  // ---------------------------------------------------------------- 1. type_punch
  SCENES.type_punch = (root, d) => {
    const background = el(root, "layer", { background: `linear-gradient(160deg, ${THEME.accent} 0%, ${THEME.accent} 55%, ${rgba(SECOND, 1)} 140%)` });
    el(background, "layer", { backgroundImage: "repeating-linear-gradient(135deg, rgba(0,0,0,.06) 0 3px, transparent 3px 34px)" });
    const shadow = el(root, "abs head", { left: "0px", top: "0px", whiteSpace: "nowrap", fontSize: "560px", lineHeight: 1,
      color: "transparent", WebkitTextStroke: "4px rgba(0,0,0,.12)" });
    shadow.textContent = d.text;
    const kicker = d.kicker ? el(root, "abs head", { fontSize: "52px", color: OVER, opacity: 0.8, whiteSpace: "nowrap" }) : null;
    if (kicker) kicker.textContent = d.kicker;
    const main = Block(root, d.text, { size: 230, w: 960, color: OVER, maxH: 620, min: 90, lh: 0.95 });
    main.el.style.textShadow = "0 10px 0 rgba(0,0,0,.18)";
    const alt = d.sub ? Block(root, d.sub, { size: 56, weight: 800, w: 900, color: OVER, maxH: 200 }) : null;
    const center = 760;
    return (t, dur) => {
      const p = clamp(t / 0.32), s = 1 + 0.9 * (1 - outBack(p, 2.2)) ;
      let ox = 0, oy = 0;
      if (t > 0.3 && t < 0.62) { const a = 16 * (1 - (t - 0.3) / 0.32); ox = a * Math.sin(t * 95); oy = a * Math.cos(t * 83); }
      const top = center - (main.h + (alt ? alt.h + 40 : 0)) / 2;
      if (kicker) { kicker.style.opacity = prog(t, 0.1, 0.3) * 0.8; kicker.style.transform = `translate(${540 - kicker.offsetWidth / 2 + ox}px,${top - 90 + oy}px)`; }
      main.set(540 + ox, top + oy, Math.max(1, s) * (1 + 0.02 * inOut(clamp(t / Math.max(1, dur)))), prog(t, 0, 0.12));
      main.el.style.transform += ` rotate(${-2 * (1 - outCubic(p))}deg)`;
      if (alt) { const q = outCubic(prog(t, 0.45, 0.85)); alt.set(540, top + main.h + 40 + 30 * (1 - q), 1, q); }
      shadow.style.transform = `translate(${-200 - t * 40}px, ${center + 260}px) rotate(-6deg)`;
    };
  };

  // ---------------------------------------------------------------- 2. price_rise
  SCENES.price_rise = (root, d, sc) => {
    const v = (sc.assets || {}).art;
    const head = Title(root, d.title, { size: 68 });
    const steps = (d.steps || []).slice(0, 5);
    const n = steps.length || 1;
    const halo = el(root, "abs", { width: "640px", height: "640px", left: "220px", top: "300px", borderRadius: "50%",
      background: `radial-gradient(circle, ${accentA(.28)} 0%, rgba(0,0,0,0) 65%)` });
    const product = Drawing(root, v, 380, 380, {});
    const name = d.item ? Txt(root, d.item, { size: 44, w: 700, color: GRAY }) : null;
    // price tag: hangs on a string, swings at every step
    const ip = el(root, "abs", { width: "4px", height: "90px", background: SCHEME.light ? "#1d1b16" : rgba(SHINE, .7), transformOrigin: "50% 0%" });
    const label = el(root, "abs head", { padding: "18px 44px 22px", borderRadius: "22px 22px 22px 22px", fontSize: "96px", whiteSpace: "nowrap",
      background: ACC, color: OVER, boxShadow: "0 18px 40px rgba(0,0,0,.4)", transformOrigin: "50% -60px" });
    // year strip
    const strip = el(root, "abs", { left: "60px", width: "960px", top: "1150px", height: "90px", display: "flex", justifyContent: "space-between" });
    const years = steps.map(a => {
      const y = el(strip, "head", { position: "relative", flex: "1", margin: "0 8px", borderRadius: "18px", fontSize: "40px",
        display: "flex", alignItems: "center", justifyContent: "center", background: "var(--card)", border: "var(--card-edge)", color: GRAY });
      y.textContent = a.label; return y;
    });
    const not = notBadge(root, d.note);
    return (t, dur) => {
      if (head) head.set(t, 250);
      const head0 = 0.35, last = Math.max(head0 + 0.8 * n, dur * 0.82);
      const k = Math.min(n - 1, Math.max(0, Math.floor((t - head0) / ((last - head0) / n))));
      const t0 = head0 + k * (last - head0) / n, local = t - t0;
      halo.style.transform = `scale(${0.9 + 0.08 * Math.sin(t * 1.5)})`;
      product.draw(prog(t, 0, 0.6));
      product.set(540, 620 + 8 * Math.sin(t * 1.8), 0.95 + 0.05 * outCubic(prog(t, 0, 0.6)), 1);
      if (name) name.set(540, 840, 1, prog(t, 0.3, 0.6));
      const isi = n > 1 ? k / (n - 1) : 0;
      label.textContent = steps[k] ? steps[k].price : "";
      label.style.background = isi > 0.6 ? WARM : ACC;
      label.style.color = isi > 0.6 ? "#fff" : OVER;
      const sal = 10 * Math.exp(-local * 3.5) * Math.sin(local * 14);
      const [es, eo] = pop(t, head0, 0.4);
      const ew = label.offsetWidth;
      ip.style.transform = `translate(538px, 860px) rotate(${sal}deg)`; ip.style.opacity = eo;
      label.style.opacity = eo;
      label.style.transform = `translate(${540 - ew / 2}px, 950px) rotate(${sal}deg) scale(${Math.max(0.01, es) * (1 + 0.12 * Math.exp(-local * 6))})`;
      years.forEach((y, j) => {
        const active = j === k, passed = j < k;
        y.style.opacity = t < head0 ? 0 : 1;
        y.style.background = active ? (isi > 0.6 ? WARM : ACC) : "var(--card)";
        y.style.color = active ? (isi > 0.6 ? "#fff" : OVER) : passed ? TEXT : GRAY;
        y.style.transform = `scale(${active ? 1.06 : 1})`;
      });
      if (not) { const [ns, no] = pop(t, 0.8, 0.4); not.set(540, 395, ns, no); }
    };
  };

  // ---------------------------------------------------------------- 3. purchasing_power
  SCENES.purchasing_power = (root, d, sc) => {
    const v = (sc.assets || {}).art;
    const head = Title(root, d.title, { size: 66 });
    const steps = (d.steps || []).slice(0, 4);
    const max = Math.max(1, Math.min(20, Math.max(...steps.map(a => +a.count || 0), 1)));
    const para = Pill(root, d.money, { size: 50, h: 96, padX: 40, bg: ACC, color: OVER });
    const equals = Txt(root, "=", { size: 70, color: GRAY });
    const column = max <= 6 ? 3 : max <= 12 ? 4 : 5, size = column === 3 ? 200 : column === 4 ? 170 : 150, search = 18;
    const gx = 540 - (column * size + (column - 1) * search) / 2, gy = 560;
    const parts = [];
    for (let i = 0; i < max; i++) {
      const c = Drawing(root, v, size - 20, size - 20, {});
      const cross = el(root, "abs", { width: (size - 20) + "px", height: "8px", borderRadius: "4px", background: WARM, transformOrigin: "50% 50%", opacity: 0 });
      parts.push({ c, cross, x: gx + (i % column) * (size + search) + size / 2, y: gy + Math.floor(i / column) * (size + search) + size / 2 });
    }
    const line = Math.ceil(max / column), altY = gy + line * (size + search) + 30;
    const year = Txt(root, "", { size: 64, color: ACCT });
    const counter = Txt(root, "", { size: 44, w: 700, color: TEXT });
    const unit = d.unit || "";
    return (t, dur) => {
      if (head) head.set(t, 250);
      const [ps, po] = pop(t, 0.1, 0.4); para.set(400, 470, ps, po);
      equals.set(660, 470, 1, po);
      const n = steps.length || 1, head0 = 0.5, last = Math.max(head0 + 0.9 * n, dur * 0.85);
      const k = Math.min(n - 1, Math.max(0, Math.floor((t - head0) / ((last - head0) / n))));
      const t0 = head0 + k * (last - head0) / n;
      const count = steps[k] ? Math.max(0, Math.min(max, +steps[k].count || 0)) : max;
      const previous = k > 0 && steps[k - 1] ? Math.max(0, Math.min(max, +steps[k - 1].count || 0)) : max;
      parts.forEach((p, i) => {
        const see = i < previous ? 1 : 0;
        let op = 0.15 + 0.85 * see, s = 1, cop = 0;
        if (i >= count && i < previous) {               // the ones disappearing in this step: crossed out, then fade
          const q = prog(t, t0 + 0.05 + (i - count) * 0.04, t0 + 0.45 + (i - count) * 0.04);
          cop = q < 1 ? clamp(q * 3) : 0.0; op = lerp(1, 0.15, q); s = lerp(1, 0.85, q);
          if (q >= 1) cop = 0;
        } else if (i >= previous) { op = 0.15; s = 0.85; }
        const [gs, go] = pop(t, 0.2 + i * 0.03, 0.35);
        p.c.draw(1);
        p.c.set(p.x, p.y, Math.max(0.01, gs) * s, go * op);
        p.c.kap.style.filter = op < 0.5 ? "grayscale(1)" : "none";
        p.cross.style.opacity = cop;
        p.cross.style.transform = `translate(${p.x - (size - 20) / 2}px,${p.y - 4}px) rotate(-35deg) scaleX(${clamp(cop * 1.2)})`;
      });
      year.text(steps[k] ? steps[k].label : ""); year.set(540, altY + 20, 1 + 0.1 * Math.exp(-(t - t0) * 6), prog(t, head0, head0 + 0.2));
      counter.text(`${count} ${unit}`.trim()); counter.set(540, altY + 100, 1, prog(t, head0, head0 + 0.2));
    };
  };

  // ---------------------------------------------------------------- 4. line_chart
  SCENES.line_chart = (root, d) => {
    const head = Title(root, d.title, { size: 66 });
    const pts = (d.points || []).slice(0, 8).filter(p => isFinite(+p.value));
    const log = !!d.log && pts.every(p => +p.value > 0);
    const PX = 60, PY = 420, PW = 960, PH = 760, left = 120, alt = 110, upper = 60, right = 60;
    const panel = el(root, "abs", Object.assign({}, GLASS, { left: PX + "px", top: PY + "px", width: PW + "px", height: PH + "px", boxSizing: "border-box" }));
    const svg = sv(panel, "svg", { width: PW, height: PH, style: "position:absolute;left:0;top:0;overflow:visible" });
    const f = v => log ? Math.log10(Math.max(1e-12, v)) : v;
    const vals = pts.map(p => f(+p.value));
    let lo = Math.min(...vals), hi = Math.max(...vals);
    if (!log) lo = Math.min(0, lo);
    if (hi - lo < 1e-9) hi = lo + 1;
    const X = i => left + (pts.length <= 1 ? 0.5 : i / (pts.length - 1)) * (PW - left - right);
    const Y = v => PH - alt - (v - lo) / (hi - lo) * (PH - alt - upper);
    // grid + axis labels
    const grid_g = sv(svg, "g", { stroke: SCHEME.light ? "rgba(0,0,0,.12)" : rgba(SHINE, .10), "stroke-width": 2 });
    const labels = [];
    for (let k = 0; k <= 4; k++) {
      const vv = lo + (hi - lo) * k / 4, y = Y(vv);
      sv(grid_g, "line", { x1: left, x2: PW - right, y1: y, y2: y });
      const real = log ? Math.pow(10, vv) : vv;
      const e = el(panel, "abs body", { fontSize: "26px", fontWeight: 700, color: "var(--text2)", whiteSpace: "nowrap" });
      e.textContent = fmtShort(real); labels.push([e, y]);
    }
    const xl = pts.map((p, i) => { const e = el(panel, "abs head", { fontSize: "30px", color: "var(--text2)", whiteSpace: "nowrap" }); e.textContent = p.label; return [e, X(i)]; });
    const pathD = pts.map((p, i) => `${i ? "L" : "M"}${X(i).toFixed(1)},${Y(vals[i]).toFixed(1)}`).join(" ");
    const gid = "lg" + Math.random().toString(36).slice(2, 7), defs = sv(svg, "defs", {});
    const lg = sv(defs, "linearGradient", { id: gid, x1: 0, y1: 0, x2: 0, y2: 1 });
    sv(lg, "stop", { offset: 0, "stop-color": THEME.accent, "stop-opacity": 0.35 }); sv(lg, "stop", { offset: 1, "stop-color": THEME.accent, "stop-opacity": 0 });
    const field = sv(svg, "path", { d: pathD + ` L${X(pts.length - 1)},${PH - alt} L${X(0)},${PH - alt} Z`, fill: `url(#${gid})` });
    const line = sv(svg, "path", { d: pathD, fill: "none", stroke: THEME.accent, "stroke-width": 8, "stroke-linecap": "round", "stroke-linejoin": "round", pathLength: 1 });
    line.style.filter = `drop-shadow(0 0 10px ${accentA(.6)})`;
    const points = pts.map((p, i) => sv(svg, "circle", { cx: X(i), cy: Y(vals[i]), r: 0, fill: SCHEME.light ? "#fff" : "#0b0b0b", stroke: THEME.accent, "stroke-width": 6 }));
    const lastValue = el(panel, "abs head", { fontSize: "64px", color: OVER, background: ACC, padding: "6px 22px 10px", borderRadius: "18px", whiteSpace: "nowrap" });
    const lastP = pts[pts.length - 1];
    lastValue.textContent = lastP ? `${fmtShort(+lastP.value)}${d.unit ? " " + d.unit : ""}` : "";
    const badge = d.estimate ? notBadge(root, ESTIMATED) : null;
    const not = d.note ? Block(root, d.note, { size: 36, weight: 700, w: 900, color: GRAY, maxH: 90 }) : null;
    if (log) { const e = el(panel, "abs body", { fontSize: "24px", color: "var(--text2)", left: "auto", right: "24px", top: "18px" }); e.textContent = "log"; }
    return (t, dur) => {
      if (head) head.set(t, 250);
      const [ps, po] = pop(t, 0, 0.45); panel.style.opacity = po; panel.style.transform = `scale(${0.97 + 0.03 * Math.min(1, ps)})`;
      labels.forEach(([e, y]) => { e.style.opacity = po; e.style.transform = `translate(${left - 14 - e.offsetWidth}px,${y - 16}px)`; });
      xl.forEach(([e, x]) => { e.style.opacity = po; e.style.transform = `translate(${x - e.offsetWidth / 2}px,${PH - alt + 26}px)`; });
      const q = inOut(prog(t, 0.35, Math.max(1.4, dur * 0.7)));
      line.style.strokeDasharray = "1"; line.style.strokeDashoffset = String(1 - q);
      field.setAttribute("opacity", q);
      points.forEach((c, i) => { const ti = pts.length <= 1 ? 0 : i / (pts.length - 1); c.setAttribute("r", q >= ti - 0.001 ? 11 * outBack(clamp((q - ti) * 8 + 0.01)) : 0); });
      if (lastP) {
        const [ss, so] = pop(t, 0.35 + Math.max(1.05, dur * 0.7 - 0.35), 0.4);
        const x = X(pts.length - 1), y = Y(vals[vals.length - 1]), w = lastValue.offsetWidth;
        lastValue.style.opacity = so; lastValue.style.transform = `translate(${Math.min(PW - w - 10, x - w / 2)}px,${Math.max(10, y - 100)}px) scale(${Math.max(0.01, ss)})`;
      }
      if (badge) { const [rs, ro] = pop(t, 0.6, 0.4); badge.set(900, PY - 10, rs, ro); }
      if (not) not.set(540, PY + PH + 30, 1, prog(t, 0.8, 1.2));
    };
  };
  // short number: 3 significant digits + unit (79.6 bn; 2.6 m; 1,000)
  function fmtShort(v) {
    const a = Math.abs(v), L = THEME.lang || "en", loc = { tr: "tr-TR", de: "de-DE", en: "en-US" }[L] || "en-US";
    const B = { tr: [" B", " Mn", " Mr", " Tn"], de: [" Tsd", " Mio", " Mrd", " Bio"], en: ["K", "M", "B", "T"] }[L] || [" B", " Mn", " Mr", " Tn"];
    const f = x => Number(x).toLocaleString(loc, { maximumSignificantDigits: 3 });
    if (a >= 1e12) return f(v / 1e12) + B[3];
    if (a >= 1e9) return f(v / 1e9) + B[2];
    if (a >= 1e6) return f(v / 1e6) + B[1];
    if (a >= 1e4) return f(v / 1e3) + B[0];
    return f(v);
  }

  // ---------------------------------------------------------------- 5. process_flow
  SCENES.process_flow = (root, d, sc) => {
    const icons = (sc.assets || {}).icons || [];
    const head = Title(root, d.title, { size: 66 });
    const steps = (d.steps || []).slice(0, 4), n = steps.length || 1;
    const upper = d.title ? 440 : 330, alt = 1200, interval = (alt - upper) / n, KH = Math.min(190, interval - 60);
    const lines = sv(el(root, "layer"), "svg", { width: W, height: 1920, style: "position:absolute;left:0;top:0;overflow:visible" });
    const okPath = (x, y1, y2) => `M${x},${y1} L${x},${y2} M${x - 18},${y2 - 22} L${x},${y2} L${x + 18},${y2 - 22}`;
    const nodes = steps.map((a, i) => {
      const y = upper + i * interval;
      const card = el(root, "abs", Object.assign({}, GLASS, { left: "200px", width: "800px", height: KH + "px", boxSizing: "border-box",
        display: "flex", alignItems: "center", padding: "0 34px" }));
      const text = el(card, "head", { fontSize: "50px", color: TEXT, lineHeight: 1.1 });
      text.textContent = a.text;
      M.fitText(text, 730, KH - 20, 30);
      const circle = el(root, "abs", { width: "150px", height: "150px", borderRadius: "50%", background: ACC, boxShadow: `0 0 30px ${accentA(.5)}`,
        left: "60px", border: SCHEME.light ? "4px solid #1d1b16" : "4px solid rgba(255,255,255,.85)", boxSizing: "border-box" });
      const ik = Drawing(circle, icons[i] ? Object.assign({}, icons[i], { kind: "icon" }) : null, 84, 84, { style: "flat" });
      if (ik.svg) { ik.svg.style.fill = OVER; ik.svg.style.color = OVER; ik.kap.style.filter = "none"; }
      else ik.kap.innerHTML = `<div class="head" style="width:84px;height:84px;display:flex;align-items:center;justify-content:center;font-size:64px;color:${OVER}">${i + 1}</div>`;
      const ok = i < n - 1 ? sv(lines, "path", { d: okPath(135, y + KH / 2 + 80, y + interval + KH / 2 - 80), fill: "none",
        stroke: SCHEME.light ? "#1d1b16" : rgba(SHINE, .85), "stroke-width": 7, "stroke-linecap": "round", "stroke-linejoin": "round", pathLength: 1 }) : null;
      return { card, circle, ik, ok, y };
    });
    const turn = d.loop && n > 1 ? sv(lines, "path", {
      d: `M1000,${nodes[n - 1].y + KH / 2} C1060,${nodes[n - 1].y + KH / 2} 1060,${nodes[0].y + KH / 2} 1000,${nodes[0].y + KH / 2} M1022,${nodes[0].y + KH / 2 - 16} L1000,${nodes[0].y + KH / 2} L1022,${nodes[0].y + KH / 2 + 18}`,
      fill: "none", stroke: WARM, "stroke-width": 7, "stroke-linecap": "round", "stroke-dasharray": "1", pathLength: 1 }) : null;
    return (t, dur) => {
      if (head) head.set(t, 250);
      const last = Math.max(0.6 * n, dur * 0.8);
      nodes.forEach((k, i) => {
        const t0 = 0.25 + i * (last - 0.25) / n, q = outCubic(prog(t, t0, t0 + 0.45));
        k.card.style.opacity = q; k.card.style.transform = `translate(${60 * (1 - q)}px,${k.y}px)`;
        const [ds, dop] = pop(t, t0 - 0.05, 0.4);
        k.circle.style.opacity = dop; k.circle.style.transform = `translate(0px,${k.y + KH / 2 - 75}px) scale(${Math.max(0.01, ds)})`;
        k.ik.draw(1); k.ik.set(75, 75, 1, 1);
        if (k.ok) { const oq = prog(t, t0 + 0.35, t0 + 0.75); k.ok.style.strokeDasharray = "1"; k.ok.style.strokeDashoffset = String(1 - oq); }
      });
      if (turn) { const q = prog(t, last, last + 0.7); turn.style.strokeDashoffset = String(1 - q); turn.style.opacity = q > 0 ? 1 : 0; }
    };
  };

  // ---------------------------------------------------------------- 6. speed_race (race at the true ratio)
  // Each runner races to the finish line at its own speed: the fastest finishes at the end of the scene, the others
  // fall behind in proportion to their speed. The viewer sees the "how many times faster" difference without reading a number.
  SCENES.speed_race = (root, d, sc) => {
    const arts = (sc.assets || {}).arts || [];
    const items = (d.items || []).slice(0, 3);
    const n = items.length, vmax = Math.max(1e-9, ...items.map(x => +x.value || 0));
    const head = Title(root, d.title, { size: 66 });
    const X0 = 90, X1 = 960, upper = n === 3 ? 580 : 660, search = n === 3 ? 270 : 380;
    // finish line (checkered pattern)
    const finish = el(root, "abs", { left: (X1 + 30) + "px", top: (upper - 60) + "px", width: "26px", height: (search * (n - 1) + 130) + "px",
      backgroundImage: `repeating-conic-gradient(${rgba(SHINE, .9)} 0 25%, transparent 0 50%)`, backgroundSize: "26px 26px", opacity: 0.85 });
    const lane = items.map((it, i) => {
      const y = upper + i * search;
      const runway = el(root, "abs", { left: X0 + "px", top: (y + 52) + "px", width: (X1 - X0 + 40) + "px", height: "6px",
        borderRadius: "3px", background: `repeating-linear-gradient(90deg, ${rgba(SHINE, .45)} 0 28px, transparent 28px 46px)` });
      const name = el(root, "abs body", { left: X0 + "px", top: (y - 150) + "px", fontSize: "46px", fontWeight: 800, color: TEXT, whiteSpace: "nowrap" });
      name.textContent = it.label;
      const speed = Txt(root, "", { size: 70, color: (+it.value || 0) >= vmax ? ACCT : TEXT, anchor: "rm" });
      const v = arts[i];
      const runner = v ? Drawing(root, v, 300, 170) : null;
      const emo = !v ? Txt(root, it.emoji || "●", { size: 150, w: 300 }) : null;
      const traces = [0, 1, 2].map(k => el(root, "abs", { height: "6px", borderRadius: "3px", background: rgba(SHINE, .5 - k * 0.12) }));
      return { it, y, runway, speed, runner, emo, traces, ratio: (+it.value || 0) / vmax };
    });
    // how many times faster (only the ratio of the two given values; computed here, no new information is invented)
    const ordered = [...items].sort((a, b) => (+b.value || 0) - (+a.value || 0));
    const layer = n >= 2 && +ordered[1].value > 0 ? (+ordered[0].value) / (+ordered[1].value) : 0;
    const layerPattern = { tr: "kat daha hızlı", de: "-mal schneller", en: "× faster" }[THEME.lang] || "× faster";
    const layerText = layer >= 1.15 ? `${ordered[0].label}: ${fmtSmart(layer, layer < 10 ? 1.5 : 10)}${THEME.lang === "tr" || !THEME.lang ? " " : ""}${layerPattern}` : "";
    const layerPill = layerText ? Pill(root, layerText, { size: 40, h: 78, padX: 30 }) : null;
    const not = notBadge(root, d.note);
    return (t, dur) => {
      if (head) head.set(t, 250);
      const T = Math.max(1.6, dur * 0.62), t0 = 0.35;
      lane.forEach((k, i) => {
        const g = clamp((t - t0) / T * k.ratio);                 // running progress (proportional to speed)
        const x = lerp(X0 + 140, X1 - 90, g);
        const zip = 6 * Math.abs(Math.sin(t * (10 + 8 * k.ratio) + i));   // running bounce
        if (k.runner) { k.runner.draw(prog(t, 0, 0.4)); k.runner.set(x, k.y - zip, 1, prog(t, 0, 0.3), -4 + 3 * Math.sin(t * 9)); }
        if (k.emo) k.emo.set(x, k.y - zip, 1, prog(t, 0, 0.3));
        k.traces.forEach((iz, j) => {
          const size = g > 0 && g < 1 ? 60 + 90 * k.ratio : 0;
          Object.assign(iz.style, { width: size + "px", transform: `translate(${x - 170 - size - j * 18}px,${k.y - 30 + j * 26}px)`,
            opacity: String(g > 0 && g < 1 ? 1 : 0) });
        });
        k.speed.text(`${fmtSmart((+k.it.value || 0) * clamp((t - t0) / T), +k.it.value)} ${d.unit || ""}`);
        k.speed.set(X1 - 10, k.y - 120, 1, prog(t, 0.2, 0.5));
      });
      finish.style.opacity = String(0.85 * prog(t, 0, 0.4));
      if (layerPill) layerPill.set(540, upper - 235, ...pop(t, t0 + T + 0.1));               // below the title: doesn't collide with the subtitles
      if (not) not.set(540, upper + search * (n - 1) + 140, ...pop(t, t0 + T + 0.4));
    };
  };
})();
