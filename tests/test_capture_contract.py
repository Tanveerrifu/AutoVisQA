"""Capture contract: shared JS/Python fixtures, differential check, and audit integration."""
import copy
import itertools
import json
import random
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from evl import audit_sessions
from evl.capture import (environment_mismatches, environment_problems, evaluate_readiness,
                         normalize_url_v2, state_id)
try:
    from tests import test_audit
except ImportError:  # discovered with -s tests
    import test_audit

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = json.loads((ROOT / "tests/fixtures/capture_contract.json").read_text())
NODE = shutil.which("node")


class SharedFixtureTest(unittest.TestCase):
    def test_route_identity(self):
        for case in FIXTURES["urls"]:
            policy = case.get("policy", "url-v2")
            with self.subTest(case["input"], policy=policy):
                if case.get("error"):
                    with self.assertRaises(ValueError):
                        normalize_url_v2(case["input"], policy)
                else:
                    self.assertEqual(normalize_url_v2(case["input"], policy), case["expected"])

    def test_normalization_is_idempotent(self):
        for case in FIXTURES["urls"]:
            if case.get("error"):
                continue
            policy = case.get("policy", "url-v2")
            once = normalize_url_v2(case["input"], policy)
            self.assertEqual(normalize_url_v2(once, policy), once, case["input"])

    def test_state_id(self):
        for case in FIXTURES["stateIds"]:
            with self.subTest(case["policy"], label=case["label"][:12]):
                if case.get("error"):
                    with self.assertRaises(ValueError):
                        state_id(case["policy"], case["route"], case["label"])
                else:
                    self.assertEqual(state_id(case["policy"], case["route"], case["label"]), case["expected"])

    def test_readiness(self):
        base = FIXTURES["readiness"]["base"]
        for case in FIXTURES["readiness"]["cases"]:
            evidence = {**base, **case.get("set", {})}
            for key in case.get("drop", []):
                evidence.pop(key)
            if "replace" in case:
                evidence = case["replace"]
            with self.subTest(case["name"]):
                self.assertEqual(evaluate_readiness(evidence), {"status": case["status"], "codes": case["codes"]})

    def test_environment(self):
        base = FIXTURES["environment"]["base"]
        self.assertEqual(environment_problems(base), [])
        for case in FIXTURES["environment"]["cases"]:
            other = {**base, **case["other"]}
            with self.subTest(case["name"]):
                self.assertEqual(environment_problems(other), case["problems"])
                if case["mismatches"] is not None:
                    self.assertEqual(environment_mismatches(base, other), case["mismatches"])


PIECES = {
    "scheme": ["https://", "http://", "HTTPS://", "ftp://", ""],
    "host": ["example.org", "EXAMPLE.org", "example.org.", "bücher.example", "a_b.example", "-x.example", "[::1]", "u@example.org"],
    "port": ["", ":80", ":443", ":8080", ":0", ":0080", ":65536", ":x"],
    "path": ["", "/", "/a", "/a/", "/a/./b", "/a/../b", "/../..", "//", "/a%2fb", "/a%2Fb", "/%7e", "/%e4%b8%ad", "/中",
             "/a%", "/a%z", "/a b", "/{}", "/a%2e%2e/b", "/é/", "/a\\b", "/%00", "/a//"],
    "query": ["", "?", "?a=1", "?b=2&a=1", "?a=1&a=0", "?utm_source=x&q=1", "?Q=%7e", "?q=a+b", "?q=%FF", "?q=100%", "?x", "?=v",
              "?&&", "?k=%E4%B8%AD", "?a=b=c", "?q=%2B", "?%75tm_source=x&a=1",
              "?a=1&a-b=2", "?a-b=2&a=1&a.b=3&a_b=4", "?a=2&a=10&a=1", "?a%20b=1&a=2"],
    "fragment": ["", "#", "#top", "#/r", "#!/r", "#/r/?z=1&a=2", "#/r%2e/x"],
}


