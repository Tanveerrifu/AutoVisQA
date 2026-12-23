// Run: node --test ssim_compare.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { PNG } from "pngjs";
import { ssimPair } from "./ssim_compare.js";

function png(file, w, h, paint) {
  const p = new PNG({ width: w, height: h });
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = (y * w + x) * 4; const v = paint(x, y);
    p.data[i] = p.data[i + 1] = p.data[i + 2] = v; p.data[i + 3] = 255;
  }
  fs.writeFileSync(file, PNG.sync.write(p));
}

test("identical images score 1, structural change scores lower, crop is reported", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "ssim-"));
  const tex = (x, y) => ((x >> 3) + (y >> 3)) % 2 ? 230 : 30;            // checkerboard texture
  png(path.join(dir, "a.png"), 64, 64, tex);
  png(path.join(dir, "b.png"), 64, 64, tex);
  png(path.join(dir, "c.png"), 64, 64, (x, y) => (x < 32 ? tex(x, y) : 128)); // half the structure removed
  png(path.join(dir, "d.png"), 64, 80, tex);
  assert.equal(ssimPair(path.join(dir, "a.png"), path.join(dir, "b.png")).mssim, 1);
  const changed = ssimPair(path.join(dir, "a.png"), path.join(dir, "c.png"));
  assert.ok(changed.mssim < 0.9, `expected a clear drop, got ${changed.mssim}`);
  const cropped = ssimPair(path.join(dir, "a.png"), path.join(dir, "d.png"));
  assert.equal(cropped.cropped, true);
  assert.deepEqual([cropped.width, cropped.height, cropped.curSize], [64, 64, [64, 80]]);
  assert.equal(cropped.comparisonContract.metric, "mean-ssim");
});
