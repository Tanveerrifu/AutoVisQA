/**
 * Independent baseline: Playwright's documented visual-comparison workflow.
 *
 *   node run.mjs --urls urls.json --snapshots <dir> --mode update|compare --out result.json
 *                [--browser chromium|firefox] [--viewport 800x600] [--max-diff-pixel-ratio r]
 *
 * "update" records reference snapshots; "compare" runs expect(page).toHaveScreenshot() against them.
 * Playwright's own stabilisation applies (it waits until two consecutive screenshots match, disables
 * animations and hides the caret by default). Nothing from the evidence auditor is used here.
 * Output: one row per URL with decision ALARM (screenshot mismatch), PASS, or ERROR (anything else:
 * navigation failure, unstable page, missing snapshot), plus Playwright's message and duration.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));

export function snapshotName(url) {
  return `s_${crypto.createHash("sha1").update(url).digest("hex").slice(0, 12)}.png`;
}

export function classify(test) {
  const result = test.results?.[test.results.length - 1];
  if (!result) return { decision: "ERROR", message: "no result" };
  if (result.status === "passed") return { decision: "PASS", message: "", diffPixels: 0, sizeMismatch: false };
  const message = (result.errors || [result.error]).filter(Boolean).map((e) => e.message || String(e)).join("\n");
  const plain = message.replace(/\u001b\[[0-9;]*m/g, "");
  // A real comparison failure; size mismatches are also mismatches in Playwright's semantics.
  const mismatch = /Screenshot comparison failed|pixels \(ratio|Expected an image \d+px by \d+px, received/i.test(plain)
    && !/doesn't exist|writing actual/i.test(plain);
  const count = /(\d+) pixels \(ratio/.exec(plain);
  const sizeMismatch = /Expected an image \d+px by \d+px, received/.test(plain);
  // diffPixels lets a tuned maxDiffPixels be applied offline with Playwright's own rule (fail if count > N);
  // a size mismatch fails regardless of that option.
  return { decision: mismatch ? "ALARM" : "ERROR", message: plain.slice(0, 600),
    diffPixels: mismatch && count ? Number(count[1]) : null, sizeMismatch };
}

function walk(suite, out = []) {
  for (const spec of suite.specs || []) for (const t of spec.tests || []) out.push({ title: spec.title, test: t });
  for (const s of suite.suites || []) walk(s, out);
  return out;
}

function args(argv) {
  const a = { browser: "chromium", viewport: "800x600" };
  for (let i = 0; i < argv.length; i += 2) a[argv[i].replace(/^--/, "")] = argv[i + 1];
  return a;
}

function main() {
  const a = args(process.argv.slice(2));
  if (!a.urls || !a.snapshots || !["update", "compare"].includes(a.mode) || !a.out) {
    console.error("usage: node run.mjs --urls urls.json --snapshots dir --mode update|compare --out result.json");
    process.exit(2);
  }
  const urls = JSON.parse(fs.readFileSync(a.urls, "utf8")).map((u) => (typeof u === "string" ? u : u.url));
  const [vw, vh] = a.viewport.split("x").map(Number);
  // Inside this package so the generated spec resolves @playwright/test (ESM ignores NODE_PATH).
  fs.mkdirSync(path.join(here, ".runs"), { recursive: true });
  const work = fs.mkdtempSync(path.join(here, ".runs", "run-"));
  const options = { fullPage: true, ...(a["max-diff-pixel-ratio"] ? { maxDiffPixelRatio: Number(a["max-diff-pixel-ratio"]) } : {}) };
  fs.writeFileSync(path.join(work, "visual.spec.mjs"), `import { test, expect } from "@playwright/test";
const urls = ${JSON.stringify(urls.map((u) => [u, snapshotName(u)]))};
for (const [url, name] of urls) {
  test(url, async ({ page }) => {
    await page.goto(url, { waitUntil: "load" });
    await expect(page).toHaveScreenshot(name, ${JSON.stringify(options)});
  });
}
`);
  fs.writeFileSync(path.join(work, "playwright.config.mjs"), `export default {
  testDir: ".", workers: 1, retries: 0, timeout: 60000, reporter: [["json", { outputFile: "report.json" }]],
  snapshotPathTemplate: ${JSON.stringify(path.resolve(a.snapshots) + "/{arg}{ext}")},
  outputDir: "artifacts",
  use: { browserName: ${JSON.stringify(a.browser)}, viewport: { width: ${vw}, height: ${vh} } },
};
`);
  const started = Date.now();
  const cli = path.join(here, "node_modules", "@playwright", "test", "cli.js");
  const run = spawnSync(process.execPath, [cli, "test", "--config", path.join(work, "playwright.config.mjs"),
    ...(a.mode === "update" ? ["--update-snapshots=all"] : [])], { cwd: work, encoding: "utf8" });
  const reportFile = path.join(work, "report.json");
  if (!fs.existsSync(reportFile)) {
    console.error(run.stdout, run.stderr);
    process.exit(2);
  }
  const report = JSON.parse(fs.readFileSync(reportFile, "utf8"));
  if ((report.errors || []).length || walk(report).length !== urls.length) {
    console.error("Playwright did not run every URL:", JSON.stringify(report.errors || []).slice(0, 1500));
    process.exit(2);
  }
  const rows = walk(report).map(({ title, test }) => ({
    url: title, snapshot: snapshotName(title), mode: a.mode, browser: a.browser,
    durationMs: test.results?.reduce((s, r) => s + (r.duration || 0), 0) ?? null, ...classify(test),
  }));
  fs.writeFileSync(a.out, JSON.stringify({ playwright: report.config?.version ?? null, options, viewport: [vw, vh],
    wallMs: Date.now() - started, rows }, null, 2));
  fs.rmSync(work, { recursive: true, force: true });
  console.log(`${a.mode}: ${rows.map((r) => r.decision).join(" ")} -> ${a.out}`);
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) main();