def generated_urls():
    rng = random.Random(20261223)
    keys = list(PIECES)
    urls = {"".join(rng.choice(PIECES[k]) for k in keys) for _ in range(1500)}
    return sorted(urls)


@unittest.skipUnless(NODE, "node is required for the cross-language check")
class DifferentialTest(unittest.TestCase):
    def test_python_and_javascript_agree(self):
        urls = generated_urls()
        script = (
            "import {normalizeUrlV2} from './analysis/capture_contract.js';"
            "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{"
            "const out=JSON.parse(s).map(([u,p])=>{try{return {ok:normalizeUrlV2(u,p)}}catch(e){return {err:String(e.message)}}});"
            "process.stdout.write(JSON.stringify(out))})")
        jobs = [(u, p) for u in urls for p in ("url-v2", "url-v2-hash")]
        done = subprocess.run([NODE, "--input-type=module", "-e", script], input=json.dumps(jobs),
                              capture_output=True, text=True, cwd=ROOT, check=True)
        results = json.loads(done.stdout)
        accepted = 0
        for (url, policy), js in zip(jobs, results):
            try:
                py = {"ok": normalize_url_v2(url, policy)}
            except ValueError:
                py = {"err": True}
            with self.subTest(url=url, policy=policy):
                self.assertEqual("ok" in py, "ok" in js, f"accept/reject disagreement: {py} vs {js}")
                if "ok" in py:
                    accepted += 1
                    self.assertEqual(py["ok"], js["ok"])
                    self.assertEqual(normalize_url_v2(py["ok"], policy), py["ok"])
        self.assertGreater(accepted, 500, "generator should exercise many accepted URLs")
        self.assertLess(accepted, len(jobs) - 500, "generator should exercise many rejected URLs")


