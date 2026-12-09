/* =====================================================================
   CASE FILE AND FLIGHT SCENES
   flight_profile : the altitude profile of a flight; the plane advances through the sky drawing its own route, an altitude badge
                    follows it, critical moments (engine failure, glide, landing) are marked when the plane reaches them
   case_file      : a folder slides onto a desk: a sheet comes out, the case name and fields are typed out, finally it gets
                    stamped (crime files, corporate collapses, court rulings). If the scene has a photo it is paper-clipped on.
   Field definitions: engine/templates.py.
   ===================================================================== */
(function () {
  "use strict";
  const M = window.ENGINE;
  const { W, H, THEME, SCHEME, COLORS, LOCALE, clamp, prog, outCubic, inOut, outBack, lerp, pop, el, sv, Txt, Pill, SCENES,
          Title, rgba, Photo } = M;
  const ACC = COLORS.yellow, OVER = COLORS.onAccent;
  const AC = SCHEME.light;
  const TYPEWRITER = '"Courier Prime","Courier New","Liberation Mono","DejaVu Sans Mono",monospace';

  function rng(seed) { let s = (seed >>> 0) || 7; return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; }
  const seed = s => [...String(s || "x")].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 17);
  const KIND_COLOR = { failure: "#ff4d3d", warning: "#ffb020", success: "#3ddc84", info: null };

  function Badge(parent, text, o = {}) {
    const e = el(parent, "pill head");
    e.textContent = text || "";
    Object.assign(e.style, { fontSize: (o.size || 40) + "px", fontWeight: 900, color: o.color || "#fff",
      background: o.bg || "rgba(0,0,0,.72)", padding: `0 ${o.padX || 24}px`, height: (o.h || 74) + "px",
      border: o.border || "none", boxShadow: o.shadow || "0 12px 30px rgba(0,0,0,.4)", whiteSpace: "nowrap" });
    return {
      el: e,
      text(v) { if (e.textContent !== v) e.textContent = v; },
      set(x, y, s = 1, op = 1) {
        if (op <= 0.01 || s <= 0.03) { e.style.display = "none"; return; }
        e.style.display = "flex"; e.style.opacity = op;
        const w = e.offsetWidth;
        const lx = clamp(x, 30 + w / 2, W - 30 - w / 2);
        e.style.transform = `translate(${lx}px,${y}px) translate(-50%,-50%) scale(${s})`;
      },
    };
  }

  // ================================================================ flight_profile
  // side-view airliner (faces right, centre 0,0; length ~180 units)
  function drawPlane(g, color) {
    sv(g, "ellipse", { cx: -4, cy: 26, rx: 70, ry: 6, fill: "rgba(0,0,0,.18)" });
    sv(g, "path", { d: "M-72,-12 L-96,-50 L-80,-50 L-44,-12 Z", fill: color });                       // vertical tail
    sv(g, "path", { d: "M-78,0 L-104,9 L-70,9 Z", fill: "#c9d3df" });                                  // horizontal stabiliser
    sv(g, "path", { d: "M-84,-4 C-84,-12 -76,-12 -70,-12 L58,-12 C76,-12 90,-4 94,2 C90,9 78,12 60,12 L-70,12 C-80,12 -84,6 -84,-4 Z",
                    fill: "#f4f7fb", stroke: "#9fb0c4", "stroke-width": 1.5 });                       // fuselage
    sv(g, "path", { d: "M-80,3 L88,3", stroke: color, "stroke-width": 4, "stroke-linecap": "round" });  // fuselage stripe
    sv(g, "path", { d: "M70,-6 L84,-2 L80,1 L68,-2 Z", fill: "#1b2a3c" });                             // cockpit window
    for (let i = 0; i < 11; i++) sv(g, "circle", { cx: -50 + i * 10, cy: -4, r: 2.2, fill: "#36506d" }); // windows
    sv(g, "path", { d: "M-10,6 L-40,30 L-20,30 L22,6 Z", fill: "#d7dee8", stroke: "#9fb0c4", "stroke-width": 1.5 }); // wing
    sv(g, "rect", { x: -26, y: 14, width: 28, height: 11, rx: 5.5, fill: "#b8c4d2" });               // engine
  }

  // monotone cubic (Fritsch–Carlson): level cruise stays level, no overshoot → dense point list [x, y, point index]
  function curve(pts, n = 40) {
    const k = pts.length, dx = [], m = [], tg = new Array(k).fill(0);
    for (let i = 0; i < k - 1; i++) { dx.push(Math.max(1e-6, pts[i + 1][0] - pts[i][0])); m.push((pts[i + 1][1] - pts[i][1]) / dx[i]); }
    tg[0] = m[0]; tg[k - 1] = m[k - 2];
    for (let i = 1; i < k - 1; i++) tg[i] = m[i - 1] * m[i] <= 0 ? 0 : (m[i - 1] + m[i]) / 2;
    for (let i = 0; i < k - 1; i++) {
      if (m[i] === 0) { tg[i] = 0; tg[i + 1] = 0; continue; }
      const a = tg[i] / m[i], b = tg[i + 1] / m[i], h = a * a + b * b;
      if (h > 9) { const q = 3 / Math.sqrt(h); tg[i] = q * a * m[i]; tg[i + 1] = q * b * m[i]; }
    }
    const out = [];
    for (let i = 0; i < k - 1; i++) {
      for (let j = 0; j < n; j++) {
        const t = j / n, t2 = t * t, t3 = t2 * t;
        const y = (2 * t3 - 3 * t2 + 1) * pts[i][1] + (t3 - 2 * t2 + t) * dx[i] * tg[i] + (-2 * t3 + 3 * t2) * pts[i + 1][1] + (t3 - t2) * dx[i] * tg[i + 1];
        out.push([pts[i][0] + t * dx[i], y, i + t]);
      }
    }
    const s = pts[k - 1]; out.push([s[0], s[1], k - 1]);
    return out;
  }

  SCENES.flight_profile = (root, d, sc) => {
    const ham = (d.points || []).slice(0, 8).filter(p => p && isFinite(+p.alt));
    const pts = ham.length >= 2 ? ham : [{ alt: 0 }, { alt: 30000 }, { alt: 0 }];
    const n = pts.length;
    const unit = d.unit === "m" ? "m" : "ft";
    const night = d.sky === "night", evening = d.sky === "dusk";
    // sky
    const sky = night ? ["#04081a", "#0b1a3d", "#1d2f5c"] : evening ? ["#1c1440", "#7a3b62", "#f0975a"] : ["#1d5fae", "#4f97dd", "#b9dcf5"];
    el(root, "layer", { background: `linear-gradient(180deg, ${sky[0]} 0%, ${sky[1]} 55%, ${sky[2]} 100%)` });
    const R = rng(seed(d.title || "flight"));
    if (night) {
      for (let i = 0; i < 70; i++) el(root, "abs", { left: R() * W + "px", top: R() * 1100 + "px", width: "3px", height: "3px",
        borderRadius: "50%", background: "#fff", opacity: String(0.25 + R() * 0.6) });
    }
    const clouds = Array.from({ length: 7 }, (_, i) => {
      const w = 240 + R() * 260;
      const b = el(root, "abs", { width: w + "px", height: w * 0.32 + "px", borderRadius: "50%",
        background: night ? "rgba(140,160,210,.10)" : "rgba(255,255,255,.55)", filter: "blur(14px)" });
      return { b, x: R() * W * 1.3 - 150, y: 420 + R() * 700, speed: 18 + R() * 40 };
    });
    // axes
    const X0 = 180, X1 = 880, AI = 1180, YT = 600;
    const ceiling = Math.max(...pts.map(p => +p.alt)) * 1.12 || 1;
    const xs = pts.every(p => isFinite(+p.x)) && n > 1 && +pts[n - 1].x > +pts[0].x
      ? pts.map(p => (+p.x - +pts[0].x) / (+pts[n - 1].x - +pts[0].x)) : pts.map((_, i) => i / (n - 1));
    const P = pts.map((p, i) => [lerp(X0, X1, xs[i]), lerp(AI, YT, +p.alt / ceiling)]);
    const place = el(root, "abs", { left: 0, top: AI + 14 + "px", width: W + "px", height: H - AI + "px",
      background: night ? "linear-gradient(180deg,#0f1a14,#050806)" : "linear-gradient(180deg,#4b6b3f,#2b3d24)" });
    const svg = sv(root, "svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, style: "position:absolute;left:0;top:0;overflow:visible" });
    const grid = sv(svg, "g", {});
    const step = [1, 2, 5, 10, 20, 50].map(k => k * Math.pow(10, Math.floor(Math.log10(ceiling)) - 1)).find(k => ceiling / k <= 5) || ceiling / 4;
    const lineLabel = [];
    for (let v = step; v < ceiling; v += step) {
      const y = lerp(AI, YT, v / ceiling);
      sv(grid, "line", { x1: X0, x2: X1 + 40, y1: y, y2: y, stroke: "rgba(255,255,255,.28)", "stroke-width": 2, "stroke-dasharray": "10 12" });
      lineLabel.push([Txt(root, Number(v).toLocaleString(LOCALE) + " " + unit, { size: 26, w: 700, color: "rgba(255,255,255,.85)", anchor: "rm" }), y]);
    }
    // runway (if it starts / ends on the ground)
    const runway = (x) => { const g = sv(svg, "g", {}); sv(g, "rect", { x: x - 90, y: AI + 8, width: 180, height: 14, rx: 3, fill: "#2b2f36" });
      for (let i = 0; i < 5; i++) sv(g, "rect", { x: x - 78 + i * 34, y: AI + 13, width: 18, height: 4, fill: "#e9edf2" }); };
    if (+pts[0].alt === 0) runway(P[0][0]);
    if (+pts[n - 1].alt === 0) runway(P[n - 1][0]);
    // route: faint full trail + the drawn trail
    const dense = curve(P);
    const long = [0];
    for (let i = 1; i < dense.length; i++) long.push(long[i - 1] + Math.hypot(dense[i][0] - dense[i - 1][0], dense[i][1] - dense[i - 1][1]));
    const TOP = long[long.length - 1] || 1;
    const dPath = dense.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join("");
    sv(svg, "path", { d: dPath, fill: "none", stroke: "rgba(255,255,255,.22)", "stroke-width": 4, "stroke-dasharray": "4 14", "stroke-linecap": "round" });
    const iz = sv(svg, "path", { d: dPath, fill: "none", stroke: "#ffffff", "stroke-width": 9, "stroke-linecap": "round",
      "stroke-dasharray": `${TOP} ${TOP}`, "stroke-dashoffset": TOP, opacity: 0.9 });
    const izBright = sv(svg, "path", { d: dPath, fill: "none", stroke: ACC, "stroke-width": 4, "stroke-linecap": "round",
      "stroke-dasharray": `${TOP} ${TOP}`, "stroke-dashoffset": TOP });
    // event points
    const events = (d.events || []).slice(0, 3).filter(o => o && Number.isInteger(o.at) && o.at >= 0 && o.at < n).map(o => {
      const color = KIND_COLOR[o.kind] || ACC;
      const ring = sv(svg, "circle", { cx: P[o.at][0], cy: P[o.at][1], r: 16, fill: "none", stroke: color, "stroke-width": 6, opacity: 0 });
      const point = sv(svg, "circle", { cx: P[o.at][0], cy: P[o.at][1], r: 11, fill: color, stroke: "#fff", "stroke-width": 4, opacity: 0 });
      const text = Badge(root, o.text || "", { size: 36, h: 70, padX: 22, bg: color === ACC ? "rgba(0,0,0,.78)" : color,
        color: color === ACC || o.kind === "warning" ? (color === ACC ? "#fff" : "#1a1300") : "#fff",
        border: color === ACC ? `3px solid ${ACC}` : "none" });
      // the event's text sits above the point; below it if too close to the top
      const upper = P[o.at][1] - 130 > 470;
      return { o, ring, point, text, upper };
    });
    // axis labels (time / place)
    const bottomLabel = pts.map((p, i) => p.label ? Txt(root, String(p.label), { size: 28, w: 700, color: "#ffffff" }) : null);
    // plane
    const ug = sv(svg, "g", {});
    drawPlane(ug, ACC);
    const altitude = Badge(root, "", { size: 40, h: 74, bg: "rgba(5,12,28,.80)", border: `3px solid ${ACC}` });
    const head = Title(root, d.title, { size: 62 });
    const dust = Array.from({ length: 8 }, () => el(root, "abs", { width: "26px", height: "26px", borderRadius: "50%",
      background: "rgba(220,210,190,.7)", opacity: 0 }));
    const search = (L) => {               // position + slope + (fractional) point index by arc length
      let lo = 0, hi = long.length - 1;
      while (hi - lo > 1) { const m = (lo + hi) >> 1; if (long[m] < L) lo = m; else hi = m; }
      const f = (L - long[lo]) / Math.max(1e-6, long[hi] - long[lo]);
      const a = dense[lo], b = dense[hi];
      return { x: lerp(a[0], b[0], f), y: lerp(a[1], b[1], f), aci: Math.atan2(b[1] - a[1], b[0] - a[0]), u: lerp(a[2], b[2], f) };
    };
    return (t, dur) => {
      if (head) head.set(t, 250);
      clouds.forEach(c => {
        const x = ((c.x - t * c.speed) % (W + 600) + W + 600) % (W + 600) - 300;
        c.b.style.transform = `translate(${x}px,${c.y}px)`;
      });
      const g0 = prog(t, 0, 0.5);
      grid.setAttribute("opacity", g0);
      lineLabel.forEach(([e, y]) => e.set(X0 - 16, y, 1, g0));
      const T0 = 0.6, T1 = Math.max(T0 + 2, dur - 0.9);
      const p = inOut(prog(t, T0, T1)) * 0.94 + 0.06 * prog(t, T0, T1);
      const L = p * TOP;
      iz.setAttribute("stroke-dashoffset", TOP - L);
      izBright.setAttribute("stroke-dashoffset", TOP - L);
      const k = search(Math.max(0.01, L));
      const slope = clamp(k.aci, -0.5, 0.5);
      const sway = Math.sin(t * 2.2) * 2;
      ug.setAttribute("transform", `translate(${k.x},${k.y + sway}) rotate(${slope * 180 / Math.PI}) scale(1.25)`);
      ug.setAttribute("opacity", prog(t, 0.2, 0.6));
      // altitude: linear between two points (the user's values are shown exactly)
      const i0 = Math.min(n - 2, Math.floor(k.u)), f = k.u - i0;
      const alt = lerp(+pts[i0].alt, +pts[i0 + 1].alt, clamp(f));
      const rounded = alt >= 1000 ? Math.round(alt / 100) * 100 : Math.round(alt);
      altitude.text(`${Number(rounded).toLocaleString(LOCALE)} ${unit}`);
      const downloaded = +pts[n - 1].alt === 0 ? prog(t, T1 - 0.5, T1) : 0;
      altitude.set(k.x, Math.max(470, k.y - 96), 1, prog(t, 0.5, 0.8) * (1 - downloaded));
      let lastX = -1e9, line = 0;
      bottomLabel.forEach((e, i) => {
        if (!e) return;
        const x = clamp(P[i][0], 90, W - 90);
        line = x - lastX < 170 ? 1 - line : 0; lastX = x;
        e.set(x, AI + 62 + line * 40, 1, prog(t, 0.2, 0.6) * (k.u + 0.3 >= i ? 1 : 0.45));
      });
      const pZ = tt => inOut(prog(tt, T0, T1)) * 0.94 + 0.06 * prog(tt, T0, T1);
      const arrival = target => { let a = T0, b = T1; for (let j = 0; j < 30; j++) { const m = (a + b) / 2; if (pZ(m) * TOP < target) a = m; else b = m; } return b; };
      events.forEach(z => {
        const t0 = arrival(long[Math.min(long.length - 1, z.o.at * 40)]) - 0.05;
        const [s, o] = pop(t, t0, 0.35);
        z.point.setAttribute("opacity", o);
        const nab = ((t - t0) * 1.4) % 1;
        z.ring.setAttribute("r", 16 + 34 * nab); z.ring.setAttribute("opacity", t > t0 ? (1 - nab) * 0.9 : 0);
        const grounded = P[z.o.at][1] > AI - 60;
        z.text.set(P[z.o.at][0], grounded ? AI - 200 : z.upper ? P[z.o.at][1] - 150 : P[z.o.at][1] + 110, s, o);
      });
      // landing dust
      if (+pts[n - 1].alt === 0) {
        const ti = t - T1;
        dust.forEach((q, i) => {
          if (ti <= 0) { q.style.opacity = 0; return; }
          const direction = i % 2 ? 1 : -1, hz = 40 + i * 22;
          q.style.opacity = String(Math.max(0, 0.7 - ti * 0.8));
          q.style.transform = `translate(${P[n - 1][0] - 13 + direction * hz * ti}px,${AI - 10 - 30 * ti}px) scale(${1 + ti * 1.5})`;
        });
      }
    };
  };

  // ================================================================ case_file
  SCENES.case_file = (root, d, sc) => {
    const fields = (d.fields || []).slice(0, 5).filter(f => f && (f.label || f.value));
    const STAMP = { red: "#c8231b", green: "#1f7a3a", blue: "#1f4fa8", black: "#1d1b16" }[d.stamp_color || "red"] || "#c8231b";
    // desk and lamp light
    el(root, "layer", { background: AC ? "linear-gradient(160deg,#cdb894,#9c825a)" : "linear-gradient(160deg,#3a2a1c,#1a120b 70%,#0d0906)" });
    el(root, "layer", { background: "repeating-linear-gradient(92deg, rgba(0,0,0,.05) 0 3px, rgba(255,255,255,.02) 3px 9px)" });
    el(root, "layer", { background: "radial-gradient(ellipse at 30% 22%, rgba(255,214,150,.30) 0%, rgba(255,214,150,0) 55%)" });
    const scene = el(root, "abs", { left: 0, top: 0, width: W + "px", height: H + "px", transformOrigin: "50% 45%" });
    // folder
    const FX = 90, FY = 420, FW = 900, FH = 910;
    const folder = el(scene, "abs", { left: FX + "px", top: FY + "px", width: FW + "px", height: FH + "px" });
    const tab = el(folder, "abs", { left: "40px", top: "-54px", width: "330px", height: "70px", borderRadius: "18px 18px 0 0",
      background: "#c99d5a", boxShadow: "inset 0 -6px 0 rgba(0,0,0,.08)" });
    if (d.number) {
      const no = el(tab, "abs", { left: 0, top: "10px", width: "330px", textAlign: "center", fontFamily: TYPEWRITER, fontWeight: 700,
        fontSize: "30px", color: "#3d2a10", letterSpacing: "2px" });
      no.textContent = String(d.number);
    }
    el(folder, "abs", { left: 0, top: 0, width: FW + "px", height: FH + "px", borderRadius: "10px 22px 22px 22px",
      background: "linear-gradient(170deg,#d9b77a,#c99d5a)", boxShadow: "0 40px 80px rgba(0,0,0,.55), inset 0 2px 0 rgba(255,255,255,.35)" });
    // paper
    const paper = el(folder, "abs", { left: "44px", top: "40px", width: FW - 88 + "px", height: FH - 70 + "px", borderRadius: "4px",
      background: "linear-gradient(180deg,#f7f2e6,#efe7d4)", boxShadow: "0 10px 30px rgba(0,0,0,.28)", overflow: "hidden" });
    el(paper, "abs", { left: 0, top: 0, width: "100%", height: "100%",
      background: "repeating-linear-gradient(180deg, rgba(60,90,140,0) 0 63px, rgba(60,90,140,.12) 63px 65px)" });
    const KW = FW - 88;
    const title = el(paper, "abs", { left: "50px", top: "56px", width: KW - 100 + "px", fontFamily: TYPEWRITER, fontWeight: 700,
      fontSize: "50px", lineHeight: "60px", color: "#1d1b16", textTransform: "uppercase", letterSpacing: "1px" });
    const line = el(paper, "abs", { left: "50px", height: "5px", width: "0px", background: "#1d1b16" });
    // fields
    const lines = fields.map(f => {
      const kap = el(paper, "abs", { left: "50px", width: KW - 100 + "px" });
      const et = el(kap, "abs", { left: 0, top: 0, fontFamily: TYPEWRITER, fontSize: "25px", fontWeight: 700, color: "#7a6a4f",
        textTransform: "uppercase", letterSpacing: "3px" });
      et.textContent = String(f.label || "");
      const de = el(kap, "abs", { left: 0, top: "34px", width: KW - 100 + "px", fontFamily: TYPEWRITER, fontSize: "39px", fontWeight: 700,
        lineHeight: "47px", color: "#14120e" });
      return { kap, et, de, text: String(f.value || "") };
    });
    // photo (if any): paper-clipped, slightly tilted
    const m = ((sc && sc.media) || []).filter(x => x && x.url)[0];
    let photo = null;
    if (m) {
      photo = el(scene, "abs", { left: "620px", top: "350px", width: "360px", height: "300px", background: "#fff", padding: "14px",
        boxShadow: "0 18px 40px rgba(0,0,0,.45)", transformOrigin: "50% 0%" });
      Photo(photo, m.url, { left: "14px", top: "14px", width: "332px", height: "272px" }, "grayscale(.35) contrast(1.05)");
      el(photo, "abs", { left: "150px", top: "-34px", width: "46px", height: "96px", borderRadius: "24px", border: "7px solid #b9c0c8",
        borderBottomColor: "transparent" });
    }
    // stamp
    let stamp = null;
    if (d.stamp) {
      stamp = el(scene, "abs head", { left: 0, top: 0, padding: "10px 34px", border: `10px solid ${STAMP}`, borderRadius: "14px",
        color: STAMP, fontSize: "86px", fontWeight: 900, letterSpacing: "6px", textTransform: "uppercase", whiteSpace: "nowrap",
        mixBlendMode: AC ? "multiply" : "normal", opacity: 0, transformOrigin: "50% 50%",
        maskImage: "repeating-linear-gradient(115deg, #000 0 14px, rgba(0,0,0,.72) 14px 17px)",
        webkitMaskImage: "repeating-linear-gradient(115deg, #000 0 14px, rgba(0,0,0,.72) 14px 17px)" });
      stamp.textContent = String(d.stamp);
    }
    const write = (e, text, p) => { const k = Math.round(text.length * clamp(p)); const s = text.slice(0, k);
      const cursor = p > 0 && p < 1 ? "▌" : ""; if (e.textContent !== s + cursor) e.textContent = s + cursor; };
    let placed = false, totalH = 0;
    return (t, dur) => {
      // measure and place the rows on the first frame (long values may wrap to two lines)
      if (!placed) {
        title.textContent = String(d.case || "");
        const bh = title.offsetHeight;
        let y = 56 + bh + 44;
        line.style.top = 56 + bh + 18 + "px";
        lines.forEach(r => { r.de.textContent = r.text; const h = 34 + r.de.offsetHeight; r.kap.style.top = y + "px"; r.y = y; y += h + 26; });
        totalH = y;
        title.textContent = ""; lines.forEach(r => { r.de.textContent = ""; });
        placed = true;
      }
      const intro = outCubic(prog(t, 0, 0.7));
      folder.style.transform = `translate(0px,${(1 - intro) * 900}px) rotate(${(1 - intro) * -6 - 1.2}deg)`;
      paper.style.transform = `translate(0px,${(1 - outCubic(prog(t, 0.35, 0.95))) * 80}px)`;
      const push = 1 + 0.045 * inOut(clamp(t / Math.max(1, dur)));
      // short shake at the moment of stamping
      const Td = Math.max(2.0, dur * 0.7);
      let sx = 0, sy = 0;
      if (stamp && t > Td && t < Td + 0.3) { const a = 10 * (1 - (t - Td) / 0.3); sx = a * Math.sin(t * 90); sy = a * Math.cos(t * 77); }
      scene.style.transform = `translate(${sx}px,${sy}px) scale(${push})`;
      // title and fields, typewriter style
      const tb0 = 0.8, tb1 = tb0 + Math.min(0.9, 0.04 * String(d.case || "").length + 0.2);
      write(title, String(d.case || ""), prog(t, tb0, tb1));
      line.style.width = (KW - 100) * outCubic(prog(t, tb1 - 0.1, tb1 + 0.3)) + "px";
      const a0 = tb1 + 0.15, a1 = Math.max(a0 + 0.6, Td - 0.25);
      const slice = (a1 - a0) / Math.max(1, lines.length);
      lines.forEach((r, i) => {
        const s0 = a0 + i * slice;
        r.et.style.opacity = prog(t, s0, s0 + 0.12);
        write(r.de, r.text, prog(t, s0 + 0.1, s0 + 0.1 + Math.min(slice * 0.85, 0.05 * r.text.length + 0.15)));
      });
      if (photo) {
        const [s, o] = pop(t, 1.0, 0.45);
        photo.style.opacity = o;
        photo.style.transform = `rotate(${4 - 2 * (1 - s)}deg) scale(${0.9 + 0.1 * s})`;
      }
      if (stamp) {
        const pd = prog(t, Td - 0.12, Td + 0.05);
        const bx = 540 - stamp.offsetWidth / 2, by = clamp(FY + 40 + totalH + 12, 760, 1170);
        stamp.style.opacity = pd > 0 ? String(0.92 * Math.min(1, pd * 3)) : "0";
        const sk = 1 + 1.4 * (1 - outCubic(pd));
        stamp.style.transform = `translate(${bx}px,${by}px) rotate(-11deg) scale(${sk})`;
      }
    };
  };
})();
