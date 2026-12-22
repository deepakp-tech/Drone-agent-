// Smoke: load app, toggle theme, full replay at max speed in both modes, open the loitering alert, ask a question.
// Fails on any console error, page error, or empty #root. Uses the installed Chrome (no browser download).
// Usage: node scripts/smoke.mjs [baseUrl] [--width=1440] [--shots=dir] [--no-detail]
import { chromium } from "playwright-core";

const args = process.argv.slice(2);
const base = args.find((a) => !a.startsWith("--")) ?? "http://127.0.0.1:8010";
const width = Number(args.find((a) => a.startsWith("--width="))?.slice(8) ?? 1440);
const shots = args.find((a) => a.startsWith("--shots="))?.slice(8);
const errors = [];

const browser = await chromium.launch({ channel: "chrome", headless: true });
const page = await browser.newPage({ viewport: { width, height: width < 600 ? 844 : 900 } });
page.on("console", (m) => m.type() === "error" && errors.push(`console: ${m.text()}`));
page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
page.on("response", (r) => r.status() >= 400 && errors.push(`http ${r.status()}: ${r.url()}`));

const rootFilled = async (where) => {
  if (!(await page.locator("#root").innerHTML()).trim()) errors.push(`empty #root ${where}`);
};
const shot = async (name) => shots && page.screenshot({ path: `${shots}/${name}-${width}.png`, fullPage: false });

try {
  await page.goto(base, { waitUntil: "networkidle" });
  await rootFilled("after load");
  const before = await page.locator("html").getAttribute("data-theme");
  await page.getByRole("button", { name: "Toggle theme" }).click();
  const after = await page.locator("html").getAttribute("data-theme");
  if (!before || before === after) errors.push(`theme toggle: ${before} -> ${after}`);

  for (const mode of ["LLM", "Rules-only"]) {
    await page.getByRole("button", { name: mode, exact: true }).click();
    await page.getByRole("button", { name: "60x" }).click();
    await page.getByRole("button", { name: /^(Play|Replay again|Resume)$/ }).click();
    await page.getByText("Replay finished.").waitFor({ timeout: 180_000 });
    await rootFilled(`after ${mode} replay`);
    await shot(`replay-${mode}-${after}`);
  }

  if (!(await page.locator("aside").isVisible())) await page.getByRole("button", { name: /^Alerts panel/ }).click(); // mobile sheet
  const back = page.getByRole("button", { name: "Back to alerts" }); // a HIGH alert auto-opened during the replay
  if (await back.isVisible()) await back.click();
  await page.locator("[data-alert-card]", { hasText: "loitering" }).first().click();
  if (!args.includes("--no-detail")) await page.locator("[data-alert-detail]").waitFor({ timeout: 5000 }); // from step C
  await rootFilled("after opening alert");
  await shot(`detail-${after}`);
  const sheet = width < 768; // mobile: the rail sheet covers the header
  if (sheet) await page.getByRole("button", { name: "Close panel" }).click();
  await page.getByRole("button", { name: "Toggle theme" }).click();
  if (sheet) await page.getByRole("button", { name: /^Alerts panel/ }).click();
  await shot(`detail-${before}`);

  await page.getByRole("tab", { name: "Ask the analyst" }).click(); // ask a suggestion, expect an answer with a source
  await page.locator("aside form").locator("..").getByRole("button").first().click();
  await page.locator("aside").getByText(/^(AI|Fallback)$/).first().waitFor({ timeout: 15000 });
  await shot(`ask-${before}`);
} catch (e) {
  errors.push(`step failed: ${e.message.split("\n").slice(0, 8).join("\n  ")}`);
  await shot("fail");
}
await browser.close();
if (errors.length) { console.error(`SMOKE FAIL (${width}px)\n` + errors.join("\n")); process.exit(1); }
console.log(`SMOKE OK (${width}px)`);