class CaptureAuditTest(test_audit.AuditTest):
    """Reuses the synthetic archive from AuditTest and upgrades it to the capture contract."""

    def setUp(self):
        super().setUp()
        policy = "url-v2"
        route = normalize_url_v2(self.url, policy)
        self.entries[0].update({
            "identityPolicy": policy, "stateLabel": "auth=anon", "stateId": state_id(policy, route, "auth=anon"),
            "finalUrl": self.url, "redirected": False,
            "readiness": copy.deepcopy(FIXTURES["readiness"]["base"]),
            "environment": copy.deepcopy(FIXTURES["environment"]["base"])})
        self.record["stateId"] = self.entries[0]["stateId"]
        self.write(self.records, [self.record])
        self.publish()

    def publish(self):
        for folder in (self.ref, self.cur):
            self.write(folder / "summary.json", self.entries)

    def entry_for(self, side, **changes):
        """Change only one side's manifest entry."""
        entry = copy.deepcopy(self.entries[0])
        entry.update(changes)
        self.write((self.ref if side == "ref" else self.cur) / "summary.json", [entry])

    def strict(self, **kwargs):
        return self.audit(capture_evidence=True, **kwargs)["pairs"][0]

    def test_complete_with_full_capture_evidence(self):
        report = self.audit(capture_evidence=True)
        self.assertTrue(report["summary"]["complete"])
        self.assertEqual(set(report["pairs"][0]["checks"].values()), {"PASS"})
        self.assertIn("state_identity", report["pairs"][0]["checks"])
        self.assertEqual(self.cli("--records", str(self.records), "--require-capture-evidence", "--require-complete"), 0)

    def test_markdown_summary(self):
        md_path = self.root / "summary.md"
        self.entry_for("cur", readiness={**FIXTURES["readiness"]["base"], "pendingRequests": 1})
        self.assertEqual(self.cli("--records", str(self.records), "--require-capture-evidence", "--markdown", str(md_path)), 0)
        md = md_path.read_text()
        self.assertIn("Complete under checks: **False**", md)
        self.assertIn("| SUSPECT | 1 |", md)
        self.assertIn("NOT_READY", md)

    def test_default_audit_ignores_capture_evidence(self):
        pair = self.audit()["pairs"][0]
        self.assertNotIn("readiness", pair["checks"])

    def test_legacy_manifest_is_unverified_only_when_evidence_required(self):
        legacy = [{"url": self.url, "normalizedUrl": self.url, "screenshotPath": "screenshots/page.png", "timeTaken": "1"}]
        for folder in (self.ref, self.cur):
            self.write(folder / "summary.json", legacy)
        self.assertTrue(self.audit()["summary"]["complete"])
        pair = self.strict()
        self.assertEqual(pair["status"], "UNVERIFIED")
        self.assertTrue({"IDENTITY_POLICY_MISSING", "READINESS_MISSING", "ENVIRONMENT_MISSING"} <= {r["code"] for r in pair["reasons"]})
        self.assertEqual(self.cli("--records", str(self.records), "--require-capture-evidence", "--require-complete"), 1)

    def assertReason(self, pair, code, severity, status=None):
        match = [r for r in pair["reasons"] if r["code"] == code]
        self.assertTrue(match, f"{code} not in {pair['reasons']}")
        self.assertEqual(match[0]["severity"], severity)
        if status:
            self.assertEqual(pair["status"], status)

    def test_not_ready_capture_is_suspect_not_complete(self):
        bad = {**FIXTURES["readiness"]["base"], "pendingRequests": 3, "heightAfter": 3500}
        self.entry_for("cur", readiness=bad)
        pair = self.strict()
        self.assertReason(pair, "NOT_READY", "SUSPECT", "SUSPECT")
        self.assertEqual(pair["checks"]["readiness"], "FAIL")
        detail = [r for r in pair["reasons"] if r["code"] == "NOT_READY"][0]["detail"]
        self.assertEqual(detail, {"side": "cur", "reasons": ["PENDING_REQUESTS", "HEIGHT_CHANGED"]})

    def test_malformed_readiness_is_inconsistent(self):
        self.entry_for("ref", readiness={**FIXTURES["readiness"]["base"], "pendingRequests": "0"})
        self.assertReason(self.strict(), "READINESS_MALFORMED", "INCONSISTENT", "INCONSISTENT")

    def test_unsupported_readiness_policy_is_unverified(self):
        self.entry_for("ref", readiness={**FIXTURES["readiness"]["base"], "policy": "readiness-v9"})
        pair = self.strict()
        self.assertReason(pair, "READINESS_POLICY_UNSUPPORTED", "UNVERIFIED", "UNVERIFIED")
        self.assertEqual(pair["checks"]["readiness"], "SKIPPED")

    def test_environment_mismatch_is_suspect_and_malformed_is_inconsistent(self):
        self.entry_for("cur", environment={**FIXTURES["environment"]["base"], "deviceScaleFactor": 2, "platform": "linux"})
        pair = self.strict()
        self.assertReason(pair, "ENVIRONMENT_MISMATCH", "SUSPECT", "SUSPECT")
        self.assertEqual([r for r in pair["reasons"] if r["code"] == "ENVIRONMENT_MISMATCH"][0]["detail"],
                         ["platform", "deviceScaleFactor"])
        self.entry_for("cur", environment={**FIXTURES["environment"]["base"], "viewport": {"width": 0, "height": 1}})
        self.assertReason(self.strict(), "ENVIRONMENT_MALFORMED", "INCONSISTENT", "INCONSISTENT")

    def test_identity_must_be_reproducible_from_the_url(self):
        # A manifest that claims an identity its own URL does not produce (e.g. written by a different normalizer).
        self.entry_for("ref", url=self.url + "/")  # normalizes to the same identity: still fine
        self.assertEqual(self.strict()["status"], "CONSISTENT_UNDER_CHECKS")
        self.entry_for("ref", url="https://example.org/other")
        self.assertReason(self.strict(), "IDENTITY_NOT_REPRODUCIBLE", "INCONSISTENT", "INCONSISTENT")
        self.entry_for("ref", url="ftp://example.org/page")
        self.assertReason(self.strict(), "IDENTITY_NOT_REPRODUCIBLE", "INCONSISTENT")

    def test_state_id_label_and_policy_disagreements(self):
        self.entry_for("cur", stateId="0" * 64)
        self.assertReason(self.strict(), "STATE_ID_MISMATCH", "INCONSISTENT", "INCONSISTENT")
        route = normalize_url_v2(self.url)
        self.entry_for("cur", stateLabel="auth=admin", stateId=state_id("url-v2", route, "auth=admin"))
        self.assertReason(self.strict(), "STATE_LABEL_MISMATCH", "INCONSISTENT", "INCONSISTENT")
        self.entry_for("cur", identityPolicy="url-v2-hash")
        self.assertReason(self.strict(), "IDENTITY_POLICY_MISMATCH", "UNVERIFIED", "UNVERIFIED")

    def test_redirect_evidence(self):
        elsewhere = "https://example.org/login"
        self.entry_for("cur", finalUrl=elsewhere, redirected=True)
        self.assertReason(self.strict(), "REDIRECT_DIVERGENCE", "SUSPECT", "SUSPECT")
        self.entry_for("cur", finalUrl=elsewhere, redirected=False)
        self.assertReason(self.strict(), "REDIRECT_FLAG_MISMATCH", "INCONSISTENT")
        # Both sessions redirected to the same place: recorded, comparable, not a divergence.
        self.entry_for("ref", finalUrl=elsewhere, redirected=True)
        self.entry_for("cur", finalUrl=elsewhere, redirected=True)
        self.assertNotIn("REDIRECT_DIVERGENCE", self.codes({"pairs": [self.strict()]}))
        self.entry_for("cur", finalUrl="chrome-error://chromewebdata/", redirected=True)
        self.assertReason(self.strict(), "FINAL_URL_INVALID", "SUSPECT")
        self.entry_for("cur", finalUrl=None)
        self.assertReason(self.strict(), "FINAL_URL_MISSING", "UNVERIFIED")

    def test_record_must_carry_the_matching_state_id(self):
        record = dict(self.record)
        record.pop("stateId")
        self.write(self.records, [record])
        pair = self.strict()
        self.assertReason(pair, "RECORD_STATE_MISSING", "UNVERIFIED", "UNVERIFIED")
        self.assertEqual(pair["checks"]["record_identity"], "FAIL")
        self.write(self.records, [dict(self.record, stateId="f" * 64)])
        pair = self.strict()
        self.assertReason(pair, "RECORD_IDENTITY_MISMATCH", "INCONSISTENT", "INCONSISTENT")
        self.assertEqual([r for r in pair["reasons"] if r["code"] == "RECORD_IDENTITY_MISMATCH"][0]["detail"], ["stateId"])


