/**
 * QA Website Crawler v4.0 (evidence-aware)
 * --------------------------------------------------------
 * Folder per session: results/<label>-30-Aug-2026(12_38PM)/{screenshots,pdfs,summary.json}
 *
 * Changes from v3.9 (kept as index_v3.9_legacy.js, used for the ICCIT 2026 pilot):
 *  - Pages are de-duplicated by NORMALIZED URL (fragment and tracking parameters
 *    removed), so /, /#top and /#site-map are captured once, not three times.
 *  - Filenames are stable across sessions AND unique: <path>__<8-char hash of the
 *    normalized URL>.png. Two different pages can no longer collide (F6).
 *  - The manifest records what the Evidence Validation Layer needs: normalized and
 *    final URL (redirects), session and page id, document.readyState, viewport,
 *    image width/height, file size and SHA-256.
 *  - screenshotLimit / savePdf / viewport come from config.json or env vars.
 *
 * Capture contract (docs/EVIDENCE_CONTRACT.md, "Capture contract"):
 *  - normalizedUrl uses the versioned identity policy (url-v2, or url-v2-hash for hash-routed
 *    apps) from analysis/capture_contract.js, which is verified against the Python auditor with
 *    shared fixtures. Each entry also carries identityPolicy, stateLabel and stateId.
 *    stateLabel is an operator DECLARATION of the application state (e.g. "auth=anon"); the
 *    crawler does not observe it.
 *  - Each entry records readiness evidence measured immediately before the screenshot (document
 *    state, HTTP status, in-flight requests, network/DOM quiet time, fonts, images, page height
 *    before/after) and the capture environment (browser, platform, scale factor, viewport,
 *    locale, timezone). Evidence is recorded, never used to retry or hide a capture.
 */
import puppeteer from "puppeteer";
import fs from "fs-extra";
import path from "path";
import crypto from "crypto";
import { URL } from "url";
import { normalizeUrlV2, stateId, validLabel, evaluateReadiness, READINESS_POLICY } from "../analysis/capture_contract.js";

// === Configuration (config.json, overridable by env) ===
const config = JSON.parse(await fs.readFile("config.json", "utf-8"));
config.startUrl = process.env.START_URL || config.startUrl;
config.waitTime = Number(process.env.WAIT_TIME ?? config.waitTime ?? 30000);
config.maxDepth = Number(process.env.MAX_DEPTH ?? config.maxDepth ?? 3);
config.screenshotLimit = Number(process.env.SCREENSHOT_LIMIT ?? config.screenshotLimit ?? 20);
config.savePdf = String(process.env.SAVE_PDF ?? config.savePdf ?? "true") !== "false";
config.viewport = config.viewport || { width: 1366, height: 768 };
config.identityPolicy = process.env.IDENTITY_POLICY || config.identityPolicy || "url-v2";
config.stateLabel = process.env.STATE_LABEL || config.stateLabel || "default";
const runLabel = process.env.RUN_LABEL || "";
if (!validLabel(config.stateLabel)) throw new Error(`Invalid stateLabel: ${config.stateLabel}`);

/** Route identity under the configured policy; throws for URLs outside the contract. */
export function normalizeUrl(raw) {
  return normalizeUrlV2(raw, config.identityPolicy);
}

export function fileBaseFor(normUrl) {
  const u = new URL(normUrl);
  let p = `${u.pathname}${u.search}`.replace(/\/$/, "");
  if (p === "" || p === "/") p = "/home";
  const readable = p.replace(/\.(html?|php|aspx)$/i, "")
    .replace(/[^a-z0-9_-]+/gi, "_").replace(/^_+|_+$/g, "").slice(0, 80) || "home";
  const hash = crypto.createHash("sha1").update(normUrl).digest("hex").slice(0, 8);
  return `${readable}__${hash}`;
}

function formatTimestampFolder(now = new Date()) {
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const day = String(now.getDate()).padStart(2, "0");
  let hours = now.getHours();
  const minutes = String(now.getMinutes()).padStart(2, "0");
  const ampm = hours >= 12 ? "PM" : "AM";
  hours = hours % 12 || 12;
  return `${day}-${months[now.getMonth()]}-${now.getFullYear()}(${hours}_${minutes}${ampm})`;
}

const sanitizeFolderPart = (v) => v.trim().replace(/[^a-z0-9_-]+/gi, "-").replace(/^-+|-+$/g, "").toLowerCase();

// PNG width/height live in the IHDR chunk at bytes 16..23.
const pngSize = (buf) => ({ width: buf.readUInt32BE(16), height: buf.readUInt32BE(20) });
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

/** In-flight request count and time since the last network event, tracked from page creation. */
function trackNetwork(page) {
  const pending = new Set();
  let last = Date.now();
  page.on("request", (r) => { pending.add(r); last = Date.now(); });
  const done = (r) => { pending.delete(r); last = Date.now(); };
  page.on("requestfinished", done);
  page.on("requestfailed", done);
  return () => ({ pendingRequests: pending.size, networkQuietMs: Date.now() - last });
}

const pageHeight = () => Math.max(document.documentElement?.scrollHeight ?? 0, document.body?.scrollHeight ?? 0);

async function readinessBefore(page, network, mainStatus) {
  const dom = await page.evaluate(() => ({
    readyState: document.readyState,
    domQuietMs: Math.round(performance.now() - (window.__avqLastMutation ?? 0)),
    fonts: document.fonts ? document.fonts.status : "unsupported",
    imagesTotal: document.images.length,
    imagesIncomplete: [...document.images].filter((i) => !(i.complete && i.naturalWidth > 0)).length,
    heightBefore: Math.max(document.documentElement?.scrollHeight ?? 0, document.body?.scrollHeight ?? 0),
  }));
  return { policy: READINESS_POLICY, mainStatus, ...network(), ...dom };
}

