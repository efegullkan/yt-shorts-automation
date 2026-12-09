/* =====================================================================
   ATLAS — maps are not a flat world picture in a box but a full-screen atlas page:
   deep ocean, water lines along the coast (like old atlases), paper-textured land raised with shading,
   thin borders, letter-spaced country names. The camera flies from region to region (pulling back slightly over long hops).

   map_story  : telling the event ON THE MAP. 1-5 steps; at each step the camera goes to the relevant place, countries are
                painted in their side's colour (a colour change in the next step means a border/control change), arrows are
                drawn (attack, migration, trade, flow), points and a zone of influence appear; the step's year and a short
                description at the bottom. Old arrows remain, faded: the events look connected.
   map_focus  : redrawn with the same atlas (flight from the world to a region, highlighted countries, markers, zone).
   route_map  : (drawing.js) draws its background with M.AtlasBackground.
   ===================================================================== */
(function () {
  "use strict";
  const M = window.ENGINE;
  const { THEME, SCHEME, accentA, clamp, prog, outCubic, inOut, lerp, pop, el, sv, SCENES, Title } = M;
  const TS = THEME.design || {};
  const LIGHT = !!SCHEME.light;
  const ACC = THEME.accent;
  const SHINE = M.SHINE || "#ffffff";
  const SVGNS = "http://www.w3.org/2000/svg";
  const MW = 2000;
  const proj = (lon, lat) => {
    const la = Math.max(-80, Math.min(84, lat)) * Math.PI / 180;
    return [(lon + 180) / 360 * MW, MW / 2 - (MW / (2 * Math.PI)) * Math.log(Math.tan(Math.PI / 4 + la / 2))];
  };
  let SAY = 0;
  const uid = p => `${p}_a${++SAY}`;
  const h2r = h => { const f = String(h || "#888888").replace("#", ""); return [0, 2, 4].map(i => parseInt(f.slice(i, i + 2), 16) || 0); };
  const rgba = (h, a) => { const c = h2r(h); return `rgba(${c[0]},${c[1]},${c[2]},${a})`; };
  const mix = (a, b, t) => { const x = h2r(a), y = h2r(b); return "#" + x.map((v, i) => Math.round(v + (y[i] - v) * t).toString(16).padStart(2, "0")).join(""); };
  const bright = c => { const [r, g, b] = h2r(c).map(v => v / 255); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };

  // ---------------------------------------------------------------- colours (derived from the palette)
  const Z = TS.background || ["#0b2a3a", "#06121c", "#020609"];
  const R = LIGHT ? {
    sea: ["#e4eef2", "#cfe0e8"], land: "#f6f0e2", landUpper: "#fbf7ee", edge: "rgba(70,58,40,.55)", limit: "rgba(70,58,40,.32)",
    su: "#3d7a9a", shadow: "rgba(70,50,20,.30)", text: "#1d1b16", halo: "rgba(251,247,238,.95)", grid: "rgba(40,70,90,.10)",
  } : {
    sea: [mix(Z[0], "#123f5a", 0.45), mix(Z[2], "#01060c", 0.35)], land: mix(mix(Z[1], "#a8b2a0", 0.42), SHINE, 0.06),
    landUpper: mix("#c9d1c0", SHINE, 0.15), edge: rgba(SHINE, 0.6), limit: "rgba(10,16,22,.55)", su: mix(SHINE, "#7fd3ff", 0.5),
    shadow: "rgba(0,0,0,.6)", text: "#ffffff", halo: "rgba(4,10,18,.88)", grid: rgba(SHINE, 0.06),
  };
  // side colours: a = the channel accent, b = the palette's second colour, c = red, d = neutral
  const SIDE = (() => {
    let b = M.SECOND || "#5aa9ff";
    if (Math.abs(bright(b) - bright(ACC)) < 0.08 && h2r(b).join() === h2r(ACC).join()) b = "#5aa9ff";
    return { a: ACC, b, c: "#ff5a5f", d: LIGHT ? "#9a958a" : "#a9b0ba" };
  })();
  const textColor = c => bright(c) > 0.62 ? "#15130f" : "#ffffff";

  // ---------------------------------------------------------------- geometry
  function pathD(rings) {
    let d = "";
    for (const h of rings) {
      let previous = null;
      h.forEach(([lon, lat], i) => {
        let [x, y] = proj(lon, lat);
        if (previous !== null && Math.abs(x - previous) > MW / 2) x += x < previous ? MW : -MW;   // international date line
        d += (i ? "L" : "M") + x.toFixed(1) + "," + y.toFixed(1);
        previous = x;
      });
      d += "Z";
    }
    return d;
  }
  // the country's largest ring: for the camera box and name position (so Russia's islands spilling over to Alaska don't enlarge the box)
  function mainRing(rings) {
    let en = null, enA = -1;
    for (const h of rings) {
      const p = h.map(([lon, lat]) => proj(lon, lat));
      let a = 0, cx = 0, cy = 0;
      for (let i = 0; i < p.length; i++) {
        const [x1, y1] = p[i], [x2, y2] = p[(i + 1) % p.length], k = x1 * y2 - x2 * y1;
        a += k; cx += (x1 + x2) * k; cy += (y1 + y2) * k;
      }
      a /= 2;
      if (Math.abs(a) > enA) {
        enA = Math.abs(a);
        const xs = p.map(q => q[0]), ys = p.map(q => q[1]);
        en = { box: [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)],
               center: Math.abs(a) > 1e-6 ? [cx / (6 * a), cy / (6 * a)] : [xs[0], ys[0]] };
      }
    }
    return en;
  }
  const boxMerge = (a, b) => !a ? b : !b ? a : [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[2], b[2]), Math.max(a[3], b[3])];
  const kmUnit = lat => (MW / 360) / 111.32 / Math.max(0.2, Math.cos(lat * Math.PI / 180));   // how many map units per km

  // ---------------------------------------------------------------- textures (generated once)
  let GRAIN = null;
  function grain() {                                   // paper/film grain: fixed and cheap (no filter on every frame)
    if (GRAIN) return GRAIN;
    const c = document.createElement("canvas"); c.width = c.height = 256;
    const g = c.getContext("2d"), im = g.createImageData(256, 256);
    let s = 1234567;
    for (let i = 0; i < im.data.length; i += 4) {
      s = (s * 1103515245 + 12345) & 0x7fffffff;
      const v = 128 + ((s >> 8) % 70) - 35;
      im.data[i] = im.data[i + 1] = im.data[i + 2] = v; im.data[i + 3] = 255;
    }
    g.putImageData(im, 0, 0);
    GRAIN = c.toDataURL();
    return GRAIN;
  }

  // ---------------------------------------------------------------- atlas background
  // box: full-screen (1080x1920) container; svg: the map layer with the camera (viewBox). Returns: { camera(vb), country(name) ... }
  function AtlasBackground(kap, data, ops = {}) {
    const W = ops.w || 1080, H = ops.h || 1920;
    const sea = el(kap, "abs", { left: "0px", top: "0px", width: W + "px", height: H + "px",
      background: `radial-gradient(120% 80% at 50% 45%, ${R.sea[0]} 0%, ${R.sea[1]} 100%)` });
    const svg = sv(kap, "svg", { width: W, height: H, style: "position:absolute;left:0;top:0;overflow:hidden" });
    const defs = sv(svg, "defs", {});
    const grid = sv(svg, "g", { stroke: R.grid, "stroke-width": 1, fill: "none" });
    for (let lon = -180; lon <= 180; lon += 10) { const a = proj(lon, -80), b = proj(lon, 84);
      sv(grid, "line", { x1: a[0], y1: a[1], x2: b[0], y2: b[1], "vector-effect": "non-scaling-stroke" }); }
    for (let lat = -70; lat <= 80; lat += 10) { const a = proj(-180, lat), b = proj(180, lat);
      sv(grid, "line", { x1: a[0], y1: a[1], x2: b[0], y2: b[1], "vector-effect": "non-scaling-stroke" }); }
    const countries = (data && data.countries) || [];
    const landId = uid("land");
    const landG = sv(defs, "g", { id: landId });
    const paths = {};
    for (const u of countries) {
      const d = pathD(u.rings);
      paths[u.name] = { d, rings: u.rings };
      sv(landG, "path", { d, "vector-effect": "non-scaling-stroke" });
    }
    const use = (at) => { const e = document.createElementNS(SVGNS, "use"); e.setAttribute("href", "#" + landId);
      for (const [k, v] of Object.entries(at)) e.setAttribute(k, v); svg.appendChild(e); return e; };
    // water lines along the coast (outside in): atlas feel
    const waterLine = [[34, 0.06], [20, 0.10], [10, 0.16], [4, 0.30]].map(([w, a]) => use({ fill: "none", stroke: R.su,
      "stroke-opacity": LIGHT ? a * 1.5 : a, "stroke-width": w, "stroke-linejoin": "round" }));
    const shadow = use({ fill: R.shadow, stroke: "none" });
    const land = use({ fill: R.land, stroke: R.limit, "stroke-width": 1.1 });
    // soft light over the land (from the north-west): a thin top layer
    const shine = use({ fill: R.landUpper, "fill-opacity": LIGHT ? 0.5 : 0.22, stroke: "none" });
    const accentG = sv(svg, "g", {});                 // painted countries (side colours) go inside this
    const edgeG = sv(svg, "g", {});                 // thick border of painted countries
    // grain and vignette (fixed, on top of the screen)
    const grainK = el(kap, "abs", { left: "0px", top: "0px", width: W + "px", height: H + "px", pointerEvents: "none",
      backgroundImage: `url(${grain()})`, opacity: LIGHT ? 0.14 : 0.10, mixBlendMode: "overlay" });
    const vignette = el(kap, "abs", { left: "0px", top: "0px", width: W + "px", height: H + "px", pointerEvents: "none",
      background: LIGHT ? "radial-gradient(120% 75% at 50% 48%, rgba(0,0,0,0) 60%, rgba(60,45,20,.22) 100%)"
                       : "radial-gradient(120% 75% at 50% 48%, rgba(0,0,0,0) 55%, rgba(0,0,0,.55) 100%)" });
    void grainK; void vignette; void sea;
    const painted = {};
    function countryPaint(name) {
      if (painted[name]) return painted[name];
      const y = paths[name];
      if (!y) return null;
      const g = sv(accentG, "g", {});
      const goal = sv(g, "path", { d: y.d, fill: "rgba(0,0,0,.45)", "vector-effect": "non-scaling-stroke" });
      const fill = sv(g, "path", { d: y.d, fill: ACC, "fill-opacity": 0, stroke: "none", "vector-effect": "non-scaling-stroke" });
      const edge = sv(edgeG, "path", { d: y.d, fill: "none", stroke: LIGHT ? "#1d1b16" : "#ffffff", "stroke-width": 2.4,
        "stroke-opacity": 0, "vector-effect": "non-scaling-stroke", "stroke-linejoin": "round" });
      const main = mainRing(y.rings);
      painted[name] = { goal, fill, edge, main, color: null };
      return painted[name];
    }
    function countryInfo(name) { const y = paths[name]; return y ? mainRing(y.rings) : null; }
    let vb = [0, 0, MW, MW];
    return {
      svg, defs, paths, countryPaint, countryInfo,
      camera(v) {
        vb = v;
        svg.setAttribute("viewBox", v.map(x => x.toFixed(3)).join(" "));
        const k = v[2] / W;                            // how many map units per screen pixel
        shadow.setAttribute("transform", `translate(${(5 * k).toFixed(3)} ${(9 * k).toFixed(3)})`);
        shine.setAttribute("transform", `translate(${(-2 * k).toFixed(3)} ${(-3 * k).toFixed(3)})`);
        for (const b of Object.values(painted)) b.goal.setAttribute("transform", `translate(${(6 * k).toFixed(3)} ${(12 * k).toFixed(3)})`);
        void waterLine; void land;
      },
      to_screen(x, y) { return [(x - vb[0]) / vb[2] * W, (y - vb[1]) / vb[3] * H]; },
      get vb() { return vb; },
    };
  }

  // camera that fits the box into the safe area of the screen (between title and subtitles)
  const SAFE = { x: 70, y: 440, w: 940, h: 800 };
  function frame(box, pad = 0.22, least = 26, W = 1080, H = 1920, field = SAFE) {
    let [x1, y1, x2, y2] = box;
    const cx = (x1 + x2) / 2, cy = (y1 + y2) / 2;
    const w = Math.max(least, x2 - x1) * (1 + 2 * pad), h = Math.max(least, y2 - y1) * (1 + 2 * pad);
    const k = Math.min(Math.max(w / field.w, h / field.h), MW / W * 1.15);   // farthest: the full width of the world
    return [cx - (field.x + field.w / 2) * k, cy - (field.y + field.h / 2) * k, W * k, H * k];
  }
  const WORLD = (() => { const a = proj(-170, 72), b = proj(175, -50); return frame([a[0], a[1], b[0], b[1]], 0.02); })();
  // flight between two cameras: centre linear, scale logarithmic; slight pull-back in between on long hops
  function flight(a, b, u) {
    const ca = [a[0] + a[2] / 2, a[1] + a[3] / 2], cb = [b[0] + b[2] / 2, b[1] + b[3] / 2];
    const distance = Math.hypot(cb[0] - ca[0], cb[1] - ca[1]) / Math.max(a[2], b[2]);
    const back = 1 + Math.min(0.9, distance * 0.8) * Math.sin(Math.PI * u);
    const s = Math.exp(lerp(Math.log(a[2]), Math.log(b[2]), u)) * back;
    const c = [lerp(ca[0], cb[0], u), lerp(ca[1], cb[1], u)];
    const ratio = a[3] / a[2];
    return [c[0] - s / 2, c[1] - s * ratio / 2, s, s * ratio];
  }

  // ---------------------------------------------------------------- shared screen elements
  function Label(kap, text, o = {}) {
    const e = el(kap, "abs", {
      padding: o.pill ? "8px 20px" : "0", borderRadius: "14px", whiteSpace: "nowrap", fontSize: (o.size || 34) + "px",
      fontWeight: o.w || 800, letterSpacing: o.letter ? "0.14em" : "0", textTransform: o.letter ? "uppercase" : "none",
      background: o.pill ? (o.bg || R.halo) : "transparent", color: o.color || R.text,
      border: o.pill && o.edge ? `3px solid ${o.edge}` : "none",
      textShadow: o.pill ? "none" : `0 0 6px ${R.halo}, 0 0 14px ${R.halo}, 0 2px 3px ${R.halo}`,
      boxShadow: o.pill ? "0 8px 22px rgba(0,0,0,.35)" : "none", display: "none" });
    e.className = "abs " + (o.head ? "head" : "body");
    e.textContent = text;
    return {
      e,
      set(x, y, s = 1, op = 1, place = null) {
        if (op <= 0.01) { e.style.display = "none"; return; }
        e.style.display = "block"; e.style.opacity = op;
        const w = e.offsetWidth, h = e.offsetHeight;
        const lx = clamp(x - w / 2, 16, 1080 - w - 16, true);
        let ly = clamp(y - h / 2, 330, 1330 - h, true);
        if (place) {                       // if it overlaps labels already placed on this frame, shift down/up
          const collides = yy => place.some(r => lx < r[0] + r[2] + 8 && lx + w + 8 > r[0] && yy < r[1] + r[3] + 6 && yy + h + 6 > r[1]);
          for (const dy of [0, h + 10, -(h + 10), 2 * (h + 10), -2 * (h + 10), 3 * (h + 10)]) {
            const yy = clamp(ly + dy, 330, 1330 - h, true);
            if (!collides(yy)) { ly = yy; break; }
          }
          place.push([lx, ly, w, h]);
        }
        e.style.transform = `translate(${lx}px,${ly}px) scale(${s})`;
      },
    };
  }
  function Cover(kap) {                                  // keep the title and subtitles readable: dark gradient at the top and bottom
    el(kap, "abs", { left: "0px", top: "0px", width: "1080px", height: "520px", pointerEvents: "none",
      background: LIGHT ? "linear-gradient(180deg, rgba(251,247,238,.96) 0%, rgba(251,247,238,.75) 45%, rgba(251,247,238,0) 100%)"
                       : "linear-gradient(180deg, rgba(3,8,14,.92) 0%, rgba(3,8,14,.6) 50%, rgba(3,8,14,0) 100%)" });
    el(kap, "abs", { left: "0px", top: "1250px", width: "1080px", height: "670px", pointerEvents: "none",
      background: LIGHT ? "linear-gradient(0deg, rgba(251,247,238,.97) 0%, rgba(251,247,238,.8) 45%, rgba(251,247,238,0) 100%)"
                       : "linear-gradient(0deg, rgba(3,8,14,.95) 0%, rgba(3,8,14,.7) 45%, rgba(3,8,14,0) 100%)" });
  }
  const OK_STYLE = {
    attack: { w: 13, dash: null, color: "c", flow: false },
    move: { w: 10, dash: null, color: "a", flow: false },
    migration: { w: 9, dash: "2 16", color: "a", flow: true },
    trade: { w: 8, dash: "2 15", color: "b", flow: true },
    flow: { w: 8, dash: "2 15", color: "b", flow: true },
  };
  // arrow: in screen coordinates (constant width, sharp tip), curved between map points
  function Ok(upper, o) {
    const st = OK_STYLE[o.kind] || OK_STYLE.move;
    const color = SIDE[o.side] || SIDE[st.color] || ACC;
    const g = sv(upper, "g", {});
    const halo = sv(g, "path", { fill: "none", stroke: LIGHT ? "rgba(255,255,255,.85)" : "rgba(0,0,0,.55)", "stroke-width": st.w + 8,
      "stroke-linecap": "round", "stroke-linejoin": "round" });
    const line = sv(g, "path", { fill: "none", stroke: color, "stroke-width": st.w, "stroke-linecap": "round",
      "stroke-linejoin": "round", ...(st.dash ? { "stroke-dasharray": st.dash } : {}) });
    const three = sv(g, "path", { fill: color, stroke: LIGHT ? "#fff" : "rgba(0,0,0,.6)", "stroke-width": 3, "stroke-linejoin": "round" });
    return { g, halo, line, three, color, st };
  }
  function drawOk(ok, A, B, p, t, op) {
    if (p <= 0.001 || op <= 0.01) { ok.g.setAttribute("opacity", 0); return null; }
    ok.g.setAttribute("opacity", op);
    const dx = B[0] - A[0], dy = B[1] - A[1], L = Math.hypot(dx, dy) || 1;
    const bk = Math.min(0.28, 120 / L) * L * (ok.st.arc || 1);               // arc: a slight bow to the left
    const C = [(A[0] + B[0]) / 2 - dy / L * bk * 0.9, (A[1] + B[1]) / 2 + dx / L * bk * 0.9];
    const point = u => [(1 - u) * (1 - u) * A[0] + 2 * (1 - u) * u * C[0] + u * u * B[0], (1 - u) * (1 - u) * A[1] + 2 * (1 - u) * u * C[1] + u * u * B[1]];
    const n = 32, last = Math.max(0.02, p);
    let d = "";
    for (let i = 0; i <= n; i++) { const [x, y] = point(last * i / n); d += (i ? "L" : "M") + x.toFixed(1) + "," + y.toFixed(1); }
    ok.halo.setAttribute("d", d); ok.line.setAttribute("d", d);
    if (ok.st.flow) ok.line.setAttribute("stroke-dashoffset", (-t * 60).toFixed(1));
    const [ux, uy] = point(last), [vx, vy] = point(Math.max(0, last - 0.03));
    const a = Math.atan2(uy - vy, ux - vx), s = ok.st.w * 2.1;
    const p1 = [ux + Math.cos(a) * s * 0.6, uy + Math.sin(a) * s * 0.6];
    const p2 = [ux + Math.cos(a + 2.5) * s, uy + Math.sin(a + 2.5) * s], p3 = [ux + Math.cos(a - 2.5) * s, uy + Math.sin(a - 2.5) * s];
    ok.three.setAttribute("d", `M${p1[0]},${p1[1]} L${p2[0]},${p2[1]} L${p3[0]},${p3[1]} Z`);
    return point(0.5);
  }
  function Point(kap, upper, color) {
    const wave = sv(upper, "circle", { r: 14, fill: "none", stroke: color, "stroke-width": 4 });
    const ic = sv(upper, "circle", { r: 13, fill: color, stroke: "#fff", "stroke-width": 5 });
    return { set(x, y, s, op, t) {
      ic.setAttribute("cx", x); ic.setAttribute("cy", y); ic.setAttribute("r", 13 * Math.max(0, s)); ic.setAttribute("opacity", op);
      const nab = ((t || 0) % 1.6) / 1.6;
      wave.setAttribute("cx", x); wave.setAttribute("cy", y); wave.setAttribute("r", 14 + nab * 40);
      wave.setAttribute("opacity", op * (1 - nab));
    } };
  }

  // ================================================================ map_story
  SCENES.map_story = (root, d, sc) => {
    const data = (sc.assets || {}).map || null;
    const match = (data && data.match) || {};
    const kap = el(root, "abs", { left: "0px", top: "0px", width: "1080px", height: "1920px", overflow: "hidden" });
    const A = AtlasBackground(kap, data);
    const upper = sv(kap, "svg", { width: 1080, height: 1920, style: "position:absolute;left:0;top:0;overflow:visible" });
    Cover(kap);
    const head = Title(root, d.title, { size: 62 });
    const steps = (d.steps || []).slice(0, 5);
    const sides = (d.sides || []).filter(x => x && SIDE[x.key]).slice(0, 3);
    // country state across steps (cumulative): name → side
    const status = [];
    let current = {};
    const okAfter = [], pointAfter = [];
    steps.forEach((a, i) => {
      current = { ...current };
      for (const h of a.highlight || []) {
        const name = match[h.country] || h.country;
        if (A.paths[name]) current[name] = { side: SIDE[h.side] ? h.side : "a", label: h.label || "" };
      }
      status.push(current);
      for (const o of a.arrows || []) if (o && o.from && o.to && [o.from.lat, o.from.lon, o.to.lat, o.to.lon].every(isFinite))
        okAfter.push({ step: i, ...o, object: Ok(upper, o), A: proj(o.from.lon, o.from.lat), B: proj(o.to.lon, o.to.lat),
                       lbl: o.label ? Label(kap, o.label, { pill: true, size: 30, edge: SIDE[o.side] || ACC }) : null });
      for (const p of a.points || []) if (p && isFinite(p.lat) && isFinite(p.lon))
        pointAfter.push({ step: i, ...p, xy: proj(p.lon, p.lat), object: Point(kap, upper, SIDE[p.side] || ACC),
                          lbl: p.label ? Label(kap, p.label, { pill: true, size: 32, edge: SIDE[p.side] || ACC }) : null });
    });
    // a name label for each country (only painted countries that were given a label; atlas lettering)
    const countryLabel = {};
    const cameras = steps.map((a, i) => {
      let k = null;
      if (a.focus && [a.focus.lat, a.focus.lon].every(isFinite)) {
        const [x, y] = proj(a.focus.lon, a.focus.lat);
        const r = Math.max(60, Math.min(6000, +a.focus.span_km || 800)) / 2 * kmUnit(a.focus.lat);
        return frame([x - r, y - r, x + r, y + r], 0.02, 8);
      }
      for (const o of okAfter.filter(o => o.step === i)) k = boxMerge(k, [Math.min(o.A[0], o.B[0]), Math.min(o.A[1], o.B[1]), Math.max(o.A[0], o.B[0]), Math.max(o.A[1], o.B[1])]);
      for (const p of pointAfter.filter(p => p.step === i)) k = boxMerge(k, [p.xy[0], p.xy[1], p.xy[0], p.xy[1]]);
      if (a.zone && [a.zone.lat, a.zone.lon].every(isFinite)) {
        const [x, y] = proj(a.zone.lon, a.zone.lat), r = Math.max(30, +a.zone.radius_km || 300) * kmUnit(a.zone.lat);
        k = boxMerge(k, [x - r, y - r, x + r, y + r]);
      }
      for (const h of a.highlight || []) {
        const b = A.countryInfo(match[h.country] || h.country);
        if (b) k = boxMerge(k, b.box);
      }
      return k ? frame(k, 0.2, 30) : (i ? null : WORLD);
    });
    for (let i = 0; i < cameras.length; i++) if (!cameras[i]) cameras[i] = cameras[i - 1] || WORLD;
    // intro camera: a bit further out than the first step (2.6x wider to introduce the region)
    const intro = cameras.length ? (() => { const k = cameras[0], s = 2.6, c = [k[0] + k[2] / 2, k[1] + k[3] / 2];
      return [c[0] - k[2] * s / 2, c[1] - k[3] * s / 2, k[2] * s, k[3] * s]; })() : WORLD;
    const regions = steps.map((a) => {
      if (!a.zone || ![a.zone.lat, a.zone.lon].every(isFinite)) return null;
      const gid = uid("zg");
      const rg = sv(A.defs, "radialGradient", { id: gid });
      const color = SIDE[a.zone.side] || ACC;
      sv(rg, "stop", { offset: "0", "stop-color": color, "stop-opacity": 0.5 });
      sv(rg, "stop", { offset: "1", "stop-color": color, "stop-opacity": 0 });
      const [x, y] = proj(a.zone.lon, a.zone.lat), r = Math.max(30, +a.zone.radius_km || 300) * kmUnit(a.zone.lat);
      const full = sv(A.svg, "circle", { cx: x, cy: y, r, fill: `url(#${gid})` });
      const ring = sv(A.svg, "circle", { cx: x, cy: y, r, fill: "none", stroke: color, "stroke-width": 3, "stroke-dasharray": "12 9", "vector-effect": "non-scaling-stroke" });
      return { x, y, r, full, ring, lbl: a.zone.label ? Label(kap, a.zone.label, { pill: true, size: 32, bg: color, color: textColor(color), head: true }) : null };
    });
    // legend (sides) and step text
    const legend = sides.map((x, i) => {
      const e = el(kap, "abs", { left: "60px", top: (420 + i * 62) + "px", display: "flex", alignItems: "center", gap: "14px",
        fontSize: "32px", fontWeight: 800, color: R.text, whiteSpace: "nowrap", opacity: 0 });
      e.className = "abs body";
      const frame = el(e, "", { width: "34px", height: "34px", borderRadius: "9px", background: SIDE[x.key],
        border: `3px solid ${LIGHT ? "#1d1b16" : "#fff"}`, position: "relative" });
      void frame;
      const ai = document.createElement("span"); ai.textContent = x.label;
      ai.style.textShadow = `0 0 8px ${R.halo}, 0 0 16px ${R.halo}`; e.appendChild(ai);
      return e;
    });
    const bottomBox = el(kap, "abs", { left: "60px", top: "1150px", width: "960px", display: "flex", alignItems: "center",
      gap: "20px", opacity: 0 });
    const year = el(bottomBox, "head", { padding: "6px 22px", borderRadius: "16px", background: ACC, color: textColor(ACC),
      fontSize: "46px", whiteSpace: "nowrap", display: "none" });
    const text = el(bottomBox, "body", { fontSize: "40px", fontWeight: 800, color: R.text, lineHeight: "1.12",
      textShadow: `0 0 8px ${R.halo}, 0 0 18px ${R.halo}` });
    const points = el(kap, "abs", { left: "60px", top: "1240px", display: "flex", gap: "12px" });
    const dots = steps.length > 1 ? steps.map(() => el(points, "", { width: "44px", height: "8px", borderRadius: "4px",
      background: LIGHT ? "rgba(0,0,0,.18)" : "rgba(255,255,255,.25)" })) : [];
    let lastStep = -1;
    return (t, dur) => {
      if (head) head.set(t);
      const n = Math.max(1, steps.length);
      const T0 = 0.25, T1 = Math.max(T0 + n * 1.2, dur - 0.25);
      const pad = (T1 - T0) / n;
      const ai = clamp(Math.floor((t - T0) / pad), 0, n - 1, true);
      const local = clamp((t - T0 - ai * pad) / pad);
      // camera
      const previous = ai ? cameras[ai - 1] : intro;
      const v = flight(previous, cameras[ai] || WORLD, inOut(clamp(local / 0.42)));
      const sur = 1 - 0.035 * clamp((local - 0.42) / 0.58);         // keep zooming in very slightly after stopping
      const c = [v[0] + v[2] / 2, v[1] + v[3] / 2];
      A.camera([c[0] - v[2] * sur / 2, c[1] - v[3] * sur / 2, v[2] * sur, v[3] * sur]);
      const place = [];                       // labels placed on this frame (overlap prevention)
      // country colours: transition to the new state at the start of the step (colour change = border / control change)
      const skip = outCubic(clamp((local - 0.12) / 0.3));
      const now = status[ai] || {}, prev = ai ? status[ai - 1] : {};
      const every = new Set([...Object.keys(now), ...Object.keys(prev)]);
      const countryLabelPlace = [];
      for (const name of every) {
        const b = A.countryPaint(name);
        if (!b) continue;
        const r0 = prev[name] ? SIDE[prev[name].side] : null, r1 = now[name] ? SIDE[now[name].side] : null;
        const color = r0 && r1 ? mix(r0, r1, skip) : (r1 || r0);
        const op = r0 && r1 ? 1 : r1 ? skip : 1 - skip;
        b.fill.setAttribute("fill", color);
        b.fill.setAttribute("fill-opacity", (0.82 * op).toFixed(3));
        b.goal.setAttribute("opacity", (op * 0.9).toFixed(3));
        b.edge.setAttribute("stroke-opacity", (0.9 * op).toFixed(3));
        const et = (now[name] && now[name].label) || (prev[name] && prev[name].label) || "";
        if (et) {
          countryLabel[name] = countryLabel[name] || Label(kap, et, { letter: true, size: 30, w: 900, head: true });
          if (countryLabel[name].e.textContent !== et) countryLabel[name].e.textContent = et;
          const [x, y] = A.to_screen(...b.main.center);
          countryLabelPlace.push([name, x, y, (now[name] && now[name].label ? skip : 1 - skip) * prog(t, 0.5, 0.9)]);
        } else if (countryLabel[name]) countryLabel[name].set(0, 0, 1, 0);
      }
      // arrows: this step's is drawn, earlier ones stay faded (so the events look connected)
      const placed = [];
      okAfter.forEach(o => {
        const AScreen = A.to_screen(...o.A), BScreen = A.to_screen(...o.B);
        const p = o.step < ai ? 1 : o.step === ai ? inOut(clamp((local - 0.35) / 0.4)) : 0;
        const op = o.step < ai ? 0.38 : 1;
        const middle = drawOk(o.object, AScreen, BScreen, p, t, o.step <= ai ? op : 0);
        if (o.lbl) {
          if (o.step === ai && middle && p > 0.6) { o.lbl.set(middle[0], middle[1] - 46, 1, prog(local, 0.6, 0.75), place); placed.push(middle); }
          else o.lbl.set(0, 0, 1, 0);
        }
      });
      pointAfter.forEach((p, j) => {
        const [x, y] = A.to_screen(...p.xy);
        const t0 = 0.32 + (j % 3) * 0.08;
        const [s, o] = p.step < ai ? [1, 0.7] : p.step === ai ? pop(local * pad, t0 * pad, 0.35) : [0, 0];
        p.object.set(x, y, s, o, t);
        if (p.lbl) p.lbl.set(x, y - 58, 1, p.step === ai ? prog(local, t0 + 0.08, t0 + 0.2) : 0, place);
      });
      regions.forEach((z, i) => {
        if (!z) return;
        const op = i === ai ? prog(local, 0.25, 0.5) : i < ai ? 0.35 : 0;
        z.full.setAttribute("opacity", op * (0.85 + 0.15 * Math.sin(t * 2.4)));
        z.ring.setAttribute("opacity", op); z.ring.setAttribute("stroke-dashoffset", -t * 30);
        if (z.lbl) { const [x, y] = A.to_screen(z.x, z.y - z.r); z.lbl.set(x, y - 30, 1, i === ai ? prog(local, 0.45, 0.6) : 0, place); }
      });
      // country names last: shifted to free space so they don't end up under the pill labels
      for (const [name, x, y, op] of countryLabelPlace) countryLabel[name].set(x, y, 1, op, op > 0.05 ? place : null);
      legend.forEach((e, i) => { e.style.opacity = prog(t, 0.5 + i * 0.12, 0.8 + i * 0.12); });
      // step text
      if (ai !== lastStep) {
        const a = steps[ai] || {};
        year.textContent = a.when || ""; year.style.display = a.when ? "block" : "none";
        text.textContent = a.text || "";
        lastStep = ai;
      }
      const ay = outCubic(clamp((local - 0.05) / 0.2));
      bottomBox.style.opacity = ay * (steps[ai] && (steps[ai].text || steps[ai].when) ? 1 : 0);
      bottomBox.style.transform = `translateY(${(1 - ay) * 24}px)`;
      dots.forEach((e, i) => { e.style.background = i <= ai ? ACC : (LIGHT ? "rgba(0,0,0,.18)" : "rgba(255,255,255,.25)"); });
    };
  };

  // ================================================================ map_focus (redone with the atlas)
  SCENES.map_focus = (root, d, sc) => {
    const data = (sc.assets || {}).map || null;
    const accent = (data && data.accent) || [];
    const step = { highlight: accent.map(c => ({ country: c, side: "a" })),
                   points: (d.markers || []).filter(m => m && isFinite(m.lat) && isFinite(m.lon)).slice(0, 3),
                   zone: d.zone || null };
    return SCENES.map_story(root, { title: d.title, steps: [step] }, { ...sc, assets: { map: data } });
  };

  Object.assign(M, { AtlasBackground, Cover, atlasFrame: frame, atlasWorld: WORLD, atlasProj: proj, atlasFlight: flight });
})();
