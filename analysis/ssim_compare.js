/**
 * Structural-similarity comparator (a structurally different oracle from pixel counting).
 *
 *   node ssim_compare.js --results <dir> --ref <session> --cur <session> --out <label>
 *
 * Pairs primary captures by identity exactly like visual_diff_v5.js and computes mean SSIM with
 * ssim.js on the common top-left overlap. Records carry their own contract (metric "mean-ssim");
 * the evidence auditor deliberately applies no pixel-count invariant to them.
 */
import fs from "fs";
import path from "path";
import crypto from "crypto";
import { createRequire } from "module";
import { fileURLToPath } from "url";
import { PNG } from "pngjs";
import { ssim } from "ssim.js";
import { pageMap, cropTo } from "./visual_diff_v5.js";

const require = createRequire(import.meta.url);
const ssimVersion = require("ssim.js/package.json").version;
// Fixed and recorded; "original" downsampling follows Wang et al.'s reference implementation.
export const SSIM_OPTIONS = Object.freeze({ ssim: "weber", downsample: "original", windowSize: 11, k1: 0.01, k2: 0.03, bitDepth: 8 });

export function ssimPair(refPath, curPath) {
  const ba = fs.readFileSync(refPath), bb = fs.readFileSync(curPath);
  let A = PNG.sync.read(ba), B = PNG.sync.read(bb);
  const width = Math.min(A.width, B.width), height = Math.min(A.height, B.height);
  const cropped = A.width !== B.width || A.height !== B.height;
  const refSize = [A.width, A.height], curSize = [B.width, B.height];
  A = cropTo(A, width, height); B = cropTo(B, width, height);
  const { mssim } = ssim({ data: A.data, width, height }, { data: B.data, width, height }, SSIM_OPTIONS);
  return {
    mssim, width, height, cropped, refSize, curSize,
    refSha256: crypto.createHash("sha256").update(ba).digest("hex"),
    curSha256: crypto.createHash("sha256").update(bb).digest("hex"),
    comparisonContract: { version: 1, backend: "ssim.js", backendVersion: ssimVersion, metric: "mean-ssim",
      domain: "top-left-overlap", representation: "rgba8", ...SSIM_OPTIONS },
  };
}

function main() {
  const a = {};
  const argv = process.argv.slice(2);
  for (let i = 0; i < argv.length; i += 2) a[argv[i].replace(/^--/, "")] = argv[i + 1];
  if (!a.results || !a.ref || !a.cur || !a.out) {
    console.log("Usage: node ssim_compare.js --results <dir> --ref <session> --cur <session> --out <label>");
    process.exit(2);
  }
  const refDir = path.resolve(a.results, a.ref), curDir = path.resolve(a.results, a.cur);
  const refMap = pageMap(refDir), curMap = pageMap(curDir);
  const records = [], skipped = [];
  for (const [key, r] of refMap) {
    const c = curMap.get(key);
    if (!c) { skipped.push({ normalizedUrl: key, reason: "missing in current session" }); continue; }
    try {
      records.push({ normalizedUrl: key, refFile: r.file, curFile: c.file, refSession: path.basename(refDir),
        curSession: path.basename(curDir), stateId: r.stateId && r.stateId === c.stateId ? r.stateId : undefined,
        ...ssimPair(path.join(refDir, "screenshots", r.file), path.join(curDir, "screenshots", c.file)) });
    } catch (err) {
      skipped.push({ normalizedUrl: key, reason: `unreadable: ${err.message}` });
    }
  }
  for (const key of curMap.keys()) if (!refMap.has(key)) skipped.push({ normalizedUrl: key, reason: "missing in reference session" });
  const outDir = path.resolve(a.results, "ssim", a.out);
  fs.mkdirSync(outDir, { recursive: true });
  fs.writeFileSync(path.join(outDir, "ssim_summary.json"), JSON.stringify(records, null, 2));
  fs.writeFileSync(path.join(outDir, "skipped.json"), JSON.stringify(skipped, null, 2));
  console.log(`${records.length} SSIM records -> ${outDir} (${skipped.length} skipped)`);
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) main();