async function captureEnvironment(browser, page) {
  const viewport = page.viewport() || config.viewport;
  const probe = await page.evaluate(() => ({
    deviceScaleFactor: window.devicePixelRatio,
    locale: navigator.language,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  }));
  return {
    browser: await browser.version(), platform: process.platform, ...probe,
    viewport: { width: viewport.width, height: viewport.height }, headless: config.headless ?? true,
  };
}

// === Session state ===
const sessionId = runLabel ? `${sanitizeFolderPart(runLabel)}-${formatTimestampFolder()}` : formatTimestampFolder();
const baseDir = path.join(process.cwd(), config.outputDir, sessionId);
const imgDir = path.join(baseDir, "screenshots");
const pdfDir = path.join(baseDir, "pdfs");
const visited = new Set();
const results = [];
let captured = 0;

async function crawlPage(browser, rawUrl, depth = 0) {
  if (captured >= config.screenshotLimit || depth > config.maxDepth) return;
  let normUrl;
  try { normUrl = normalizeUrl(rawUrl); } catch { return; }
  if (visited.has(normUrl)) return;
  visited.add(normUrl);

  const page = await browser.newPage();
  const network = trackNetwork(page);
  await page.evaluateOnNewDocument(() => {
    window.__avqLastMutation = performance.now();
    new MutationObserver(() => { window.__avqLastMutation = performance.now(); })
      .observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
  });
  const start = Date.now();
  let mainStatus = null;
  console.log(`Visiting (depth ${depth}): ${rawUrl}`);
  try {
    for (let attempt = 1; attempt <= 3; attempt++) {
      try {
        const response = await page.goto(rawUrl, { waitUntil: "domcontentloaded", timeout: 120000 });
        mainStatus = response ? response.status() : null;
        break;
      } catch (err) {
        console.warn(`  attempt ${attempt} failed: ${err.message}`);
        if (attempt === 3) throw err;
        await wait(5000);
      }
    }
    await wait(config.waitTime);

    const fileBase = fileBaseFor(normUrl);
    const screenshotPath = path.join(imgDir, `${fileBase}.png`);
    const readiness = await readinessBefore(page, network, mainStatus);
    const buf = await page.screenshot({ path: screenshotPath, fullPage: true });
    readiness.heightAfter = await page.evaluate(pageHeight);
    let pdfPath = null;
    if (config.savePdf) {
      pdfPath = path.join(pdfDir, `${fileBase}.pdf`);
      await page.pdf({ path: pdfPath, format: "A4", printBackground: true });
    }
    const readyState = await page.evaluate(() => document.readyState).catch(() => null);
    const finalUrl = page.url();
    let redirected = true;
    try { redirected = normalizeUrl(finalUrl) !== normUrl; } catch { /* non-http final URL (e.g. chrome-error://) */ }
    const environment = await captureEnvironment(browser, page);
    const verdict = evaluateReadiness(readiness);
    captured++;
    const { width, height } = pngSize(buf);
    results.push({
      url: rawUrl,
      normalizedUrl: normUrl,
      finalUrl,
      redirected,
      identityPolicy: config.identityPolicy,
      stateLabel: config.stateLabel,
      stateId: stateId(config.identityPolicy, normUrl, config.stateLabel),
      sessionId,
      pageId: captured,
      depth,
      screenshotPath,
      pdfPath,
      timeTaken: ((Date.now() - start) / 1000).toFixed(2),
      timestamp: new Date().toISOString(),
      readyState,
      readiness,
      environment,
      viewport: config.viewport,
      width,
      height,
      fileSize: buf.length,
      sha256: crypto.createHash("sha256").update(buf).digest("hex"),
    });
    console.log(`  [${captured}/${config.screenshotLimit}] ${fileBase}.png  ${width}x${height}  readiness: ${verdict.status}${verdict.codes.length ? " (" + verdict.codes.join(", ") + ")" : ""}`);
    if (captured >= config.screenshotLimit) return;

    const links = await page.$$eval("a", (as) => as.map((a) => a.href).filter((h) => h.startsWith(location.origin)));
    for (const link of links) {
      if (captured >= config.screenshotLimit) break;
      await crawlPage(browser, link, depth + 1);
    }
  } catch (error) {
    console.error(`  error at ${rawUrl}: ${error.message}`);
    results.push({
      url: rawUrl, normalizedUrl: normUrl, identityPolicy: config.identityPolicy, stateLabel: config.stateLabel,
      stateId: stateId(config.identityPolicy, normUrl, config.stateLabel),
      sessionId, error: error.message, timestamp: new Date().toISOString(),
    });
  } finally {
    await page.close().catch(() => {});
  }
}

async function main() {
  await fs.ensureDir(imgDir);
  if (config.savePdf) await fs.ensureDir(pdfDir);
  console.log(`Starting crawl of ${config.startUrl} -> ${baseDir}\n`);
  const browser = await puppeteer.launch({
    headless: config.headless ?? true,
    defaultViewport: config.viewport,
    args: ["--no-sandbox", "--disable-setuid-sandbox"],
  });
  try {
    await crawlPage(browser, config.startUrl);
  } finally {
    await browser.close();
  }
  const summaryPath = path.join(baseDir, "summary.json");
  await fs.writeJson(summaryPath, results, { spaces: 2 });
  console.log(`\nCaptured ${captured} pages. Manifest: ${summaryPath}`);
}

if (process.argv[1] && process.argv[1].endsWith("index.js")) {
  main().catch((e) => { console.error(e); process.exit(1); });
}
