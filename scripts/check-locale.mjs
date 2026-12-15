#!/usr/bin/env node
// Report which translatable units of index.html a locale file covers.
//
//   node scripts/check-locale.mjs [locales/zh-CN.json] [--units out.json]
//
// Serves the repo root, opens index.html in Chromium (rinnegan off, then on) and asks the
// page's own scanner (globalThis.DS4CC_I18N.units) for every unit, so the keys are exactly the
// ones the page matches at runtime. A unit is covered when the locale has an entry for it or
// lists it under "keep" (deliberately English: plugin names, category chips, …). Entries that
// match no unit are stale: the page ignores them, and that text shows in English.
// It also round-trips the switch: 中文 must leave no translated unit in English, and English
// must give back the page byte for byte.
// Exits 1 on an uncovered unit, a stale entry or a failed round trip. --units writes the
// uncovered units.
//
// Needs playwright-core resolvable from the current directory and Chromium at
// $CHROMIUM_PATH (default /usr/bin/chromium).
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { readFile, writeFile } from "node:fs/promises";
import { extname, join, normalize, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

const ROOT = resolve(fileURLToPath(import.meta.url), "../..");
const { values, positionals } = parseArgs({ options: { units: { type: "string" } }, allowPositionals: true });
const unitsOut = values.units ?? null;
const localePath = positionals[0] ?? join(ROOT, "locales/zh-CN.json");
const locale = JSON.parse(await readFile(localePath, "utf8"));

const { chromium } = createRequire(join(process.cwd(), "noop.js"))("playwright-core");

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".json": "application/json", ".css": "text/css", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".png": "image/png" };
const server = createServer(async (req, res) => {
  const path = normalize(decodeURIComponent(new URL(req.url, "http://x").pathname));
  const file = join(ROOT, path.endsWith("/") ? path + "index.html" : path);
  try {
    const body = await readFile(file);
    res.writeHead(200, { "content-type": TYPES[extname(file)] ?? "application/octet-stream" }).end(body);
  } catch {
    res.writeHead(404).end();
  }
});
await new Promise((ok) => server.listen(0, "127.0.0.1", ok));

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium" });
let pageUnits;
const roundTrip = [];
try {
  // reduced motion: the install terminal prints at once instead of typing during the snapshot
  const page = await browser.newPage({ reducedMotion: "reduce" });
  await page.goto(`http://127.0.0.1:${server.address().port}/`, { waitUntil: "load" });
  const off = await page.evaluate(() => globalThis.DS4CC_I18N.units());
  await page.waitForTimeout(200);
  const snapshot = () => page.evaluate(() => document.documentElement.outerHTML);
  const english = await snapshot();
  await page.click('#langSwitch button[data-lang="zh-CN"]');
  await page.waitForFunction(() => document.documentElement.lang === "zh-CN", null, { timeout: 5000 });
  const translatedKeys = locale.html.map((e) => e.original);
  const leftEnglish = await page.evaluate((keys) => {
    const wanted = new Set(keys);
    return globalThis.DS4CC_I18N.units().filter((u) => u.kind === "html" && wanted.has(u.original)).map((u) => u.original);
  }, translatedKeys);
  for (const original of leftEnglish) roundTrip.push(`still English after 中文: ${original.slice(0, 160)}`);
  await page.click('#langSwitch button[data-lang="en"]');
  await page.waitForFunction(() => document.documentElement.lang === "en");
  if ((await snapshot()) !== english) roundTrip.push("English after 中文 differs from the page before it");
  await page.click("#rinneganBtn");
  const on = await page.evaluate(() => globalThis.DS4CC_I18N.units());
  pageUnits = [...off, ...on];
} finally {
  await browser.close();
  server.close();
}

const key = (u) => `${u.kind}\n${u.attr ?? ""}\n${u.original}`;
const units = [...new Map(pageUnits.map((u) => [key(u), u])).values()];
const entries = [
  { kind: "title", ...locale.title },
  ...locale.html.map((e) => ({ kind: "html", ...e })),
  ...locale.attr.map((e) => ({ kind: "attr", ...e })),
];
const translated = new Set(entries.map(key));
const keep = new Set(locale.keep);
const live = new Set(units.map(key));

const uncovered = units.filter((u) => !translated.has(key(u)) && !keep.has(u.original));
const stale = entries.filter((e) => !live.has(key(e)));
const staleKeep = locale.keep.filter((k) => !units.some((u) => u.original === k));
const shown = units.filter((u) => translated.has(key(u))).length;

console.log(`${units.length} page units: ${shown} translated, ${units.length - shown - uncovered.length} kept English, ${uncovered.length} uncovered`);
console.log(`${entries.length} locale entries: ${stale.length} stale; ${locale.keep.length} keep: ${staleKeep.length} stale`);
for (const u of uncovered) console.log(`uncovered ${u.kind}${u.attr ? `[${u.attr}]` : ""}: ${u.original.slice(0, 160)}`);
for (const e of stale) console.log(`stale ${e.kind}${e.attr ? `[${e.attr}]` : ""}: ${e.original.slice(0, 160)}`);
for (const k of staleKeep) console.log(`stale keep: ${k.slice(0, 160)}`);
console.log(roundTrip.length ? roundTrip.join("\n") : "round trip English → 中文 → English: identical");
if (unitsOut) await writeFile(unitsOut, JSON.stringify(uncovered, null, 1) + "\n");
process.exitCode = uncovered.length || stale.length || staleKeep.length || roundTrip.length ? 1 : 0;
