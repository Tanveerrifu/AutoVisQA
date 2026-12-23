// Run: node --test crawler/fileBase.test.mjs  (does not launch a browser)
import test from "node:test";
import assert from "node:assert/strict";
process.argv[1] = "test"; // keep index.js from starting a crawl
const { normalizeUrl, fileBaseFor, normalizeBrowserVersion, readUrlList } = await import("./index.js");

test("fragment URLs are the same page", () => {
  assert.equal(normalizeUrl("https://www.python.org/#top"), normalizeUrl("https://www.python.org/"));
});

test("filenames are unique per page and stable across runs", () => {
  const a = fileBaseFor(normalizeUrl("https://ex.org/w/index.php?title=A"));
  const b = fileBaseFor(normalizeUrl("https://ex.org/w/index.php?title=B"));
  assert.notEqual(a, b);
  assert.equal(a, fileBaseFor(normalizeUrl("https://ex.org/w/index.php?title=A")));
});

test("browser versions are normalised to the environment contract", () => {
  assert.equal(normalizeBrowserVersion("firefox/164.0a1"), "firefox/164.0");
  assert.equal(normalizeBrowserVersion("Chrome/127.0.6533.88"), "Chrome/127.0.6533.88");
  assert.equal(normalizeBrowserVersion("HeadlessChrome/131.0.1"), "HeadlessChrome/131.0.1");
  assert.throws(() => normalizeBrowserVersion("nightly"));
});

test("URL lists carry per-state labels and reject bad input", () => {
  const list = readUrlList(JSON.stringify(["https://ex.org/a#x", { url: "https://ex.org/b", stateLabel: "auth=admin" }]));
  assert.deepEqual(list.map((i) => [i.normalizedUrl, i.stateLabel]),
    [["https://ex.org/a", "default"], ["https://ex.org/b", "auth=admin"]]);
  assert.throws(() => readUrlList("[]"));
  assert.throws(() => readUrlList(JSON.stringify([{ url: "https://ex.org/", stateLabel: "bad label" }])));
  assert.throws(() => readUrlList(JSON.stringify([{ url: "ftp://ex.org/" }])));
  assert.throws(() => readUrlList(JSON.stringify([{ nourl: 1 }])));
});
