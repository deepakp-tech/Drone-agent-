// WCAG contrast check of every text/background pair the UI uses, in both themes. Exit 1 if any pair < 4.5:1.
// Tokens are read from src/index.css. Tinted backgrounds = color at 12% over surface (severity cards, badges).
// Usage rule this encodes: accent-colored TEXT only on bg/surface; on raised and tints, text is fg/muted and the
// accent goes on icons, borders and stripes (non-text, checked at 3:1).
import { readFileSync } from "node:fs";

const css = readFileSync(new URL("../src/index.css", import.meta.url), "utf8");
const NEUTRAL = ["fg", "muted"];
const ACCENT = ["primary", "ai", "high", "medium", "low", "ok"];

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
  for (const bg of ["bg", "surface", "raised"]) for (const fg of NEUTRAL) pairs.push([fg, bg, t[fg], t[bg], 4.5]);
  for (const bg of ["bg", "surface"]) for (const fg of ACCENT) pairs.push([fg, bg, t[fg], t[bg], 4.5]);
  for (const c of ACCENT) {
    const tint = mix(t[c], t.surface, 0.12);
    pairs.push(["fg", `${c}/12`, t.fg, tint, 4.5], ["muted", `${c}/12`, t.muted, tint, 4.5], [`${c} icon`, `${c}/12`, t[c], tint, 3]);
  }
  pairs.push(["on-primary", "primary", t["on-primary"], t.primary, 4.5], ["bg", "high (unread badge)", t.bg, t.high, 4.5]);
  const rows = pairs.map(([f, b, x, y, need]) => [f, b, ratio(x, y), need]);
  const text = rows.filter(([, , , need]) => need === 4.5);
  const bad = rows.filter(([, , r, need]) => r < need);
  console.log(`${theme}: ${text.length} text pairs >= 4.5 (min ${Math.min(...text.map((r) => r[2])).toFixed(2)}), ` +
    `${rows.length - text.length} icon pairs >= 3 (min ${Math.min(...rows.filter((r) => r[3] === 3).map((r) => r[2])).toFixed(2)}), ${bad.length} failing`);
  bad.forEach(([f, b, r, need]) => console.log(`  FAIL ${f} on ${b}: ${r.toFixed(2)} < ${need}`));
  fail += bad.length;
}
process.exit(fail ? 1 : 0);
