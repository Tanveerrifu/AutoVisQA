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
 *    locale, timezone). Evidence never hides a capture.
 *  - Optional: URLS_FILE (explicit state list with per-state labels), REPEAT=k (A/A repeat captures,
 *    role "repeat"), RECAPTURE=n with RECAPTURE_WAIT ms (bounded recapture while readiness is NOT_READY;
 *    earlier attempts kept with role "superseded"), BROWSER=chrome|firefox.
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
config.outputDir = process.env.OUTPUT_DIR || config.outputDir;
config.waitTime = Number(process.env.WAIT_TIME ?? config.waitTime ?? 30000);
config.maxDepth = Number(process.env.MAX_DEPTH ?? config.maxDepth ?? 3);
config.screenshotLimit = Number(process.env.SCREENSHOT_LIMIT ?? config.screenshotLimit ?? 20);
config.savePdf = String(process.env.SAVE_PDF ?? config.savePdf ?? "true") !== "false";
config.viewport = config.viewport || { width: 1366, height: 768 };
config.identityPolicy = process.env.IDENTITY_POLICY || config.identityPolicy || "url-v2";
config.stateLabel = process.env.STATE_LABEL || config.stateLabel || "default";
config.repeat = Number(process.env.REPEAT ?? config.repeat ?? 1);
config.recapture = Number(process.env.RECAPTURE ?? config.recapture ?? 0);
config.recaptureWait = Number(process.env.RECAPTURE_WAIT ?? config.recaptureWait ?? 2000);
config.browser = process.env.BROWSER || config.browser || "chrome";
config.urlsFile = process.env.URLS_FILE || config.urlsFile || null;
const runLabel = process.env.RUN_LABEL || "";
for (const [key, min, max] of [["repeat", 1, 20], ["recapture", 0, 10], ["recaptureWait", 0, 600000]]) {
  if (!Number.isInteger(config[key]) || config[key] < min || config[key] > max) throw new Error(`${key} must be an integer in [${min}, ${max}]`);
}
if (!["chrome", "firefox"].includes(config.browser)) throw new Error("BROWSER must be chrome or firefox");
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

/** "firefox/164.0a1" -> "firefox/164.0" (contract form); the raw string is kept separately. */
export function normalizeBrowserVersion(raw) {
  const m = /^([A-Za-z][A-Za-z ]*)\/(\d+(?:\.\d+)*)/.exec(String(raw));
  if (!m) throw new Error(`Unrecognised browser version: ${raw}`);
  return `${m[1]}/${m[2]}`;
}

async function captureEnvironment(browser, page) {
  const viewport = page.viewport() || config.viewport;
  const probe = await page.evaluate(() => ({
    deviceScaleFactor: window.devicePixelRatio,
    locale: navigator.language,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  }));
  return {
    browser: normalizeBrowserVersion(await browser.version()), browserRaw: await browser.version(),
    platform: process.platform, ...probe,
    viewport: { width: viewport.width, height: viewport.height }, headless: config.headless ?? true,
  };
}

// === Session state ===
const sessionId = runLabel ? `${sanitizeFolderPart(runLabel)}-${formatTimestampFolder()}` : formatTimestampFolder();
// resolve (not join) so an absolute OUTPUT_DIR works; relative paths behave as before.
const baseDir = path.resolve(process.cwd(), config.outputDir, sessionId);
const imgDir = path.join(baseDir, "screenshots");
const pdfDir = path.join(baseDir, "pdfs");
const visited = new Set();
const results = [];
let captured = 0;

async function openPage(browser) {
  const page = await browser.newPage();
  const network = trackNetwork(page);
  await page.evaluateOnNewDocument(() => {
    window.__avqLastMutation = performance.now();
    new MutationObserver(() => { window.__avqLastMutation = performance.now(); })
      .observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
  });
  return { page, network };
}

async function navigate(page, rawUrl) {
  for (let attempt = 1; attempt <= 3; attempt++) {
    try {
      const response = await page.goto(rawUrl, { waitUntil: "domcontentloaded", timeout: 120000 });
      return response ? response.status() : null;
    } catch (err) {
      console.warn(`  navigation attempt ${attempt} failed: ${err.message}`);
      if (attempt === 3) throw err;
      await wait(5000);
    }
  }
}

