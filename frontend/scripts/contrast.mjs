// WCAG contrast check of every text/background pair the UI uses, in both themes. Exit 1 if any pair < 4.5:1.
// Tokens are read from src/index.css. Tinted backgrounds = color at 12% over raised/surface (severity cards, badges).
// Status colors have a fill token (stripes, bars, dots: non-text) and a text token (checked here); accent and
// waypoint are fills/paths only, never text, so they are not checked.
import { readFileSync } from "node:fs";

const css = readFileSync(new URL("../src/index.css", import.meta.url), "utf8");
const NEUTRAL = ["fg", "secondary", "muted"];
const ACCENT = ["primary-text", "ai", "high", "medium", "low", "ok"];
const BGS = ["bg", "surface", "raised"];

const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const mix = (a, b, t) => a.map((v, i) => Math.round(v * t + b[i] * (1 - t)));
const lum = (rgb) => {
  const [r, g, b] = rgb.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

let fail = 0;
for (const theme of ["dark", "light"]) {
  const block = css.match(new RegExp(`data-theme="${theme}"\\]\\s*{([^}]*)}`))[1];
  const t = Object.fromEntries([...block.matchAll(/--([\w-]+):\s*(#[0-9A-Fa-f]{6})/g)].map(([, k, v]) => [k, hex(v)]));
  const pairs = [];
  for (const bg of BGS) for (const fg of [...NEUTRAL, ...ACCENT]) pairs.push([fg, bg, t[fg], t[bg]]);
  for (const c of ACCENT) { // tinted cards/badges sit on raised cards; text on them is neutral, the accent is the icon (3:1)
    const tint = mix(t[c], t.raised, 0.12);
    for (const fg of NEUTRAL) pairs.push([fg, `${c}/12`, t[fg], tint]);
    pairs.push([`${c} icon`, `${c}/12`, t[c], tint, 3]);
  }
  pairs.push(["on-primary", "primary", t["on-primary"], t.primary], ["on-primary", "primary-hover", t["on-primary"], t["primary-hover"]]);
  for (const c of ["high", "medium", "ok"]) pairs.push(["on-fill", `${c}-fill`, t["on-fill"], t[`${c}-fill`]]);
  const rows = pairs.map(([f, b, x, y, need = 4.5]) => [f, b, ratio(x, y), need]);
  const bad = rows.filter(([, , r, need]) => r < need);
  const text = rows.filter((r) => r[3] === 4.5);
  console.log(`${theme}: ${text.length} text pairs >= 4.5 (min ${Math.min(...text.map((r) => r[2])).toFixed(2)}), ${rows.length - text.length} icon pairs >= 3, ${bad.length} failing`);
  bad.forEach(([f, b, r, need]) => console.log(`  FAIL ${f} on ${b}: ${r.toFixed(2)} < ${need}`));
  fail += bad.length;
}
process.exit(fail ? 1 : 0);
