// Run: node --test run.test.mjs   (parsing only; the browser run is exercised by benchmark/build.py)
import test from "node:test";
import assert from "node:assert/strict";
import { classify, snapshotName } from "./run.mjs";

const failed = (message) => ({ results: [{ status: "failed", errors: [{ message }] }] });

test("classification follows Playwright's messages", () => {
  assert.deepEqual(classify({ results: [{ status: "passed" }] }), { decision: "PASS", message: "", diffPixels: 0, sizeMismatch: false });
  const diff = classify(failed("Error: expect(page).toHaveScreenshot(expected) failed\n\n  11 pixels (ratio 0.01 of all image pixels) are different."));
  assert.equal(diff.decision, "ALARM");
  assert.equal(diff.diffPixels, 11);
  const size = classify(failed("Expected an image 800px by 819px, received 800px by 600px. 14652 pixels (ratio 0.03 of all image pixels) are different."));
  assert.equal(size.decision, "ALARM");
  assert.equal(size.sizeMismatch, true);
  assert.equal(classify(failed("A snapshot doesn't exist at /x.png, writing actual.")).decision, "ERROR");
  assert.equal(classify(failed("page.goto: net::ERR_CONNECTION_REFUSED")).decision, "ERROR");
  assert.equal(classify({ results: [] }).decision, "ERROR");
});

test("snapshot names are stable per URL", () => {
  assert.equal(snapshotName("http://a/"), snapshotName("http://a/"));
  assert.notEqual(snapshotName("http://a/"), snapshotName("http://a/b"));
});