/** One screenshot with readiness measured just before it and the height just after it. */
async function shoot(page, network, mainStatus, file) {
  const readiness = await readinessBefore(page, network, mainStatus);
  const buf = await page.screenshot({ path: file, fullPage: true });
  readiness.heightAfter = await page.evaluate(pageHeight);
  return { buf, readiness, verdict: evaluateReadiness(readiness), at: new Date().toISOString() };
}

function entry(common, shot, file, extra) {
  const { width, height } = pngSize(shot.buf);
  return {
    ...common, ...extra, screenshotPath: file, timestamp: shot.at, readiness: shot.readiness,
    width, height, fileSize: shot.buf.length, sha256: crypto.createHash("sha256").update(shot.buf).digest("hex"),
  };
}

/**
 * Capture one page. Bounded recapture (RECAPTURE=n) waits and re-shoots while readiness evidence says
 * NOT_READY; every earlier attempt stays in the manifest with role "superseded". Repeat captures
 * (REPEAT=k) navigate again in a fresh page and are stored with role "repeat" for A/A noise estimation.
 * Only the "primary" entry is paired by the comparison backends.
 */
async function capturePage(browser, rawUrl, normUrl, label, depth) {
  const start = Date.now();
  const base = fileBaseFor(normUrl);
  const ident = { url: rawUrl, normalizedUrl: normUrl, identityPolicy: config.identityPolicy, stateLabel: label,
    stateId: stateId(config.identityPolicy, normUrl, label), sessionId, depth, viewport: config.viewport };
  let links = [];
  const { page, network } = await openPage(browser);
  try {
    const mainStatus = await navigate(page, rawUrl);
    await wait(config.waitTime);
    const shots = [];
    for (let attempt = 1; ; attempt++) {
      const file = path.join(imgDir, `${base}${attempt > 1 ? `__a${attempt}` : ""}.png`);
      const shot = await shoot(page, network, mainStatus, file);
      shots.push({ file, shot });
      if (shot.verdict.status === "READY" || attempt > config.recapture) break;
      console.log(`  not ready (${shot.verdict.codes.join(", ")}); recapture ${attempt}/${config.recapture} after ${config.recaptureWait} ms`);
      await wait(config.recaptureWait);
    }
    const finalUrl = page.url();
    let redirected = true;
    try { redirected = normalizeUrl(finalUrl) !== normUrl; } catch { /* non-http final URL (e.g. chrome-error://) */ }
    const environment = await captureEnvironment(browser, page);
    const readyState = await page.evaluate(() => document.readyState).catch(() => null);
    let pdfPath = null;
    if (config.savePdf) {
      pdfPath = path.join(pdfDir, `${base}.pdf`);
      await page.pdf({ path: pdfPath, format: "A4", printBackground: true });
    }
    captured++;
    const common = { ...ident, finalUrl, redirected, environment, readyState, pageId: captured, pdfPath,
      timeTaken: ((Date.now() - start) / 1000).toFixed(2), attempts: shots.length };
    shots.forEach(({ file, shot }, i) => results.push(entry(common, shot, file, {
      role: i === shots.length - 1 ? "primary" : "superseded", attempt: i + 1,
    })));
    const last = shots[shots.length - 1].shot;
    console.log(`  [${captured}] ${path.basename(shots[shots.length - 1].file)}  ${pngSize(last.buf).width}x${pngSize(last.buf).height}` +
      `  readiness: ${last.verdict.status}${last.verdict.codes.length ? " (" + last.verdict.codes.join(", ") + ")" : ""}` +
      `${shots.length > 1 ? `  attempts: ${shots.length}` : ""}`);
    links = await page.$$eval("a", (as) => as.map((a) => a.href).filter((h) => h.startsWith(location.origin))).catch(() => []);
  } catch (error) {
    console.error(`  error at ${rawUrl}: ${error.message}`);
    results.push({ ...ident, role: "primary", error: error.message, timestamp: new Date().toISOString() });
    return [];
  } finally {
    await page.close().catch(() => {});
  }
  for (let r = 2; r <= config.repeat; r++) {
    const { page: rp, network: rn } = await openPage(browser);
    try {
      const status = await navigate(rp, rawUrl);
      await wait(config.waitTime);
      const file = path.join(imgDir, `${base}__r${r}.png`);
      const shot = await shoot(rp, rn, status, file);
      results.push(entry({ ...ident, finalUrl: rp.url(), environment: await captureEnvironment(browser, rp) }, shot, file,
        { role: "repeat", repeatIndex: r }));
    } catch (error) {
      results.push({ ...ident, role: "repeat", repeatIndex: r, error: error.message, timestamp: new Date().toISOString() });
    } finally {
      await rp.close().catch(() => {});
    }
  }
  return links;
}