@unittest.skipUnless(NODE, "node is required for the backend integration check")
class BackendStateIdTest(unittest.TestCase):
    def test_v5_copies_state_id_only_when_both_sessions_agree(self):
        from PIL import Image
        import numpy as np
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            route, policy = "https://example.org/p", "url-v2"
            pixels = np.full((20, 20, 4), 255, dtype=np.uint8)
            for name, label in (("a", "x"), ("b", "x"), ("c", "y")):
                (root / name / "screenshots").mkdir(parents=True)
                Image.fromarray(pixels).save(root / name / "screenshots/p.png")
                (root / name / "summary.json").write_text(json.dumps([{
                    "url": route, "normalizedUrl": route, "screenshotPath": "screenshots/p.png",
                    "identityPolicy": policy, "stateLabel": label, "stateId": state_id(policy, route, label)}]))
            for ref, cur, expected in (("a", "b", state_id(policy, route, "x")), ("a", "c", None)):
                subprocess.run([NODE, "analysis/visual_diff_v5.js", "--results", str(root), "--ref", ref,
                                "--cur", cur, "--out", f"{ref}{cur}"], cwd=ROOT, check=True, capture_output=True)
                record = json.loads((root / "visual_diffs_v5" / f"{ref}{cur}" / "visual_diff_summary.json").read_text())[0]
                self.assertEqual(record.get("stateId"), expected)


if __name__ == "__main__":
    unittest.main()
