/* =====================================================================
   DESIGN THEMES — the visual identity of each channel
   Theme = colours + fonts + card style + background + subtitle style + transition type.
   Combined with the channel's accent colour and name (motif placement) every channel looks unique.
   When adding a new theme, also add it to the DESIGNS list in engine/templates.py.
   ===================================================================== */
(function () {
  "use strict";
  const DARK_TEXT_SHADOW = "0 8px 30px rgba(0,0,0,.55)";
  const SHARED = {
    light: false, largeLetter: false,
    fTitle: "InterD", fBody: "InterD", titleWeight: 900, titleInterval: "-0.005em",
    text: "#ffffff", text2: "#a5afcd", accentOver: "#14121e", second: "#5aa9ff",
    card: "rgba(255,255,255,.065)", cardEdge: "2px solid rgba(255,255,255,.13)", cardShadow: "0 24px 60px rgba(0,0,0,.35)",
    cardBlurry: "blur(16px)", corner: 36, thin: "rgba(255,255,255,.10)", thin2: "rgba(255,255,255,.30)",
    textShadow: DARK_TEXT_SHADOW, glow: 1, vignette: 1,
    subtitle: "outline", transition: "zoom", hit: 1,
  };
  window.THEMES = {
    // Dark, glass cards, calm lights — general purpose
    night: { ...SHARED, backPlan: "dark" },
    dark: { ...SHARED, backPlan: "dark" },            // shown as "Night" in the dashboard
    // Starry space — science / astronomy
    space: { ...SHARED, backPlan: "space" },
    // Dark gradient from the accent colour
    gradient: { ...SHARED, backPlan: "gradient", transition: "shift" },
    // Black background, neon grid floor, glowing frames — technology / gaming
    neon: { ...SHARED, backPlan: "neon", fTitle: "ArchivoBlack", titleWeight: 400, largeLetter: true, titleInterval: "0.01em",
            text2: "#b8b2d9", second: "#22d3ee", card: "rgba(8,4,22,.72)", cardEdge: "3px solid ACCENT",
            cardShadow: "0 0 34px ACCENT_A35, inset 0 0 24px ACCENT_A12", corner: 18, subtitle: "box", transition: "flash", hit: 1.25 },
    // Cream paper, dark text, hard-shadowed "sticker" cards — education / language learning
    paper: { ...SHARED, backPlan: "paper", light: true, fTitle: "Bitter", fBody: "DMSans", titleWeight: 900,
             text: "#1d1b16", text2: "#6b6457", accentOver: "#1d1b16", second: "#2f6df6",
             card: "#fffdf8", cardEdge: "4px solid #1d1b16", cardShadow: "10px 10px 0 #1d1b16", cardBlurry: "none", corner: 26,
             thin: "rgba(29,27,22,.08)", thin2: "rgba(29,27,22,.35)", textShadow: "0 0 0 transparent", glow: 0, vignette: 0.25,
             subtitle: "card", transition: "shift" },
    // Saturated colours, huge dense headlines, thick black frame — entertainment / fun facts
    pop: { ...SHARED, backPlan: "pop", fTitle: "Anton", fBody: "Poppins", titleWeight: 400, largeLetter: true, titleInterval: "0.012em",
           text2: "rgba(255,255,255,.78)", second: "#ffffff", card: "rgba(0,0,0,.38)", cardEdge: "5px solid #000",
           cardShadow: "12px 12px 0 #000", cardBlurry: "none", corner: 28, textShadow: "0 6px 0 rgba(0,0,0,.35)",
           subtitle: "box", transition: "shift", hit: 1.35 },
    // Navy studio, red stripe, scrolling ticker — news / current events
    news: { ...SHARED, backPlan: "news", fTitle: "Montserrat", fBody: "InterD", titleWeight: 900, second: "#e5484d",
             card: "rgba(255,255,255,.06)", cardEdge: "2px solid rgba(255,255,255,.16)", corner: 14, subtitle: "card", transition: "shift" },
    // Black, thin lines, elegant serif heading, gold tones — premium / history / finance
    lux: { ...SHARED, backPlan: "lux", fTitle: "Lora", fBody: "DMSans", titleWeight: 700, titleInterval: "0",
           text: "#f4efe4", text2: "#a39d90", second: "#c8a96a", card: "rgba(255,255,255,.035)",
           cardEdge: "1.5px solid rgba(244,239,228,.22)", cardShadow: "0 30px 80px rgba(0,0,0,.5)", corner: 10,
           glow: 0.45, subtitle: "plain", transition: "zoom", hit: 0.7 },
  };
})();