async function crawlPage(browser, rawUrl, depth = 0) {
  if (captured >= config.screenshotLimit || depth > config.maxDepth) return;
  let normUrl;
  try { normUrl = normalizeUrl(rawUrl); } catch { return; }
  if (visited.has(normUrl)) return;
  visited.add(normUrl);
  console.log(`Visiting (depth ${depth}): ${rawUrl}`);
  const links = await capturePage(browser, rawUrl, normUrl, config.stateLabel, depth);
  for (const link of links) {
    if (captured >= config.screenshotLimit) break;
    await crawlPage(browser, link, depth + 1);
  }
}

/** URL-list mode: capture exactly the listed states, each with its own declared label; no link following. */
export function readUrlList(text) {
  const list = JSON.parse(text);
  if (!Array.isArray(list) || !list.length) throw new Error("URL list must be a nonempty JSON array");
  return list.map((item, i) => {
    const it = typeof item === "string" ? { url: item } : item;
    if (!it || typeof it.url !== "string") throw new Error(`URL list item ${i} needs a url`);
    const label = it.stateLabel ?? config.stateLabel;
    if (!validLabel(label)) throw new Error(`URL list item ${i}: invalid stateLabel ${label}`);
    return { url: it.url, normalizedUrl: normalizeUrl(it.url), stateLabel: label };
  });
}

async function main() {
  await fs.ensureDir(imgDir);
  if (config.savePdf) await fs.ensureDir(pdfDir);
  const list = config.urlsFile ? readUrlList(await fs.readFile(config.urlsFile, "utf-8")) : null;
  console.log(`Starting ${list ? `${list.length} listed states` : `crawl of ${config.startUrl}`} with ${config.browser} -> ${baseDir}\n`);
  // Puppeteer 22 selects Firefox with product + WebDriver BiDi; an unknown option is silently ignored,
  // so the launched browser is checked instead of trusted.
  const browser = await puppeteer.launch({
    ...(config.browser === "firefox" ? { product: "firefox", protocol: "webDriverBiDi" } : { product: "chrome" }),
    headless: config.headless ?? true,
    defaultViewport: config.viewport,
    args: config.browser === "chrome" ? ["--no-sandbox", "--disable-setuid-sandbox"] : [],
  });
  const launched = (await browser.version()).toLowerCase();
  if (!launched.includes(config.browser)) {
    await browser.close();
    throw new Error(`Requested ${config.browser} but launched ${launched}`);
  }
  try {
    if (list) {
      const seen = new Set();
      for (const item of list) {
        const key = `${item.normalizedUrl}\n${item.stateLabel}`;
        if (seen.has(key)) throw new Error(`duplicate state in URL list: ${item.url} (${item.stateLabel})`);
        seen.add(key);
        console.log(`Capturing ${item.url} [${item.stateLabel}]`);
        await capturePage(browser, item.url, item.normalizedUrl, item.stateLabel, 0);
      }
    } else {
      await crawlPage(browser, config.startUrl);
    }
  } finally {
    await browser.close();
  }
  const summaryPath = path.join(baseDir, "summary.json");
  await fs.writeJson(summaryPath, results, { spaces: 2 });
  console.log(`\nCaptured ${captured} pages (${results.length} manifest entries). Manifest: ${summaryPath}`);
}

if (process.argv[1] && process.argv[1].endsWith("index.js")) {
  main().catch((e) => { console.error(e); process.exit(1); });
}
