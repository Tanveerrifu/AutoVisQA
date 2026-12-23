// Run: node --test capture_contract.test.mjs  (shares tests/fixtures/capture_contract.json with Python)
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { fileURLToPath } from "node:url";
import {
  normalizeUrlV2, stateId, evaluateReadiness, environmentProblems, environmentMismatches,
} from "./capture_contract.js";

const fixtures = JSON.parse(fs.readFileSync(
  fileURLToPath(new URL("../tests/fixtures/capture_contract.json", import.meta.url)), "utf8"));

test("route identity matches the shared fixtures", () => {
  for (const c of fixtures.urls) {
    const policy = c.policy || "url-v2";
    if (c.error) assert.throws(() => normalizeUrlV2(c.input, policy), undefined, JSON.stringify(c.input));
    else assert.equal(normalizeUrlV2(c.input, policy), c.expected, JSON.stringify(c.input));
  }
});

test("normalization is idempotent for every accepted fixture", () => {
  for (const c of fixtures.urls.filter((x) => !x.error)) {
    const policy = c.policy || "url-v2";
    const once = normalizeUrlV2(c.input, policy);
    assert.equal(normalizeUrlV2(once, policy), once, c.input);
  }
});

test("state identity matches the shared fixtures", () => {
  for (const c of fixtures.stateIds) {
    if (c.error) assert.throws(() => stateId(c.policy, c.route, c.label));
    else assert.equal(stateId(c.policy, c.route, c.label), c.expected);
  }
});

test("readiness evaluation matches the shared fixtures", () => {
  const { base, cases } = fixtures.readiness;
  for (const c of cases) {
    let ev = { ...base, ...(c.set || {}) };
    for (const key of c.drop || []) delete ev[key];
    if ("replace" in c) ev = c.replace;
    assert.deepEqual(evaluateReadiness(ev), { status: c.status, codes: c.codes }, c.name);
  }
});

test("environment comparison matches the shared fixtures", () => {
  const { base, cases } = fixtures.environment;
  assert.deepEqual(environmentProblems(base), []);
  for (const c of cases) {
    const other = { ...base, ...c.other };
    assert.deepEqual(environmentProblems(other), c.problems, c.name);
    if (c.mismatches !== null) assert.deepEqual(environmentMismatches(base, other), c.mismatches, c.name);
  }
});
