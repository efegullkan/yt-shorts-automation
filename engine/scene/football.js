/* =====================================================================
   FOOTBALL SCENES — animations that SHOW the match instead of WRITING it on a card.
   scoreboard        : two teams (in club colours), the match clock runs from 0 to 90/120; at every goal minute a ball
                       drops onto the timeline, the scorer's name appears and the score ticks up live
   penalty_shootout  : goal + net + keeper; kicks in turn (goal / save / miss), two rows of ✓ / ✗ at the bottom
   pitch_play        : top-down half pitch; passes are drawn as arrows, the ball travels from player to player, shot → goal
   Club crests/logos are never drawn (trademark rights): a team is shown by its name and colours. Field definitions: engine/templates.py
   ===================================================================== */
(function () {
  "use strict";
  const M = window.ENGINE;
  const { THEME, SCHEME, COLORS, accentA, clamp, prog, outCubic, inOut, lerp, pop, el, Txt, SCENES, Title, rgba } = M;
  const ACC = COLORS.yellow, OVER = COLORS.onAccent, TEXT = COLORS.white, GRAY = COLORS.gray;
  const AC = SCHEME.light;
  const SVGNS = "http://www.w3.org/2000/svg";
  const LANG = THEME.lang || "en";
  const PATTERN = {
    goal: { tr: "GOAL!", de: "TOR!", en: "GOAL!" }[LANG] || "GOAL!",
    finished: { tr: "MAÇ SONU", de: "ABPFIFF", en: "FULL TIME" }[LANG] || "FULL TIME",
  };
  const GREEN = "#2fbf71", DANGER = "#ff4d4d";

  const svgEl = (name, at = {}, parent) => {
    const e = document.createElementNS(SVGNS, name);
    for (const [k, v] of Object.entries(at)) e.setAttribute(k, v);
    if (parent) parent.appendChild(e);
    return e;
  };
  // SVG layer covering the whole scene (1080x1920 coordinates)
  const Canvas = root => {
    const kap = el(root, "abs", { left: "0px", top: "0px", width: "1080px", height: "1920px" });
    return svgEl("svg", { viewBox: "0 0 1080 1920", width: 1080, height: 1920, style: "overflow:visible" }, kap);
  };
  const colorValid = c => typeof c === "string" && /^#[0-9a-fA-F]{6}$/.test(c);
  const brightness = c => { const f = c.replace("#", ""); const [r, g, b] = [0, 2, 4].map(i => parseInt(f.slice(i, i + 2), 16) / 255);
    return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const upperColor = c => brightness(c) > 0.6 ? "#111" : "#fff";
  function teamColors(d) {
    let a = colorValid(d.color_a) ? d.color_a : ACC;
    let b = colorValid(d.color_b) ? d.color_b : (AC ? "#2b4c7e" : "#5aa9ff");
    if (a.toLowerCase() === b.toLowerCase()) b = brightness(a) > 0.5 ? "#2b2b33" : "#f2f2f2";
    return [a, b];
  }

  // football (white + black pentagons); r is the radius
  function Top(parent, r = 26) {
    const g = svgEl("g", {}, parent);
    const ic = svgEl("g", {}, g);
    const id = "topk" + Math.random().toString(36).slice(2, 8);
    const section = svgEl("clipPath", { id }, ic);
    svgEl("circle", { cx: 0, cy: 0, r }, section);
    svgEl("circle", { cx: 0, cy: 0, r, fill: "#fbfbfb", stroke: "#1b1b1b", "stroke-width": r * 0.09 }, ic);
    const dk = svgEl("g", { "clip-path": `url(#${id})` }, ic);
    const pentagon = (cx, cy, s) => svgEl("polygon", { points: [0, 1, 2, 3, 4].map(i => {
      const a = -Math.PI / 2 + i * 2 * Math.PI / 5; return `${cx + s * Math.cos(a)},${cy + s * Math.sin(a)}`; }).join(" "),
      fill: "#1b1b1b" }, dk);
    pentagon(0, 0, r * 0.36);
    for (let i = 0; i < 5; i++) {
      const a = -Math.PI / 2 + i * 2 * Math.PI / 5;
      pentagon(Math.cos(a) * r * 0.95, Math.sin(a) * r * 0.95, r * 0.3);
    }
    svgEl("ellipse", { cx: -r * 0.32, cy: -r * 0.38, rx: r * 0.3, ry: r * 0.18, fill: "rgba(255,255,255,.55)" }, ic);
    return {
      g,
      set(x, y, s = 1, aci = 0, op = 1) {
        g.setAttribute("transform", `translate(${x} ${y}) scale(${s})`);
        ic.setAttribute("transform", `rotate(${aci})`);
        g.setAttribute("opacity", op);
      },
    };
  }

  // pill label whose text can change every frame (HTML)
  function Pill(root, o = {}) {
    const e = el(root, "pill head");
    Object.assign(e.style, { fontSize: (o.size || 38) + "px", fontWeight: 900, color: o.color || "#fff",
      background: o.bg || "rgba(0,0,0,.72)", padding: `0 ${o.padX || 22}px`, height: (o.h || 64) + "px",
      boxShadow: "0 10px 26px rgba(0,0,0,.38)", whiteSpace: "nowrap", border: o.border || "none" });
    return {
      e,
      text(v) { if (e.textContent !== v) e.textContent = v; },
      set(x, y, s = 1, op = 1) {
        if (op <= 0.01 || s <= 0.03) { e.style.display = "none"; return; }
        e.style.display = "flex"; e.style.opacity = op;
        e.style.transform = `translate(${x}px,${y}px) translate(-50%,-50%) scale(${s})`;
      },
    };
  }

  // ================================================================ 1. scoreboard
  SCENES.scoreboard = (root, d) => {
    const head = Title(root, d.title, { size: 64 });
    const [ca, cb] = teamColors(d);
    const LAST = d.minutes === 120 ? 120 : 90;
    const sa = d.score_a | 0, sb = d.score_b | 0;
    const goals = (Array.isArray(d.goals) ? d.goals : []).filter(g => g && g.minute > 0)
      .map(g => ({ ...g, dk: Math.min(LAST, g.minute) })).sort((x, y) => x.dk - y.dk);
    const PY = 490, PH = 230;                                   // score panel
    const panel = el(root, "abs", { left: "70px", top: PY + "px", width: "940px", height: PH + "px", borderRadius: "34px",
      background: AC ? "#fffdf8" : "rgba(8,12,18,.78)", border: AC ? "5px solid #1d1b16" : "2px solid rgba(255,255,255,.14)",
      boxShadow: AC ? "12px 12px 0 #1d1b16" : "0 30px 70px rgba(0,0,0,.5)", overflow: "hidden" });
    const block = (color, left) => {
      const b = el(panel, "abs", { left: (left ? 0 : 640) + "px", top: "0px", width: "300px", height: PH + "px", background: color });
      const name = el(b, "abs head", { left: "0px", top: "0px", width: "300px", height: PH + "px", display: "flex",
        alignItems: "center", justifyContent: "center", textAlign: "center", padding: "0 18px", boxSizing: "border-box",
        color: upperColor(color), lineHeight: "1.05", fontSize: "50px", whiteSpace: "nowrap" });
      return { b, name };
    };
    const A = block(ca, true), B = block(cb, false);
    const write = (x, m) => { x.ic = document.createElement("span"); x.ic.textContent = m; x.name.appendChild(x.ic); };
    write(A, d.team_a); write(B, d.team_b);
    // a long team name is never split mid-word: it shrinks until it fits one line (two words may wrap to two lines)
    [A, B].forEach(x => {
      let size = 50;
      const single = !/\s/.test(x.ic.textContent || "");
      if (!single) x.name.style.whiteSpace = "normal";
      // measure: the inner text's own width/height (the box itself is always 300 px)
      const overflows = () => single ? x.ic.offsetWidth > 268 : (x.ic.offsetHeight > PH - 24 || longest(x.ic.textContent) * size * 0.6 > 268);
      while (overflows() && size > 28) { size -= 2; x.name.style.fontSize = size + "px"; }
    });
    const score = el(panel, "abs head", { left: "300px", top: "0px", width: "340px", height: PH + "px", display: "flex",
      alignItems: "center", justifyContent: "center", fontSize: "132px", color: AC ? "#1d1b16" : "#fff",
      fontVariantNumeric: "tabular-nums", letterSpacing: "-0.02em" });
    // timeline
    const svg = Canvas(root);
    const X0 = 120, X1 = 960, LY = 990;
    const xOf = m => lerp(X0, X1, m / LAST);
    const background = svgEl("line", { x1: X0, y1: LY, x2: X1, y2: LY, stroke: AC ? "rgba(0,0,0,.25)" : "rgba(255,255,255,.22)",
      "stroke-width": 12, "stroke-linecap": "round" }, svg);
    if (LAST === 120) svgEl("line", { x1: xOf(90), y1: LY, x2: X1, y2: LY, stroke: accentA(.25), "stroke-width": 12,
      "stroke-linecap": "round" }, svg);
    const full = svgEl("line", { x1: X0, y1: LY, x2: X0, y2: LY, stroke: ACC, "stroke-width": 12, "stroke-linecap": "round" }, svg);
    const labels = [0, 45, 90].concat(LAST === 120 ? [120] : []).map(m => {
      svgEl("line", { x1: xOf(m), y1: LY - 18, x2: xOf(m), y2: LY + 18, stroke: AC ? "rgba(0,0,0,.35)" : "rgba(255,255,255,.35)",
        "stroke-width": 4 }, svg);
      const t = Txt(root, `${m}'`, { size: 30, w: 700, color: GRAY });
      return { t, x: xOf(m) };
    });
    const needle = svgEl("circle", { cx: X0, cy: LY, r: 20, fill: "#fff", stroke: ACC, "stroke-width": 7 }, svg);
    const hour = Pill(root, { size: 40, h: 64, bg: ACC, color: OVER });
    // goals: the ball drops onto the line, label (a above, b below); nearby minutes go on separate levels
    const layerLast = { a: [], b: [] };
    const goalObject = goals.map(g => {
      const upper = g.team !== "b";
      const x = xOf(g.dk);
      const text = `${g.minute}' ${g.scorer}`;
      const half = 24 + text.length * 10;                    // roughly half the label width (34 px text)
      const lx = clamp(x, 40 + half, 1040 - half, true);
      let layer = 0;
      while ((layerLast[upper ? "a" : "b"][layer] ?? -1e9) > lx - half - 12) layer++;
      layerLast[upper ? "a" : "b"][layer] = lx + half;
      const top = Top(svg, 22);
      const lbl = Pill(root, { size: 34, h: 60, bg: upper ? ca : cb, color: upperColor(upper ? ca : cb) });
      lbl.text(text);
      const k3 = Math.min(layer, 2);
      const y = upper ? LY - 84 - k3 * 66 : LY + 84 + k3 * 66;
      const ip = svgEl("line", { x1: x, y1: LY, x2: x, y2: LY, stroke: upper ? ca : cb, "stroke-width": 4 }, svg);
      return { g, x, lx, y, top, lbl, ip, upper };
    });
    const not = d.note ? Pill(root, { size: 44, h: 80, bg: AC ? "#1d1b16" : "rgba(255,255,255,.95)", color: AC ? "#fff" : "#111" }) : null;
    if (not) not.text(d.note);
    const finished = Pill(root, { size: 34, h: 58, bg: DANGER, color: "#fff" });
    finished.text(PATTERN.finished);
    let lastScore = "";
    return (t, dur) => {
      if (head) head.set(t);
      const g0 = outCubic(prog(t, 0.05, 0.55));
      panel.style.opacity = Math.min(1, g0 * 1.4);
      panel.style.transform = `translateY(${(1 - g0) * 60}px) scale(${0.95 + 0.05 * g0})`;
      const T0 = 0.7, T1 = Math.max(T0 + 1.5, dur - (d.note ? 1.5 : 0.9));
      const e = inOut(prog(t, T0, T1));
      const dk = e * LAST;
      const x = xOf(dk);
      full.setAttribute("x2", x); needle.setAttribute("cx", x);
      const zo = prog(t, 0.35, 0.7);
      background.setAttribute("opacity", zo); full.setAttribute("opacity", zo); needle.setAttribute("opacity", zo);
      labels.forEach(k => k.t.set(k.x, LY + 52, 1, zo));
      hour.text(`${Math.min(LAST, Math.floor(dk))}'`);
      hour.set(x, LY - 50, 1, zo * (e < 1 ? 1 : 1 - prog(t, T1, T1 + 0.3)));
      let ga = 0, gb = 0;
      goalObject.forEach(o => {
        const tg = lerp(T0, T1, inOutReverse(o.g.dk / LAST));
        const p = prog(t, tg, tg + 0.35);
        if (t >= tg) { if (o.upper) ga++; else gb++; }
        const fall = outCubic(p);
        o.top.set(o.x, lerp(o.upper ? LY - 260 : LY + 260, LY, fall), lerp(1.6, 1, fall), 540 * fall, p > 0 ? 1 : 0);
        o.ip.setAttribute("y2", lerp(LY, o.y, outCubic(prog(t, tg + 0.15, tg + 0.45))));
        const [s, op] = pop(t, tg + 0.2);
        o.lbl.set(o.lx, o.y, s, op);
      });
      // score: the real score shows at the end even if the goal list is incomplete
      if (t >= T1) { ga = sa; gb = sb; }
      ga = Math.min(ga, sa); gb = Math.min(gb, sb);
      const fresh = `${ga} - ${gb}`;
      if (fresh !== lastScore) { score.textContent = fresh; lastScore = fresh; }
      const lastGoal = goalObject.filter(o => t >= lerp(T0, T1, inOutReverse(o.g.dk / LAST))).pop();
      const zip = lastGoal ? Math.max(0, 1 - (t - lerp(T0, T1, inOutReverse(lastGoal.g.dk / LAST))) / 0.45) : 0;
      score.style.transform = `scale(${1 + 0.18 * Math.sin(zip * Math.PI)})`;
      score.style.color = zip > 0.05 ? ACC : (AC ? "#1d1b16" : "#fff");
      const [bs, bo] = pop(t, T1 + 0.05);
      finished.set(540, PY - 50, bs, bo);
      if (not) { const [s, o] = pop(t, T1 + 0.35); not.set(540, 1215, s, o); }
    };
  };
  const longest = m => Math.max(...String(m || "").split(/\s+/).map(w => w.length));
  // ratio matching the minute's "inOut" progress on the timeline (the ball drops when the needle gets there)
  function inOutReverse(y) {
    let a = 0, b = 1;
    for (let i = 0; i < 30; i++) { const m = (a + b) / 2; if (inOut(m) < y) a = m; else b = m; }
    return (a + b) / 2;
  }

  // ================================================================ 2. penalty_shootout
  SCENES.penalty_shootout = (root, d) => {
    const head = Title(root, d.title, { size: 64 });
    const [ca, cb] = teamColors(d);
    const ka = (d.kicks_a || []).slice(0, 10), kb = (d.kicks_b || []).slice(0, 10);
    const first = d.first === "b" ? "b" : "a";
    const queue = [];
    for (let i = 0; i < Math.max(ka.length, kb.length); i++) {
      for (const tk of first === "a" ? ["a", "b"] : ["b", "a"]) {
        const l = tk === "a" ? ka : kb;
        if (i < l.length) queue.push({ tk, result: l[i], i });
      }
    }
    const svg = Canvas(root);
    // grass + penalty spot
    const CIM_Y = 760;
    const cim = svgEl("path", { d: `M0 ${CIM_Y} L1080 ${CIM_Y} L1080 1180 L0 1180 Z`, fill: AC ? "#cfe7c8" : "#1f5f36", opacity: 0.9 }, svg);
    for (let i = 0; i < 5; i++) svgEl("rect", { x: 0, y: CIM_Y + i * 84, width: 1080, height: 42, fill: AC ? "#bfdcb6" : "#236b3d" }, svg);
    svgEl("line", { x1: 60, y1: CIM_Y, x2: 1020, y2: CIM_Y, stroke: "#fff", "stroke-width": 6, opacity: 0.85 }, svg);
    svgEl("ellipse", { cx: 540, cy: 1010, rx: 12, ry: 6, fill: "#fff" }, svg);
    // goal: posts + net
    const GX0 = 250, GX1 = 830, GY0 = 520;
    const file = svgEl("g", { opacity: 0.5 }, svg);
    for (let x = GX0; x <= GX1; x += 29) svgEl("line", { x1: x, y1: GY0, x2: x + (x - 540) * 0.06, y2: CIM_Y - 30, stroke: "#fff", "stroke-width": 2 }, file);
    for (let y = GY0; y <= CIM_Y - 30; y += 24) svgEl("line", { x1: GX0, y1: y, x2: GX1, y2: y, stroke: "#fff", "stroke-width": 2 }, file);
    svgEl("path", { d: `M${GX0} ${CIM_Y} L${GX0} ${GY0} L${GX1} ${GY0} L${GX1} ${CIM_Y}`, fill: "none", stroke: "#fff",
      "stroke-width": 16, "stroke-linejoin": "round" }, svg);
    // keeper (in the defending team's colour)
    const keeper = svgEl("g", {}, svg);
    const body = svgEl("rect", { x: -34, y: -150, width: 68, height: 96, rx: 22, fill: cb, stroke: "rgba(0,0,0,.35)", "stroke-width": 3 }, keeper);
    svgEl("circle", { cx: 0, cy: -178, r: 24, fill: "#e8c39e", stroke: "rgba(0,0,0,.35)", "stroke-width": 3 }, keeper);
    const armS = svgEl("rect", { x: -88, y: -146, width: 58, height: 18, rx: 9, fill: "#eee" }, keeper);
    const armD = svgEl("rect", { x: 30, y: -146, width: 58, height: 18, rx: 9, fill: "#eee" }, keeper);
    svgEl("rect", { x: -28, y: -58, width: 22, height: 58, rx: 10, fill: "#222" }, keeper);
    svgEl("rect", { x: 6, y: -58, width: 22, height: 58, rx: 10, fill: "#222" }, keeper);
    const top = Top(svg, 30);
    // kick rows
    const SY = [1095, 1185], CR = 30;
    const n = Math.max(5, ka.length, kb.length);
    const line = ["a", "b"].map((tk, j) => {
      const color = tk === "a" ? ca : cb;
      const name = el(root, "abs head", { left: "40px", top: (SY[j] - 32) + "px", width: "250px", height: "64px", display: "flex",
        alignItems: "center", justifyContent: "flex-start", fontSize: "38px", color: TEXT, whiteSpace: "nowrap", overflow: "hidden" });
      name.textContent = tk === "a" ? d.team_a : d.team_b;
      const strip = el(root, "abs", { left: "24px", top: (SY[j] - 26) + "px", width: "8px", height: "52px", borderRadius: "4px", background: color });
      const circle = [];
      for (let i = 0; i < n; i++) {
        const x = 330 + i * Math.min(72, 560 / n);
        const c = svgEl("circle", { cx: x, cy: SY[j], r: CR, fill: "none", stroke: AC ? "rgba(0,0,0,.35)" : "rgba(255,255,255,.4)", "stroke-width": 4 }, svg);
        const marker = svgEl("path", { d: "", stroke: "#fff", "stroke-width": 7, fill: "none", "stroke-linecap": "round" }, svg);
        circle.push({ c, marker, x });
      }
      const score = el(root, "abs head", { left: "930px", top: (SY[j] - 40) + "px", width: "110px", height: "80px", display: "flex",
        alignItems: "center", justifyContent: "center", fontSize: "64px", color: color === "#ffffff" ? "#fff" : TEXT });
      return { name, strip, circle, score, color };
    });
    const winner = d.winner_text ? Pill(root, { size: 52, h: 96, bg: ACC, color: OVER, padX: 34 }) : null;
    if (winner) winner.text(d.winner_text);
    const goalText = Pill(root, { size: 64, h: 100, bg: GREEN, color: "#fff", padX: 34 });
    goalText.text(PATTERN.goal);
    // target of each kick (deterministic): right/left corner; on a save the keeper goes the same way; on a miss wide/over
    const targets = queue.map((k, i) => {
      const direction = (i * 7 + 3) % 2 === 0 ? -1 : 1;
      if (k.result === "miss") return { direction, x: 540 + direction * 360, y: i % 3 === 0 ? 470 : 600, dive: -direction };
      if (k.result === "saved") return { direction, x: 540 + direction * 170, y: 640, dive: direction };
      return { direction, x: 540 + direction * 220, y: 590 + (i % 2) * 70, dive: -direction };
    });
    return (t, dur) => {
      if (head) head.set(t);
      const T0 = 0.6, T1 = Math.max(T0 + queue.length * 0.6, dur - (winner ? 1.4 : 0.6));
      const pad = (T1 - T0) / Math.max(1, queue.length);
      const op = outCubic(prog(t, 0.05, 0.45));
      svg.style.opacity = op;
      line.forEach(s => { s.name.style.opacity = op; s.strip.style.opacity = op; s.score.style.opacity = op; });
      const score = { a: 0, b: 0 };
      let active = null, local = 0;
      queue.forEach((k, i) => {
        const t0 = T0 + i * pad;
        if (t >= t0 && t < t0 + pad) { active = i; local = (t - t0) / pad; }
        const s = line[k.tk === "a" ? 0 : 1], dd = s.circle[k.i];
        if (t >= t0 + pad * 0.6) {
          if (k.result === "goal") score[k.tk]++;
          const p = outCubic(prog(t, t0 + pad * 0.6, t0 + pad * 0.8));
          dd.c.setAttribute("fill", k.result === "goal" ? GREEN : DANGER);
          dd.c.setAttribute("stroke", "#fff");
          dd.c.setAttribute("r", CR * (0.7 + 0.3 * p + 0.15 * Math.sin(p * Math.PI)));
          const x = dd.x, y = SY[k.tk === "a" ? 0 : 1];
          dd.marker.setAttribute("d", k.result === "goal" ? `M${x - 12} ${y} L${x - 3} ${y + 10} L${x + 13} ${y - 10}`
            : `M${x - 10} ${y - 10} L${x + 10} ${y + 10} M${x + 10} ${y - 10} L${x - 10} ${y + 10}`);
          dd.marker.setAttribute("opacity", p);
        } else {
          dd.c.setAttribute("fill", "none"); dd.marker.setAttribute("opacity", 0); dd.c.setAttribute("r", CR);
          dd.c.setAttribute("stroke", i === active ? s.color : (AC ? "rgba(0,0,0,.35)" : "rgba(255,255,255,.4)"));
        }
      });
      line[0].score.textContent = score.a; line[1].score.textContent = score.b;
      // active kick: ball and keeper
      if (active !== null) {
        const k = queue[active], h = targets[active];
        body.setAttribute("fill", k.tk === "a" ? cb : ca);
        const flight = inOut(prog(local, 0.18, 0.55));
        const dal = outCubic(prog(local, 0.22, 0.5));
        let bx = lerp(540, h.x, flight), by = lerp(1000, h.y, flight) - Math.sin(flight * Math.PI) * 60;
        let bs = lerp(1, 0.62, flight);
        if (k.result === "saved" && local > 0.5) {               // hits the keeper and bounces off
          const g = outCubic(prog(local, 0.5, 0.85));
          bx = h.x - h.direction * 120 * g; by = h.y + 180 * g; bs = 0.62 + 0.1 * g;
        }
        if (k.result === "goal" && local > 0.55) {               // net ripple: ball slightly inside
          by = h.y - 10 * outCubic(prog(local, 0.55, 0.7));
          file.setAttribute("transform", `translate(0 ${-6 * Math.sin(prog(local, 0.55, 0.8) * Math.PI)})`);
        } else file.setAttribute("transform", "");
        top.set(bx, by, bs, flight * 900 * h.direction, 1 - prog(local, 0.92, 1));
        keeper.setAttribute("transform", `translate(${540 + h.dive * 170 * dal} ${CIM_Y - 8 - 40 * Math.sin(dal * Math.PI)}) rotate(${h.dive * 75 * dal})`);
        armS.setAttribute("transform", `rotate(${dal * 40} -30 -137)`);
        armD.setAttribute("transform", `rotate(${-dal * 40} 30 -137)`);
        const goalAn = k.result === "goal" ? pop(t, T0 + active * pad + pad * 0.56, 0.3) : [0, 0];
        goalText.set(540, 420, goalAn[0], goalAn[1] * (1 - prog(local, 0.88, 1)));
      } else {
        top.set(540, 1000, 1, 0, t < T0 ? op : 0);
        keeper.setAttribute("transform", `translate(540 ${CIM_Y - 8})`);
        goalText.set(540, 420, 0, 0);
      }
      if (winner) { const [s, o] = pop(t, T1 + 0.1); winner.set(540, 640, s, o); }
    };
  };

  // ================================================================ 3. pitch_play
  SCENES.pitch_play = (root, d) => {
    const head = Title(root, d.title, { size: 64 });
    const color = colorValid(d.team_color) ? d.team_color : ACC;
    const svg = Canvas(root);
    const PX0 = 90, PX1 = 990, PY0 = 480, PY1 = 1250;
    const X = v => lerp(PX0, PX1, clamp(v / 100)), Y = v => lerp(PY0, PY1, clamp(v / 100));
    const pitch = svgEl("g", {}, svg);
    svgEl("rect", { x: PX0 - 20, y: PY0 - 70, width: PX1 - PX0 + 40, height: PY1 - PY0 + 90, rx: 28,
      fill: AC ? "#cfe7c8" : "#1f5f36" }, pitch);
    for (let i = 0; i < 8; i++) svgEl("rect", { x: PX0, y: PY0 + i * (PY1 - PY0) / 8, width: PX1 - PX0, height: (PY1 - PY0) / 16,
      fill: AC ? "#bfdcb6" : "#236b3d" }, pitch);
    const line = { fill: "none", stroke: "rgba(255,255,255,.85)", "stroke-width": 5 };
    svgEl("rect", { x: PX0, y: PY0, width: PX1 - PX0, height: PY1 - PY0, ...line }, pitch);
    const sx = v => (PX1 - PX0) * v / 68, sy = v => (PY1 - PY0) * v / 52.5;      // metres → pixels
    svgEl("rect", { x: 540 - sx(20.15), y: PY0, width: sx(40.3), height: sy(16.5), ...line }, pitch);
    svgEl("rect", { x: 540 - sx(9.15), y: PY0, width: sx(18.3), height: sy(5.5), ...line }, pitch);
    svgEl("circle", { cx: 540, cy: PY0 + sy(11), r: 5, fill: "#fff" }, pitch);
    svgEl("path", { d: `M${540 - sx(7.3)} ${PY0 + sy(16.5)} A ${sx(9.15)} ${sy(9.15)} 0 0 0 ${540 + sx(7.3)} ${PY0 + sy(16.5)}`, ...line }, pitch);
    svgEl("path", { d: `M${540 - sx(9.15)} ${PY1} A ${sx(9.15)} ${sy(9.15)} 0 0 1 ${540 + sx(9.15)} ${PY1}`, ...line }, pitch);
    // goal (net) — at the top
    const KW = Math.max(130, sx(7.32)), KY = PY0 - 46;
    const file = svgEl("g", {}, pitch);
    svgEl("rect", { x: 540 - KW / 2, y: KY, width: KW, height: 46, fill: "rgba(255,255,255,.12)", stroke: "#fff", "stroke-width": 7 }, file);
    for (let x = 540 - KW / 2 + 13; x < 540 + KW / 2; x += 13) svgEl("line", { x1: x, y1: KY, x2: x, y2: PY0, stroke: "rgba(255,255,255,.45)", "stroke-width": 2 }, file);
    for (let y = KY + 12; y < PY0; y += 12) svgEl("line", { x1: 540 - KW / 2, y1: y, x2: 540 + KW / 2, y2: y, stroke: "rgba(255,255,255,.45)", "stroke-width": 2 }, file);
    const players = (d.players || []).slice(0, 11);
    const rival = (d.opponents || []).slice(0, 11).map(p => {
      const c = svgEl("circle", { cx: X(p.x), cy: Y(p.y), r: 22, fill: "#9aa0a8", stroke: "#3a3f47", "stroke-width": 4 }, svg);
      return c;
    });
    const path = (d.ball_path || []).filter(i => Number.isInteger(i) && i >= 0 && i < players.length);
    if (!path.length && players.length) path.push(0);
    const arrows = [];
    const pause = path.map(i => [X(players[i].x), Y(players[i].y)]);
    if (d.shot) pause.push([540, KY + 22]);
    for (let i = 1; i < pause.length; i++) {
      const [x0, y0] = pause[i - 1], [x1, y1] = pause[i];
      const sut = d.shot && i === pause.length - 1;
      const ok = svgEl("path", { d: `M${x0} ${y0} L${x0} ${y0}`, stroke: sut ? "#fff" : color, "stroke-width": sut ? 8 : 7,
        fill: "none", "stroke-dasharray": sut ? "none" : "18 12", "stroke-linecap": "round", opacity: 0.95 }, svg);
      const three = svgEl("path", { d: "M-16 -11 L0 0 L-16 11", stroke: sut ? "#fff" : color, "stroke-width": 7, fill: "none",
        "stroke-linecap": "round", "stroke-linejoin": "round" }, svg);
      arrows.push({ ok, three, x0, y0, x1, y1, aci: Math.atan2(y1 - y0, x1 - x0) * 180 / Math.PI });
    }
    const ben = players.map((p, i) => {
      const g = svgEl("g", {}, svg);
      const halo = svgEl("circle", { cx: 0, cy: 0, r: 46, fill: rgba(color, 0.25) }, g);
      svgEl("circle", { cx: 0, cy: 0, r: 28, fill: color, stroke: "#fff", "stroke-width": 5 }, g);
      const lbl = p.label ? Txt(root, p.label, { size: 30, w: 800, color: "#fff" }) : null;
      return { g, halo, lbl, x: X(p.x), y: Y(p.y), i };
    });
    const top = Top(svg, 17);
    const goalText = Pill(root, { size: 72, h: 110, bg: GREEN, color: "#fff", padX: 40 });
    goalText.text(PATTERN.goal);
    const alt = d.caption ? Pill(root, { size: 40, h: 72, bg: "rgba(0,0,0,.75)" }) : null;
    if (alt) alt.text(d.caption);
    return (t, dur) => {
      if (head) head.set(t);
      const so = outCubic(prog(t, 0.05, 0.5));
      pitch.setAttribute("opacity", so);
      pitch.setAttribute("transform", `translate(0 ${40 * (1 - so)})`);
      rival.forEach((c, i) => c.setAttribute("opacity", prog(t, 0.3 + i * 0.03, 0.55 + i * 0.03)));
      const T0 = 0.9, T1 = Math.max(T0 + 0.8 * Math.max(1, arrows.length), dur - 0.9);
      const pad = (T1 - T0) / Math.max(1, arrows.length);
      // ball position
      let bx = pause[0] ? pause[0][0] + 20 : 540, by = pause[0] ? pause[0][1] + 20 : PY1, activePlayer = path[0];
      arrows.forEach((o, i) => {
        const t0 = T0 + i * pad;
        const p = inOut(prog(t, t0, t0 + pad * 0.8));
        const xe = lerp(o.x0, o.x1, p), ye = lerp(o.y0, o.y1, p);
        o.ok.setAttribute("d", `M${o.x0} ${o.y0} L${xe} ${ye}`);
        o.ok.setAttribute("opacity", p > 0 ? 0.95 : 0);
        o.three.setAttribute("transform", `translate(${xe} ${ye}) rotate(${o.aci})`);
        o.three.setAttribute("opacity", p > 0.05 && p < 1 ? 1 : p >= 1 ? 0.95 : 0);
        if (t >= t0) {
          bx = xe + (p < 1 ? 0 : 20); by = ye + (p < 1 ? 0 : 20);
          if (p >= 1) activePlayer = path[i + 1];
        }
      });
      const sutFinished = d.shot && t >= T0 + (arrows.length - 1) * pad + pad * 0.8;
      if (sutFinished) { bx = 540; by = KY + 22; }
      top.set(bx, by, sutFinished ? 0.8 : 1, (bx + by) * 2, prog(t, 0.6, 0.8));
      ben.forEach((b, i) => {
        const [s] = pop(t, 0.35 + i * 0.05, 0.4);
        const accent = b.i === activePlayer ? 1 : 0;
        const pulse = accent ? 1 + 0.12 * Math.sin(t * 9) : 1;
        b.g.setAttribute("transform", `translate(${b.x} ${b.y}) scale(${s * pulse})`);
        b.halo.setAttribute("opacity", accent * 0.9);
        if (b.lbl) b.lbl.set(b.x, b.y + 52, 1, prog(t, 0.6 + i * 0.05, 0.9 + i * 0.05));
      });
      if (d.shot) {
        const tg = T0 + (arrows.length - 1) * pad + pad * 0.8;
        file.setAttribute("transform", `translate(0 ${-8 * Math.sin(prog(t, tg, tg + 0.45) * Math.PI)})`);
        const [s, o] = pop(t, tg + 0.05, 0.35);
        goalText.set(540, 620, s, o);
      } else goalText.set(540, 620, 0, 0);
      if (alt) { const [s, o] = pop(t, 0.8); alt.set(540, PY1 - 50, s, o); }
    };
  };
})();
