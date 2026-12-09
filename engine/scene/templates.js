/* =====================================================================
   GENERAL SCENE TEMPLATES — independent of topic and language.
   Every template: (root, data, scene) => (t, dur, gt) => draws a frame
   Field definitions and limits: engine/templates.py (single source of truth)
   Safe area: content y=220..1200, subtitles y≈1290; the bottom and right edge are left to the YouTube UI.
   ===================================================================== */
(function () {
  "use strict";
  const M = window.ENGINE;
  const { W, SCHEME, Photo, COLORS, accentA, clamp, prog, outCubic, inOut, outBack, lerp, pop, el, sv, Txt, Pill, Planet, fitText, fmtNum, fmtSmart, fmtPct, SCENES } = M;
  const ACC = COLORS.yellow;                  // accent: fill (bar, badge, box)
  const ACCT = COLORS.accText;               // accent: text colour (a readable shade on a light theme)
  const OVER = COLORS.onAccent;              // text on top of an accent-background element
  const TEXT = COLORS.white, THIN = "var(--thin)", THIN2 = "var(--thin2)";
  const GLOW = SCHEME.glow !== 0;
  const glowOf = a => GLOW ? accentA(a) : null;
  // emphasised word on a light theme: dark text + a highlighter stripe behind it (readable, "notebook" feel)
  const MARKER = SCHEME.light;
  const marker = t => `<span style="background:linear-gradient(transparent 52%, ${ACC} 52%, ${ACC} 92%, transparent 92%);` +
    `-webkit-box-decoration-break:clone;box-decoration-break:clone;padding:0 .08em">${esc(t)}</span>`;
  const GLASS = { background: "var(--card)", border: "var(--card-edge)", borderRadius: "var(--corner)",
                  backdropFilter: "var(--card-blurry)", boxShadow: "var(--card-shadow)" };

  // Text block: a text element that wraps lines and fits its box (with an entry animation)
  function Block(parent, text, o = {}) {
    const e = el(parent, "abs", { width: (o.w || 920) + "px", fontSize: (o.size || 56) + "px", fontWeight: o.weight || 900,
      color: o.color || TEXT, lineHeight: o.lh || 1.12, textAlign: o.align || "center",
      textShadow: o.glow && GLOW ? `0 0 40px ${o.glow}, var(--text-shadow)` : "var(--text-shadow)",
      letterSpacing: o.ls || "-0.005em", wordBreak: "break-word", whiteSpace: o.nowrap ? "nowrap" : "normal" });
    e.classList.add((o.weight || 900) >= 800 ? "head" : "body");
    let words = null;
    if (o.html) e.innerHTML = text;
    else if (o.kinetic) {
      // each word in its own box for the word-by-word entry (line wrapping stays intact)
      e.innerHTML = String(text).split(/(\s+)/).map(p => /^\s+$/.test(p) ? p
        : `<span class="kk" style="display:inline-block;will-change:transform">${esc(p)}</span>`).join("");
    } else e.textContent = text;
    fitText(e, o.w || 920, o.maxH || 0, o.min || 22);
    if (o.kinetic) words = [...e.querySelectorAll(".kk")];
    e.style.width = (o.w || 920) + "px";
    const h = e.offsetHeight;
    return {
      el: e, h,
      // words slide in one after another from below (t0: start, gap: delay between words)
      kinetic(t, t0 = 0, search = 0.065, duration = 0.42) {
        if (!words) return;
        words.forEach((k, i) => {
          const p = prog(t, t0 + i * search, t0 + i * search + duration), q = outCubic(p);
          k.style.opacity = Math.min(1, p * 1.6);
          k.style.transform = `translateY(${(1 - q) * 0.55}em) rotate(${(1 - q) * 3}deg)`;
        });
      },
      set(x, y, s = 1, op = 1, anchor = "top") {
        e.style.display = op <= 0.01 ? "none" : "block";
        e.style.opacity = op;
        const ty = anchor === "mid" ? -h / 2 : 0;
        const tx = o.align === "left" ? 0 : -(o.w || 920) / 2;
        e.style.transform = `translate(${x + tx}px,${y + ty}px) scale(${s})`;
        e.style.transformOrigin = o.align === "left" ? "0 50%" : "50% 50%";
      },
    };
  }
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const reveal = (t, t0, dy = 40) => { const [s, o] = pop(t, t0, 0.4); return { y: (1 - Math.min(1, s)) * dy, s: Math.max(0.6, s), o }; };
  const slide = (t, t0, dur = 0.45) => { const p = outCubic(prog(t, t0, t0 + dur)); return { p, o: prog(t, t0, t0 + 0.15) }; };
  // spreads n items over the [a, b] range of the scene duration
  const spread = (i, n, d, a = 0.12, b = 0.7) => (n <= 1 ? a * d : lerp(a, b, i / (n - 1)) * d);
  const emojiEl = (parent, e, size) => e ? Txt(parent, e, { size, w: 400 }) : null;

  // ---------------------------------------------------------------- 1. hook_title
  SCENES.hook_title = (root, d, sc) => {
    // if no real photo was found the opening isn't left empty: a large drawing (silhouette) of the topic drifts behind it
    const art = sc && !(sc.media || []).length && (sc.assets || {}).art && M.Drawing ? M.Drawing(root, sc.assets.art, 980, 760) : null;
    const emo = art ? null : emojiEl(root, d.emoji, 190);
    const blocks = d.lines.map((line, i) => {
      const hit = i === d.highlight, mk = hit && MARKER;
      return Block(root, mk ? marker(line) : line, { html: mk, kinetic: !mk,
        size: hit ? 150 : 104, w: 900, color: hit && !mk ? ACCT : TEXT,
        glow: hit ? accentA(.35) : null, nowrap: true, min: 48 });
    });
    const gap = 18, totalH = blocks.reduce((a, b) => a + b.h, 0) + gap * (blocks.length - 1);
    const top = 760 - totalH / 2 + (emo ? 90 : 0);
    return (t) => {
      let ox = 0, oy = 0;
      if (t < 0.35) { const a = 14 * (1 - t / 0.35); ox = a * Math.sin(t * 90); oy = a * Math.cos(t * 77); }
      const breathe = 1 + 0.012 * Math.sin(t * 3);
      if (emo) { const [s, o] = pop(t, -0.15, 0.5); emo.set(540 + ox, top - 150 + oy + 8 * Math.sin(t * 2.5), s, o); }
      if (art) { art.draw(prog(t, -0.2, 0.7)); art.set(540 + 30 * Math.sin(t * 0.5), 1180 - 18 * t, 1.02 + 0.03 * t, 0.9, -4 + 2 * Math.sin(t)); }
      let y = top;
      blocks.forEach((b, i) => {
        if (MARKER && d.highlight === i) { const [s, o] = pop(t, -0.3 + i * 0.16); b.set(540 + ox, y + oy, s * breathe, o); }
        else { b.set(540 + ox, y + oy, breathe, 1); b.kinetic(t, -0.25 + i * 0.16, 0.06, 0.38); }
        y += b.h + gap;
      });
    };
  };

  // ---------------------------------------------------------------- 2. big_number
  SCENES.big_number = (root, d) => {
    const glow = el(root, "abs", { width: "760px", height: "760px", borderRadius: "50%", transform: "translate(160px,420px)",
      background: `radial-gradient(circle, ${accentA(GLOW ? .28 : .16)} 0%, rgba(0,0,0,0) 65%)` });
    const label = Block(root, d.label, { size: 58, weight: 700, color: COLORS.gray, maxH: 140 });
    const num = el(root, "abs head", { whiteSpace: "nowrap", fontWeight: 900, color: ACCT, fontSize: "230px", lineHeight: 1,
      textShadow: GLOW ? `0 0 60px ${accentA(.45)}, var(--text-shadow)` : "var(--text-shadow)", transformOrigin: "50% 50%" });
    const finalTxt = `${d.prefix || ""}${fmtNum(d.value, d.decimals)}`;
    const sfx = d.suffix ? `<span style="font-size:.42em;margin-left:.12em;color:var(--text)">${esc(d.suffix)}</span>` : "";
    num.innerHTML = esc(finalTxt) + sfx;
    let size = 230;
    while (num.scrollWidth > 960 && size > 70) { size *= 0.94; num.style.fontSize = size + "px"; }
    const nw = () => num.offsetWidth, nh = num.offsetHeight;
    const cap = d.caption ? Block(root, d.caption, { size: 48, weight: 700, maxH: 170 }) : null;
    // estimated value: must not look like a precise fact on screen
    const estimated = d.estimate ? Pill(root, { tr: "Estimated value", de: "Schätzwert", en: "Estimate" }[M.THEME.lang] || "Estimated value",
      { size: 34, h: 66, padX: 26, bg: "rgba(0,0,0,.5)", color: "#fff", border: `2px solid ${ACC}`, shadow: "none" }) : null;
    return (t, dur) => {
      if (estimated) { const [ts, to] = pop(t, 0.5, 0.4); estimated.set(540, 640, ts, to); }
      const g = 1 + 0.06 * Math.sin(t * 2.2);
      glow.style.transform = `translate(160px,420px) scale(${g})`;
      label.set(540, 470, 1, prog(t, 0, 0.3));
      const p = outCubic(prog(t, 0.15, Math.min(dur * 0.6, 2.4)));
      num.innerHTML = esc(`${d.prefix || ""}${fmtNum(p >= 1 ? d.value : d.value * p, d.decimals)}`) + sfx;
      const bump = 1 + 0.08 * (1 - prog(t, Math.min(dur * 0.6, 2.4), Math.min(dur * 0.6, 2.4) + 0.3));
      num.style.opacity = prog(t, 0.05, 0.2);
      num.style.transform = `translate(${540 - nw() / 2}px,${800 - nh / 2}px) scale(${bump})`;
      if (cap) { const r = reveal(t, Math.min(dur * 0.62, 2.6)); cap.set(540, 1000 + r.y, 1, r.o); }
    };
  };

  // ---------------------------------------------------------------- 3. bar_compare
  SCENES.bar_compare = (root, d) => {
    const title = Block(root, d.title, { size: 70, maxH: 180, kinetic: true });
    const n = d.items.length, area0 = 330 + title.h + 50, rowH = Math.min(215, (1200 - area0) / n);
    const top = area0 + Math.max(0, ((1200 - area0) - rowH * n) / 2 - 40);
    const max = Math.max(...d.items.map(x => x.value)) || 1;
    const rows = d.items.map((it, i) => {
      const y = top + i * rowH;
      const lbl = Txt(root, (it.emoji ? it.emoji + " " : "") + it.label, { size: Math.min(44, rowH * 0.3), w: 700, anchor: "lm",
        color: it.highlight ? ACCT : TEXT });
      fitText(lbl.el, 860, 0, 24);
      el(root, "abs", { width: "860px", height: `${rowH * 0.36}px`, borderRadius: "999px", background: THIN,
        transform: `translate(110px,${y + rowH * 0.34}px)` });
      const bar = el(root, "abs", { height: `${rowH * 0.36}px`, borderRadius: "999px",
        background: it.highlight ? `linear-gradient(90deg, ${accentA(.75)}, ${ACC})` : "var(--second)",
        border: SCHEME.light ? "3px solid #1d1b16" : "none",
        boxShadow: it.highlight && GLOW ? `0 0 34px ${accentA(.5)}` : "none" });
      const val = Txt(root, "", { size: Math.min(42, rowH * 0.28), anchor: "rm", color: it.highlight ? OVER : (SCHEME.light ? "#fff" : "#0b0d16") });
      const valOut = Txt(root, "", { size: Math.min(42, rowH * 0.28), anchor: "lm" });
      return { it, y, lbl, bar, val, valOut, w: 860 * Math.max(0.04, it.value / max) };
    });
    const isPct = (d.unit || "").trim() === "%";
    const unit = d.unit && !isPct ? " " + d.unit : "";
    const show = (v, ref) => isPct ? fmtPct(v, ref) : fmtSmart(v, ref) + unit;
    return (t, dur) => {
      title.set(540, 330, 1, 1); title.kinetic(t, 0);
      rows.forEach((r, i) => {
        const t0 = spread(i, n, dur, 0.1, 0.5);
        r.lbl.set(110, r.y + rowH * 0.15, 1, prog(t, t0, t0 + 0.2));
        const p = outCubic(prog(t, t0 + 0.1, t0 + 1.0));
        const w = r.w * p;
        r.bar.style.width = w + "px"; r.bar.style.display = w > 2 ? "block" : "none";
        r.bar.style.transform = `translate(110px,${r.y + rowH * 0.34}px)`;
        const txt = show(r.it.value * p, r.it.value);
        const cy = r.y + rowH * 0.34 + rowH * 0.18, inside = r.w > 330;
        r.val.text(txt); r.valOut.text(txt);
        r.val.set(110 + w - 22, cy, 1, inside && p > 0.5 ? 1 : 0);
        r.valOut.set(110 + w + 20, cy, 1, !inside && p > 0.3 ? 1 : 0);
      });
    };
  };

  // ---------------------------------------------------------------- 4. versus
  SCENES.versus = (root, d) => {
    const title = d.title ? Block(root, d.title, { size: 66, maxH: 170, kinetic: true }) : null;
    const card = (side, x) => {
      const c = el(root, "abs", { ...GLASS, width: "440px", height: "520px" });
      const e = side.emoji ? Txt(root, side.emoji, { size: 150 }) : null;
      const l = Block(root, side.label, { size: 52, weight: 800, w: 380, maxH: 130 });
      const v = Block(root, side.value, { size: 72, color: ACCT, w: 380, maxH: 170, glow: glowOf(.3) });
      return { c, e, l, v, x };
    };
    const L = card(d.left, 300), R = card(d.right, 780);
    const vs = el(root, "abs head", { width: "140px", height: "140px", borderRadius: "50%", background: ACC, color: OVER,
      border: SCHEME.light ? "4px solid #1d1b16" : "none",
      display: "flex", alignItems: "center", justifyContent: "center", fontSize: "56px", fontWeight: 900,
      boxShadow: `0 0 50px ${accentA(.6)}` });
    vs.textContent = "VS";
    const verdict = d.verdict ? Pill(root, d.verdict, { size: 40, h: 100, blur: !SCHEME.light, bg: SCHEME.light ? "var(--card)" : THIN,
      border: SCHEME.light ? "var(--card-edge)" : `2px solid ${THIN2}`, shadow: "var(--card-shadow)" }) : null;
    const top = title ? 330 + title.h + 50 : 470;
    return (t, dur) => {
      if (title) { title.set(540, 330, 1, 1); title.kinetic(t, 0); }
      [[L, -1, 0.1], [R, 1, 0.35]].forEach(([k, dir, t0]) => {
        const s = slide(t, t0, 0.5);
        const x = k.x + dir * 300 * (1 - s.p) - 220;
        k.c.style.opacity = s.o; k.c.style.transform = `translate(${x}px,${top}px)`;
        if (k.e) k.e.set(x + 220, top + 120, 1, s.o);
        // if the label wraps to two lines the value shifts down (no overlap: the "Garber's view" bug)
        const ly = k.e ? top + 215 : top + 120;
        k.l.set(x + 220, ly, 1, s.o);
        k.v.set(x + 220, Math.max(top + 330, ly + k.l.h + 22), 1, prog(t, t0 + 0.4, t0 + 0.6));
      });
      const [vsS, vsO] = pop(t, 0.7);
      vs.style.opacity = vsO;
      vs.style.transform = `translate(470px,${top + 190}px) scale(${vsS}) rotate(${(1 - Math.min(1, vsS)) * -90}deg)`;
      if (verdict) verdict.set(540, top + 640, ...pop(t, Math.min(dur * 0.6, 2.6)));
    };
  };

  // ---------------------------------------------------------------- 5. ranking
  SCENES.ranking = (root, d) => {
    const title = Block(root, d.title, { size: 68, maxH: 170, kinetic: true });
    const n = d.items.length, top = 330 + title.h + 40, rowH = Math.min(165, (1180 - top) / n);
    const order = d.items.map((_, i) => i);
    const rows = d.items.map((it, i) => {
      const num = d.countdown ? n - i : i + 1;
      const y = top + (d.countdown ? n - 1 - i : i) * rowH;
      const box = el(root, "abs", { ...GLASS, borderRadius: "28px", width: "940px", height: (rowH - 20) + "px" });
      const badge = el(root, "abs head", { width: "86px", height: "86px", borderRadius: "50%", background: num === 1 ? ACC : THIN,
        color: num === 1 ? OVER : TEXT, display: "flex", alignItems: "center", justifyContent: "center",
        fontSize: "44px", fontWeight: 900 });
      badge.textContent = num;
      const label = Txt(root, (it.emoji ? it.emoji + " " : "") + it.label, { size: 46, w: 800, anchor: "lm" });
      fitText(label.el, 720, 0, 24);
      const det = it.detail ? Txt(root, it.detail, { size: 32, w: 600, anchor: "lm", color: COLORS.gray }) : null;
      if (det) fitText(det.el, 720, 0, 20);
      return { box, badge, label, det, y, num };
    });
    void order;
    return (t, dur) => {
      title.set(540, 330, 1, 1); title.kinetic(t, 0);
      rows.forEach((r, i) => {
        const t0 = spread(i, n, dur, 0.15, 0.72);
        const s = slide(t, t0, 0.45), x = 70 + 200 * (1 - s.p);
        const cy = r.y + (rowH - 20) / 2;
        r.box.style.opacity = s.o; r.box.style.transform = `translate(${x}px,${r.y}px)`;
        const [bs] = pop(t, t0 + 0.1);
        r.badge.style.opacity = s.o; r.badge.style.transform = `translate(${x + 28}px,${cy - 43}px) scale(${bs})`;
        if (r.num === 1) r.box.style.borderColor = accentA(.7 * s.o);
        r.label.set(x + 140, r.det ? cy - 20 : cy, 1, s.o);
        if (r.det) r.det.set(x + 140, cy + 30, 1, s.o);
      });
    };
  };

  // ---------------------------------------------------------------- 6. fact_card
  SCENES.fact_card = (root, d) => {
    const card = el(root, "abs", { ...GLASS, width: "940px" });
    const kick = Pill(root, d.kicker, { size: 34, h: 76, color: OVER, bg: ACC, border: SCHEME.light ? "4px solid #1d1b16" : "none",
      shadow: GLOW ? `0 0 30px ${accentA(.45)}` : "none" });
    const emo = emojiEl(root, d.emoji, 130);
    const title = Block(root, d.title, { size: 72, w: 840, maxH: 270, kinetic: true });
    const body = Block(root, d.body, { size: 46, weight: 600, w: 840, maxH: 360, color: TEXT, lh: 1.3 });
    const h = 110 + (emo ? 160 : 0) + title.h + 40 + body.h + 80;
    const top = Math.max(250, 760 - h / 2);
    card.style.height = h + "px";
    return (t, dur) => {
      const s = slide(t, 0, 0.5);
      card.style.opacity = s.o; card.style.transform = `translate(70px,${top + 60 * (1 - s.p)}px)`;
      kick.set(540, top, ...pop(t, 0.15));
      let y = top + 80;
      if (emo) { const [es, eo] = pop(t, 0.25); emo.set(540, y + 70, es, eo); y += 160; }
      title.set(540, y, 1, 1); title.kinetic(t, 0.25); y += title.h + 40;
      const r2 = reveal(t, Math.min(0.9, dur * 0.25)); body.set(540, y + r2.y, 1, r2.o);
    };
  };

  // ---------------------------------------------------------------- 7. timeline
  SCENES.timeline = (root, d) => {
    const title = Block(root, d.title, { size: 68, maxH: 170, kinetic: true });
    const n = d.events.length, top = 330 + title.h + 70, step = Math.min(200, (1180 - top) / (n - 0.5));
    const line = el(root, "abs", { width: "6px", borderRadius: "3px", background: `linear-gradient(${ACC}, ${THIN2})` });
    const evs = d.events.map((ev, i) => {
      const y = top + i * step;
      const dot = el(root, "abs", { width: "38px", height: "38px", borderRadius: "50%", background: ACC,
        boxShadow: GLOW ? `0 0 0 10px ${accentA(.18)}, 0 0 30px ${accentA(.6)}` : `0 0 0 10px ${accentA(.25)}` });
      const when = Txt(root, ev.when, { size: 46, color: ACCT, anchor: "lm" });
      const lbl = Block(root, ev.label, { size: 42, weight: 700, w: 700, align: "left", maxH: step - 70, lh: 1.15 });
      return { y, dot, when, lbl };
    });
    return (t, dur) => {
      title.set(540, 330, 1, 1); title.kinetic(t, 0);
      const lp = outCubic(prog(t, 0.1, dur * 0.75));
      const lh = (n - 1) * step * lp + 20;
      line.style.height = lh + "px"; line.style.transform = `translate(157px,${top + 10}px)`;
      evs.forEach((e, i) => {
        const t0 = 0.1 + (dur * 0.75 - 0.1) * (n === 1 ? 0 : i / (n - 1));
        const [s, o] = pop(t, t0);
        e.dot.style.opacity = o; e.dot.style.transform = `translate(141px,${e.y + 10}px) scale(${s})`;
        const r = slide(t, t0 + 0.05, 0.4);
        e.when.set(230 + 60 * (1 - r.p), e.y + 29, 1, r.o);
        e.lbl.set(230 + 60 * (1 - r.p), e.y + 64, 1, r.o);
      });
    };
  };

  // ---------------------------------------------------------------- 8. word_card
  SCENES.word_card = (root, d) => {
    const tag = d.language_tag ? Pill(root, d.language_tag, { size: 34, h: 76, bg: THIN,
      border: `2px solid ${THIN2}`, shadow: "none" }) : null;
    const word = Block(root, MARKER ? marker(d.word) : d.word, { html: MARKER, size: 140, color: MARKER ? TEXT : ACCT,
      glow: glowOf(.35), maxH: 340, w: 900 });
    const pron = d.pronunciation ? Block(root, `/ ${d.pronunciation} /`, { size: 44, weight: 600, color: COLORS.gray, maxH: 120 }) : null;
    const mean = Block(root, d.meaning, { size: 62, weight: 800, maxH: 170 });
    const card = el(root, "abs", { ...GLASS, width: "940px" });
    let exHtml = esc(d.example);
    const k = d.word.toLowerCase(), idx = d.example.toLowerCase().indexOf(k);
    if (idx >= 0) {
      exHtml = esc(d.example.slice(0, idx)) + `<span style="color:${ACCT}">${esc(d.example.slice(idx, idx + k.length))}</span>` +
               esc(d.example.slice(idx + k.length));
    }
    const ex = Block(root, exHtml, { html: true, size: 48, weight: 700, w: 840, maxH: 220, lh: 1.25 });
    const tr = d.example_translation ? Block(root, d.example_translation, { size: 38, weight: 600, w: 840, color: COLORS.gray, maxH: 170, lh: 1.25 }) : null;
    const cardH = 60 + ex.h + (tr ? 24 + tr.h : 0) + 60;
    const totalH = (tag ? 80 : 0) + word.h + 10 + (pron ? pron.h + 30 : 0) + mean.h + 50 + cardH;
    const y0 = Math.max(260, 720 - totalH / 2);
    return (t, dur) => {
      let y = y0;
      if (tag) { tag.set(540, y, ...pop(t, 0)); y += 80; }
      const [ws, wo] = pop(t, 0.1); word.set(540, y, ws, wo); y += word.h + 10;
      if (pron) { pron.set(540, y, 1, prog(t, 0.35, 0.55)); y += pron.h + 30; }
      const r = reveal(t, 0.55); mean.set(540, y + r.y, 1, r.o); y += mean.h + 50;
      const s = slide(t, Math.min(1.0, dur * 0.3), 0.5);
      card.style.height = cardH + "px"; card.style.opacity = s.o;
      card.style.transform = `translate(70px,${y + 60 * (1 - s.p)}px)`;
      ex.set(540, y + 60 + 60 * (1 - s.p), 1, s.o);
      if (tr) tr.set(540, y + 60 + ex.h + 24 + 60 * (1 - s.p), 1, prog(t, Math.min(1.3, dur * 0.4), Math.min(1.5, dur * 0.45)));
    };
  };

  // ---------------------------------------------------------------- 9. chat
  SCENES.chat = (root, d) => {
    const n = d.messages.length;
    let y = 300;
    const items = d.messages.map((m) => {
      const right = m.side === "right";
      const name = m.name ? Txt(root, m.name, { size: 30, w: 700, color: COLORS.gray, anchor: right ? "rm" : "lm" }) : null;
      const b = el(root, "abs", { maxWidth: "720px", padding: "26px 34px", borderRadius: right ? "36px 36px 8px 36px" : "36px 36px 36px 8px",
        background: right ? `linear-gradient(135deg, ${accentA(.95)}, ${accentA(.8)})` : (SCHEME.light ? "var(--card)" : THIN),
        border: SCHEME.light ? "4px solid #1d1b16" : (right ? "none" : `2px solid ${THIN}`), color: right ? OVER : TEXT,
        fontSize: "50px", fontWeight: 700, lineHeight: 1.25, whiteSpace: "normal",
        boxShadow: SCHEME.light ? "8px 8px 0 #1d1b16" : "0 14px 40px rgba(0,0,0,.3)" });
      b.textContent = m.text;
      fitText(b, 720, 330, 26);
      const bw = b.offsetWidth, bh = b.offsetHeight;
      const top = y + (name ? 44 : 0);
      const it = { right, name, b, bw, bh, top, nameY: y + 18 };
      y = top + bh + 34;
      return it;
    });
    // if it's too long shift it up, if short drop it to the middle of the content area (no crowding at the top with an empty bottom)
    const shift = y > 1200 ? y - 1200 : -Math.max(0, (1200 - y) / 2 - 40);
    const dots = el(root, "abs", { padding: "22px 30px", borderRadius: "30px", background: THIN,
      fontSize: "40px", color: TEXT, letterSpacing: "6px" });
    dots.textContent = "•••";
    return (t, dur) => {
      let typing = null;
      items.forEach((it, i) => {
        const t0 = spread(i, n, dur, 0.15, 0.75);
        const x = it.right ? 1010 - it.bw : 70;
        const s = slide(t, t0, 0.35);
        it.b.style.opacity = s.o;
        it.b.style.transform = `translate(${x}px,${it.top - shift + 30 * (1 - s.p)}px) scale(${lerp(0.9, 1, s.p)})`;
        it.b.style.transformOrigin = it.right ? "100% 100%" : "0 100%";
        if (it.name) it.name.set(it.right ? 1000 : 80, it.nameY - shift, 1, s.o);
        if (t > t0 - 0.45 && t < t0 && i > 0) typing = { x: it.right ? 1010 - 150 : 70, y: it.top - shift };
      });
      if (typing) {
        dots.style.display = "block";
        dots.style.transform = `translate(${typing.x}px,${typing.y}px)`;
        dots.style.opacity = 0.6 + 0.4 * Math.abs(Math.sin(t * 9));
      } else dots.style.display = "none";
    };
  };

  // ---------------------------------------------------------------- 10. news_brief
  SCENES.news_brief = (root, d) => {
    const tag = Pill(root, d.tag, { size: 36, h: 80, color: "#fff", bg: "#e5484d", shadow: "0 0 30px rgba(229,72,77,.5)" });
    const date = d.date ? Txt(root, d.date, { size: 34, w: 600, color: COLORS.gray, anchor: "rm" }) : null;
    const head = Block(root, d.headline, { size: 76, w: 940, align: "left", maxH: 360, lh: 1.1 });
    const bar = el(root, "abs", { height: "6px", borderRadius: "3px", background: ACC });
    let y0 = 300 + 80 + head.h + 60;
    const pts = d.points.map((p) => {
      const dot = el(root, "abs", { width: "22px", height: "22px", borderRadius: "50%", background: ACC });
      const b = Block(root, p, { size: 44, weight: 700, w: 860, align: "left", maxH: 160, color: TEXT, lh: 1.22 });
      const it = { dot, b, y: y0 };
      y0 += b.h + 36;
      return it;
    });
    return (t, dur) => {
      const [ts, to] = pop(t, 0);
      tag.set(70 + 140, 300, ts, to);
      if (date) date.set(1010, 300, 1, prog(t, 0.2, 0.4));
      const r = reveal(t, 0.15); head.set(70, 380 + r.y, 1, r.o);
      const bp = outCubic(prog(t, 0.45, 0.9));
      bar.style.width = 940 * bp + "px"; bar.style.transform = `translate(70px,${380 + head.h + 25}px)`;
      pts.forEach((p, i) => {
        const t0 = spread(i, pts.length, dur, 0.25, 0.65);
        const s = slide(t, t0, 0.4);
        p.dot.style.opacity = s.o; p.dot.style.transform = `translate(${80 + 40 * (1 - s.p)}px,${p.y + 18}px)`;
        p.b.set(130 + 40 * (1 - s.p), p.y, 1, s.o);
      });
    };
  };

  // ---------------------------------------------------------------- 11. scale_compare
  SCENES.scale_compare = (root, d) => {
    const title = Block(root, d.title, { size: 68, maxH: 170, kinetic: true });
    const items = d.items, gap = 30, base = 1040, MIN_SLOT = 190;
    const max = Math.max(...items.map(x => x.size)) || 1;
    // scale: the largest is at most 560 px; every object gets at least MIN_SLOT width (labels don't collide)
    let k = 560 / max;
    const slotW = kk => items.reduce((a, x) => a + Math.max(MIN_SLOT, x.size * kk), 0) + gap * (items.length - 1);
    while (slotW(k) > 980 && k > 0.0001) k *= 0.97;
    const ds = items.map(x => Math.max(12, x.size * k));
    const slots = ds.map(v => Math.max(MIN_SLOT, v));
    let x = 540 - (slots.reduce((a, b) => a + b, 0) + gap * (items.length - 1)) / 2;
    const objs = items.map((it, i) => {
      const dia = ds[i], cx = x + slots[i] / 2; x += slots[i] + gap;
      const tex = it.texture && it.texture !== "none" ? it.texture : "color";
      const p = Planet(root, tex, { color: it.color || ["#8fb4ff", "#f2a65a", "#7ee0b8", "#d88cf0"][i % 4], glow: dia > 60 });
      const ring = dia < 40 ? el(root, "abs", { width: "90px", height: "90px", borderRadius: "50%",
        border: `4px solid ${ACC}`, boxShadow: `0 0 24px ${accentA(.6)}` }) : null;
      const lbl = Txt(root, it.label, { size: 40, w: 800 });
      fitText(lbl.el, slots[i] + gap - 10, 0, 22);
      return { p, lbl, dia, cx, ring };
    });
    const note = d.note ? Pill(root, d.note, { size: 38, h: 96, blur: !SCHEME.light, bg: SCHEME.light ? "var(--card)" : THIN,
      border: SCHEME.light ? "var(--card-edge)" : `2px solid ${THIN2}`, shadow: "var(--card-shadow)" }) : null;
    return (t, dur, gt) => {
      title.set(540, 330, 1, 1); title.kinetic(t, 0);
      objs.forEach((o, i) => {
        const t0 = spread(i, objs.length, dur, 0.15, 0.5);
        const s = outBack(prog(t, t0, t0 + 0.55));
        const dia = o.dia * Math.max(0, s);
        o.p.set(o.cx, base - dia / 2, dia, dia > 1 ? 1 : 0, (gt || 0) * 0.01 + i * 0.2);
        o.lbl.set(o.cx, base + 60, 1, prog(t, t0 + 0.2, t0 + 0.4));
        if (o.ring) {
          const rp = prog(t, t0 + 0.3, t0 + 0.6), pulse = 1 + 0.12 * Math.sin(t * 5);
          o.ring.style.opacity = rp;
          o.ring.style.transform = `translate(${o.cx - 45}px,${base - o.dia / 2 - 45}px) scale(${(2 - rp) * pulse})`;
        }
      });
      if (note) note.set(540, 1190, ...pop(t, Math.min(dur * 0.6, 2.8)));
    };
  };

  // ---------------------------------------------------------------- 12. percent_ring
  SCENES.percent_ring = (root, d) => {
    const label = Block(root, d.label, { size: 60, weight: 800, maxH: 170 });
    const svg = sv(root, "svg", { width: W, height: 1920, style: "position:absolute;left:0;top:0" });
    const R = 250, C = 2 * Math.PI * R, cx = 540, cy = 800;
    sv(svg, "circle", { cx, cy, r: R, fill: "none", style: "stroke: var(--thin)", "stroke-width": 46 });
    const arc = sv(svg, "circle", { cx, cy, r: R, fill: "none", stroke: ACC, "stroke-width": 46, "stroke-linecap": "round",
      transform: `rotate(-90 ${cx} ${cy})`, style: GLOW ? `filter: drop-shadow(0 0 18px ${accentA(.6)})` : "" });
    const num = Txt(root, fmtPct(d.value), { size: 150, color: TEXT });
    fitText(num.el, 400, 0, 60);
    const cap = d.caption ? Block(root, d.caption, { size: 46, weight: 700, maxH: 170 }) : null;
    return (t, dur) => {
      label.set(540, 370, 1, prog(t, 0, 0.25));
      const p = outCubic(prog(t, 0.2, Math.min(dur * 0.65, 2.6)));
      arc.setAttribute("stroke-dasharray", `${C * d.value / 100 * p} ${C}`);
      arc.setAttribute("opacity", p > 0.002 ? 1 : 0);
      num.text(fmtPct(p >= 1 ? d.value : d.value * p, d.value));
      num.set(cx, cy, 1 + 0.06 * (1 - prog(t, Math.min(dur * 0.65, 2.6), Math.min(dur * 0.65, 2.6) + 0.3)), prog(t, 0.1, 0.25));
      if (cap) { const r = reveal(t, Math.min(dur * 0.66, 2.8)); cap.set(540, 1100 + r.y, 1, r.o); }
    };
  };

  // ---------------------------------------------------------------- 13. question_cta
  SCENES.question_cta = (root, d) => {
    const emo = emojiEl(root, d.emoji, 170);
    const blocks = d.lines.map((l, i) => Block(root, MARKER && i === d.lines.length - 1 ? marker(l) : l, {
      kinetic: !(MARKER && i === d.lines.length - 1), size: i === d.lines.length - 1 ? 104 : 92, w: 900,
      color: i === d.lines.length - 1 && !MARKER ? ACCT : TEXT, glow: i === d.lines.length - 1 ? glowOf(.3) : null, nowrap: true,
      min: 44, html: MARKER && i === d.lines.length - 1 }));
    const btn = Pill(root, d.button, { size: 50, color: OVER, bg: ACC, h: 124, padX: 60, border: SCHEME.light ? "4px solid #1d1b16" : "none",
      shadow: SCHEME.light ? "8px 8px 0 #1d1b16" : `0 0 60px ${accentA(.45)}, 0 18px 40px rgba(0,0,0,.4)` });
    const totalH = blocks.reduce((a, b) => a + b.h + 16, 0);
    const top = 700 - totalH / 2;
    return (t, dur) => {
      if (emo) { const [s, o] = pop(t, 0); emo.set(540, top - 140 + 10 * Math.sin(t * 2.4), s, o); }
      let y = top;
      blocks.forEach((b, i) => {
        if (b.el.querySelector(".kk")) { b.set(540, y, 1, 1); b.kinetic(t, 0.05 + i * 0.2); }
        else { const [s, o] = pop(t, 0.1 + i * 0.15); b.set(540, y, s, o); }
        y += b.h + 16;
      });
      const [bs, bo] = pop(t, 0.6);
      btn.set(540, y + 150, bs * (1 + 0.035 * Math.sin(Math.max(0, t - 0.6) * 6)), bo);
    };
  };

  // ---------------------------------------------------------------- outro: a strong ending without asking a question
  // Shows the video's most surprising result or the one sentence that completes the story, large and calm; the topic's
  // photo (broll) slowly zooms in behind it if available. No button: so not every video is forced to end with "leave a comment".
  SCENES.outro = (root, d) => {
    const shine = el(root, "abs", { width: "900px", height: "900px", left: "90px", top: "330px", borderRadius: "50%",
      background: `radial-gradient(circle, ${accentA(.22)} 0%, rgba(0,0,0,0) 62%)` });
    const kicker = d.kicker ? Pill(root, d.kicker, { size: 36, h: 70, padX: 28, bg: "rgba(0,0,0,.55)", color: "#fff",
      border: `2px solid ${ACC}`, shadow: "none" }) : null;
    const emo = emojiEl(root, d.emoji, 150);
    const line = Block(root, d.line, { size: 96, w: 920, kinetic: true, maxH: 520, min: 46, color: TEXT, glow: glowOf(.25) });
    const top = 760 - line.h / 2;
    return (t, dur) => {
      shine.style.transform = `scale(${0.85 + 0.15 * outCubic(prog(t, 0, 1.2))})`;
      if (emo) { const [s, o] = pop(t, 0); emo.set(540, top - 150, s, o); }
      if (kicker) { const [s, o] = pop(t, 0.15); kicker.set(540, top - (emo ? 260 : 90), s, o); }
      line.set(540, top, 1 + 0.02 * prog(t, 0, dur), 1); line.kinetic(t, 0.1, 0.07, 0.45);
    };
  };

  // ---------------------------------------------------------------- templates with real photos
  const mediaUrl = (sc, i = 0) => ((sc && sc.media) || []).filter(m => m && m.url)[i]?.url || "";
  const sceneNo = sc => (window.PLAN.scenes || []).indexOf(sc);
  // if there is no photo (no key / not found): an elegant texture in the theme colours — the scene still works
  function PhotoNone(root, css) {
    return el(root, "abs", Object.assign({ background: `radial-gradient(120% 80% at 30% 20%, ${accentA(.55)} 0%, rgba(0,0,0,0) 60%),
      radial-gradient(90% 70% at 80% 90%, ${accentA(.25)} 0%, rgba(0,0,0,0) 65%), ${SCHEME.light ? "#e9e1d2" : "#141824"}` }, css));
  }

  // 14. photo_hero: full-screen photo + title rising from the bottom
  SCENES.photo_hero = (root, d, sc) => {
    const url = mediaUrl(sc), n = sceneNo(sc);
    const photo = url ? Photo(root, url, { left: "0px", top: "0px", width: W + "px", height: "1920px" }) : null;
    if (!photo) PhotoNone(root, { left: "0px", top: "0px", width: W + "px", height: "1920px" });
    el(root, "layer", { background: "linear-gradient(180deg, rgba(0,0,0,.35) 0%, rgba(0,0,0,0) 22%, rgba(0,0,0,0) 42%, rgba(0,0,0,.72) 70%, rgba(0,0,0,.9) 100%)" });
    const tag = d.tag ? Pill(root, d.tag, { size: 34, h: 72, color: OVER, bg: ACC, shadow: "0 10px 30px rgba(0,0,0,.35)",
      border: "none" }) : null;
    const title = Block(root, d.title, { size: 104, w: 920, align: "left", maxH: 360, lh: 1.04, color: "#fff", kinetic: true });
    title.el.style.textShadow = "0 6px 30px rgba(0,0,0,.6)";
    const y0 = 1180 - title.h;
    return (t, dur) => {
      if (photo) photo.kb(t, dur, n, 1);
      if (tag) { const [s, o] = pop(t, 0.15, 0.35); tag.set(80 + 110, y0 - 60, s, o); tag.el && (tag.el.style.transformOrigin = "0 50%"); }
      title.set(80, y0, 1, 1); title.kinetic(t, 0.1, 0.07, 0.45);
    };
  };

  // 15. photo_card: large framed photo + kinetic title below
  SCENES.photo_card = (root, d, sc) => {
    const url = mediaUrl(sc), n = sceneNo(sc);
    const FW = 920, FH = 660, FX = 80, FY = 250;      // the title + description at the bottom must not collide with the subtitles
    const frame = el(root, "abs", { width: FW + "px", height: FH + "px", borderRadius: "34px", overflow: "hidden",
      border: SCHEME.light ? "5px solid #1d1b16" : "3px solid rgba(255,255,255,.16)",
      boxShadow: SCHEME.light ? "12px 12px 0 #1d1b16" : "0 30px 70px rgba(0,0,0,.55)", background: "#111" });
    const photo = url ? Photo(frame, url, { left: "0px", top: "0px", width: "100%", height: "100%" }) : null;
    if (!photo) PhotoNone(frame, { left: "0px", top: "0px", width: "100%", height: "100%" });
    const badge = d.badge ? Pill(root, d.badge, { size: 36, h: 78, color: OVER, bg: ACC,
      border: SCHEME.light ? "4px solid #1d1b16" : "none", shadow: "0 12px 30px rgba(0,0,0,.4)" }) : null;
    const title = Block(root, d.title, { size: 82, w: 920, maxH: 230, kinetic: true });
    const sub = d.sub ? Block(root, d.sub, { size: 44, weight: 600, w: 880, maxH: 140, color: COLORS.gray, lh: 1.25 }) : null;
    return (t, dur) => {
      const g = outCubic(prog(t, 0, 0.55));
      frame.style.opacity = Math.min(1, g * 1.5);
      frame.style.transform = `translate(${FX}px,${FY + 70 * (1 - g)}px) rotate(${(1 - g) * -3}deg) scale(${0.94 + 0.06 * g})`;
      if (photo) photo.kb(t, dur, n, 1);
      if (badge) { const [s, o] = pop(t, 0.45); badge.set(FX + FW - 120, FY + 10, s, o); }
      title.set(540, FY + FH + 50, 1, 1); title.kinetic(t, 0.35);
      if (sub) { const r = reveal(t, 0.75); sub.set(540, FY + FH + 70 + title.h + r.y, 1, r.o); }
    };
  };

  // 16. photo_split: two photos stacked, VS between them
  SCENES.photo_split = (root, d, sc) => {
    const n = sceneNo(sc), FW = 940, FH = 450, X = 70, Y1 = 235, Y2 = Y1 + FH + 40;
    const card = (url, data) => {
      const c = el(root, "abs", { width: FW + "px", height: FH + "px", borderRadius: "30px", overflow: "hidden", background: "#111",
        border: SCHEME.light ? "5px solid #1d1b16" : "3px solid rgba(255,255,255,.14)",
        boxShadow: SCHEME.light ? "10px 10px 0 #1d1b16" : "0 24px 60px rgba(0,0,0,.5)" });
      const f = url ? Photo(c, url, { left: "0px", top: "0px", width: "100%", height: "100%" }) : null;
      if (!f) PhotoNone(c, { left: "0px", top: "0px", width: "100%", height: "100%" });
      el(c, "abs", { left: "0px", top: "0px", width: "100%", height: "100%",
        background: "linear-gradient(180deg, rgba(0,0,0,0) 45%, rgba(0,0,0,.75) 100%)" });
      const lbl = el(c, "abs head", { left: "34px", top: "auto", bottom: "26px", fontSize: "58px", color: "#fff", whiteSpace: "nowrap",
        textShadow: "0 4px 18px rgba(0,0,0,.6)" });
      lbl.textContent = data.label;
      let val = null;
      if (data.value) {
        val = el(c, "abs head", { left: "auto", top: "auto", right: "30px", bottom: "26px", fontSize: "52px", color: OVER, background: ACC,
          padding: "6px 22px 10px", borderRadius: "18px", whiteSpace: "nowrap" });
        val.textContent = data.value;
      }
      return { c, f, lbl, val };
    };
    const A = card(mediaUrl(sc, 0), d.top), B = card(mediaUrl(sc, 1), d.bottom);
    const vs = el(root, "abs head", { width: "130px", height: "130px", borderRadius: "50%", background: ACC, color: OVER,
      display: "flex", alignItems: "center", justifyContent: "center", fontSize: "54px",
      border: SCHEME.light ? "5px solid #1d1b16" : "5px solid rgba(255,255,255,.9)", boxShadow: "0 14px 40px rgba(0,0,0,.45)" });
    vs.textContent = "VS";
    return (t, dur) => {
      [[A, Y1, -1, 0], [B, Y2, 1, 0.3]].forEach(([k, y, direction, t0], i) => {
        const g = outCubic(prog(t, t0, t0 + 0.5));
        k.c.style.opacity = Math.min(1, g * 1.4);
        k.c.style.transform = `translate(${X + direction * 160 * (1 - g)}px,${y}px)`;
        if (k.f) k.f.kb(t, dur, n + i, 0.9);
        const lg = outCubic(prog(t, t0 + 0.3, t0 + 0.7));
        k.lbl.style.opacity = lg; k.lbl.style.transform = `translateY(${(1 - lg) * 30}px)`;
        if (k.val) { const [s, o] = pop(t, t0 + 0.55); k.val.style.opacity = o; k.val.style.transform = `scale(${s})`; }
      });
      const [s, o] = pop(t, 0.6);
      vs.style.opacity = o;
      vs.style.transform = `translate(${540 - 65}px,${Y1 + FH + 20 - 65}px) scale(${s}) rotate(${(1 - Math.min(1, s)) * -90}deg)`;
    };
  };
  Object.assign(M, { Block, GLASS, esc });
})();
